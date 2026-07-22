# API 명세 (REST + SSE)

> 서버가 내려주는 에러 응답의 계약을 정의한다. 모든 4xx/5xx 응답과 SSE 스트림 중단을 동일한 봉투로 통일해, 프론트엔드가 단일 형태로 에러를 소비하게 한다.

상태: v0.1 (Phase 1 — 표준 에러 계약·SSE error 봉투)

> 엔드포인트별 요청·응답 본문 전체 스펙은 안정화 후 본 문서로 확장한다(아래 [미정](#미정-예정)). 현재 엔드포인트 개요는 [PRD 0001 §API Contracts](./prd/0001-phase1-text-rag-ask.md#api-contracts) 참조.

---

## 표준 에러 봉투

모든 REST 4xx/5xx 응답과 SSE `event: error` 프레임은 다음 최상위 형태를 따른다. FastAPI 기본 `{"detail": ...}` 중첩은 전역 핸들러가 제거한다.

| 필드 | 타입 | 설명 |
|---|---|---|
| `error_code` | string | 에러 분류 코드(아래 표) |
| `message` | string | 사람이 읽는 일반화 메시지. 내부 식별자·스택·토큰은 담지 않는다 |
| `retryable` | boolean | 동일 요청 재시도로 해소될 수 있는지 |

`message`는 API 계약상의 일반화 메시지다. 웹 클라이언트는 이 원문을 직접 표시하지 않고 `error_code`를 키로 자체 한국어 문구를 매핑해 노출한다(미지 코드는 일반 한국어 폴백). 매핑 구현: `apps/web/lib/api/error-messages.ts`. 따라서 본 문서가 적는 `message`/메시지 값은 계약값이며, 실제 화면 문구와 1:1 일치하지 않을 수 있다.

REST 예시 (`400`):

```json
{ "error_code": "invalid_url", "message": "Invalid YouTube URL.", "retryable": false }
```

구현: `apps/api/src/api/errors.py` (`ErrorResponse`·`error_body()`·`register_exception_handlers`). 비표준 키 금지는 `tests/api/test_error_contract.py`의 `assert_envelope`가 강제한다.

---

## 에러 코드

| error_code | HTTP | retryable | 발생 위치 | 트리거 |
|---|---|---|---|---|
| `invalid_url` | 400 | false | POST /videos | 지원하지 않는 URL 형식 |
| `invalid_request` | 422 | false | 전 엔드포인트 | 요청 body·쿼리 Pydantic 검증 실패(틀린 필드는 비노출) |
| `video_too_long` | 422 | false | POST /videos | 90분(`duration_sec > 5400`) 초과 |
| `metadata_unavailable` | 422 | false | POST /videos | 라이브·공개예정 등 메타데이터 부재(`duration=None`) |
| `private_video` | 403 | false | POST /videos | 비공개·지역제한 영상 |
| `auth_required` | 401 | false | 전 엔드포인트 | `Authorization` 토큰 없음·미검증 |
| `video_not_found` | 404 | false | GET /videos/{id}, POST /ask | 영상 미존재 또는 미소유(소유권 우선 — 담지 않은 영상은 404) |
| `indexing_incomplete` | 409 | **true** | POST /ask | 영상 인덱싱 미완료(`indexed_at=None`) |
| `job_not_found` | 404 | false | GET /jobs/{id}, GET /jobs/{id}/stream | job_id 미존재 |
| `not_found` / `method_not_allowed` | 404 / 405 | false | 프레임워크 | 알 수 없는 경로·허용되지 않은 메서드(상태에서 코드 도출) |
| `no_grounding` | **200 (SSE)** | true | POST /ask 스트림 | 근거(인용) 0건 — 아래 [SSE error 이벤트](#sse-error-이벤트) 참조 |
| `internal_error` | 500 / 200 (SSE) | true | 전 경로 | 매핑되지 않은 예외(REST)·워커 스레드 예외(SSE) |

`indexing_incomplete`는 유일하게 retryable인 4xx다(영상은 존재하나 인덱싱 진행 중 — 잠시 후 재시도 가능). 나머지 4xx는 모두 재시도 불가.

`forbidden`(403) — 인증(`auth_required`)과 구분되는 인가 거부용으로 예약한 코드. Phase 1 미구현(예정).

---

## SSE error 이벤트

`POST /ask`는 `text/event-stream`으로 응답한다. HTTP 200은 **연결의 구조적 성공**만 의미하며, 응답 상태가 이미 전송된 뒤이므로 에러는 스트림 본문의 `event: error` 프레임으로만 전달한다. 프레임 데이터는 REST와 같은 표준 봉투다.

프레임 형식 (`event:` 줄 + `data:` 줄 + 빈 줄):

```
event: error
data: {"error_code": "no_grounding", "message": "No grounded answer could be produced.", "retryable": true}
```

| 상황 | error_code | retryable | 비고 |
|---|---|---|---|
| 근거 부족(검증 인용 0건 — overview 는 factual 재검색 fallback 1회 후에도 0건, #62) | `no_grounding` | true | 인프라는 성공, 답변 근거만 부재. 거부된 초안은 전송되지 않는다(전면 버퍼링, ADR 0015) |
| 워커 스레드 예외(graph·LLM·retrieve 실패) | `internal_error` | true | 메시지 일반화, 스택은 서버 로그로만 |

같은 스트림의 정상 이벤트는 `event: delta`(`{"text": ...}`)와 `event: done`(`{ask_id, route, citations, latency_ms, reranker_used, original_route, fallback_used}`)다. `delta`는 **인용 검증 통과 후 답변 전체가 1건**으로 온다 — 실시간 토큰 스트리밍이 아니다(전면 버퍼링, ADR 0015). `original_route`·`fallback_used`는 overview→factual fallback(#62) 기록으로, 미발동이면 각각 `null`/`false`(키는 항상 존재). 구현: `apps/api/src/api/routers/ask.py`.

---

## Job 에러

인덱싱은 비동기 Stage 1~7로 실행되므로, Stage 실패는 두 곳에 동일한 봉투로 기록된다.

- `GET /jobs/{job_id}` 응답의 `error` 필드 (`dict | null` — 실패 시 `{error_code, message, retryable}`)
- `GET /jobs/{job_id}/stream`의 SSE `event: error` 프레임

| error_code | retryable | 실패 Stage | 메시지(`message` 필드) |
|---|---|---|---|
| `no_transcript` | false | transcript_fetch | 자막이 없어 인덱싱할 수 없습니다. |
| `private_video` | false | transcript_fetch | 비공개이거나 접근할 수 없는 영상입니다. |
| `chapter_split_failed` | false | chapter_split | 목차를 생성하지 못했습니다. |
| `embedding_failed` | true | embedding | 임베딩 생성에 실패했습니다. 잠시 후 다시 시도해 주세요. |
| `vector_upsert_failed` | true | qdrant_upsert | 검색 색인 적재에 실패했습니다. 잠시 후 다시 시도해 주세요. |
| `indexing_failed` | true | 전 Stage | 인덱싱 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요. |

`indexing_failed`는 위 5종에 잡히지 않은 예외(예: DB 무결성 위반)를 마감하는 최후 방어선이다. 예외를 삼키지 않고 job을 `failed`로 닫은 뒤 재throw해 서버 로그에 스택을 남긴다(사일런트 실패 방지). 구현: `apps/api/src/application/indexing_pipeline.py`.

---

## 설계 근거

| 결정 | 이유 |
|---|---|
| REST·SSE 단일 봉투(`error_body()`) | 프론트엔드가 응답 위치(상태 코드 vs 스트림 프레임)와 무관히 한 형태로 에러를 처리 |
| 전역 예외 핸들러 일원화 | 도메인 예외 → HTTP 매핑을 `errors.py` 한 곳에 모아, 라우터는 도메인 예외 throw만 담당(임시 try-except 분산 방지) |
| SSE 에러는 200 + `event: error` | 200 헤더가 이미 나간 뒤라 상태 코드로 에러를 못 바꾼다 — 스트림 본문 프레임이 유일한 전달 수단 |
| `message` 일반화 | 사용자엔 일반 메시지만, 내부 식별자·스택·토큰·키는 서버 로그로만(민감 정보 비노출) |
| Job 에러 이중 기록(DB + SSE) | 실시간 구독자(SSE)와 사후 조회(`GET /jobs/{id}`) 모두 동일 봉투로 일관 |

---

## 미정 (예정)

- 엔드포인트별 요청·응답 본문 전체 스펙(POST /videos·GET /jobs·POST /ask 등) — 엔드포인트 안정화 후 확장.
- `forbidden`(403) 인가 거부 코드 — 구현 시 위 [에러 코드](#에러-코드) 표로 승격.
