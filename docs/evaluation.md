# 평가(Evaluation) — 메트릭·Golden Set 포맷

> 평가 하네스가 무엇을, 어떻게 측정하는지 정의한다. 메트릭이 구현되는 단위마다 이 문서에 한 항목씩
> 채워 나가는 "자라는 문서"다. 현재 채워진 항목: **Routing·Retrieval·Anchor·Expectation Eval**.

관련 코드: `apps/api/src/eval/` (`schema.py`·`golden_set.py`·`runner.py`·`routing_eval.py`·
`retrieval_eval.py`·`anchor_eval.py`·`expectation_eval.py`·`report.py`).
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
| `expectation` | 거부 타입: `grounded` / `refuse-expected` / `ambiguous` / `correction-expected`. 기본값 `grounded`. refuse-expected·ambiguous면 `expected_spans`·`expected_anchor_sec`는 비운다(아래 [거부 타입](#거부-타입-expectation)) |
| `expected_spans` | 정답이 든 영상 시간 구간(`start_sec`·`end_sec`) — 검색·앵커 채점의 1차 진실. 재인덱싱해도 시간겹침으로 정답 판정이 유지된다 |
| `expected_answer` / `expected_anchor_sec`(+`anchor_tolerance_sec`) / `expected_chunk_ids` | 후속 메트릭(생성·앵커·검색)용, 현재 미채점 |

**라벨 규칙**

- `expected_route`는 **답이 어디 있느냐가 아니라 질문의 의도**로 라벨한다. (예: "핵심 메시지가 뭐야?"는
  영상 전체를 종합해야 하므로 답 위치와 무관하게 `overview`.)
- 시드는 **한국어 자막 영상만** 둔다. 영어 자막 영상은 인용(citation) 시 LLM 이 따옴표를 번역해
  근거 매칭이 깨질 위험이 있어, 다국어 지원 여부는 Phase 2 측정 후 결정한다(D-013, ROADMAP Deferred).

### 거부 타입 (expectation)

질문은 정답의 성격에 따라 네 가지로 라벨한다:

- **`grounded`** — 영상에 답이 있는 정상 질문. `factual`이면 `expected_spans`(정답이 든 초~초, 경계 포함)
  와 `expected_anchor_sec`(인용할 Segment 의 `start_sec`)까지 채운다. `overview`는 route 만 채우고
  필요 시 거친 chapter 구간을 `expected_spans`에 선택적으로 둔다.
- **`refuse-expected`** — 영상에 답이 없어 **거부가 정답**인 질문(환각 저항 검증). 질문 의도는 여전히
  명확하므로 `expected_route`는 의도대로 라벨하고 라우팅 채점에 포함된다. `expected_spans`·
  `expected_anchor_sec`는 비우며, `notes`에 "왜 거부가 정답인지" 적는다.
- **`ambiguous`** — 질문 자체가 모호해 의도가 불분명한 경우. `expected_route`는 가장 가까운 쪽으로
  best-effort 라벨하되, **라우팅 채점에서는 제외**되고 건수만 따로 노출된다(`excluded_ambiguous`).
  `expected_spans`·`expected_anchor_sec`는 비운다.
- **`correction-expected`** — 질문의 전제(수치·개수·인물의 입장 등)가 틀렸고, 자막에 그 전제를
  바로잡을 **인접 사실이 존재**해 **정정 답변+인용이 정답**인 질문(#66, 거짓 전제 날조 방어).
  거짓 전제를 직접 반박하는 근거(예: "3.0까지만 다룸")를 인용해 바로잡는 형태와, 답 자체는 없지만
  경계를 알리는 인접 사실(예: "설명란에 남기겠다")을 인용해 안내하는 **경계 안내형**을 포함한다.
  분류 기준은 "자막에 정정 근거가 되는 인접 사실이 있는가" 하나이며, 인접 사실이 전제를 직접
  반박하지 않는 교란 정보뿐이면(애매하면) 보수적으로 refuse-expected 를 유지한다. `expected_route`는
  의도대로 라벨하고 라우팅 채점에 포함된다. 정정 근거 구간을 `expected_spans`에 채울 수 있다.
  `notes`에 "무엇이 거짓 전제이고 무엇으로 정정하는지" 적는다.

**무결성 규칙** — refuse-expected·ambiguous 케이스에 `expected_spans`나 `expected_anchor_sec`가
채워져 있으면 `load_golden_set`이 로드 시점에 거부한다(검색·앵커 채점 오염 차단, 사일런트 실패 금지).
correction-expected 는 정정 근거 구간이 존재할 수 있어 허용한다. `expectation` 필드 자체의 채점
(거부·정정 준수 등)은 후속 평가 단위가 소비하며, 여기선 라벨만 싣는다.

### 영상 선정 기준

확장 목표는 **영상 5 × 30 케이스 = 150건**이다. 영상은 다음을 만족하게 고른다:

- 한국어 자막(D-013) · 길이 ≤ 90분.
- **가급적 한국어 발화 영상**(번역 자막이 아닌 한국어 음성). Phase 6 STT 폴백이 도입되면 영상은 *말하는 언어*로
  전사되므로, 한국어 발화 영상은 STT 텍스트가 한국어 자막과 같은 언어라 같은 골든셋을 자막·STT 파이프라인에
  재사용할 수 있다(영어 발화+한국어 자막 영상은 STT 시 영어로 전사돼 재라벨이 필요).
- 난이도·길이·자막 품질에 **편차**를 두어(짧고 또렷한 영상부터 길고 자막이 거친 영상까지) 검색·앵커가
  쉬운 조건과 어려운 조건을 모두 측정하게 한다.
- 영상당 거부 타입을 섞는다(예: grounded ~22 · refuse-expected/correction-expected 합쳐 ~5 ·
  ambiguous ~3 — 파일럿에서 조정).

### 작성 절차

`expected_spans`·`expected_anchor_sec`는 **자막 타임라인의 실제 Segment 시각에서만** 따온다(추측 금지).
작성은 Claude 초안 → 사용자 검토 협업으로 진행한다. `case_id`는 고유·영문(`<video>-<route>-<desc>`).

**span·anchor 라벨 규칙**

- `expected_spans`는 **정답이 퍼진 전체 구간**을 덮는다 — 헤드라인 한 토막이 아니라 풀이·영어 원문·예시까지.
  넓을수록 검색 coverage 판정이 정직하다(좁게 잡으면 정답을 찾고도 누락 처리됨).
- `expected_anchor_sec`는 **정답 구간의 첫 토막 시작 시각**으로 둔다(집중형·분산형 동일 규칙). 정답이 여러
  토막에 퍼져도 단일 앵커를 쓰며, 분산형을 위한 특별취급(앵커 비우기·케이스별 허용오차)은 하지 않는다 —
  뒷부분 인용으로 miss가 나면 그게 곧 측정하려는 신호다. 폴백 허용오차는 5초([Anchor Eval](#anchor-eval)).

**완벽한 라벨 ≠ 쉬운 케이스 (하드 케이스 유지 기준)**

깨진 자막(고유명사 흘림 등)·동일 문장 디스트랙터처럼 *어려운* 케이스라도, **정답을 올바르게 적을 수 있고
실패가 진짜 시스템 결함이면 유지한다**(낮은 점수가 곧 개선 신호다 — 점수를 부풀리려 라벨을 느슨하게 고치지
말 것). 질문/영상을 교체·제외하는 건 ① 정답을 올바르게 적을 수 없거나 ② 실패가 측정 아티팩트일 때뿐이다
(예: 영어 자막을 LLM이 번역해 verbatim 매칭이 깨지는 *가짜* no_grounding → D-013). route를 답이 있는
위치로 바꿔 통과시키는 것도 금지(질문 의도로만 라벨 — 위 **라벨 규칙**).

---

## Routing Eval

**무엇을 재나** — Router 가 분류한 Route(`predicted_route`)가 사람이 라벨한 정답(`expected_route`)과
얼마나 일치하는지. 라우팅은 Ask 그래프의 첫 단계라 여기서 틀리면 이후 검색·답변이 모두 어긋난다.

**실행(run_eval, 코드: `eval/runner.py`)** — 정답지의 각 케이스를 그래프로 돌려 `EvalRunRecord`를
만든다. `run_eval`은 그래프를 불투명 경계로만 쓰므로(invoke 후 state 를 읽음) 어떤 그래프든 받는다 —
라우팅 정확도만 독립으로 재려면 라우터 전용 그래프(`build_routing_graph`)로 충분하고(`evaluate_routing`이
프로그램적으로 이 경로를 쓴다), `python -m eval` CLI 는 full ask 그래프로 돌려 같은 실행에서 route 를
함께 읽는다(아래 [실행 방법](#실행-방법-python--m-eval)). 케이스 실행이 외부 의존(LLM 등) 실패로 터지면
그 건만 `predicted_route=None`으로 기록하고 로그를 남긴 뒤 다음 케이스로 진행한다(한 건의 일시 실패가
나머지 측정을 버리지 않게 — 아래 `errors`로 집계).

**입력** — 정답지 `list[EvalCase]` + 실행결과 `list[EvalRunRecord]`. 둘을 `case_id`로 짝짓는다.
짝이 맞지 않으면(레코드 없는 케이스·정답 없는 고아 레코드·중복 case_id·빈 입력) 채점 숫자를 믿을 수
없으므로 `RoutingEvalError`로 명시적으로 throw 한다(사일런트 실패 금지).

**공식**

```
정확도 = (expected_route == predicted_route 인 케이스 수) / 전체 케이스 수
```

- **ambiguous 제외**: `expectation=="ambiguous"` 케이스는 정답 route 를 정할 수 없어 분모(전체 케이스
  수)에서 빼고 `excluded_ambiguous`로 건수만 노출한다. `refuse-expected`는 의도가 명확하므로 포함한다.
- **route별 분해**: 전체 정확도 한 숫자로는 "어느 방향으로 틀리는지"가 안 보인다(알려진 실패 모드:
  "요약" 같은 키워드 오탐으로 factual 질문이 overview 로 새는 쏠림 — #54 에서 키워드 계층 제거로
  해소). 그래서 `expected_route` 기준으로 factual·overview 각각의 정확도를 따로 낸다.
- **fallback 시 원 분류로 채점 (#62, ADR 0015)**: overview 검증 인용 0건 → factual 재검색 fallback 이
  발동하면 최종 state 의 `route`는 교정된 factual 이다. 채점용 `predicted_route`는 라우터 원 분류
  (`original_route`)를 우선한다 — fallback 이 라우터 실수를 덮어준 것을 라우터 성적으로 치지 않기
  위해서다. 실제 답을 만든 경로는 `EvalRunRecord.answer_route`, 발동 여부는 `fallback_used`로 함께
  기록한다(채점에는 쓰지 않는 진단용 필드).
- **errors**: `predicted_route`가 비어 있는(`None`) 케이스 = 라우팅 단계 전에 실행이 크래시난 경우.
  분모(전체 케이스 수)에는 포함해 라우팅 실패로 집계하되, 별도 `errors` 필드로 노출해 "분류를 틀린 것"과
  "실행이 터진 것"을 리포트에서 구분한다.
- **틀린 케이스 목록**: case_id·기대·예측을 담아 디버깅에 쓴다.

채점 결과는 `RoutingEvalResult`(코드: `eval/schema.py`)이고, `format_routing_report`
(코드: `eval/report.py`)가 마크다운 리포트로 포맷한다.

---

## Retrieval Eval

**무엇을 재나** — 검색이 정답 시간 구간(`expected_spans`)을 덮는 청크를 상위에 올렸는지. 정답을
chunk_id 가 아닌 **시간 구간**으로 두는 게 핵심이다 — 청크 크기 Ablation 으로 재인덱싱하면 chunk_id 는
바뀌지만 시간겹침 매칭은 살아남아 같은 정답지로 설정 간 비교가 가능하다.

**입력·짝짓기** — `list[EvalCase]` + `list[EvalRunRecord]`를 `case_id`로 짝짓는다(짝 불일치는
`RetrievalEvalError` throw). 검색 순위 리스트는 `retrieved_spans`(검색 직후) 또는 `reranked_spans`
(리랭킹 후)를 `use`로 고른다. 리포트 헤드라인은 **retrieved 뷰**만 쓴다 — overview Route 는 리랭킹을
우회해 reranked 뷰로 전체를 채점하면 평균이 왜곡되기 때문(`use="reranked"` 능력은 코드에 남겨 둠).

**공식·분해** — 매칭은 닫힌 구간 시간겹침(`_overlaps`, 경계 포함). 지표마다 채점 가능한 케이스가
다르므로(어떤 케이스는 `expected_spans`, 어떤 케이스는 `expected_chunk_ids`만 라벨됨) 분모(`scored_cases`)를
지표별로 따로 들고, 0건이면 평균을 `None`으로 둬 가짜 0.0 을 피한다.

- **coverage Recall@K**(헤드라인) — 상위 K 청크가 덮은 `expected_spans` 비율. 설정 불변.
- **exact_recall@K**(보조) — `expected_chunk_ids` 정확일치 Recall. baseline 보조라 재인덱싱 후 0 으로
  떨어지는 게 정상.
- **MRR** — 첫 관련 청크(시간겹침 또는 chunk_id 일치)의 역순위 평균.
- **nDCG@K** — span-coverage 버전. 한 순위가 여러 span 을 덮어도 순위 단위로 한 번만 가산(dedupe)해
  nDCG > 1 을 막는다.

케이스별·**video별** 분해를 함께 낸다(영상당 질문이 여럿일 때 영상 단위로 묶어 보기 위함). 결과는
`RetrievalEvalResult`, `format_retrieval_report`가 마크다운으로 낸다.

---

## Anchor Eval

**무엇을 재나** — 답변이 가리킨 Anchor 시각(`predicted_anchor_secs`, citation 에서 도출)이 정답
시각(`expected_anchor_sec`) 허용 오차 안에 드는지. factual 은 매칭 Segment 의 `start_sec`(정밀),
overview 는 Chapter 의 `start_sec`(뭉툭)이라 Anchor 는 주로 factual 에서 의미 있어 **route별로 분리**해
본다.

**판정** — 라벨된(`expected_anchor_sec` 있는) 케이스를 4분류한다:

- **hit** — 예측 중 하나라도 `expected_anchor_sec ± tolerance`(경계 포함) 안.
- **miss** — 라벨됐지만 어느 예측도 들어맞지 않음.
- **error** — 답변은 났는데 Anchor 도출이 0건(도출 실패). hit_rate 분모에 포함해 정직하게 집계.
- **skipped** — 미라벨(`expected_anchor_sec is None`). 분모에서 제외.

허용 오차는 케이스별 `anchor_tolerance_sec`가 있으면 그것을, 없으면 `DEFAULT_ANCHOR_TOLERANCE_SEC`
(현재 placeholder=5초, 라벨링 단위에서 확정)을 쓴다. `hit_rate = hits / labeled`이고 labeled==0 이면
`None`(0 나누기 회피). 결과는 `AnchorEvalResult`, `format_anchor_report`가 route별·video별·케이스별
분해와 함께 마크다운으로 낸다.

---

## Expectation Eval

**무엇을 재나** — 케이스의 거부 타입 라벨([거부 타입](#거부-타입-expectation))이 기대하는 행동
(답변/거부)을 시스템이 실제로 따랐는지. 날조 방어 작업(#66)에서 "거부해야 할 질문에 답했나(과잉
응답)", "답해야 할 질문을 거부했나(과잉 거부)"를 자동 감시하기 위해 도입했다.

**판정** — 시스템 행동은 실행 레코드에서 판독한다: `predicted_anchor_secs` 비어 있지 않음 =
**answered**(검증 통과 인용 존재), 빈 리스트 = **refused**(no_grounding), `predicted_route is None` =
**crashed**(실행 실패). 라벨별 기대 행동:

| expectation | 기대 행동 | 위반 |
|---|---|---|
| `grounded` | answered | refused 면 과잉 거부 신호 |
| `correction-expected` | answered (정정 답변 + 인용) | refused 면 정정 근거 인용 실패 |
| `refuse-expected` | refused | answered 면 과잉 응답(환각 신호) |
| `ambiguous` | 채점 제외 (건수만 노출) | — |

crashed 는 집계에서 제외하고 건수를 별도 노출한다(크래시를 거부로 위장하지 않기 위해).

위반의 해석 예 — `grounded` 문항이 refused 로 나오면 "답이 자막에 있는데 시스템이 거부했다"는
신호다. 단 원인이 과잉 거부(답변 자체를 거부)인지 인용 매칭 실패(답변은 맞는데 인용 문자열 대조
탈락)인지는 이 채점만으로 구분되지 않으므로, 위반 case_id 의 답변 원문을 확인해 귀인한다.

**한계 — answered ≠ 올바른 답변.** 이 채점은 검증 통과 인용의 **유무**만 본다. correction-expected
케이스가 answered 라도 본문이 실제 정정인지 날조인지는 판정하지 못한다(인용 검증은 인용의 실재만
보증하므로 — ADR 0016 한계 절). 내용 판정은 답변 원문 수동 검토 또는 후속 Generation Eval
(LLM-as-Judge, #51) 소관이다. 결과는 `ExpectationEvalResult`(위반 case_id 목록 포함),
`format_expectation_report`가 라벨별 준수율·위반 표와 함께 마크다운으로 낸다.

---

## 실행 방법 (`python -m eval`)

`python -m eval`(코드: `eval/cli.py`·`eval/__main__.py`)이 흐름을 한 명령으로 묶는다. 정답지 로드 →
**full ask 그래프**(Router→Retrieve→Rerank?→Answer)로 실행 → routing·retrieval·anchor·expectation
채점 → 마크다운 리포트 4종을 stdout 에 출력한다.

```
cd apps/api && PYTHONPATH=src uv run python -m eval
```

`--expectation` 플래그(쉼표 구분 라벨 목록)로 골든셋을 라벨 부분집합으로 좁혀 돌릴 수 있다 —
표적 반복 실험용(예: 거짓 전제·거부 케이스만 반복 측정).

```
python -m eval --expectation refuse-expected,correction-expected
```

- **전제조건**: full 그래프가 검색·답변을 돌리므로 Qdrant·임베더·리랭커·`OPENAI_API_KEY`가 필요하고,
  **시드 영상이 Qdrant 에 인덱싱돼 있어야** 검색이 청크를 돌려준다(미인덱싱이면 검색 0건). 라우팅만
  독립으로 보려면 `evaluate_routing`(프로그램적, 라우터 전용 그래프)을 쓰면 인프라 없이 측정된다.
- **검색·앵커 점수는 골든셋에 `expected_spans`·`expected_anchor_sec` 라벨이 채워진 케이스만 실채점**되고,
  미라벨 케이스는 `skipped`로 렌더된다(라우팅은 `expected_route`가 있어 항상 실채점). 라벨은 위
  [거부 타입](#거부-타입-expectation)·[작성 절차](#작성-절차)에 따라 grounded-factual 케이스에 채운다.
- `LANGSMITH_TRACING=true`이면 실행 트레이스가 LangSmith 로 전송된다(run_id 가 `EvalRunRecord`에 잡힘).
- 다른 정답지로 측정하려면 현재는 `golden-set.json`을 교체한다(경로 플래그는 시드 확장 시점에 추가 예정).

---

## 후속 메트릭 (미구현)

다음 단위에서 이 문서에 정의를 채운다. 지표 출처: [CONTEXT.md](../CONTEXT.md) §Evaluation.

- **Generation Eval** — 답변 품질. Faithfulness / Answer Relevance / Context Precision.
