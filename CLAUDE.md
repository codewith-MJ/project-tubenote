# TubeNote — CLAUDE.md

> 프로젝트 작업 시 이 파일을 먼저 읽고 시작할 것. 변경 발생 시 즉시 갱신.

---

## 1. 절대 규칙 (위반 금지)

- **시크릿 파일 절대 커밋 금지** — `.env`, `*.key`, `credentials.json` 등. 커밋 전 `git status`로 확인
- **`main`은 배포(production) 전용** — 모든 개발은 `develop` 브랜치 기준. 기능 브랜치는 `develop`에서 분기, `develop`으로 PR. 배포 시점에만 `develop` → `main` 머지. `main` 직접 push 금지
- **이슈 단위 브랜치 + 머지 커밋 보존** — 이슈 1건 = 브랜치 1개 (`feat/<issue>-<slug>` / `fix/<issue>-<slug>` 등). `develop` 머지는 반드시 **`--no-ff`** (또는 GitHub PR "Create a merge commit") — squash·rebase merge 금지. 머지 커밋이 이슈 단위 작업 경계를 `develop` 히스토리에 남김
- **사일런트 에러 실패 금지** — 자막 추출·LLM·임베딩·Qdrant 등 외부 의존 실패 시 명시적 throw + 상태 기록. catch-all로 삼키지 말 것
- **워크플로우 준수** — 사용자 승인 없는 코드 작성·테스트 없는 구현·hook 우회(`--no-verify`) 금지. 상세: [docs/workflow.md](./docs/workflow.md)
- **ADR과 코드의 일치 책임** — [docs/adr/](./docs/adr/)의 결정과 어긋나는 변경 시, 코드와 ADR을 같은 PR에서 동시 갱신 (또는 ADR supersede)
- **도메인 용어 통일** — [CONTEXT.md](./CONTEXT.md) 정의된 용어(Segment / Chunk / Chapter / Source / Route / Citation / Anchor 등)만 사용. `Avoid` 목록의 동의어 금지
- **커밋 메시지: 한국어 본문 + `Co-Authored-By` 라인 금지** — `<type>(<scope>): <subject>` 형식

---

## 2. 작업 방식 (요약)

- 이슈 픽 → `develop`에서 브랜치 분기 → 계획 → 사용자 승인 → 단위별 TDD(Red→Green→Refactor) → 커밋(1단위=1커밋) → PR(`develop` 대상) → `--no-ff` 머지
- 막히거나 결정이 필요하면 즉시 질문. 추측 진행 금지
- 테스트 실패 3회 반복 시 중단 + 사용자에게 보고
- 전체 정책: [docs/workflow.md](./docs/workflow.md)

---

## 3. 아키텍처

> 상세 의사결정은 [docs/adr/](./docs/adr/) 15건 + [docs/prd/0001-phase1-text-rag-ask.md](./docs/prd/0001-phase1-text-rag-ask.md). 이 섹션은 빠른 참조용 요약.

### 3.1 문서 위치 매핑

| 주제 | 문서 |
|---|---|
| 전체 개요·기술 스택·구조 | [README.md](./README.md) |
| 도메인 용어집 | [CONTEXT.md](./CONTEXT.md) |
| Phase 1~7 로드맵·Deferred 목록 | [ROADMAP.md](./ROADMAP.md) |
| 아키텍처 결정 15건 | [docs/adr/](./docs/adr/) |
| 백엔드(FastAPI) 작업 지침 | [apps/api/CLAUDE.md](./apps/api/CLAUDE.md) |
| 프론트엔드(Next.js) 작업 지침 | [apps/web/CLAUDE.md](./apps/web/CLAUDE.md) |

> 명세·다이어그램·PRD는 §3.3 표 참조.

### 3.2 레이어 책임 경계 (Hexagonal)

```
api → application → domain ← ports ← adapters
                              ↑
                          graph (LangGraph)
```

- **domain**: chunking·routing·citation·models. 외부 의존 0, 순수 함수만
- **application**: IndexingPipeline·AskService. 유즈케이스 오케스트레이션
- **ports**: TranscriptSource·LLMClient·Embedder·VectorStore·SparseIndex·Reranker·JobStore 인터페이스
- **adapters**: yt-dlp·OpenAI·bge-m3·Qdrant·rank_bm25·bge-reranker·Supabase Postgres 구현
- **graph**: LangGraph 노드는 application 서비스 호출의 wrapper. 노드 간 직접 호출 금지, 엣지로만 전이
- **api**: 요청 파싱·응답 직렬화만. DB·LLM·임베딩 직접 호출 금지

### 3.3 명세 문서 위치 매핑

