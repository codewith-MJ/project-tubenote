# PRD — Phase 1 MVP: Text-RAG Ask on a Single Video

본 PRD는 ROADMAP.md의 Phase 1 범위만 다룬다. Phase 2 이후는 별도 PRD로 분리.

## Problem Statement

학습자는 YouTube에 흩어진 정보·강의 영상에서 필요한 내용을 빠르게 찾고 이해해야 한다. 영상 길이가 길어질수록 (1) 원하는 발언 지점을 찾는 데 시간이 오래 걸리고, (2) 영상이 무엇을 말했는지 정리·검색 가능한 형태로 남지 않으며, (3) 학습이 누적되지 않아 동일 영상을 다시 봐도 같은 노력이 반복된다.

## Solution

사용자가 YouTube URL을 등록하면 영상의 자막을 가져와 Chunk·Chapter로 구조화하고 Multi-indexing RAG 인덱스를 구축한다. 사용자는 영상에 대해 자연어로 **Ask**할 수 있고, 답변에는 영상 시점을 가리키는 **Citation**이 포함되어 클릭 시 해당 Anchor로 점프한다. Router는 질의를 Route로 분류해 각 Specialist 서브그래프로 분기, 적절한 Source 기반으로 답한다.

Phase 1은 텍스트 자막만 다루며(Caption·Summary Source 2종), Citation 기반 Ask 경험과 평가 가능한 baseline 파이프라인을 완성하는 것을 목표로 한다.

## User Stories

1. 학습자로서, YouTube URL을 등록하고 싶다. 그래야 영상을 학습 어시스턴트에 추가할 수 있다.
2. 학습자로서, 영상 등록 후 현재 IndexingJob의 Stage 진행률을 보고 싶다. 그래야 언제 Ask를 시작할 수 있는지 알 수 있다.
3. 학습자로서, 자막이 없는 영상을 등록했을 때 명확한 실패 메시지를 받고 싶다. 그래야 다른 영상을 시도할지 STT 폴백을 기다릴지 판단할 수 있다 (STT는 Phase 5).
4. 학습자로서, 인덱싱이 끝난 영상에 자연어로 질문하고 싶다. 그래야 긴 영상을 처음부터 보지 않고도 핵심을 얻을 수 있다.
5. 학습자로서, 답변이 스트리밍되어 표시되기를 원한다. 그래야 응답 지연을 체감하지 않는다.
6. 학습자로서, 답변에 포함된 `[mm:ss]` Citation을 클릭하면 영상이 해당 Anchor로 점프하기를 원한다. 그래야 답변 근거를 직접 확인할 수 있다.
7. 학습자로서, 한 문장에 여러 Anchor가 인용될 수 있기를 원한다. 그래야 여러 부분에서 같은 내용을 다룰 때 모두 확인할 수 있다.
8. 학습자로서, "이 영상 핵심 3가지" 같은 종합 질문도 답변되기를 원한다. 그래야 Chapter 수준의 요약을 얻을 수 있다 (overview Route).
9. 학습자로서, 영상 뷰어에서 YouTube를 직접 재생할 수 있기를 원한다. 그래야 답변과 영상 시청을 한 화면에서 할 수 있다.
10. 학습자로서, 인덱싱 중인 영상에는 Ask가 비활성화되기를 원한다. 그래야 불완전한 결과를 받지 않는다.
11. 학습자로서, Google 계정으로 로그인하고 싶다. 그래야 별도 계정 생성 없이 시작할 수 있다.
12. 학습자로서, 내가 라이브러리에 추가한 영상 목록만 보이기를 원한다. 그래야 다른 사용자의 활동에 방해받지 않는다.
13. 학습자로서, 다른 사용자가 이미 인덱싱한 영상을 등록하면 즉시 Ask가 가능하기를 원한다(ADR 0008). 그래야 매번 인덱싱을 기다리지 않는다.
14. 학습자로서, 다른 사용자가 인덱싱을 진행 중인 영상을 등록하면 별도 인덱싱 없이 같은 진행 상태를 공유하기를 원한다. 그래야 중복 작업을 기다리지 않는다.
15. 학습자로서, 답변 본문 외에 인용된 원문 Quote·Source 정보가 같이 표시되기를 원한다. 그래야 LLM이 근거를 가공하지 않았는지 확인할 수 있다.
16. 학습자로서, IndexingJob이 중간 Stage에서 실패하면 실패한 Stage 정보를 보고 싶다. 그래야 재시도 또는 신고 판단을 할 수 있다.
17. 학습자로서, 인덱싱이 완료된 영상의 메타데이터(제목·길이·등록일·Chapter 목차)를 보고 싶다. 그래야 영상을 식별·관리할 수 있다.
18. 학습자로서, 길이 제한을 초과하는 영상을 등록하면 명확한 거부 사유를 받고 싶다. 그래야 잘못된 입력을 신속히 인지할 수 있다.
19. 학습자로서, 라이브러리에서 영상을 제거할 수 있기를 원한다. 그래야 더 이상 학습하지 않는 영상을 정리할 수 있다.
20. 학습자로서, 로그아웃이 한 번의 클릭으로 가능하기를 원한다.
21. 개발자로서, 모든 답변이 Citation을 반드시 포함하기를 원한다. 그래야 근거 없는 답변(hallucination)을 줄일 수 있다.
22. 개발자로서, Router가 분류한 Route를 응답 메타데이터에 노출하기를 원한다. 그래야 디버깅·평가가 가능하다.
23. 개발자로서, LangGraph 실행 trace가 LangSmith에 기록되기를 원한다. 그래야 노드별 레이턴시·토큰 사용량을 사후 분석할 수 있다.

