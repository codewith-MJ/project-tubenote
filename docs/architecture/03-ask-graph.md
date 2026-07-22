# C3 — Ask LangGraph + Citation Enforcement

> **목적**: 사용자가 자연어 질문(`Ask`)을 입력했을 때 LangGraph가 Route 분류 → Specialist 서브그래프(retrieve→rerank→answer) → Citation 강제 검증을 거쳐 응답 SSE를 만드는 흐름을 보여주는 다이어그램.
> **범위**: Phase 1. `visual` Route(Phase 4), `note_recall` Route(Phase 5 / ADR 0007), Critic 노드 + 재검색 루프(Phase 5 / ADR 0005)는 의도적 제외.
> **명세 의존**: [ADR 0001](../adr/0001-hybrid-retrieval-with-pluggable-reranker.md), [ADR 0002](../adr/0002-langgraph-router-specialist-pattern.md), [CONTEXT.md §Agent](../../CONTEXT.md), [CONTEXT.md §Reference](../../CONTEXT.md)
> 버전: v0.3 — 2026-07-21

---

## 다이어그램 1 — LangGraph 노드 전이 (State Machine)

> 노드 명명 (CLAUDE.md §6.2 / PRD 0001 line 113 정합화 완료): 디자인 명 = **PascalCase**, 구현 함수 명 = `snake_case` (Python convention). 문서·다이어그램은 PascalCase 우선 표기, 괄호 안 `snake_case`로 구현 식별자 병기.

```mermaid
stateDiagram-v2
  direction TB

  Router: 🧭 Router  (impl: router_node)<br/>LLM 2-class 분류, temperature=0 (Phase 1)
  Retrieve: 🔍 Retrieve  (impl: retrieve_node)<br/>Dense (Qdrant) + Sparse (BM25)<br/>RRF k=60 (baseline)
  Rerank: 🔀 Rerank  (impl: rerank_node, 조건부)<br/>bge-reranker-v2-m3 (Reranker 포트)
  Answer: ✍️ Answer  (impl: answer_node)<br/>JSON {answer, citations[]}
  Validate: 🛡️ Validate  (impl: validate_node)<br/>domain.citation (순수 함수)<br/>통과 시 답변 통짜 1회 방출 (ADR 0015)
  Fallback: ♻️ Fallback  (impl: fallback_node, #62)<br/>route→factual 교정, original_route 보존<br/>fallback_used 래치 (1회 제한)
  NoGround: ❌ no_grounding<br/>SSE event:error
  Done: ✅ SSE event:done

  [*] --> Router
  Router --> Retrieve
  Retrieve --> Rerank: route=factual
  Retrieve --> Answer: route=overview (rerank 우회)
  Rerank --> Answer
  Answer --> Validate
  Validate --> Done: citations valid (이 시점에 방출)
  Validate --> Fallback: route=overview & citations empty & 미발동
  Fallback --> Retrieve: factual 설정으로 재검색 재진입
  Validate --> NoGround: factual citations empty 또는 래치 소진
  Done --> [*]
  NoGround --> [*]

  note right of Retrieve
    Route별 파라미터 (PRD 0001 line 116-123):
    · factual: source=caption, top_K=50 → rerank top_K=5
    · overview: source=summary, top_K=20 → 3 (rerank off)
    Router→Retrieve(→Rerank?)→Answer 묶음이
    ADR 0002 "Specialist" 패턴 (서브그래프 개념)
  end note

  note right of Validate
    검증 조건:
    · citations 배열 non-empty?
    · anchor_sec ∈ chunk [start_sec, end_sec]?
    · quote ⊂ chunk.text (또는 segment.text)?
    Answer 는 델타를 흘리지 않는다 (전면 버퍼링, ADR 0015)
    — 검증 통과 후 이 노드가 답변 전체를 1회 방출
    Phase 5: Critic 노드 + 재검색 루프 (max 2 iter, ADR 0005)
  end note
```

---

## 다이어그램 2 — Ask 시퀀스 (실제 호출 흐름)

