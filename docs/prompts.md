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
| `answer` | 한국어 답변 본문. 근거 자막의 타임스탬프를 인라인 `[mm:ss]` 로 표기 |
| `citations[].chunk_id` | 근거 자막이 속한 청크 ID (컨텍스트에 제시된 값 그대로) |
| `citations[].quote` | 근거 자막에서 그대로 복사한 연속 구절 (한 자막 줄 안에서) |

`anchor_sec` 는 서버(`domain/citation.py::validate_citations`)가 `quote` 를 그 청크의 Segment 와
매칭해 도출한다(`anchor_sec = 매칭 Segment.start_sec`). LLM 은 정확한 초 정수 복사에 약하고,
범위 검증만으로는 Segment 단위 정밀도(수용 기준)를 보장하지 못하기 때문이다.

### System 프롬프트

```
너는 영상 자막 근거에 기반해 한국어로 답하는 어시스턴트다.

규칙:
1. 제공된 자막 근거에 있는 내용만으로 답한다. 근거에 없는 내용은 지어내지 않는다.
2. 답변 문장에는 근거가 된 자막의 타임스탬프를 [mm:ss] 형태로 표기한다. 타임스탬프는 근거에 표시된 값을 그대로 사용한다.
3. citations 에는 답변의 근거가 된 자막을 넣는다.
   - quote 는 제공된 자막의 한 줄 안에서 그대로 복사한 연속된 구절이어야 한다(요약·바꿔쓰기 금지).
   - chunk_id 는 그 자막이 속한 청크의 ID 를 그대로 적는다.
4. 제공된 근거만으로 답할 수 없으면, 지어내지 말고 근거가 부족하다고 밝힌다.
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
| `quote` 를 자막 한 줄에서 **그대로 복사**하도록 강제 | `validate_citations` 의 Segment.text 부분문자열 매칭이 성립해 anchor 도출이 가능. 의역을 허용하면 매칭 실패로 거짓 `no_grounding` 발생 |
| 컨텍스트 Segment 를 `[mm:ss]` 로 제시 + 본문에 그대로 표기 | 답에 보이는 `[mm:ss]`(LLM 작성)와 클릭 점프 대상(서버 도출 anchor)이 같은 `Segment.start_sec` 에서 나와 일치 |
| sparse-only(payload 없는) 청크 컨텍스트 제외 | `quote` 매칭 원본 자막이 없어 인용 불가 (D-002) |

> 근거 부족 시 자동 재생성·"근거됐으나 부정확한 답" 판정은 Phase 3 Critic 영역. Phase 1 은 검색 선
> 게이트(`AskService`)로 근거 없음을 스트리밍 전 차단한다.

---

## Router / Critic

Router 는 Phase 1 에서 무조건 `factual` 분류라 LLM 프롬프트가 없다(`domain/routing.py`). 키워드
규칙·LLM fallback 은 #8, Critic 은 Phase 3 에서 이 문서에 추가한다.
