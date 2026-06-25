# C2 — IndexingJob Pipeline (Sequence View)

> **목적**: 사용자가 YouTube URL을 등록한 순간부터 Hybrid Index (Qdrant + BM25)를 구축하는 IndexingJob의 시간 순서를 보여주는 시퀀스.
> **범위**: Phase 1 (Stage 1~7). `keyframe_extract`·`ocr_vision`(Phase 4), `note_init` + `note` source 인덱싱(Phase 5)은 의도적으로 제외.
> **명세 의존**: [CONTEXT.md §Async Processing](../../CONTEXT.md), [ADR 0003](../adr/0003-single-qdrant-collection-with-source-payload.md), [ADR 0006](../adr/0006-caption-first-pipeline-with-stt-fallback.md), [PRD 0001](../prd/0001-phase1-text-rag-ask.md)
> 버전: v0.1 — 2026-05-21

> **Stage 정의 (정합화 완료, 2026-05-21)**
> Canonical 순서 — CLAUDE.md §3.2 + CONTEXT.md §Stage + PRD 0001 동기화 완료:
> `transcript_fetch → chapter_split → chunking → chapter_summarize → embedding → qdrant_upsert → bm25_build → keyframe_extract (Phase 4) → ocr_vision (Phase 4) → note_init (Phase 5)`
>
> Phase 1 활성: 1~7. `chapter_summarize`(Phase 1, retrieval 최적화)와 `note_init`(Phase 5, 학습 노트 최적화)은 프롬프트·출력 형식이 달라 분리 Stage. 본 다이어그램은 Phase 1 활성 Stage만 그림 (Phase 4·5는 §하단 "후속 Phase 추가 예정" 참고).

---

## Stage 시퀀스 다이어그램

```mermaid
sequenceDiagram
  autonumber
  actor U as 👤 User
  participant FE as 🖥️ Frontend
  participant API as ⚙️ FastAPI (api)
  participant App as 🧠 IndexingPipeline (application)
  participant W as 🔄 Worker (BackgroundTasks)
  participant YT as 🌐 YouTube (yt-dlp)
  participant LLM as 🤖 OpenAI (GPT-4o-mini)
  participant Emb as 🔤 bge-m3 (local, 1024d)
  participant QD as 💾 Qdrant
  participant BM25 as 🔤 rank_bm25
  participant PG as 💾 Supabase Postgres
  participant JS as 📒 JobStore

  U->>FE: YouTube URL 입력
  FE->>API: POST /videos {url}
  API->>App: register_video(url, user_id)
  App->>App: URL 정규화 → video_id 도출 (yt-dlp ID)
  App->>PG: INSERT videos(video_id)  -- title/duration NULL (yt-dlp 이후 채움)<br/>INSERT users_videos(user_id, video_id)
  App->>JS: create indexing_jobs(status=pending,<br/>stage=NULL, stage_index=NULL, total_stages=7)<br/>※ stage_index는 1-based, Stage 1 진입 시 1
  API-->>FE: 201 {video_id, job_id,<br/>already_indexed:false, already_indexing:false}
  FE-->>U: "인덱싱 중…" + GET /jobs/{id} polling

  App->>W: enqueue run_job(job_id)
  Note over W,JS: Stage 진입 전 indexing_jobs.status=running.<br/>Stage마다 멱등 확인 (chunk_id 결정성 + JobStore stage 진행) → 완료 Stage skip.

  rect rgba(212, 237, 218, 0.4)
    Note over W,YT: ① transcript_fetch  (Caption-first, ADR 0006)
    W->>YT: yt-dlp 자막 + 메타 (kind, title, duration)
    alt kind ∈ {manual, auto-generated}
      YT-->>W: Segment[] (메모리 보관, 다음 Stage로 전달)<br/>+ title/duration
      W->>PG: UPDATE videos SET title, duration_sec
    else kind = none
      W->>JS: Stage failed, error_code="no_transcript"
      Note over W: Phase 6: STT fallback 진입.<br/>Phase 1: 명시적 Job 실패 (사일런트 실패 금지)
    end
  end

  rect rgba(255, 243, 205, 0.4)
    Note over W,LLM: ② chapter_split (LLM 의미 분할만, ADR 0011)
    W->>LLM: chapter_split 프롬프트 (semantic 분할)
    LLM-->>W: Chapter 경계 (title, start_sec)
    alt 빈 결과 / LLM 호출 실패
      W->>JS: Stage failed (NoChaptersError, fallback 없음)
    end
    W->>PG: UPSERT chapters (chapter_id, chapter_index,<br/>title, start_sec, end_sec)<br/>UNIQUE (video_id, chapter_index)
  end

  rect rgba(204, 229, 255, 0.4)
    Note over W: ③ chunking (in-memory, 결정적 chunk_id)
    W->>W: Segments + Chapters → caption Chunks<br/>(60s 윈도우 + 10s overlap, Chapter 경계 미넘김)<br/>chunk_id = "{video_id}:caption:{chapter_index}:{offset}"
    Note over W: 별도 staging 테이블 없음 (PRD 0001).<br/>재시작 시 chapter row + yt-dlp segments로 재실행 → 동일 chunk_id
  end

  rect rgba(255, 230, 230, 0.5)
    Note over W,LLM: ④ chapter_summarize (in-memory, summary Chunk 생성)
    loop 각 Chapter
      W->>LLM: chapter_summarize 프롬프트
      LLM-->>W: Chapter 요약 텍스트
    end
    W->>W: summary Chunk 생성 (Chapter당 1개)<br/>chunk_id = "{video_id}:summary:{chapter_index}"
  end

  rect rgba(245, 230, 255, 0.4)
    Note over W,QD: ⑤ embedding + ⑥ qdrant_upsert
    par caption Chunk
      W->>Emb: embed(caption chunk text) — 배치
      Emb-->>W: vectors(1024d)
      W->>QD: upsert {vector, payload:{<br/>chunk_id, video_id, chapter_index,<br/>start_sec, end_sec, text, source:"caption",<br/>segments:[{start_sec,end_sec,text}]}}
    and summary Chunk
      W->>Emb: embed(chapter summary)
      Emb-->>W: vectors(1024d)
      W->>QD: upsert {vector, payload:{<br/>chunk_id, video_id, chapter_index,<br/>start_sec=chapter.start_sec,<br/>end_sec=chapter.end_sec,<br/>text=summary, source:"summary"}}
    end
    Note over QD: 단일 collection `chunks`. 결정적 chunk_id → 재실행 시 덮어쓰기 (ADR 0003)
  end

  rect rgba(248, 215, 218, 0.4)
    Note over W,BM25: ⑦ bm25_build
    W->>QD: scan(video_id, source="caption") → chunk text
    W->>BM25: build index(caption Source Chunk text)
    Note over W: lazy rebuild — 서버 재시작 시 Qdrant chunk 텍스트로 재구성 (PRD 0001 Adapters)
  end

  W->>PG: UPDATE videos SET indexed_at = NOW()
  W->>JS: indexing_jobs.status=completed, stage_index=7

  Note over FE,API: FE polling (GET /jobs/{id})
  FE->>API: GET /jobs/{job_id}
  API->>PG: SELECT status, stage, stage_index FROM indexing_jobs
  PG-->>API: {status:"completed", stage_index:7, total_stages:7}
  API-->>FE: job completed
  FE->>API: GET /videos/{id}
  API->>PG: SELECT videos JOIN chapters
  PG-->>API: title, duration, indexed_at, chapters[]
  API-->>FE: {video_id, title, chapters:[{chapter_index, title, start_sec, end_sec}]}
  FE-->>U: 인덱싱 완료 (Chapter 목차 + Ask 진입 가능)
```

