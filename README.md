<div align="center">

# 🎬 TubeNote

<strong>TubeNote</strong>는 YouTube 영상을 자막 기반 RAG와 LangGraph Agent로 분석해<br/>
**근거(Citation) 있는 질의응답**과 **타임스탬프 탐색**을 제공하는 학습 어시스턴트입니다.

<br />

**📚 영상으로 학습하는 사람 (개발자·학생 등)**<br/>
강의·컨퍼런스·튜토리얼처럼 긴 영상에서 원하는 내용을 자연어로 묻고,
`[mm:ss]` 근거를 눌러 바로 그 지점으로 점프해 학습할 수 있습니다.

**🔍 영상으로 리서치·정리하는 사람**<br/>
처음부터 끝까지 보지 않고 핵심을 질의로 빠르게 확인하고,
질문·답변 히스토리로 다시 찾아볼 수 있습니다.

<br />

`Phase 1 (Text-RAG MVP) — 구현 완료 · 운영 배포됨`

🔗 **Live**: https://tubenote-bice.vercel.app

</div>

<br />

## 🎬 데모 & 직접 써보기 <a id="데모"></a>

<p align="center">
  <!-- 데모 GIF 자리: apps/web/public/readme/demo.gif (영상 등록 → 질문 → Citation 점프 한 사이클) -->
  <em>📸 데모 GIF 예정 — 영상 등록 → 질문 → <code>[mm:ss]</code> 근거 점프</em>
</p>

