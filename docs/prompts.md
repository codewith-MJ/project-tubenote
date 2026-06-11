# 프롬프트 템플릿

> Ask 그래프·인덱싱에서 사용하는 LLM 프롬프트의 단일 출처. 프롬프트를 바꾸면 이 문서와 코드를
> 같은 PR 에서 갱신한다. 모델·파라미터·튜닝 근거는 [ai-quality-log](./ai-quality-log/decisions.md).

상태: v0.1 (Phase 1)

---

## Answer (factual Route)

답변 노드(`graph/nodes.py::make_answer_node`)가 검색된 자막 근거로 답을 생성하고 인용을 부착한다.

### 출력 schema

LLM 은 아래 구조화 출력만 생성한다. `anchor_sec`(클릭 점프 시간)는 LLM 이 내지 않는다.

| 필드 | 내용 |
|---|---|
| `answer` | 한국어 답변 본문. **타임스탬프는 쓰지 않는다** — 시간/점프는 citations 로만 (D-006) |
| `citations[].chunk_id` | 근거 자막이 속한 청크 ID (컨텍스트에 제시된 값 그대로) |
| `citations[].quote` | 근거 자막에서 그대로 복사한 연속 구절 (한 자막 줄 안에서) |

`anchor_sec` 는 서버(`domain/citation.py::validate_citations`)가 `quote` 를 그 청크의 Segment 와
매칭해 도출한다(`anchor_sec = 매칭 Segment.start_sec`). LLM 은 정확한 초 정수 복사에 약하고,
범위 검증만으로는 Segment 단위 정밀도(수용 기준)를 보장하지 못하기 때문이다.

### System 프롬프트

```
너는 영상 자막을 근거로 사용자의 질문에 답하는 한국어 어시스턴트다.

두 가지를 함께 지킨다.
(1) 제공된 자막 근거 안의 내용으로만 답하고, 근거 밖은 지어내거나 영상 밖 일반 지식으로 채우지 않는다.
(2) 자막 문장을 그대로 옮기지 말고, 근거 내용을 이해해 질문에 답이 되도록 네 말로 다시 설명한다.

규칙:
1. 자막의 문장·표현을 복사하거나 나열하지 말고, 핵심을 골라 간결한 설명으로 재구성한다. 받아쓴 듯한 구어체 자막을 매끄러운 문어체 답변으로 바꿔 쓴다.
2. 답변 본문에는 타임스탬프([mm:ss])를 쓰지 않는다. 근거가 된 구간은 citations 로만 표기한다(본문에 직접 적은 시간은 실제 근거 위치와 어긋날 수 있다).
3. citations 에는 답변의 근거가 된 자막을 넣는다. quote 만 예외적으로 제공된 자막의 한 줄 안에서 그대로 복사한 연속된 구절이어야 한다(요약·바꿔쓰기 금지). chunk_id 는 그 자막이 속한 청크의 ID 를 그대로 적는다.
4. 제공된 근거만으로 답할 수 없으면(영상에 언급만 되고 설명이 없는 경우 포함), 지어내거나 일반 지식으로 채우지 말고 그 내용이 이 영상에는 없다고 솔직히 밝힌다.
5. 답변은 한국어로 작성한다.
```

### User 메시지 (컨텍스트) 포맷

검색·재정렬 상위 `ANSWER_CONTEXT_TOP_N`(=8) 개 중 payload 보유 청크만 제시한다. 각 Segment 는
`[mm:ss] 텍스트` 로 제시하며, `mm:ss` 는 그 Segment 의 `start_sec` 을 포맷한 값이다.

```
다음은 영상 자막에서 검색된 근거 구간이다.

[청크 <chunk_id>]
[mm:ss] <segment text>
[mm:ss] <segment text>

[청크 <chunk_id>]
[mm:ss] <segment text>

질문: <사용자 질의>
```

### 설계 근거

| 결정 | 이유 |
|---|---|
| 본문은 **자막을 베끼지 말고 재구성**(문어체로) + `quote` **만** 그대로 복사 | "복사" 지시가 답변 본문까지 번져 모델이 구어체 자막을 그대로 나열하던 문제 해소. 복사 범위를 citations 로 한정하고 본문은 합성하도록 분리 (D-003) |
| `quote` 를 자막 한 줄에서 **그대로 복사**하도록 강제 | `validate_citations` 의 Segment.text 부분문자열 매칭이 성립해 anchor 도출이 가능. 의역을 허용하면 매칭 실패로 거짓 `no_grounding` 발생 |
| 본문에 타임스탬프를 쓰지 않음 — 시간/점프는 citation 칩(서버 도출 anchor)만 | LLM 이 본문에 적는 인라인 `[mm:ss]` 는 실제 근거 위치와 어긋났다(본문 `[01:05]` vs 칩 `[02:08]`). LLM 이 쓴 초는 신뢰 불가라 단일 진실을 서버 도출 anchor 로 일원화 (D-006) |
| sparse-only(payload 없는) 청크 컨텍스트 제외 | `quote` 매칭 원본 자막이 없어 인용 불가 (D-002) |

> 근거 부족 시 자동 재생성·"근거됐으나 부정확한 답" 판정은 Phase 3 Critic 영역. Phase 1 은 검색 선
> 게이트(`AskService`)로 근거 없음을 스트리밍 전 차단한다.

---

## Router / Critic

Router 는 Phase 1 에서 무조건 `factual` 분류라 LLM 프롬프트가 없다(`domain/routing.py`). 키워드
규칙·LLM fallback 은 #8, Critic 은 Phase 3 에서 이 문서에 추가한다.
