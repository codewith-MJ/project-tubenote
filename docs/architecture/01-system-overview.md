# C1 — Phase 1 System Overview (Static View)

> **목적**: Phase 1 (Text-RAG MVP) 시점의 컴포넌트·외부 의존·Hexagonal 레이어 배치를 한 장으로 보여주는 정적 구성도.
> **범위**: Phase 1만. Phase 3 (Note Source / Critic), Phase 5 (Multimodal), Phase 6 (Arq) 등은 진입 시점에 별도 문서 추가.
> **출처 정합성**: [CLAUDE.md §3](../../CLAUDE.md), [CONTEXT.md](../../CONTEXT.md), [docs/adr/](../adr/), [docs/prd/0001-phase1-text-rag-ask.md](../prd/0001-phase1-text-rag-ask.md)
> 버전: v0.1 — 2026-05-21

---

## 다이어그램

```mermaid
flowchart LR
  %% ========== Actor ==========
  User([👤 User])

  %% ========== Frontend ==========
  subgraph FE["🖥️ Frontend (Next.js)"]
    direction TB
    UI["UI<br/>플레이어 · 노트 · Ask"]
    Player["YouTube IFrame Player"]
  end

  %% ========== Backend — Hexagonal ==========
  subgraph BE["⚙️ Backend (FastAPI, Python 3.11+)"]
    direction TB

    subgraph API_LAYER["api (요청/응답만)"]
      REST["REST + SSE<br/>POST /videos · POST /ask (SSE)<br/>GET /jobs/{id} · GET /videos · GET /videos/{id}<br/>DELETE /videos/{id}/library"]
    end

    subgraph APP_LAYER["application (유즈케이스)"]
      Indexing["IndexingPipeline"]
      Ask["AskService"]
    end

    subgraph DOMAIN_LAYER["domain (순수 함수)"]
      Chunking["chunking"]
      Routing["routing"]
      Citation["citation"]
      Models["models"]
    end

    subgraph GRAPH_LAYER["graph (LangGraph wrapper)"]
      Router["Router"]
      Specialist["Specialist<br/>(retrieve→rerank→answer)"]
    end

    subgraph PORTS_LAYER["ports (인터페이스)"]
      P["TranscriptSource · LLMClient<br/>Embedder · VectorStore<br/>SparseIndex · Reranker · JobStore"]
    end

    subgraph ADAPTERS_LAYER["adapters (구현체)"]
      A_YT["yt-dlp"]
      A_OAI["OpenAI client"]
      A_BGE["bge-m3 (local)"]
      A_QD["Qdrant client"]
      A_BM25["rank_bm25"]
      A_RR["bge-reranker-v2-m3"]
      A_PG["Supabase Postgres"]
    end

    REST --> Indexing
    REST --> Ask
    Indexing --> DOMAIN_LAYER
    Ask --> GRAPH_LAYER
    GRAPH_LAYER --> APP_LAYER
    Indexing --> PORTS_LAYER
    Ask --> PORTS_LAYER
    PORTS_LAYER --> ADAPTERS_LAYER
  end

  %% ========== Async Worker (MVP) ==========
  subgraph WORKER["🔄 Worker (MVP: FastAPI BackgroundTasks)"]
    BG["IndexingJob runner<br/>invokes IndexingPipeline.run<br/>(Phase 6: Arq, ADR 0009)"]:::v1
  end

  %% ========== External ==========
  subgraph EXT["🌐 External Services"]
    direction TB
    YT["YouTube<br/>caption / metadata"]:::external
    OAI["OpenAI<br/>GPT-4o-mini"]:::external
    SB["Supabase<br/>Postgres + Auth(GitHub OAuth) + RLS"]:::external
    Up["Upstash Redis<br/>cache · session<br/>(Arq broker, Phase 6)"]:::external
    LF["Langfuse Cloud<br/>(Phase 2)"]:::v1
  end

  %% ========== Vector / Sparse ==========
  subgraph STORE["💾 Index & Storage"]
    direction TB
    QD[("Qdrant<br/>단일 collection 'chunks'<br/>Phase 1: source ∈ {caption, summary}<br/>Phase 3: +note · Phase 5: +ocr, vision<br/>(ADR 0003)")]
    BM25Mem["BM25 (in-memory, Phase 1)<br/>rank_bm25, lazy rebuild from Qdrant"]
  end

  %% ========== Connections ==========
  User --> UI
  UI --> Player
  UI -->|HTTPS / SSE| REST

  Indexing -. enqueue job_id .-> BG
  BG -->|invoke .run| Indexing
  A_YT --> YT
  A_OAI --> OAI
  A_QD --> QD
  A_BM25 --> BM25Mem
  A_PG --> SB

  Up -. cache .- REST
  BG -. trace .-> LF
  Specialist -. trace .-> LF

  %% ========== Style ==========
  classDef external fill:#fff3cd,stroke:#856404
  classDef v1 fill:#e9ecef,stroke:#6c757d,stroke-dasharray:5 5

  style FE fill:#d1ecf1,stroke:#0c5460
  style BE fill:#d4edda,stroke:#155724
  style WORKER fill:#fff3cd,stroke:#856404
  style STORE fill:#cce5ff,stroke:#004085,stroke-width:3px
  style EXT fill:#fff3cd,stroke:#856404
  style API_LAYER fill:#ffffff,stroke:#155724
  style APP_LAYER fill:#ffffff,stroke:#155724
  style DOMAIN_LAYER fill:#ffffff,stroke:#155724,stroke-width:3px
  style GRAPH_LAYER fill:#ffffff,stroke:#155724
  style PORTS_LAYER fill:#ffffff,stroke:#155724,stroke-dasharray:3 3
  style ADAPTERS_LAYER fill:#ffffff,stroke:#155724
```