1. [tubenote-bice.vercel.app](https://tubenote-bice.vercel.app) 접속 → **Google 로그인**
2. **자막 있는 YouTube URL 등록** → 인덱싱 완료까지 진행률을 보며 대기
3. **질문 입력** → 답변에 붙은 `[mm:ss]` 근거 칩 클릭 → **영상 해당 지점으로 점프**

> ⚠️ 현재는 자막(수동/자동 생성)이 있는 영상만 지원합니다. 자막이 없는 영상의 음성 인식(STT)은 Phase 6 예정입니다.

<br />

## 목차

- [🎬 데모 & 직접 써보기](#데모)
- [✨ 핵심 설계 결정](#핵심-설계-결정)
- [📘 프로젝트 소개](#프로젝트-소개)
  - [🗂️ 리포지토리 구조](#리포지토리-구조)
- [🚀 핵심 기능 소개](#핵심-기능-소개)
- [🏋️‍♀️ 기능 구현 방식 / 기술 챌린지](#기능-구현-방식)
- [🛠️ 기술 스택](#기술-스택)
- [🏗️ 아키텍처](#아키텍처)
- [📊 Evaluation](#evaluation)
- [🚀 배포](#배포)
- [💻 개발](#개발)
- [🪄 작업 방식 — 깃 브랜치 전략](#작업-방식)
- [🔨 향후 계획](#향후-계획)
- [📚 Documentation](#documentation)

<br />

## ✨ 핵심 설계 결정 <a id="핵심-설계-결정"></a>

> 이 프로젝트에서 가장 신경 쓴 다섯 가지. 자세한 시퀀스·근거는 [아키텍처](#아키텍처) · [ADR](./docs/adr/)에 있습니다.

- **Hexagonal (Ports & Adapters)로 외부 의존 격리** — `domain`은 외부 의존이 0인 순수 함수만 두고, 모델·벤더 교체를 어댑터 한 곳으로 흡수합니다.
- **Citation 강제로 환각 차단** — LLM 출력을 JSON 스키마로 강제하고 `domain.citation` 순수 함수로 anchor·인용을 검증합니다. 실패 시 1회 재호출 후에도 근거가 없으면 조용히 넘기지 않고 명시적으로 `no_grounding` 에러를 보냅니다. ([ADR 0002](./docs/adr/0002-langgraph-router-specialist-pattern.md))
- **단일 Qdrant collection + `source` payload** — caption·summary(이후 note·ocr·vision)를 컬렉션 하나에서 `source` 필터로 운영합니다. ([ADR 0003](./docs/adr/0003-single-qdrant-collection-with-source-payload.md))
- **리랭커를 포트로 추상화** — 구체 모델(bge-reranker-v2-m3 / Cohere Rerank)에 직접 의존하지 않고 `Reranker` 포트를 두어 런타임 환경 변수로 교체합니다. ([ADR 0001](./docs/adr/0001-hybrid-retrieval-with-pluggable-reranker.md))
- **호스팅 추론 분리로 API 박스 얇게** — 무거운 로컬 모델(torch·sentence-transformers)을 배포 이미지에서 제외하고, 임베딩·리랭킹을 Hugging Face·Cohere 호스팅 추론으로 분리합니다. ([ADR 0014](./docs/adr/0014-deployment-topology-hosted-inference.md))

<br />

## 📘 프로젝트 소개 <a id="프로젝트-소개"></a>

영상 길이가 길어질수록 학습자는 (1) 원하는 내용이 어디서 나오는지 찾으려 영상을 앞뒤로 돌려봐야 하고, (2) 영상이 무엇을 말했는지 검색 가능한 형태로 남지 않으며, (3) 한 번 본 내용도 기록으로 남지 않아, 다시 확인하려면 영상을 처음부터 또 뒤져야 합니다.

TubeNote는 자막을 의미 단위로 구조화하고, 근거(Citation)를 갖춘 자연어 질의응답으로 이 문제를 해결합니다. 답변에 붙은 `[mm:ss]` 근거는 영상의 정확한 시점으로 연결되어, "어디서 그 말을 했더라"를 직접 확인할 수 있습니다.

### 🗂️ 리포지토리 구조 <a id="리포지토리-구조"></a>

<pre>
.
├── apps/
│   ├── api/                     # ⚙️ 백엔드 (FastAPI · Python 3.11+ · Hexagonal)
│   │   └── src/
│   │       ├── domain/          #   chunking · routing · citation · models (외부 의존 0, 순수 함수)
│   │       ├── application/      #   IndexingPipeline · AskService (유즈케이스 오케스트레이션)
│   │       ├── ports/            #   TranscriptSource · LLMClient · Embedder · VectorStore … (인터페이스)
│   │       ├── adapters/         #   yt-dlp · OpenAI · bge-m3 · Qdrant · BM25 · reranker · Supabase (구현체)
│   │       ├── graph/            #   LangGraph 노드·엣지·State 정의
│   │       └── api/              #   REST + SSE 라우터 · 인증 · 스키마 (요청/응답만)
│   └── web/                     # 🖥️ 프론트엔드 (Next.js 14 App Router · TypeScript)
│       ├── app/(authed)/         #   인증 라우트 (홈·영상 상세)
│       ├── components/           #   ask-panel · youtube-player · register-form · 사이드바 …
│       └── lib/                  #   api 클라이언트 · hooks · supabase
├── docs/                        # 📚 adr · architecture · prd · prompts · workflow
├── supabase/                    # DB 마이그레이션 (Supabase CLI)
├── docker-compose.yml           # 로컬 인프라 (Redis · Qdrant · Ollama)
├── Dockerfile                   # 배포 이미지 (API)
└── pyproject.toml               # uv 의존성 · lint · type-check · test 설정
</pre>

Python(`apps/api`) + TypeScript(`apps/web`) 2-app 모노레포입니다. 백엔드 의존성은 **uv**, 프론트엔드는 **npm**으로 관리하며, 백엔드는 Ports & Adapters를 경량 적용했습니다.

<br />

## 🚀 핵심 기능 소개 <a id="핵심-기능-소개"></a>

> Phase 1 (Text-RAG MVP)에서 **실제로 동작하는** 기능입니다.

### 1️⃣ 영상 등록 & 내 라이브러리

YouTube URL을 입력하면 등록 상태를 토스트로 안내합니다. 좌측 사이드바에는 내가 등록한 영상이 상태 배지와 함께 쌓입니다.

<p align="center">
  <!-- 스크린샷 자리: apps/web/public/readme/01-register.png -->
  <em>📸 스크린샷 예정 — 영상 등록 & 라이브러리</em>
</p>

| 응답 | 의미 | 화면 |
|---|---|---|
| `201 Created` | 신규 등록 — 인덱싱 작업 시작 | "영상을 분석하고 있어요" |
| `202 Accepted` | 이미 누군가 인덱싱 중 — 같은 작업 공유 | "영상을 분석하고 있어요" |
| `200 OK` | 이미 인덱싱 완료된 영상 | "바로 준비됐어요" / "이미 라이브러리에 있어요" |

영상 자체는 전역으로 공유되고, **라이브러리(누가 어떤 영상을 담았는지)와 질문 히스토리는 사용자별로 격리**됩니다. ([ADR 0008](./docs/adr/0008-globally-shared-videos-user-scoped-notes.md))

### 2️⃣ 실시간 인덱싱 진행

영상 상세에 들어가면 인덱싱 진행 상황을 실시간(SSE)으로 보여줍니다. 외부 의존(자막·LLM·임베딩·Qdrant) 실패는 조용히 넘기지 않고 명시적인 실패 상태로 표시합니다.

<p align="center">
  <!-- 스크린샷 자리: apps/web/public/readme/02-indexing.png -->
  <em>📸 스크린샷 예정 — 인덱싱 진행률</em>
</p>

7단계 파이프라인이 진행률 바와 한국어 단계명으로 노출됩니다:

```
자막 수집 → 목차 분할 → 청킹 → 요약 생성 → 임베딩 → 벡터DB 적재 → 검색 인덱스 구축
```

### 3️⃣ 근거 기반 Ask

자연어 질문을 입력하면 답변이 토큰 단위로 스트리밍되고, 끝에 `[mm:ss]` 근거 칩이 자동으로 붙습니다. **칩을 클릭하면 플레이어가 해당 시점으로 점프**합니다.

<p align="center">
  <!-- 스크린샷 자리: apps/web/public/readme/03-ask.png -->
  <em>📸 스크린샷 예정 — Ask 답변 & Citation 점프</em>
</p>

- Router가 질의 유형을 분기합니다 — `factual`(특정 사실, 자막 근거) / `overview`(전체 요약, 챕터 요약 근거).
- 답변 근거는 검증을 통과한 것만 노출됩니다 (환각 타임스탬프·존재하지 않는 인용 차단).

### 4️⃣ Ask 히스토리

영상별 과거 질문·답변·근거를 keyset 페이지네이션 + 위로 무한 스크롤로 다시 볼 수 있습니다.

<p align="center">
  <!-- 스크린샷 자리: apps/web/public/readme/04-history.png -->
  <em>📸 스크린샷 예정 — Ask 히스토리</em>
</p>

> 💡 **코넬식 학습 노트 자동 누적**은 Phase 5 예정 기능으로, 현재는 구현되어 있지 않습니다. 단계별 계획은 [ROADMAP.md](./ROADMAP.md)를 참고하세요.

<br />

## 🏋️‍♀️ 기능 구현 방식 / 기술 챌린지 <a id="기능-구현-방식"></a>

> 🚧 추후 정리 예정 — 구현 중 마주친 기술 챌린지와 의사결정 과정은 [docs/learnings/](./docs/learnings/) · [docs/adr/](./docs/adr/)에 기록되어 있습니다.

<br />

## 🛠️ 기술 스택 <a id="기술-스택"></a>

### 🖥️ 프론트엔드

<img src="https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white" />
<img src="https://img.shields.io/badge/Next.js-000000?style=for-the-badge&logo=nextdotjs&logoColor=white" />
<img src="https://img.shields.io/badge/React-61DAFB?style=for-the-badge&logo=react&logoColor=black" />
<img src="https://img.shields.io/badge/TanStack_Query-FF4154?style=for-the-badge&logo=reactquery&logoColor=white" />
<img src="https://img.shields.io/badge/Tailwind_CSS-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white" />
<img src="https://img.shields.io/badge/shadcn/ui-18181B?style=for-the-badge&logo=shadcnui&logoColor=white" />

### ⚙️ 백엔드

<img src="https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white" />
<img src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" />
<img src="https://img.shields.io/badge/LangGraph-1C3C3C?style=for-the-badge&logo=langchain&logoColor=white" />
<img src="https://img.shields.io/badge/Pydantic-E92063?style=for-the-badge&logo=pydantic&logoColor=white" />

### 🤖 AI & Retrieval

<img src="https://img.shields.io/badge/OpenAI-412991?style=for-the-badge&logo=openai&logoColor=white" />
<img src="https://img.shields.io/badge/bge--m3-FFD21E?style=for-the-badge&logo=huggingface&logoColor=black" />
<img src="https://img.shields.io/badge/Cohere_Rerank-39594D?style=for-the-badge&logo=cohere&logoColor=white" />
<img src="https://img.shields.io/badge/Qdrant-DC244C?style=for-the-badge&logo=qdrant&logoColor=white" />
<img src="https://img.shields.io/badge/LangSmith-1C3C3C?style=for-the-badge&logo=langchain&logoColor=white" />

### 📀 Data

<img src="https://img.shields.io/badge/Supabase-3FCF8E?style=for-the-badge&logo=supabase&logoColor=white" />
<img src="https://img.shields.io/badge/PostgreSQL-4169E1?style=for-the-badge&logo=postgresql&logoColor=white" />
<img src="https://img.shields.io/badge/Redis-FF4438?style=for-the-badge&logo=redis&logoColor=white" />

### 🚀 Infra & Deploy

<img src="https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white" />
<img src="https://img.shields.io/badge/uv-DE5FE9?style=for-the-badge&logo=uv&logoColor=white" />
<img src="https://img.shields.io/badge/Vercel-000000?style=for-the-badge&logo=vercel&logoColor=white" />
<img src="https://img.shields.io/badge/Railway-0B0D0E?style=for-the-badge&logo=railway&logoColor=white" />

### 선택 근거

| 영역 | 선택 | Why |
|------|------|-----|
| Backend | FastAPI + Python | LangGraph·LangChain이 Python 우선, asyncio 친화 |
| Frontend | Next.js (App Router) + TypeScript | SSR·SSE 친화, shadcn/ui로 빠른 UI 구축 |
| Vector DB | Qdrant | payload 필터로 다중 source를 단일 컬렉션에서 운영 ([ADR 0003](./docs/adr/0003-single-qdrant-collection-with-source-payload.md)) |
| Embedding | bge-m3 (1024d) | 다국어(KO+EN), 8K 토큰 컨텍스트, 로컬 무료 |
| Retriever | Hybrid (Dense + BM25, RRF) + Reranker | 자막 도메인(고유명사·코드) 대응, reranker는 포트로 추상화 ([ADR 0001](./docs/adr/0001-hybrid-retrieval-with-pluggable-reranker.md)) |
| Agent | LangGraph (Router + Specialist) | Source별 retrieval 분기 + Routing 평가 분리 ([ADR 0002](./docs/adr/0002-langgraph-router-specialist-pattern.md)) |
| DB / Auth | Supabase Postgres + RLS, Google OAuth | 영상은 전역, 노트는 user_id 격리 ([ADR 0008](./docs/adr/0008-globally-shared-videos-user-scoped-notes.md) · [0010](./docs/adr/0010-auth-provider-supabase-google-oauth.md)) |
| 데이터 페칭 | TanStack Query | 서버 상태 캐싱·무한 스크롤 ([ADR 0012](./docs/adr/0012-frontend-data-fetching-tanstack-query.md)) |
| Cache / Queue | Upstash Redis | 캐시·세션·Phase 6 Arq broker 통합 ([ADR 0009](./docs/adr/0009-arq-over-celery-for-async-jobs.md)) |
| LLM | GPT-4o-mini | 비용 통제, 측정 기반 비교는 평가 단계에서 |
| Tracing | LangSmith | LangGraph 노드·LLM 호출 trace 자동화 ([ADR 0013](./docs/adr/0013-tracing-with-langsmith.md)) |

<br />

## 🏗️ 아키텍처 <a id="아키텍처"></a>

Hexagonal (Ports & Adapters)을 경량 적용했습니다. 의존 방향은 `api → application → ports ← adapters`이고, `domain`은 화살표를 받기만 하는(외부 의존 0) 순수 영역입니다.

| 레이어 | 책임 | 외부 의존 |
|---|---|---|
| **api** | HTTP/SSE 파싱·직렬화만 | 없음 (application 호출만) |
| **application** | `IndexingPipeline` · `AskService` 유즈케이스 오케스트레이션 | ports 인터페이스만 |
| **domain** | chunking · routing · citation · models — **순수 함수, 외부 의존 0** | 없음 |
| **graph** | LangGraph 노드 = application 호출 wrapper. 노드 간 직접 호출 금지, 엣지 전이만 | application |
| **ports** | TranscriptSource · LLMClient · Embedder · VectorStore · SparseIndex · Reranker · JobStore 인터페이스 | 없음 (정의만) |
| **adapters** | yt-dlp · OpenAI · bge-m3 · Qdrant · rank_bm25 · reranker · Supabase 구현 | 모든 외부 라이브러리·서비스 |

### 시스템 구성도

```mermaid
flowchart LR
  User([User])

  subgraph Frontend
    UI["UI / 플레이어 / Ask 패널"]
  end

  subgraph Backend
    direction TB
    API["api - REST + SSE"]
    APP["application - IndexingPipeline / AskService"]
    GRAPH["graph - LangGraph"]
    DOMAIN["domain - 순수 함수"]
    PORTS["ports - 인터페이스"]
    ADAPTERS["adapters - 구현체"]
    API --> APP
    APP --> GRAPH
    APP --> DOMAIN
    GRAPH --> APP
    APP --> PORTS
    PORTS --> ADAPTERS
  end

  subgraph External
    YT["YouTube / yt-dlp"]
    OAI["OpenAI GPT-4o-mini"]
    SB["Supabase Postgres + Auth"]
  end

  subgraph Storage
    QD[("Qdrant - collection chunks")]
    BM25["BM25 in-memory"]
  end

  User --> UI
  UI -->|HTTPS / SSE| API
  ADAPTERS --> YT
  ADAPTERS --> OAI
  ADAPTERS --> SB
  ADAPTERS --> QD
  ADAPTERS --> BM25
```

> 전체 상세: [docs/architecture/01-system-overview.md](./docs/architecture/01-system-overview.md)

### 인덱싱 파이프라인 (Stage 단위 멱등)

<p align="center">
  <img src="./docs/assets/indexing-pipeline.svg" alt="Indexing Pipeline" width="900" />
</p>

각 Stage는 멱등이며(결정적 `chunk_id`), 실패 시 Stage 단위로 재시도하고 이전 결과를 보존합니다. 자막이 없으면(`kind=none`) 조용히 넘기지 않고 명시적으로 작업을 실패 처리합니다.

> 전체 시퀀스: [docs/architecture/02-indexing-pipeline.md](./docs/architecture/02-indexing-pipeline.md)

### Ask 그래프 (Router → Retrieve → Rerank? → Answer)

<p align="center">
  <img src="./docs/assets/ask-graph.svg" alt="Ask Graph" width="900" />
</p>

`factual`은 자막(caption) 후보를 Hybrid 검색 후 리랭킹하고, `overview`는 챕터 요약(summary)을 리랭킹 없이 종합합니다. Answer 이후 `domain.citation` 순수 함수로 근거를 검증하고, 비면 1회 재호출 → 그래도 없으면 `no_grounding` 에러를 SSE로 보냅니다.

> 전체 상세: [docs/architecture/03-ask-graph.md](./docs/architecture/03-ask-graph.md)

<br />

## 📊 Evaluation (Phase 2) <a id="evaluation"></a>

Golden Set 기반 정량 평가로, 멀티모달 도입 전 텍스트 RAG baseline을 먼저 잠급니다 ([ADR 0005](./docs/adr/0005-evaluation-baseline-before-multimodal.md)).

| 레이어 | 지표 |
|--------|------|
| Retrieval | Recall@K, MRR, nDCG |
| Generation | Faithfulness, Answer Relevance, Context Precision (RAGAS) |
| Routing | Router accuracy (expected_route vs predicted_route) |
| Anchor | Anchor hit rate (허용 오차 ±15초) |

Ablation 축: chunking 전략 · retriever 구성 · reranker on/off · Source 조합. Phase 2 PRD에서 EvalRunner·Golden Set 설계를 상세화합니다.

<br />

## 🚀 배포 <a id="배포"></a>

Phase 1은 운영에 배포되어 공개 URL로 동작합니다. 토폴로지·구성 결정 근거는 [ADR 0014](./docs/adr/0014-deployment-topology-hosted-inference.md)에 있습니다.

| 구성 | 플랫폼 | 비고 |
|---|---|---|
| Frontend | Vercel | Next.js, Root Directory = `apps/web` |
| Backend API | Railway | 루트 `Dockerfile`, 단일 인스턴스(인메모리 진행률 broker 전제) |
| Postgres + Auth | Supabase (us-west) | RLS · Google OAuth |
| Vector DB | Qdrant Cloud (us-west) | 단일 collection `chunks` |
| Embedding (운영) | Hugging Face Inference (bge-m3) | 배포는 로컬 모델 대신 호스팅 추론 |
| Reranking (운영) | Cohere Rerank | 배포는 호스팅 추론 — `Reranker` 포트 경유 모델 교체 ([ADR 0001](./docs/adr/0001-hybrid-retrieval-with-pluggable-reranker.md)) |

인터랙티브 경로 지연을 줄이기 위해 API·Postgres·벡터 DB와 외부 AI 제공자(주로 미국)를 **us-west로 정렬**했습니다.

### 배포 흐름

- **`main` = 운영 브랜치.** `develop` → `main` 머지 시 CI 통과 후 Railway·Vercel이 자동 재배포합니다.
- 무거운 로컬 모델(torch·Ollama·sentence-transformers)은 배포 이미지에서 제외하고(`uv sync --no-group local`), 임베딩·리랭킹을 호스팅 추론(HF·Cohere)으로 분리해 API 박스를 얇게 유지합니다.
- 로컬/배포 런타임은 환경 변수로 고릅니다: `EMBEDDING_RUNTIME`(`ollama` | `huggingface`) · `RERANKER_RUNTIME`(`sentence_transformers` | `cohere`).

### 환경 변수 / 시크릿

- 운영 시크릿은 각 플랫폼(Railway·Vercel) 대시보드에만 둡니다(레포 미포함).
- **프론트의 `NEXT_PUBLIC_*`는 빌드 시점에 코드로 인라인됩니다** — Vercel에서 값 변경 후에는 반드시 **재빌드**해야 반영됩니다(런타임 주입인 Railway와 다른 점).
- 변수 목록: 백엔드 [`apps/api/.env.example`](./apps/api/.env.example) · 프론트 [`apps/web/.env.example`](./apps/web/.env.example).

<br />

## 💻 개발 <a id="개발"></a>

### Prerequisites

- Python 3.11+ · Node.js 20+
- Docker Desktop (Redis · Qdrant · Ollama 로컬 컨테이너)
- [uv](https://docs.astral.sh/uv/) (`brew install uv`)
- [GitHub CLI](https://cli.github.com/) (`brew install gh`) — PR 생성에 사용, 최초 1회 `gh auth login`
- Supabase 프로젝트 · OpenAI API key · LangSmith 계정(optional)

### Setup

```bash
# 1) 클론 후 1회: 가상환경 동기화 + git hooks 설치 (pre-commit + pre-push)
uv sync
uv run pre-commit install --install-hooks

# 2) 환경 변수: 앱별 템플릿 복사 후 필요한 값 채우기
cp apps/api/.env.example apps/api/.env   # OPENAI_API_KEY, SUPABASE_*, QDRANT_* 등
cp apps/web/.env.example apps/web/.env    # NEXT_PUBLIC_* 등

# 3) 로컬 인프라 기동 (Redis + Qdrant + Ollama)
docker compose up -d

# 4) 동작 확인
uv run pytest
```

### 앱 실행

```bash
# 백엔드 (:8000)
cd apps/api && uv run uvicorn api.main:app --reload --port 8000

# 프론트엔드 (:3000)
cd apps/web && npm run dev
```

### 일상 명령

```bash
uv run pytest                                       # 테스트
uv run ruff check . && uv run ruff format --check . # 린트 + 포맷 검사
uv run mypy                                         # 타입 체크
```

> 커밋 시 pre-commit hook이 ruff·시크릿 검사를 자동 실행하고, push 시 pre-push hook이 전체 pytest를 실행합니다. 작업 규약 상세는 [CLAUDE.md](./CLAUDE.md)를 참고하세요.

### Testing (TDD)

- domain·application 레이어 변경 시 대응 테스트 작성 필수 (pre-commit hook 강제)
- CI는 domain + application 커버리지 90% 미달 시 fail
- 통합 테스트는 실제 의존(DB·Qdrant) 사용 — 모킹 금지
- 상세 정책: [docs/prd/0001-phase1-text-rag-ask.md#testing-decisions](./docs/prd/0001-phase1-text-rag-ask.md#testing-decisions)

<br />

## 🪄 작업 방식 — 깃 브랜치 전략 <a id="작업-방식"></a>

`main` / `develop` / 기능 브랜치로 운영합니다. `main`은 운영(배포) 전용이고, 모든 개발은 `develop`을 기준으로 진행합니다.

<p align="center">
  <img src="./docs/assets/git-flow.svg" alt="Git Branch Strategy" width="720" />
</p>

기능 브랜치는 `develop`에서 분기해 `--no-ff` 머지 커밋으로 다시 `develop`에 합치고(이슈 경계 보존), 배포 시점에만 `develop`을 `main`에 머지합니다.

| 브랜치 | 역할 |
|---|---|
| **main** | 운영(배포) 전용 안정 버전. 직접 push 금지 |
| **develop** | 다음 배포를 통합하는 개발 브랜치 |
| **feat/fix/...** | 이슈 단위 기능 브랜치 (`feat/<issue>-<slug>`) |

### 병합 방식

| 방향 | 방식 | 목적 |
|---|---|---|
| `feature` → `develop` | **`--no-ff` 머지 커밋** | 이슈 단위 작업 경계를 히스토리에 보존 (squash·rebase 금지) |
| `develop` → `main` | 배포 시점 머지 | 배포 단위 히스토리 유지 |

- **이슈 1건 = 브랜치 1개 = PR 1개**를 원칙으로 합니다.
- 커밋 훅: pre-commit(ruff·시크릿·`main` 직접 커밋 차단) + pre-push(전체 pytest). 훅 우회(`--no-verify`)는 금지합니다.

<br />

## 🔨 향후 계획 <a id="향후-계획"></a>

> Phase 2~7 로드맵과 Deferred 항목은 [ROADMAP.md](./ROADMAP.md)를 참고하세요. (Evaluation → 멀티턴 대화 → 멀티모달(OCR·Vision) → 코넬식 노트·Critic 루프 → Arq 워커 전환 순)

<br />

## 📚 Documentation <a id="documentation"></a>

- [CONTEXT.md](./CONTEXT.md) — 도메인 용어집 (Segment / Chunk / Chapter · Source · Route · Citation · Anchor · EvalCase 등)
- [ROADMAP.md](./ROADMAP.md) — Phase 1~7 단계별 작업 + Deferred 항목
- [docs/architecture/](./docs/architecture/) — 시스템 구성도 · 인덱싱 파이프라인 · Ask 그래프 다이어그램
- [docs/prd/0001-phase1-text-rag-ask.md](./docs/prd/0001-phase1-text-rag-ask.md) — Phase 1 MVP 명세
- [docs/adr/](./docs/adr/) — 아키텍처 결정 기록 14건
  - 0001 Hybrid Retrieval with Pluggable Reranker
  - 0002 LangGraph Router + Specialist Pattern
  - 0003 Single Qdrant Collection with Source Payload
  - 0004 Cornell Note Variant: 3-field Schema
  - 0005 Evaluation Baseline Before Multimodal
  - 0006 Caption-first Pipeline with STT Fallback
  - 0007 Notes Indexed as RAG Source
  - 0008 Globally Shared Videos, User-scoped Notes
  - 0009 Arq over Celery for Async Jobs
  - 0010 Auth Provider: Supabase Google OAuth
  - 0011 Chapter from LLM Semantic Split
  - 0012 Frontend Data Fetching: TanStack Query
  - 0013 Tracing with LangSmith
  - 0014 Deployment Topology: Hosted Inference

<br />

## License

추후 결정.