---

## Stage 책임 · 출력 · 실패 정책

| # | Stage | 출력 | 영속 위치 | 멱등 키 | 실패 정책 |
|---|---|---|---|---|---|
| ① | `transcript_fetch` | `Segment[]`, `kind`, title, duration | videos.title/duration_sec UPDATE. Segment[]는 메모리 (이후 Chunk payload로 흡수) | yt-dlp 결정성 | `kind=none` → Job failed, `error_code=no_transcript` (Phase 6 STT fallback) |
| ② | `chapter_split` | Chapter 경계 | `chapters` UPSERT (UNIQUE (video_id, chapter_index)) | (video_id, chapter_index) | LLM 의미 분할만 (ADR 0011). 빈 결과·LLM 실패 → Job `failed` (fallback 없음) |
| ③ | `chunking` | caption `Chunk[]` (in-memory) | 별도 테이블 없음. Qdrant payload가 source of truth | 결정적 `chunk_id = {video_id}:caption:{chapter_index}:{offset}` | 입력 segments 0개 → 명시적 throw |
| ④ | `chapter_summarize` | Chapter 요약 텍스트 → summary `Chunk` (Chapter당 1개) | 별도 테이블 없음. Qdrant payload가 source of truth | 결정적 `chunk_id = {video_id}:summary:{chapter_index}` | OpenAI 일시 실패 → exponential backoff (max 3) |
| ⑤ | `embedding` | `Vector[1024d]` | 메모리 (다음 Stage로 전달) | Stage 비영속, qdrant_upsert 멱등성에 의존 | bge-m3 미가용 → 명시적 throw, Job `failed` |
| ⑥ | `qdrant_upsert` | Qdrant points (payload `source ∈ {caption, summary}`) | Qdrant 단일 collection `chunks` | 결정적 `chunk_id` → upsert 덮어쓰기 | Qdrant 실패 → Stage 단위 재시도 (max 3) |
| ⑦ | `bm25_build` | BM25 in-memory index | 비영속. lazy rebuild (재시작 시 Qdrant scan으로 재구성) | (video_id) | caption Source만 대상. 실패 시 단일 재시도 |