## Implementation Decisions

### Architecture

- **Hexagonal (경량) + Ports & Adapters**. 의존성 방향: `api → application → domain ← ports ← adapters`.
- 도메인 레이어는 외부 의존 0 (pytest 단위 테스트 빠름).
- 모든 외부 의존(LLM, Embedder, VectorStore, SparseIndex, Reranker, JobStore, TranscriptSource)은 ports로 정의, 어댑터로 구현.
- LangGraph는 `graph/`에 격리, 각 노드는 application 서비스 함수 호출의 wrapper.
- LangChain 의존 없음. LangGraph만 사용. Retriever·LLMClient는 자체 인터페이스로 운영.
- AuthGate는 FastAPI 미들웨어로 처리 (ports 외).

### Modules (Domain)

- **chunking**: Segment[] + Chapter[] → Chunk[]. 60초 윈도우 + 10초 overlap. Chapter 경계를 가로지르지 않음.
- **routing**: query → Route. 규칙 우선(명확한 overview 신호어 "요약"·"총정리"·"개요" 등 → `overview`. "핵심"·"정리"·"개념"처럼 뒤 명사에 따라 의미가 갈리는 모호어는 의도적으로 제외해 LLM 판단에 위임 — 오탐 회피), miss 시 LLM few-shot. LLMClient 포트에 의존.
- **citation**: LLM 출력 JSON 파싱·검증 (`{ answer, citations: [{ anchor_sec, chunk_id, quote }] }`). citations 비면 invalid 판정.
- **url_parsing**: YouTube URL(다양한 포맷 `youtu.be/...`, `youtube.com/watch?v=...`, `youtube.com/embed/...`) → video_id 정규화. 실패 시 도메인 에러.
- **models**: Segment, Chunk, Chapter, Note(Phase 3), Citation, Anchor, IndexingJob, Stage.

scoring (Recall@K, MRR, Anchor hit rate)·EvalRunner는 Phase 2 PRD에서 정의.

### Modules (Application)