> 새 명세 문서 작성 시 **반드시 이 표에 한 줄 추가**. 미등록 명세는 존재하지 않는 것으로 간주.

| 분류 | 문서 | 상태 |
|---|---|---|
| 도메인 용어 | [CONTEXT.md](./CONTEXT.md) | v0.1 |
| Phase 1 PRD (테스트 결정 포함) | [docs/prd/0001-phase1-text-rag-ask.md](./docs/prd/0001-phase1-text-rag-ask.md) | v0.1 |
| 작업 워크플로우 | [docs/workflow.md](./docs/workflow.md) | v0.1 |
| 시스템 다이어그램 (정적 구성도·시퀀스) | [docs/architecture/](./docs/architecture/) (01 system-overview · 02 indexing-pipeline · 03 ask-graph) | v0.1 (Phase 1) |
| DB 스키마 (Postgres + Qdrant payload) | `docs/db-schema.md` | (예정) |
| API 명세 (REST + SSE) | [docs/api-spec.md](./docs/api-spec.md) | v0.1 (Phase 1 — 에러 계약) |
| LangGraph State·노드 시그니처 | `docs/agent-state.md` | (예정) |
| 프롬프트 템플릿 (Router·Answer·Critic) | [docs/prompts.md](./docs/prompts.md) | v0.5 (Summary·Router LLM 단독·Answer factual/overview·factual 전제 검증 few-shot) |
| 평가 메트릭·Golden Set 포맷 | [docs/evaluation.md](./docs/evaluation.md) | v0.2 (Routing·Retrieval·Anchor·Expectation Eval) |

---

## 4. 빌드 / 테스트 / 배포

### 4.1 사전 요구사항

- Python 3.11+ · Node.js 20+ · Docker (Postgres·Redis·Qdrant 로컬)
- Supabase 프로젝트 · OpenAI API key · LangSmith 계정(optional)

### 4.2 개발 명령어

- 패키지·환경 관리자: **uv** (Astral). `brew install uv`로 설치
- 최초 1회: `uv sync && uv run pre-commit install --install-hooks` (`.venv` 자동 생성 + pre-commit/pre-push 훅 동시 설치). 훅은 `.venv/bin/python` 절대경로를 박아두므로 셸 활성화 불필요
- lint: `uv run ruff check . && uv run ruff format --check .`
- test: `uv run pytest`
- 의존성 추가: `uv add <pkg>` / dev: `uv add --group dev <pkg>`. `uv.lock`은 커밋, `.venv`는 gitignore
- 훅 우회 금지 — `--no-verify` 사용 시 절대 규칙 위반
- 앱 실행:
  - backend: `cd apps/api && uv run uvicorn api.main:app --reload --port 8000`
  - frontend: `cd apps/web && npm run dev` (기본 :3000)

### 4.2.1 커밋 훅 정책

- **pre-commit**: ruff lint+format, 시크릿/대용량/병합충돌 검사, `main` 직접 커밋 차단
- **pre-push**: `pytest` 전체 실행 (느린 테스트 마찰 회피 차원에서 커밋이 아닌 push 시점)
- **훅이 커버하는 검증을 수동 중복 실행 금지** — lint·pytest는 커밋/push 시 훅이 변경 파일 기준으로 자동 실행. `.py` 변경은 pre-commit ruff가 처리하고, toml/설정만 변경하면 ruff 대상이 아니라 스킵됨. PR 체크박스 근거 목적으로 `ruff check .`·`pytest`를 따로 돌리지 말 것 (훅 결과를 근거로 사용)
- 설정: [.pre-commit-config.yaml](../.pre-commit-config.yaml)

### 4.3 테스트 (TDD 필수)

