# 평가(Evaluation) — 메트릭·Golden Set 포맷

> 평가 하네스가 무엇을, 어떻게 측정하는지 정의한다. 메트릭이 구현되는 단위마다 이 문서에 한 항목씩
> 채워 나가는 "자라는 문서"다. 현재 채워진 항목: **Routing Eval**.

관련 코드: `apps/api/src/eval/` (`schema.py`·`golden_set.py`·`runner.py`·`routing_eval.py`·`report.py`).
설계 배경: [ADR 0005](./adr/0005-evaluation-baseline-before-multimodal.md), [ROADMAP.md](../ROADMAP.md) Phase 2.

---

## Golden Set 포맷

평가 정답지는 `EvalCase`(코드: `eval/schema.py`) 한 항목들의 배열이며, 시드는
`apps/api/src/eval/golden-set.json`에 둔다. 핵심 필드:

| 필드 | 의미 |
|---|---|
| `case_id` | 케이스 고유 식별자(실행결과와 짝짓는 키) |
| `video_id` | 대상 YouTube 영상 ID |
| `question` | 사용자 질문 |
| `expected_route` | 사람이 라벨한 정답 Route (Routing Eval 채점 대상) |
| `expected_spans` | 정답이 든 영상 시간 구간(`start_sec`·`end_sec`) — 검색·앵커 채점의 1차 진실. 재인덱싱해도 시간겹침으로 정답 판정이 유지된다 |
| `expected_answer` / `expected_anchor_sec`(+`anchor_tolerance_sec`) / `expected_chunk_ids` | 후속 메트릭(생성·앵커·검색)용, 현재 미채점 |

**라벨 규칙**

- `expected_route`는 **답이 어디 있느냐가 아니라 질문의 의도**로 라벨한다. (예: "핵심 메시지가 뭐야?"는
  영상 전체를 종합해야 하므로 답 위치와 무관하게 `overview`.)
- 시드는 **한국어 자막 영상만** 둔다. 영어 자막 영상은 인용(citation) 시 LLM 이 따옴표를 번역해
  근거 매칭이 깨질 위험이 있어, 다국어 지원 여부는 Phase 2 측정 후 결정한다(D-013, ROADMAP Deferred).

---

## Routing Eval

**무엇을 재나** — Router 가 분류한 Route(`predicted_route`)가 사람이 라벨한 정답(`expected_route`)과
얼마나 일치하는지. 라우팅은 Ask 그래프의 첫 단계라 여기서 틀리면 이후 검색·답변이 모두 어긋난다.

**실행(run_eval, 코드: `eval/runner.py`)** — 정답지의 각 케이스를 그래프로 돌려 `EvalRunRecord`를
만든다. 라우팅 정확도만 재므로 **라우터 전용 그래프(`build_routing_graph`)로 라우팅까지만** 실행한다 —
검색·리랭킹·답변은 라우팅과 무관하고, 돌리면 Qdrant·인덱싱·답변 LLM 이 필요해져 실행 준비물만 커진다.
케이스 실행이 외부 의존(LLM 등) 실패로 터지면 그 건만 `predicted_route=None`으로 기록하고 로그를
남긴 뒤 다음 케이스로 진행한다(한 건의 일시 실패가 나머지 측정을 버리지 않게 — 아래 `errors`로 집계).

**입력** — 정답지 `list[EvalCase]` + 실행결과 `list[EvalRunRecord]`. 둘을 `case_id`로 짝짓는다.
짝이 맞지 않으면(레코드 없는 케이스·정답 없는 고아 레코드·중복 case_id·빈 입력) 채점 숫자를 믿을 수
없으므로 `RoutingEvalError`로 명시적으로 throw 한다(사일런트 실패 금지).

**공식**

```
정확도 = (expected_route == predicted_route 인 케이스 수) / 전체 케이스 수
```

- **route별 분해**: 전체 정확도 한 숫자로는 "어느 방향으로 틀리는지"가 안 보인다(알려진 실패 모드:
  "요약" 같은 키워드 오탐으로 factual 질문이 overview 로 새는 쏠림). 그래서 `expected_route` 기준으로
  factual·overview 각각의 정확도를 따로 낸다.
- **errors**: `predicted_route`가 비어 있는(`None`) 케이스 = 라우팅 단계 전에 실행이 크래시난 경우.
  분모(전체 케이스 수)에는 포함해 라우팅 실패로 집계하되, 별도 `errors` 필드로 노출해 "분류를 틀린 것"과
  "실행이 터진 것"을 리포트에서 구분한다.
- **틀린 케이스 목록**: case_id·기대·예측을 담아 디버깅에 쓴다.

채점 결과는 `RoutingEvalResult`(코드: `eval/schema.py`)이고, `format_routing_report`
(코드: `eval/report.py`)가 마크다운 리포트로 포맷한다.

**실행 방법** — `python -m eval`(코드: `eval/cli.py`·`eval/__main__.py`)이 위 흐름을 한 명령으로 묶는다.
정답지 로드 → 라우터 전용 그래프로 실행 → 채점 → 마크다운 리포트를 stdout 에 출력한다.

```
cd apps/api && PYTHONPATH=src uv run python -m eval
```

- 라우터 전용 그래프라 검색·답변을 돌리지 않아 Qdrant·임베딩 인프라가 필요 없다. `OPENAI_API_KEY`만
  있으면 된다(키워드로 안 걸리는 질문이 라우팅 판단에 실제 LLM 을 호출하므로).
- `LANGSMITH_TRACING=true`이면 실행 트레이스가 LangSmith 로 전송된다(run_id 가 `EvalRunRecord`에 잡힘).
- 다른 정답지로 측정하려면 현재는 `golden-set.json`을 교체한다(경로 플래그는 시드 확장 시점에 추가 예정).

---

## 후속 메트릭 (미구현)

다음 단위에서 이 문서에 정의를 채운다. 지표 출처: [CONTEXT.md](../CONTEXT.md) §Evaluation.

- **Retrieval Eval** — retriever·reranker 품질. Recall@K / MRR / nDCG, `expected_chunk_ids` 매칭.
- **Generation Eval** — 답변 품질. Faithfulness / Answer Relevance / Context Precision.
- **Anchor Eval** — 답변 Anchor 정확도. `expected_anchor_sec` 허용 오차 내 hit rate.