---

## 범례

| 표기 | 의미 |
|---|---|
| 청록 박스 (`FE`) · 녹색 박스 (`BE`) | **Phase 1 — MVP 필수**, 자체 컴포넌트 |
| 노란 박스 (`WORKER`, `EXT`) | Phase 1 active. WORKER는 메커니즘이 Phase 6에서 Arq로 전환 |
| 회색 점선 노드 (`:::v1`) | Phase 1 active이지만 후속 Phase에서 구현 교체 (BG runner→Arq, Langfuse 도입 Phase 2) |
| 굵은 테두리 (`domain`, `Qdrant`) | 변경 제약이 강한 영역 (ADR 결정 직접 영향) |
| 점선 테두리 (`ports`) | 인터페이스 (구현 0, 의존성 격리 지점) |
| `-.->` 점선 화살표 | 비동기 / trace / 후속 도입 경로 |

---

## Hexagonal 레이어 책임 (CLAUDE.md §3.2 시각화)

| 레이어 | 책임 | 외부 의존 |
|---|---|---|
| **api** | HTTP/SSE 파싱·직렬화만 | 없음 (application 호출만) |
| **application** | `IndexingPipeline`, `AskService` 유즈케이스 오케스트레이션 | ports 인터페이스만 |
| **domain** | chunking · routing · citation · models. **순수 함수, 외부 의존 0** | 없음 |
| **graph** | LangGraph 노드 = application 호출의 wrapper. 노드 간 직접 호출 금지, 엣지 전이만 | application |
| **ports** | TranscriptSource · LLMClient · Embedder · VectorStore · SparseIndex · Reranker · JobStore 인터페이스 | 없음 (정의만) |
| **adapters** | yt-dlp · OpenAI · bge-m3 · Qdrant · rank_bm25 · bge-reranker · Supabase 구현 | 모든 외부 라이브러리·서비스 |

→ 의존 방향: `api → application → ports ← adapters`, `domain`은 화살표를 받기만 함.

---

## 핵심 의사결정 매핑

| 다이어그램 요소 | 결정 근거 |
|---|---|
| 단일 Qdrant collection + `source` payload | [ADR 0003](../adr/0003-single-qdrant-collection-with-source-payload.md) — 컬렉션 분리 금지 |
| Hybrid Dense + BM25 + Reranker(추상 포트) | [ADR 0001](../adr/0001-hybrid-retrieval-with-pluggable-reranker.md) — 구체 모델 직접 의존 금지 |
| Router → Specialist 패턴 | [ADR 0002](../adr/0002-langgraph-router-specialist-pattern.md) |
| Note 3-field, RAG Source 포함 | [ADR 0004](../adr/0004-cornell-note-variant-three-fields.md), [ADR 0007](../adr/0007-notes-indexed-as-rag-source.md) |
| Caption-first (yt-dlp), STT는 Phase 5 fallback | [ADR 0006](../adr/0006-caption-first-pipeline-with-stt-fallback.md) |
| 영상 글로벌 공유, 노트 사용자 스코프 | [ADR 0008](../adr/0008-globally-shared-videos-user-scoped-notes.md) |
| Worker: MVP BackgroundTasks → Phase 6 Arq | [ADR 0009](../adr/0009-arq-over-celery-for-async-jobs.md) |

---

## Phase 1 제외 (다이어그램 의도적 누락)

| 요소 | 이유 | 도입 예정 |
|---|---|---|
| Critic 노드 + 재검색 루프 | Phase 3 평가 baseline 확정 후 도입 (ADR 0005) | Phase 3 |
| `note` source 인덱싱 경로 | 노트 작성 UX·필드 안정화 후 (ADR 0007) | Phase 3 |
| 키프레임·OCR·Vision · `ocr`/`vision` source | 멀티모달 | Phase 5 |
| Arq worker + Upstash broker | 트래픽 증가 시점 | Phase 6 |
| STT fallback (faster-whisper / Modal) | 자막 없는 영상 비율 측정 후 | Phase 5 |

---

## SPOF · 확장성 노트

- **SPOF (Phase 1)**: Supabase Postgres 단일 프로젝트, Qdrant 단일 인스턴스, OpenAI rate limit, bge-m3 로컬 모델 (단일 호스트)
- **첫 병목 예측**: 영상 등록 동시 처리 시 BackgroundTasks 큐 → Phase 6 Arq 전환 트리거
- **단일 collection 비용**: payload 필터 인덱스 (`source`, `video_id`, `user_id`) 미설정 시 쿼리 지연 — 운영 전 명시 인덱스 생성 필수

---

## 변경 이력

| 버전 | 날짜 | 변경 |
|---|---|---|
| v0.1 | 2026-05-21 | 초안. 이전 architecture/ 5종 폐기 후 Phase 1 한정 재작성. PRD 0001 API 엔드포인트·BM25 lazy rebuild·Worker→application 호출 경로에 정렬 |
| v0.2 | 2026-05-21 | M1: Qdrant payload Phase별 source 명시. M2: 범례 색상 의미 재정의 (WORKER 노란색 + BG `:::v1` 회색의 의미 분리). M3: BG → Indexing 화살표에 `invoke .run` 라벨 추가 |