- domain·application 변경 시 대응 테스트 작성 필수 (pre-commit hook 강제)
- CI는 domain + application 커버리지 90% 미달 시 fail
- 상세 정책: [docs/prd/0001-phase1-text-rag-ask.md#testing-decisions](./docs/prd/0001-phase1-text-rag-ask.md#testing-decisions)
- 통합 테스트는 실제 의존 사용 — DB·Qdrant 모킹 금지

### 4.4 커밋 전 체크리스트

- [ ] `.env`·시크릿 파일 미스테이징
- [ ] lint·typecheck·관련 테스트 통과
- [ ] 워크플로우 준수 (1단위=1커밋, 사용자 승인 완료)
- [ ] ADR/CONTEXT/명세 갱신 필요 여부 확인

---

## 5. 도메인 컨텍스트

### 5.1 외부 서비스 / 환경 변수

| 서비스 | 용도 | 키 위치 | 도입 Phase |
|---|---|---|---|
| OpenAI (GPT-4o-mini) | LLM (Router·Answer·Summary) | `.env` `OPENAI_API_KEY` | Phase 1 |
| YouTube (yt-dlp) | 자막 수집 | API 키 불필요 | Phase 1 |
| bge-m3 | 임베딩 (KO+EN, 8K 컨텍스트) | 로컬 모델 | Phase 1 |
| bge-reranker-v2-m3 | 재정렬 (factual Route Rerank) | 로컬 모델 (인프로세스) | Phase 1 |
| Qdrant | 벡터 DB | docker, `http://localhost:6333` | Phase 1 |
| Supabase | Postgres + Auth (Google OAuth) + RLS | `.env` Supabase keys | Phase 1 |
| Upstash Redis | 캐시·세션·Arq broker (Phase 6) | `.env` Upstash keys | Phase 1 |
| LangSmith | LangGraph·LLM tracing (ADR 0013) | `.env` `LANGSMITH_*` | Phase 1 (통합) |
| Modal.com | GPU 워커 (멀티모달) | `.env` Modal token | Phase 4+ (GPU 도입 시) |
| faster-whisper | STT 폴백 | 로컬/Modal | Phase 6 |

### 5.2 핵심 데이터 흐름

- **Indexing Pipeline** (Stage 단위 멱등): `transcript_fetch → chapter_split → chunking → chapter_summarize → embedding → qdrant_upsert → bm25_build → keyframe_extract (Phase 4) → ocr_vision (Phase 4) → note_init (Phase 5)`
- **Ask Graph**: `Router → Retrieve → Rerank? → Answer → Validate` (Rerank는 조건부, overview Route 우회. Validate=인용 검증·anchor 도출). Phase 5: `Critic` + 재검색 루프 ≤2. 구현 함수명은 snake_case (§6.2)
- **Route 분기**: `factual` → caption / `overview` → summary / `visual` → ocr+vision (Phase 4) / `note_recall` → note (Phase 5)

### 5.3 Phase·일정

- 현재 Phase 1 (Text-RAG MVP) 구현 진행 중. Phase 정의·Deferred: [ROADMAP.md](./ROADMAP.md)

---

## 6. 코딩 컨벤션

### 6.1 공통

- 함수 단일 책임. 순수 함수 선호 (전역 상태 변경 금지)
- 명시적 타이핑 (`any` 금지, 최소 `unknown` + 타입 가드)
- 매직 넘버 금지 → 상수/enum
- 조건문 3단 중첩 금지 → early return
- 명시적 throw. catch-all 금지. 도메인 에러는 커스텀 Error 클래스
- 민감 정보 로그 출력 금지
- 커밋 메시지 형식
  - `<type>(<scope>): <subject>` + **한국어 본문**
  - type: `feat` / `fix` / `docs` / `refactor` / `test` / `chore`
  - scope: `domain` / `application` / `ports` / `adapters` / `graph` / `api` / `eval` / `docs` 등
  - **`Co-Authored-By` 라인 금지**

### 6.2 프로젝트 고유 규칙

- **Qdrant 단일 collection**: ADR 0003에 따라 collection 1개 + payload `source` 필드(`caption` / `summary` / `ocr` / `vision` / `note`)로 구분. collection 분리 금지
- **LangGraph 노드 명명**: 디자인 명 = **PascalCase** (`Router` / `Specialist` / `Retrieve` / `Rerank` / `Answer` / `Critic`). 구현 함수 명 = **snake_case** (`router_node` / `retrieve_node` / `rerank_node` / `answer_node` / `critic_node`) — Python convention. 문서·다이어그램·논의는 PascalCase 우선, 코드 식별자는 snake_case. 노드 간 직접 호출 금지, 엣지로만 전이
- **타임스탬프 단위 통일**: 청크 메타·로그·내부 모두 초 단위 정수. UI 표시 시점에만 `[mm:ss]` 포맷팅
- **임베딩 차원 고정 (Phase 1)**: bge-m3 = 1024. 모델 교체 시 별도 마이그레이션 PR + ADR
- **Reranker 추상화 유지 (ADR 0001)**: 구체 모델(bge-reranker-v2-m3 / Cohere)에 직접 의존 금지. `Reranker` 포트 경유
- **Tool/Node 추가 시**: LangGraph 정의 + ADR(필요 시) + tracing 라벨 + 테스트를 같은 PR에서

---

## 7. 메타

- **버전**: v0.1 — 2026-05-21
- **200줄 이하 유지** — 초과 시 하위 디렉토리 CLAUDE.md 또는 `docs/*.md`로 분산
- **갱신 트리거**: 새 컴포넌트 도입 / 컨벤션 변경 / 외부 의존 추가 / 두 번 이상 반복 설명한 내용 / ADR 추가·변경
