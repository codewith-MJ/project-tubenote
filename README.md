# TubeNote

YouTube 영상을 자막 기반 RAG와 LangGraph Agent로 분석해 **질의응답·타임스탬프 탐색·코넬식 학습 노트 자동 누적**을 지원하는 학습 어시스턴트.

> **Status**: Phase 1 (Text-RAG MVP) — 설계 완료, 구현 진행 중.

---

## Why

정보의 바다에서 학습자는 영상 길이가 길어질수록 (1) 원하는 발언 지점을 찾는 데 시간이 오래 걸리고, (2) 영상이 무엇을 말했는지 정리·검색 가능한 형태로 남지 않으며, (3) 학습이 누적되지 않아 동일 영상을 다시 봐도 같은 노력이 반복된다.

TubeNote는 자막을 의미 단위로 구조화하고, 근거(Citation)를 갖춘 자연어 질의응답과 학습 누적 노트로 이 문제를 해결한다.

---

## Core Features (Phase 1 MVP)

- **Ask** — 자연어 질문에 답변 + `[mm:ss]` Citation 자동 첨부. 클릭 시 영상 해당 시점으로 점프.
- **Multi-indexing RAG** — 단일 Qdrant collection에 caption·summary Source를 함께 적재. Router가 질의 유형에 따라 분기.
- **LangGraph Router + Specialist** — `factual` / `overview` Route를 분리해 Source 필터·전략 차별화.
- **자막 우선 파이프라인** — 수동 자막 우선 사용, 자동생성·없음은 STT 폴백(Phase 5).
- **사용자 라이브러리** — Supabase Auth (Google OAuth), 영상은 글로벌 공유·노트는 사용자별 격리.

확장 로드맵은 [ROADMAP.md](./ROADMAP.md) 참조.

---

## Architecture

Hexagonal (Ports & Adapters) 경량 적용.

```
api → application → domain ← ports ← adapters
                              ↑
                          graph (LangGraph)
```

- **domain**: chunking, routing, citation, models — 외부 의존 0, 순수 함수
- **application**: IndexingPipeline, AskService — 유즈케이스 오케스트레이션
- **ports**: TranscriptSource, LLMClient, Embedder, VectorStore, SparseIndex, Reranker, JobStore — 인터페이스
- **adapters**: yt-dlp, OpenAI, bge-m3, Qdrant, rank_bm25, bge-reranker, Supabase Postgres — 포트 구현
- **graph**: LangGraph 노드는 application 서비스 호출의 wrapper

### Indexing Pipeline (Stages)

```
transcript_fetch → chapter_split → chunking → chapter_summarize
                 → embedding → qdrant_upsert → bm25_build
```

각 Stage 멱등, 실패 시 Stage 단위 재시도 + 이전 결과 보존.

### Ask Graph

```
router_node → retrieve_node → rerank_node → answer_node
(Phase 3에 critic_node + 재검색 루프 추가)
```

---

## Tech Stack

| 영역 | 선택 | Why |
|------|------|-----|
| Backend | FastAPI + Python | LangGraph·LangChain·AI SDK가 Python 우선, asyncio 친화 |
| Frontend | Next.js (App Router) + TypeScript | SSR·SSE 친화, shadcn/ui로 빠른 UI 구축 |
| Vector DB | Qdrant | payload 필터·다중 source 통합 운영 단순 (ADR 0003) |
| Embedding | bge-m3 | 다국어(KO+EN), 8K 토큰 컨텍스트, 로컬 무료 |
| Retriever | Hybrid (Dense + BM25, RRF) + bge-reranker-v2-m3 | 자막 도메인(고유명사·코드) 대응, reranker 추상화로 Cohere 교체 가능 (ADR 0001) |
| Agent | LangGraph (Router + Specialist 패턴) | Source별 retrieval 분기 + Routing Eval 분리 (ADR 0002) |
| DB | Supabase Postgres + RLS | 영상은 글로벌, 노트는 user_id 격리 (ADR 0008) |
| Auth | Supabase Auth (Google OAuth) | RLS 통합으로 boilerplate 최소화 |
| Cache / Queue | Upstash Redis | 캐시·세션·Phase 6 Arq broker 통합 (ADR 0009) |
| LLM (dev) | GPT-4o-mini | 비용 통제, Vision 통합 가능 |
| LLM (judge, Phase 2) | cross-family 모델 | self-preference bias 방지 |
| Tracing | LangSmith | LangGraph 노드·LLM 호출 trace 자동화 (ADR 0013) |
| Worker (MVP) | FastAPI BackgroundTasks → Arq (Phase 6) | MVP는 인프라 최소, 트래픽 시 전환 |
| Deploy | Vercel (frontend) + Railway (backend) + Modal.com (GPU, Phase 5) | 비용 0~$30/월, 단계별 GPU 도입 |