- **IndexingPipeline**: Stage 순차 실행. 각 Stage 멱등. 실패 시 Stage 단위 재시도.

  Stage 출력은 영속 저장소(Postgres·Qdrant)를 source of truth로 사용한다. 즉 chapter_split → `chapters` 테이블에 저장, chunking/chapter_summarize → 그 다음 Stage(embedding → qdrant_upsert)로 메모리 전달 후 Qdrant 적재. chunking·chapter_summarize 단계는 별도 staging 테이블 없이 재시작 시 chapter 데이터로부터 재실행(결정적). 멱등성은 결정적 `chunk_id` 생성 규칙으로 보장 (아래 Qdrant Schema 참조).

  Stage 목록:
  1. `transcript_fetch` — TranscriptSource 호출, 자막 종류 판별. 자막 완전 없음(`kind: none`)이면 Job 실패(`no_transcript`). 자동생성 자막(`kind: auto-generated`)은 Phase 1에서 그대로 사용(정확도 한계는 알려진 약점, Phase 5 STT 폴백으로 해소).
  2. `chapter_split` — Chapter 분할. 자막을 LLMClient에 넘겨 의미 단위로 분할(구조화 출력). 결과를 `chapters` 테이블에 upsert. LLM 호출 실패·빈 결과는 명시적 에러(`chapter_split` 실패)로 throw — 무작정 시간 윈도우로 가르는 fallback은 두지 않는다.
  3. `chunking` — Segment[] + Chapter[] → Chunk[]. 결정적 chunk_id 생성.
  4. `chapter_summarize` — Chapter별 요약 텍스트 생성(LLMClient) → `source: summary` Chunk 1개씩 추가. `overview` Route의 검색 대상이 됨.
  5. `embedding` — Embedder로 모든 Chunk 임베딩.
  6. `qdrant_upsert` — VectorStore에 적재. payload `source`로 caption/summary 구분. 결정적 chunk_id → 재실행 시 덮어쓰기.
  7. `bm25_build` — SparseIndex가 영상별로 인덱스 빌드. caption Source만 대상(요약은 dense에 의존).

- **AskService**: LangGraph 컴파일된 그래프의 실행·trace 래핑·에러 변환을 담당하는 application wrapper. Citation 비면 1회 재호출, 재호출 후도 비면 `no_grounding` 에러로 SSE `event: error` 전송.

### Ports (Interfaces)

- `TranscriptSource.fetch(video_id) -> { segments, kind: manual | auto-generated | none, title, duration_sec }`
- `LLMClient.complete(messages, schema=None) -> str | BaseModel` (구조화 출력: `schema` 지정 시 해당 모델 인스턴스, 미지정 시 텍스트). 스트리밍은 Ask SSE 단위에서 추가 예정.
- `Embedder.embed(texts: list[str]) -> list[Vector]`
- `VectorStore.upsert(collection, points)` / `search(query_vector, filters, top_k)`
- `SparseIndex.build(video_id, chunks)` / `search(query, video_id, top_k)` (영상별 인덱스, lazy rebuild)
- `Reranker.rerank(query, candidates, top_k) -> ranked_candidates`
- `JobStore.create / update_stage / mark_failed / mark_completed / get / find_running_by_video`
- `VideoStore.get(video_id) -> Video | None / create(video_id, title, duration_sec)` (글로벌 videos 테이블, service_role 로 RLS 우회)
- `LibraryStore.add(user_id, video_id) / list_by_user(user_id) / remove(user_id, video_id)` (사용자 라이브러리 users_videos)

NoteStore는 Phase 3 PRD에서 정의.

### Adapters

- TranscriptSource → yt-dlp
- LLMClient → OpenAI SDK (GPT-4o-mini for dev, premium 교체 가능)
- Embedder → bge-m3 로컬
- VectorStore → Qdrant (단일 collection, payload `source/video_id/user_id`, ADR 0003)
- SparseIndex → `rank_bm25` 기반 (영상별 인덱스, lazy rebuild — 서버 재시작 시 Qdrant chunk 텍스트로 재구성)
- Reranker → bge-reranker-v2-m3 (ADR 0001)
- JobStore → Supabase Postgres (SQLAlchemy)
- AuthGate (미들웨어) → Supabase JWT 검증

### Graph (LangGraph)

```
AgentState = {
  query, user_id, video_id,
  route,
  retrieved_chunks, reranked_chunks,
  draft_answer, citations
}
```

노드 (디자인 명 = PascalCase per CLAUDE.md §6.2 / 구현 함수 = snake_case Python convention):
`Router` (`router_node`) → `Retrieve` (`retrieve_node`) → `Rerank` (`rerank_node`)? → `Answer` (`answer_node`). `Rerank`는 조건부 — overview Route는 우회.
Phase 3 추가: `iteration` 필드 + `Critic` (`critic_node`) + 조건부 엣지로 `Retrieve` 재진입.