```mermaid
sequenceDiagram
  autonumber
  actor U as 👤 User
  participant FE as 🖥️ Frontend
  participant API as ⚙️ FastAPI (api)
  participant AS as 🧠 AskService (application)
  participant G as 🧭 LangGraph (graph)
  participant Emb as 🔤 bge-m3
  participant QD as 💾 Qdrant (single collection)
  participant BM as 🔤 BM25
  participant RR as 🔀 Reranker (port)
  participant LLM as 🤖 OpenAI GPT-4o-mini
  participant DOM as 🧮 domain.citation

  U->>FE: 질문 입력
  FE->>API: POST /ask {video_id, question}<br/>Accept: text/event-stream
  API->>AS: ask(video_id, question, user_id)
  AS->>G: invoke(state)

  rect rgba(255, 243, 205, 0.4)
    Note over G,LLM: ① Router  (impl: router_node, ADR 0002)
    G->>LLM: few-shot 2-class 분류, temperature=0 (Phase 1)<br/>※ Phase 4+: +visual / Phase 5+: +note_recall
    LLM-->>G: route ∈ {factual, overview}
  end

  rect rgba(204, 229, 255, 0.4)
    Note over G,RR: ② Retrieve + Rerank? (impl: retrieve_node + rerank_node, 조건부)
    G->>Emb: embed(question)
    Emb-->>G: q_vec(1024d)

    alt route = factual
      par Dense
        G->>QD: search(q_vec, filter:{video_id,<br/>source:"caption"}, top_K=50)
        QD-->>G: caption candidates (payload.segments[] 포함)
      and Sparse
        G->>BM: bm25.search(question, video_id, top_K=50)
        BM-->>G: caption candidates
      end
      G->>G: RRF 머지 (k=60, baseline)
      G->>RR: rerank(question, candidates, top_K=5)
      RR-->>G: 5 Chunk (정렬)
    else route = overview
      G->>QD: search(q_vec, filter:{video_id,<br/>source:"summary"}, top_K=20)
      QD-->>G: summary candidates (rerank 우회)
      G->>G: 상위 3 Chunk 선택
    end
    Note over G: segments는 Qdrant payload에 embedded — 별도 PG 조회 불필요
  end

  rect rgba(255, 230, 230, 0.55)
    Note over G,FE: ③ Answer (전면 버퍼링 — 생성 중 델타 없음, ADR 0015)
    G->>G: 컨텍스트 조립 — Chunk text + segments 메타(caption 시)
    G->>LLM: JSON schema 강제<br/>{answer, citations:[{chunk_id, quote}]}<br/>emit=None — 생성 중 델타를 흘리지 않는다
    LLM-->>G: 최종 JSON {answer, citations[]}
  end

  rect rgba(248, 215, 218, 0.4)
    Note over G,DOM: ④ Validate + Fallback (graph 내 노드, #62)
    G->>DOM: validate_for_route(route, citations, chunks)
    alt citations valid
      DOM-->>G: validated_citations (anchor_sec 도출 포함)
      G-->>AS: emit(답변 전체 1건 — 검증 통과 후에만)
      AS-->>API: SSE event:delta {text}
      API-->>FE: delta
      G-->>AS: 최종 state (validated_citations, route,<br/>original_route, fallback_used)
      AS-->>API: SSE event:done<br/>{ask_id, route, citations, latency_ms,<br/>reranker_used, original_route, fallback_used}
      API-->>FE: done
    else route=overview & citations empty & fallback 미발동
      Note over G: fallback_node — route→factual 교정,<br/>original_route 보존, fallback_used 래치
      G->>G: Retrieve 부터 재진입 (factual 설정:<br/>caption top_K=50 + rerank)
      Note over G: 2차 Answer→Validate 도 동일하게 버퍼링
    else factual citations empty 또는 래치 소진
      G-->>AS: 최종 state (validated_citations=[])
      AS-->>API: SSE event:error<br/>{error_code:"no_grounding", retryable:true}
      API-->>FE: error
    end
  end

  FE-->>U: 답변 표시 + [mm:ss] Citation 칩 (또는 에러)
  Note over FE,U: 칩 클릭 → Player.seekTo(anchor_sec)
```

---

## Citation 강제 — 환각 차단 3단 + 명시적 실패

CONTEXT.md §Reference + PRD 0001 §Cross-cutting 충실 구현.

| 단계 | 동작 | 효과 |
|---|---|---|
| ① 컨텍스트 태깅 | Chunk text + caption Source는 payload `segments[]` 메타 포함 주입 | LLM이 응답에 chunk_id·anchor_sec 정확 인용 가능 |
| ② 출력 스키마 강제 | LLM 호출 JSON schema 강제 `{answer, citations:[{anchor_sec, chunk_id, quote}]}` | answer와 evidence 구조 분리, citations 비면 검증 단계에서 포착 |
| ③ Validate 노드 검증 (graph 내) | `domain.citation`(순수 함수)으로 anchor_sec ∈ chunk [start_sec, end_sec], quote ⊂ chunk.text 검증 | 환각 ts·존재하지 않는 인용 차단 |