---

## Evaluation (Phase 2)

Golden Set 기반 정량 평가. 멀티모달 도입 전 텍스트 RAG baseline을 먼저 잠근다(ADR 0005).

| 레이어 | 지표 |
|--------|------|
| Retrieval | Recall@K, MRR, nDCG |
| Generation | Faithfulness, Answer Relevance, Context Precision (RAGAS) |
| Routing | Router accuracy (expected_route vs predicted_route) |
| Anchor | Anchor hit rate (허용 오차 ±15초) |

Ablation 축: chunking 전략 · retriever 구성 · reranker on/off · Source 조합.
Phase 2 PRD에서 EvalRunner·Golden Set 설계 상세화.

---

## Project Structure

```
.
├── README.md
├── CONTEXT.md              # 도메인 용어집
├── ROADMAP.md              # Phase 1~7 로드맵
├── docs/
│   ├── adr/                # 0001~0009 아키텍처 결정 기록
│   └── prd/                # 0001 Phase 1 PRD (Phase별 누적)
└── src/                    # (구현 시 추가)
    ├── domain/
    ├── application/
    ├── ports/
    ├── adapters/
    ├── graph/
    └── api/
```

---

## Documentation

- [CONTEXT.md](./CONTEXT.md) — 도메인 용어집 (Segment / Chunk / Chapter, Source, Route, Citation, Anchor, EvalCase 등)
- [ROADMAP.md](./ROADMAP.md) — Phase 1~7 단계별 작업 + Deferred 항목
- [docs/adr/](./docs/adr/) — 아키텍처 결정 기록 9건
  - 0001 Hybrid Retrieval with Pluggable Reranker
  - 0002 LangGraph Router + Specialist Pattern
  - 0003 Single Qdrant Collection with Source Payload
  - 0004 Cornell Note Variant: 3-field Schema
  - 0005 Evaluation Baseline Before Multimodal
  - 0006 Caption-first Pipeline with STT Fallback
  - 0007 Notes Indexed as RAG Source
  - 0008 Globally Shared Videos, User-scoped Notes
  - 0009 Arq over Celery for Async Jobs
- [docs/prd/0001-phase1-text-rag-ask.md](./docs/prd/0001-phase1-text-rag-ask.md) — Phase 1 MVP 명세

---

## Development

### Prerequisites

- Python 3.11+
- Docker Desktop (Redis · Qdrant 로컬 컨테이너)
- [uv](https://docs.astral.sh/uv/) (`brew install uv`)
- [GitHub CLI](https://cli.github.com/) (`brew install gh`) — GitHub PR 생성에 사용. 최초 1회 `gh auth login`

Phase 1 구현 시 추가로 필요: Supabase 프로젝트 · OpenAI API key · LangSmith 계정(optional) · Node.js 20+ (frontend).

### Setup

```bash
# 1) 클론 후 1회: 가상환경 동기화 + git hooks 설치 (pre-commit + pre-push)
uv sync
uv run pre-commit install --install-hooks

# 2) 환경 변수: 템플릿 복사 후 필요한 값 채우기
#    Phase 1 최소: OPENAI_API_KEY, SUPABASE_* 키
cp .env.example .env

# 3) 로컬 인프라 기동 (Redis + Qdrant)
docker compose up -d

# 4) 동작 확인
uv run pytest
```

> 커밋 시 pre-commit hook이 ruff · mypy · 시크릿 검사를 자동 실행하고, push 시 pre-push hook이 전체 pytest를 실행합니다. 작업 규약 상세는 [CLAUDE.md](./CLAUDE.md) 참조.

### 일상 명령

```bash
uv run pytest                                       # 테스트
uv run ruff check . && uv run ruff format --check . # 린트 + 포맷 검사
uv run mypy                                         # 타입 체크
```

### Testing (TDD)

- Domain·application 레이어 변경 시 대응 테스트 작성 필수 (pre-commit hook 강제)
- CI는 도메인+애플리케이션 커버리지 90% 미달 시 fail
- 자세한 정책: [docs/prd/0001-phase1-text-rag-ask.md#testing-decisions](./docs/prd/0001-phase1-text-rag-ask.md#testing-decisions)

---

## License

추후 결정.