### Specialist 설정 (Route별)

| Route | Source 필터 | retrieve top-K | reranker | Answer 컨텍스트 |
|-------|------------|---------------|----------|----------------|
| `factual` | `source = caption` | 50 | on (실통합 #9, Phase 1은 no-op 통과) | 상위 8 (`ANSWER_CONTEXT_TOP_N`) |
| `overview` | `source = summary` | 20 | **off** (rerank 우회) | 검색 전부 (≤20) |

overview는 Chapter당 summary 1개 → 후보 수가 적고 reranker 효과가 미미하여 `rerank_node`를 우회한다. 검색된 summary 전부(≤20)를 Answer 컨텍스트로 주어 종합 질문에 Chapter 누락을 막는다(rerank top-K 재검토는 #9 reranker 도입 시). 운영 파라미터 변경 시 application 설정으로 분리. 근거: ai-quality-log D-009.

### API Contracts

#### Endpoints

- `POST /videos` body `{ url }`
  - 신규: `201 { video_id, job_id, already_indexed: false, already_indexing: false }`
  - 진행 중: `202 { video_id, job_id: <existing>, already_indexed: false, already_indexing: true }` (기존 IndexingJob 공유, 사용자 라이브러리 자동 추가)
  - 완료: `200 { video_id, job_id: null, already_indexed: true, already_indexing: false }` (라이브러리 자동 추가)
  - URL 정규화 실패: `400 { error_code: "invalid_url", ... }`
  - 길이 제한 초과: `422 { error_code: "video_too_long", ... }`
- `GET /jobs/{job_id}` → `{ status: pending|running|completed|failed, stage, stage_index, total_stages, error? }`. `stage_index`는 **1-based**. `total_stages = 7`. 초기 상태: `status=pending`일 때 `stage=NULL`, `stage_index=NULL`. Stage 1 진입 시 worker가 `stage="transcript_fetch"`, `stage_index=1`로 set. Stage 완료마다 `stage_index` 증가, 모든 Stage 완료 시 `status=completed, stage_index=7`.
- `GET /videos/{video_id}` → `{ video_id, title, duration_sec, indexed_at, chapters: [{chapter_index, title, start_sec, end_sec}] }`
- `GET /videos` (사용자 라이브러리, RLS 적용) → `[ { video_id, title, indexed_at, added_at, status } ]`. `status`는 `ready` | `indexing` | `failed` — 저장값이 아니라 `indexed_at` + 영상의 최신 IndexingJob status 에서 도출한다: `indexed_at` 있으면 `ready`, 없고 최신 job 이 `failed` 면 `failed`, 그 외(`pending`·`running`·job 없음)는 `indexing`.
- `DELETE /videos/{video_id}/library` → `204` (사용자 라이브러리에서 제거 + 해당 사용자의 ask_history 삭제. 글로벌 영상·Chunk·타 사용자 기록은 유지.)
- `POST /ask` body `{ video_id, query }` → SSE 스트림
- 모든 엔드포인트 `Authorization: Bearer <supabase_jwt>` 필요

#### SSE 이벤트 형식 (`POST /ask`)

```
event: delta
data: {"text": "..."}

event: done
data: {"route": "factual", "citations": [{"anchor_sec": 150, "chunk_id": "...", "quote": "..."}], "latency_ms": 1234}

event: error
data: {"error_code": "no_grounding", "message": "근거를 찾지 못함", "retryable": true}
```

#### 표준 에러 응답 (4xx/5xx)

```json
{ "error_code": "string", "message": "human readable", "retryable": true }
```

전체 에러 코드(HTTP·retryable·발생 위치)·SSE error 봉투·Job error 필드 계약은 [docs/api-spec.md](../api-spec.md)를 진실원천으로 둔다.

#### 제약

- 영상 길이 한도: 90분 (`duration_sec <= 5400`). 초과 시 `video_too_long`.

### Schema (Postgres)

- **videos** (글로벌): `video_id PK`, title, duration_sec, indexed_at, created_at
- **chapters** (글로벌): `chapter_id PK`, video_id FK, chapter_index, title, start_sec, end_sec. `UNIQUE (video_id, chapter_index)`.
- **users_videos** (사용자 라이브러리): `(user_id, video_id) PK`, added_at
- **indexing_jobs**: `job_id PK`, user_id FK, video_id FK, status, stage, stage_index, total_stages, error jsonb, created_at, updated_at. 동시 인덱싱 방지를 위한 부분 UNIQUE 인덱스: `CREATE UNIQUE INDEX ON indexing_jobs (video_id) WHERE status IN ('pending', 'running')`.
- **ask_history**: `ask_id PK`, user_id FK, video_id FK, query, answer, citations jsonb, route, latency_ms, error_code, created_at. 인덱스 `(user_id, video_id, created_at desc, ask_id desc)`(keyset 페이지네이션 타이브레이크). 모든 Ask 결과(성공·근거부족·인프라오류)를 기록(디버깅·평가 재현). 라이브러리에서 영상 제거 시 해당 사용자의 기록은 함께 삭제.
- **notes** (Phase 3): `note_id PK`, user_id FK, video_id FK, chapter_id FK, transcript_distilled, learner_questions jsonb, learner_insights, updated_at

#### RLS (Row Level Security)

- `users_videos`, `indexing_jobs`, `ask_history`, `notes`: `user_id = auth.uid()` 정책 적용 (ADR 0008)
- `videos`, `chapters`: 공개 읽기 (글로벌)

### Schema (Qdrant)

- 단일 collection `chunks`, vector dim 1024 (bge-m3)
- payload:
  ```
  {
    chunk_id, video_id, chapter_index,
    start_sec, end_sec, text,
    source: "caption" | "summary",         // Phase 5: + "ocr" | "vision"; Phase 3: + "note"
    user_id?,                              // source=note 일 때만
    segments: [{start_sec, end_sec, text}] // source=caption 일 때만, Anchor 정밀도 확보용
  }
  ```
- **chunk_id 생성 규칙** (결정적, upsert 멱등성 보장):
  - caption: `{video_id}:caption:{chapter_index}:{chunk_offset_in_chapter}` (chapter 내 0-based 순서)
  - summary: `{video_id}:summary:{chapter_index}` (Chapter당 1개)
  - note (Phase 3): `{video_id}:note:{user_id}:{chapter_index}`

### Cross-cutting

- **Citation 강제**: AnswerGenerator는 JSON 구조 출력. citations 비면 1회 재호출, 그래도 비면 `no_grounding` 에러 반환. Phase 3에서 Critic 노드로 승격하여 재검색 루프로 확장.
- **Source 필터링**: Phase 1은 `caption` + `summary` 2종만 사용. Router가 `factual` 분류 → `source: caption`, `overview` → `source: summary`.
- **Anchor 정밀도**:
  - caption Source: Segment 단위. AnswerGenerator가 Chunk payload의 `segments` 리스트에서 정답을 포함하는 Segment를 선택해 `anchor_sec` 채움.
  - summary Source: Chapter 단위. Anchor = 해당 Chapter `start_sec`.
- **Trace**: LangSmith로 IndexingPipeline·AskService·각 그래프 노드를 계측(LangGraph 자동 계측 + 어댑터는 `@traceable`). ADR 0013.

## Testing Decisions

### What makes a good test

- 외부 동작 검증 (public contract). 구현 디테일에 결합 금지.
- 도메인 테스트는 외부 의존 0, 1초 이내 수백 개 실행.
- 애플리케이션 테스트는 fake adapters로 실행, 실제 SDK·네트워크 호출 금지.
- 어댑터 테스트는 port contract 충족 + 실제 SDK 통합 (네트워크 호출 허용, 단 dev 환경 한정).
- E2E는 골든 패스 1~2개에 한정.

### Module → 테스트 정책

- `domain/chunking`: TDD. 케이스 — 빈 입력, Chapter 경계, overlap 누락 검증, 매우 긴 Segment, chunk_id 결정성.
- `domain/routing`: TDD. 키워드 매칭 케이스 + fallback 호출 검증 (LLMClient는 fake).
- `domain/citation`: TDD. JSON 파싱·검증, 빈 citations 거부, anchor_sec 범위 검증.
- `domain/url_parsing`: TDD. 다양한 YouTube URL 포맷, 잘못된 URL.
- `application/indexing`: TDD. Stage 멱등성(같은 입력 → 같은 chunk_id), 부분 실패 후 재시도, JobStore 상태 전이, 동시 등록 시 부분 UNIQUE 인덱스 동작, chapter_summarize에서 LLM 실패 시 Stage 단위 재시도.
- `application/ask`: TDD. fake LLM이 정상 JSON → Citation 통과, 비정상 JSON → 1회 재호출, 재호출 후도 실패 → `no_grounding` 에러. overview Route에서 reranker 미호출 검증.
- `graph/nodes`: 노드별 단위 테스트 (state in → state out).
- `adapters/*`: 계약 테스트. port 시그니처 만족 + 1~2 실제 호출 happy path. yt-dlp는 fixture 영상 1개로 통합 테스트.
- `api/http`: E2E 2건 — 영상 등록 → 인덱싱 완료 폴링 → Ask 1회.

### TDD 강제

- pre-commit framework (`pre-commit`) + 커스텀 hook: 변경된 도메인/애플리케이션 파일에 대응하는 테스트 파일 존재 여부 검사. 미존재 시 커밋 거부.
- CI: 도메인+애플리케이션 레이어 커버리지 90% 미달 시 fail. `pytest-cov` 사용.
- PR 규칙: 도메인 모듈 변경 PR은 테스트 변경 포함 필수, 미포함 시 자동 라벨 `needs-tests` + 머지 차단.

### Prior Art

- pytest + httpx 표준 테스트 패턴. LangSmith `@traceable` 데코레이터 trace 자동화 (테스트 환경에서는 `LANGSMITH_TRACING` 미설정으로 no-op).

## Out of Scope

Phase 1 PRD 범위 밖. ROADMAP.md 참조.

- STT 폴백 (faster-whisper, Modal.com 워커) → Phase 5
- OCR + Vision caption → Phase 5
- CLIP 시각 검색 → Phase 7
- 코넬 Note 자동 생성·편집·동기화·MD export → Phase 3·4
- Importance Score (Chapter ★) → Phase 3
- 영상 내 키워드 Search UI → Phase 3
- Critic / Self-correction 노드 (Phase 1은 1회 재호출 후 명시적 에러) → Phase 3
- 노트·재생 양방향 동기화 UI → Phase 4
- 다중 영상 cross-search → Phase 7
- 플레이리스트/채널 단위 인덱싱 → Phase 7
- Arq 전환 (Phase 1은 FastAPI BackgroundTasks) → Phase 6
- Rate limit, 사용량 대시보드 → Phase 6
- GitHub Actions 평가 자동화 → Phase 2 후반/Phase 6
- 모바일 반응형 UI 완성도 (데스크탑 우선, 모바일 best-effort) → Phase 4
- 답변 캐싱 (동일 질의 단기 재사용) → Phase 6
- 이메일·비밀번호 가입 (Phase 1은 Google OAuth만) → Phase 6 이후
- Sentry·헬스체크·모니터링 → Phase 6
- Phase 2 진입 시 정량 평가(EvalRunner, Golden Set, 4 Eval 레이어) → Phase 2 PRD

## Further Notes

- 도메인 용어는 CONTEXT.md 기준. 신규 용어 도입 시 PR에 CONTEXT.md 갱신 포함.
- 본 PRD가 다루는 결정은 ADR 0001~0009와 정합. 결정 변경 시 ADR 신설 또는 supersede 명시.
- Phase 2 진입 조건: 본 PRD의 도메인+애플리케이션 커버리지 90% 달성, Ask 골든 패스 E2E 통과, 라이브 데모 URL 동작.
- Phase 2 평가 baseline 재현성: 본 PRD의 인덱싱 파이프라인·Router 동작은 결정적이어야 하며(동일 입력 → 동일 Chunk·Route), LLM 호출 외 비결정 요소 도입 금지.
- LLM 비용 통제: 개발 단계는 GPT-4o-mini 통일. 검증 단계 진입 시 cross-family LLM-as-judge 적용 (답변 모델과 다른 패밀리).