**실패 경로 (#62, ADR 0015)**:
- overview 에서 검증 citations 0건이면 **fallback 재진입 1회** — route 를 factual 로 교정해 caption 재검색 후 Answer→Validate 재실행 (`original_route` 보존, `fallback_used` 래치)
- factual 에서 0건(또는 fallback 후에도 0건)이면 SSE `event: error` + `error_code: "no_grounding"` 전송 (retryable:true) — 전면 버퍼링이라 거부된 초안은 화면에 나가지 않는다
- Phase 5엔 Critic 노드로 승격하여 재검색 루프 (max 2 iter, ADR 0005 평가 baseline 확정 후) — fallback 재진입 구조를 재사용

**Anchor 정밀도 (PRD 0001 line 202)**:
- caption Source: validate_node 가 quote 를 Chunk payload의 `segments[]` 와 매칭해 `anchor_sec = segment.start_sec` 도출 (서버 도출 — LLM 이 정하지 않는다)
- summary Source: `anchor_sec = chapter.start_sec` (Chapter 단위 정밀도)

---

## Specialist 설정 매핑 (PRD 0001 line 116-123)

| Route | 활성 Phase | source 필터 | retrieve top-K | reranker | Answer 컨텍스트 |
|---|---|---|---|---|---|
| `factual` | Phase 1 | `source = caption` | 50 | on (bge-reranker-v2-m3)¹ | 상위 8 (`ANSWER_CONTEXT_TOP_N`) |
| `overview` | Phase 1 | `source = summary` | 20 | **off** (Chapter당 summary 1개 → 후보 적음) | 검색 전부 (≤20)² |
| `visual` | Phase 4 | `source ∈ {ocr, vision}` | TBD | TBD | TBD |
| `note_recall` | Phase 5 | `source = note` | TBD | TBD | TBD |

¹ reranker 실통합은 #9. Phase 1 `rerank_node` 는 no-op 통과(reranked = retrieved).
² overview 는 `rerank_node` 를 우회하고 검색된 summary 청크 전부(≤`OVERVIEW_RETRIEVE_TOP_K`=20)를
Answer 컨텍스트로 준다 — 요약은 Chapter 당 1개라 top-20 이 사실상 영상 전체를 담아 종합 질문에
Chapter 누락이 없어야 하기 때문(ai-quality-log D-009). rerank top-3 은 #9 reranker 도입 시 재검토.

운영 파라미터는 application 설정으로 분리 (PRD 0001).

---

## Hybrid Retrieval 상세 (ADR 0001)

| 검색 경로 | 인덱스 | 잘 잡는 것 |
|---|---|---|
| Dense | Qdrant (bge-m3 1024d, `source` payload filter) | 의미적 유사 표현, 동의어 |
| Sparse | BM25 (rank_bm25, in-memory, lazy rebuild from Qdrant) | 고유명사·숫자·코드명 |

**RRF 머지**

```
score(chunk) = Σ  1 / (k + r_i)     where k = 60 (baseline)
              i
```

→ Dense·Sparse 양쪽에서 두루 상위인 Chunk가 가산점. 어느 한쪽 단일 신호는 약화. `k`는 baseline 값으로 Phase 2 Ablation 대상 (ADR 0005).

**Reranker 경계**: `Reranker` 포트 경유 호출. 구체 모델(bge-reranker-v2-m3 / Cohere 등)에 application·graph 레이어가 직접 의존 금지 (CLAUDE.md §6.2 + ADR 0001).

---

## Phase 5 추가 예정 — Critic 루프 (미구현 영역, 참고용)

```mermaid
flowchart LR
  Answer --> Critic{Critic<br/>faithfulness 평가}
  Critic -- pass --> Validate
  Critic -- fail iter < 2 --> Retrieve
  Critic -- fail iter ≥ 2 --> Validate
```

→ ADR 0005 평가 baseline 측정 후 본 다이어그램 갱신 (Phase 5 진입 시).

---

## SPOF · 레이턴시 노트

- **LLM 호출 횟수 (Phase 1)**: Router 1회(빈 질의만 0회) + Answer 1회 (+overview fallback 발동 시 1회) = 2~3회
- **레이턴시 기여**: Embedding(~50ms) + Qdrant(~30ms) + BM25(~10ms) + Reranker factual만(~200ms) + Answer LLM. 전면 버퍼링(ADR 0015)으로 **첫 방출은 검증 완료 후** — 총 소요는 스트리밍 때와 같고 체감 시점만 뒤로 이동. 방출 전 무음 구간은 15초 주기 keepalive 가 연결을 유지
- **SPOF**: OpenAI 다운 시 Router·Answer 정지 (Answer 가 어차피 OpenAI 의존이라 실질 가용성은 동일). Phase 3+에서 fallback 모델 검토 — LLMClient 포트 경유로 격리되어 있어 어댑터 교체만 필요
- **Citation 검증 비용**: 순수 함수, 비용 무시할 수 있음 (factual top_K=5, overview top_K=3)

---

## 변경 이력

| 버전 | 날짜 | 변경 |
|---|---|---|
| v0.1 | 2026-05-21 | 초안. Phase 1 한정. PRD 0001 사양 (overview rerank 우회, top_K, no_grounding SSE, Anchor 정밀도, segments payload embedded) 정렬 |
| v0.2 | 2026-05-21 | C2: 재호출 책임을 LangGraph → AskService로 이전 (PRD line 77 정렬). I3: state diagram을 flat 구조로 재작성 (composite state scope 충돌 회피). I4: 노드 명명 PascalCase 1차 + snake_case implementation hint 병기. C1: BM25 설명 lazy rebuild 통일. M4: Router 2-class 분류를 Phase 1로 명시 |
| v0.3 | 2026-07-21 | #62 (ADR 0015): Validate 를 graph 노드로 이관(validate_node), AskService 재호출을 fallback_node 로 교체(overview 검증 0건 시 factual 재진입·1회 래치·original_route 보존), 전면 버퍼링(Answer 델타 억제, 검증 통과 후 통짜 방출), done 프레임에 original_route·fallback_used 반영 |
