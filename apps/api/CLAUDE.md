# apps/api — CLAUDE.md

> 루트 [`/CLAUDE.md`](../../CLAUDE.md) 위에 backend 고유 규칙만 기술. 중복 금지.

---

## 1. 모듈 개요

- **무엇**: FastAPI 백엔드. Hexagonal 구조 (`src/{api,application,domain,ports,adapters,graph}`)
- **수정 가이드**: 엔드포인트는 `src/api/routers/`, 요청·응답 스키마는 `src/api/schemas/`. 신규 라우터는 `src/api/main.py` 에서 `app.include_router(...)` 로 등록 필요. 외부 의존(LLM·임베딩·DB·벡터스토어) 호출은 `ports/` 인터페이스 정의 → `adapters/` 구현 경유
- **빌드 깰 패턴**: `api` 레이어에서 DB·LLM·임베딩 직접 호출 금지 (파싱·직렬화·HTTP 매핑만). LangGraph 노드 간 직접 호출 금지 — 엣지로만 전이
- **의존성**: Supabase(Auth JWT 검증 `src/api/auth/`, Postgres), OpenAI, Qdrant, Redis. 클라이언트는 `apps/web`
- **부족 지식**: LangGraph 노드는 문서·디자인 명 PascalCase, 구현 함수명 snake_case (루트 §6.2)

---

## 2. 환경 변수

> `apps/api/.env.example` 와 동기화. 새 변수 추가 시: ① `src/api/config.py` `Settings` 클래스에 필드 추가 → ② `.env.example` 갱신 → ③ 이 표에 한 줄 추가