→ 각 Stage 멱등 + JobStore 단위 진행 추적 → 재시작 시 완료된 Stage skip. 결정적 `chunk_id` 생성 규칙은 PRD 0001 Qdrant Schema 참고.

### 후속 Phase 추가 예정 (현재 다이어그램 외)

| # | Stage | Phase | 비고 |
|---|---|---|---|
| ⑧ | `keyframe_extract` | Phase 4 | OpenCV 씬 체인지 + 휴리스틱 필터 |
| ⑨ | `ocr_vision` | Phase 4 | EasyOCR + Vision caption → `ocr`·`vision` Source Chunk |
| ⑩ | `note_init` | Phase 5 | Chapter별 `transcript_distilled` 생성 + Note row 초기화. PRD `0002-phase5-notes-and-recall` (예정) 에서 정의 |

---

## 사일런트 실패 금지 — 명시적 에러 경로

CLAUDE.md §1 절대 규칙 ("외부 의존 실패 시 명시적 throw + 상태 기록") 적용 지점:

| 실패 지점 | 처리 |
|---|---|
| yt-dlp `kind=none` | Job `failed`, `error_code=no_transcript`. FE는 "자막 없는 영상" 안내. PRD 0001 §API 에러 코드 |
| OpenAI rate limit | exponential backoff (max 3 retry) → 초과 시 Stage `failed`, Job 중단 (`error_code=indexing_failed`) |
| bge-m3 로드 실패 | 즉시 throw. Job `failed` |
| Qdrant 연결 실패 | upsert 트랜잭션 단위 롤백, Stage 재시도. 3회 초과 시 Job `failed` |
| Supabase Postgres 실패 | 명시적 throw. catch-all 금지 |

→ 모든 실패는 `indexing_jobs.status='failed'` + `indexing_jobs.error` jsonb 에 흔적 남김. videos 테이블에 status 컬럼 없음.

---

## 핵심 데이터 흐름 요약 (Phase 1)

```
YouTube ──(yt-dlp)──> Segment[] (in-mem) ──> caption Chunk (60s + 10s overlap)
                                                       │
                                                       └──> Qdrant (payload.source=caption,
                                                              segments[] embedded)
                                                                    │
                                                                    └──> BM25 (lazy rebuild,
                                                                          Qdrant scan)

Chapter ──(LLM chapter_summarize)──> summary Chunk ──> Qdrant (payload.source=summary)
```

Phase 4+ 추가될 흐름 (참고용):

```
Chapter ──(LLM note_init, Phase 5)──> transcript_distilled ──> Note row
Note 3-field ──(Phase 5, ADR 0007)──> note Chunk ──> Qdrant (payload.source=note)
Keyframe ──(Phase 4)──> OCR/Vision text ──> Qdrant (payload.source ∈ {ocr, vision})
```

---

## SPOF · 운영 노트

- **Qdrant payload 인덱스 필수**: `source`, `video_id` 에 인덱스 생성 안 하면 Phase 1 단일 collection 전략의 필터 비용 폭증
- **BM25 in-memory**: 영속화 없음. 워커 재시작 시 Qdrant scan(video_id, source=caption)으로 lazy rebuild. Phase 6 (Arq) 전환 시 다수 워커 공유 전략 재검토 (현재 단일 프로세스 전제)
- **bge-m3 배치 크기**: M2 16GB 기준 32 chunk 배치 권장. 측정 후 운영 명령어 섹션 (CLAUDE.md §4.2) 갱신
- **OpenAI 비용 (Phase 1)**: `chapter_split` LLM fallback 0~1회 + `chapter_summarize` Chapter당 1회. 영상 1시간(Chapter 6개) ≈ 6~7 호출. Phase 5 진입 시 `note_init` Chapter당 +1회

---

## 변경 이력

| 버전 | 날짜 | 변경 |
|---|---|---|
| v0.1 | 2026-05-21 | 초안. CLAUDE.md + CONTEXT.md Stage 정합화 완료 (note_init Phase 3 배치 결정). PRD 0001 사양 (Postgres 스키마·결정적 chunk_id·Qdrant payload·에러 코드)에 정렬 |
| v0.2 | 2026-05-21 | C3: videos INSERT 순서 교정 (POST /videos 시점에는 video_id만, title/duration은 transcript_fetch 후 UPDATE). I1: 201 응답에 `already_indexed: false` 추가. I2: summary payload `end_sec` 추가. I5: stage_index 1-based 명시, 초기값 NULL |
| v0.3 | 2026-06-22 | ROADMAP Phase 재배치 반영: 멀티모달(`keyframe_extract`·`ocr_vision`) Phase 5→4, `note_init`/`note` source Phase 3→5, STT 폴백 Phase 5→6. 후속 Stage 표 순서·번호(⑧⑨⑩)를 Phase 순(keyframe·ocr_vision → note_init)으로 교정 |