| 변수 | 용도 | 도입 Phase |
|---|---|---|
| `SUPABASE_URL` | Supabase 프로젝트 URL | Phase 1 |
| `SUPABASE_ANON_KEY` | Supabase anon 키 (클라이언트 공유 가능) | Phase 1 |
| `FRONTEND_ORIGIN` | CORS 허용 origin (기본 `http://localhost:3000`) | Phase 1 |
| `OPENAI_API_KEY` | LLM 호출 | Phase 1 (도입 시) |
| `OPENAI_CHAT_MODEL` | chapter_split 모델(기본 `gpt-4o-mini`, 교체·비교용) | Phase 1 |
| `OPENAI_ANSWER_TEMPERATURE` | Ask 답변 전용 temperature(#66 실험용). 미설정 = 제공자 기본값. 빈 값 금지(float 파싱 실패) | Phase 1 |
| `DATABASE_URL` | Supabase Postgres 직접 접속 (postgres 역할 = RLS 우회). dev/운영은 `.env` 로 클라우드 지정 | Phase 1 |
| `TEST_DATABASE_URL` | 통합 테스트 전용 DB (미지정 시 로컬 `127.0.0.1:54322`). §4.3 참조 | Phase 1 |
| `REDIS_URL` / `QDRANT_URL` | 로컬 인프라 (`docker-compose.yml`) | Phase 1~ |
| `QDRANT_COLLECTION` | 단일 벡터 collection 이름 (기본 `chunks`, ADR 0003) | Phase 1 |
| `QDRANT_API_KEY` | Qdrant Cloud 인증 키 (로컬 docker 는 비움, 클라우드 연결 시 주입, ADR 0014) | Phase 1 |
| `EMBEDDING_RUNTIME` | 임베딩 런타임 선택 (`ollama` 로컬 기본 \| `huggingface` 배포 호스팅, ADR 0014) | Phase 1 |
| `OLLAMA_URL` | 로컬 임베딩 런타임 (`docker-compose.yml`, 기본 `http://localhost:11434`) | Phase 1 |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` | 임베딩 모델·차원 (기본 `bge-m3` / `1024`, 교체·비교용) | Phase 1 |
| `HF_API_KEY` | Hugging Face Inference 인증 키 (`EMBEDDING_RUNTIME=huggingface` 일 때, 로컬은 비움) | Phase 1 |
| `HF_EMBEDDING_MODEL` | HF 임베딩 모델 id (기본 `BAAI/bge-m3`, repo 형식) | Phase 1 |
| `RERANKER_RUNTIME` | 재정렬 런타임 선택 (`sentence_transformers` 로컬 기본 \| `cohere` 배포 호스팅, ADR 0014) | Phase 1 |
| `RERANKER_MODEL` | 로컬 재정렬 모델 (기본 `BAAI/bge-reranker-v2-m3`, 인프로세스 실행, ADR 0001) | Phase 1 |
| `RERANKER_DEVICE` | 로컬 재정렬 실행 디바이스 (기본 `auto` = mac MPS·배포 CPU 자동, 문제 시 `cpu`) | Phase 1 |
| `COHERE_API_KEY` | Cohere Rerank 인증 키 (`RERANKER_RUNTIME=cohere` 일 때, 로컬은 비움) | Phase 1 |
| `COHERE_RERANK_MODEL` | Cohere 재정렬 모델 id (기본 `rerank-v3.5`, 교체·비교용) | Phase 1 |
| `LANGSMITH_TRACING` | 트레이싱 스위치(`true`/`1`/`yes`/`on`=on, 빈 값=off). `init_tracing` 이 os.environ 으로 반영 | Phase 1 |
| `LANGSMITH_API_KEY` | LangSmith API 키(비어 있으면 스위치 켜도 off + 경고) | Phase 1 |
| `LANGSMITH_PROJECT` | trace 가 쌓일 프로젝트 이름(기본 `tubenote`) | Phase 1 |
| `LANGSMITH_ENDPOINT` | LangSmith 엔드포인트(기본값 사용 시 비움, EU 리전 등만 지정) | Phase 1 |

---

## 3. 에러 처리

- 외부 의존(자막 추출·LLM·임베딩·Qdrant) 실패는 **명시적 throw** — 루트 §1 절대 규칙. catch-all (`except Exception`) 금지, 구체 예외 타입으로 처리
- 도메인 에러는 `src/domain/` 또는 `src/application/` 의 **커스텀 Error 클래스** 정의 (예: `TranscriptNotFoundError`)
- `api` 레이어가 도메인 예외 → HTTP 코드 매핑 책임. 라우터는 도메인 예외를 throw하거나 `error_body()` dict를 `detail`로 한 `HTTPException`을 raise하고, **전역 예외 핸들러**(`src/api/errors.py`)가 표준 봉투 `{error_code, message, retryable}`로 일원화한다. 라우터 임시 try-except 금지. 계약 상세: [docs/api-spec.md](../../docs/api-spec.md)
- 사용자 노출 메시지(`HTTPException.detail`)는 **일반화**, 상세·스택은 `logger.error` 로만 (민감 정보·키·토큰 절대 노출 금지 — 루트 §1)

---

## 4. 커밋 전 체크리스트 (backend 한정)

- [ ] `apps/api/.env` 미스테이징 (`git status` 확인)
- [ ] `uv run ruff check . && uv run ruff format --check .` 통과
- [ ] `uv run pytest tests/` 통과 (루트 `tests/` 와 별도)
- [ ] 신규 외부 의존 호출은 `ports/` 인터페이스 경유 (어댑터에서만 구체 라이브러리 import)
- [ ] 환경 변수 추가 시 §2 표 + `.env.example` 동시 갱신

### 4.3 통합 테스트 DB 격리 (절대 규칙)

- 통합 테스트는 매 테스트 후 `videos·users_videos·chapters·indexing_jobs·ask_history` 를 **truncate** 한다. 따라서 **dev/운영 DB(클라우드)를 절대 가리키면 안 된다** — 가리키면 실데이터가 삭제됨
- `tests/conftest.py` 가 테스트 시 `DATABASE_URL` 을 로컬(`TEST_DATABASE_URL` 또는 `127.0.0.1:54322`)로 **강제**한다. `create_app()` 과 db_engine 픽스처가 함께 로컬을 보게 함
- `require_local_db` 가드: 테스트 DB 호스트가 로컬이 아니면 truncate 전에 **즉시 실패**. db_engine 이 이 가드에 의존
- 로컬 테스트 DB 준비: 로컬 Supabase 기동 후 `supabase db reset` 로 마이그레이션 적용 (`chapters` 등 스키마 동기화)
- Qdrant 통합 테스트는 이미 테스트별 고유 collection 으로 격리됨(운영 `chunks` 미오염)
