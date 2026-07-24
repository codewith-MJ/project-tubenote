# 프롬프트 템플릿

> Ask 그래프·인덱싱에서 사용하는 LLM 프롬프트의 단일 출처. 프롬프트를 바꾸면 이 문서와 코드를
> 같은 PR 에서 갱신한다. 모델·파라미터·튜닝 근거는 [ai-quality-log](./ai-quality-log/decisions.md).

상태: v0.4 (Phase 1 — 인덱싱 chapter_split·chapter_summarize + Ask Router(LLM 단독)·Answer factual/overview·factual 전제 검증)

---

## chapter_split (인덱싱 Stage 2)

자막을 의미 단위 Chapter 로 나눠 노트·목차의 뼈대를 만든다(`application/chapter_split_service.py::split_chapters`). native 목차·시간 윈도우 fallback 없이 LLM 분할로 일관된 굵기를 확보한다.

### 출력 schema

| 필드 | 내용 |
|---|---|
| `chapters[].title` | 구간을 대표하는 구체적 한국어 제목 |
| `chapters[].start_sec` | 구간 시작 시각(초 정수). 첫 Chapter 는 0초 |

`index`·`end_sec` 부여와 검증은 도메인(`chapters_from_boundaries`)이 맡는다. 빈 결과는 `NoChaptersError`(fallback 없음).

### System 프롬프트

```
당신은 영상 자막을 보고, 시청자가 내용을 정리할 노트의 뼈대(목차)가 될 Chapter 로 나누는 도우미입니다. 목차의 목적은 영상의 핵심 흐름을 한눈에 보여주고, 각 부분의 노트가 걸릴 자리를 잡아 주는 것입니다.
다음을 따르세요.
- 나중에 노트의 한 절(section)이 될 만한 의미 있는 주제 단위로 묶으세요. 개별 사례·예시·나열 항목 하나하나를 별도 Chapter 로 쪼개지 말고, 같은 주제를 이루면 하나로 묶으세요.
- Chapter 개수를 미리 정하지 마세요. 영상 길이와 내용 전개에 따라 자연스럽게 정하되, 짧은 영상은 적게, 길고 내용이 풍부한 영상은 더 많이 두세요.
- 한 Chapter 가 서로 다른 독립 주제를 여럿 담을 만큼 길어지면 나누세요.
- 각 Chapter 에는 그 구간을 대표하는 구체적인 한국어 제목을 붙이세요.
첫 Chapter 는 0초에서 시작하며, 각 시작 시각(start_sec)은 초 단위 정수입니다.
```

### User 메시지 포맷

```
영상 길이: <duration_sec>초

자막:
[<start_sec>] <segment text>
...
```

> 굵기·개수 정책(개수 고정 대신 관점 제시)의 상세 근거는 ai-quality-log D-001.

---

## chapter_summarize (인덱싱 Stage 4)

Chapter 별 자막을 요약해 `source="summary"` 청크로 적재한다(`application/chapter_summarize_service.py::summarize_chapters`). 이 요약은 **retrieval 전용** — overview Route 가 종합 질문에 답하려고 검색하는 재료다(영상 없이 읽는 서술형 노트는 Phase 5 note_init 가 별도 담당). Chapter 1개 = LLM 1회 호출.

### 출력 schema

| 필드 | 내용 |
|---|---|
| `summary` | 해당 Chapter 구간의 핵심 요약(자막과 같은 언어) |

SummaryChunk 의 `start_sec/end_sec` 은 Chapter 경계를 그대로 써 overview anchor 정렬에 쓴다.

### System 프롬프트

```
당신은 영상 한 구간(Chapter)의 자막을 읽고, 그 구간의 핵심을 요약하는 도우미입니다.
이 요약은 "이 영상 핵심 정리", "전체 요약" 같은 종합 질문에 답하기 위해 검색됩니다.
다음을 따르세요.
- 이 구간이 다룬 핵심 주장·개념·결론을 빠짐없이 담되, 군더더기 없이 간결하게 쓰세요.
- 검색에 걸리도록 핵심 키워드(용어·고유명사·수치)를 요약 안에 자연스럽게 포함하세요.
- 자막에 없는 내용을 지어내지 마세요. 본문에 등장한 내용만 요약하세요.
- 인사말·구독 요청 같은 비핵심 잡담은 제외하세요.
- 요약은 자막과 같은 언어로 쓰세요. 번역하지 마세요.
```

### User 메시지 포맷

```
Chapter 제목: <title>
구간: <start_sec>~<end_sec>초

자막:
<segment text>
...
```

### 설계 근거

| 결정 | 이유 |
|---|---|
| 요약을 **검색 키워드 풍부·간결**하게 쓰도록 유도 | overview 종합 질문에 dense 검색으로 걸리려면 용어·고유명사·수치가 요약에 남아야 한다 |
| **자막과 같은 언어로 요약**(번역 금지) | 원문=진실 전략 — 한국어 생성·표시는 Answer 시점에서만 |
| 자막에 없는 내용 생성 금지 | 요약 단계 hallucination 이 overview 답변 근거를 오염시키지 않도록 |

> 모델은 chapter_split 과 동일 `OPENAI_CHAT_MODEL` 재사용. 결정·트레이드오프는 ai-quality-log D-007.

---

## Router (Route 분류)

질의를 Route(`factual`/`overview`)로 분류한다. `application/routing_service.py::classify_route` 가 모든 질의를 **LLM few-shot 단독(temperature=0)** 으로 분류한다. 빈 질의만 LLM 호출 없이 factual.

#### 출력 schema

| 필드 | 내용 |
|---|---|
| `route` | `factual` 또는 `overview` (스키마가 유효값을 강제) |

#### System 프롬프트

```
당신은 영상 Q&A 시스템의 라우터입니다. 사용자 질의를 정확히 두 갈래 중 하나로 분류하세요.

- factual: 영상 속 특정 대상(용어·인물·사실·특정 개념·세부 내용)을 묻는 질문.
- overview: 영상 전체를 아우르는 종합을 원하는 질문. 전체 흐름이나 핵심을 한꺼번에 원함.

핵심 판단: 질문이 가리키는 '대상의 범위'로 가르세요. 특정 대상 하나에 한정되면 factual, 영상 전체를 아우르면 overview.
'핵심', '정리', '중요', '요약' 같은 단어의 유무는 판단 기준이 아닙니다 — 이 단어들은 factual·overview 양쪽 질문에 모두 나타납니다. 대상이 특정되면(예: "핵심 개념 A", "X를 요약") factual, 영상 전체를 가리키면 overview입니다.
판단이 애매하면 factual로 분류하세요(특정 검색이 더 안전합니다).

예시:
- "이 영상에서 추천한 책 제목이 뭐야?" → factual
- "핵심 개념 A가 뭐야?" → factual
- "X 개념 정리해줘" → factual
- "X 개념을 요약해줘" → factual
- "X가 말한 세 가지 원칙을 요약해줘" → factual
- "정리해고가 뭐야?" → factual
- "이 영상 핵심 3가지 알려줘" → overview
- "이 영상 요약해줘" → overview
- "결론이 뭐야?" → overview
- "이 사람이 결국 하고 싶은 말이 뭐야?" → overview
- "what's the key concept of X?" → factual
- "what are the main points?" → overview
```

User 메시지는 사용자 질의 원문 그대로.

### 설계 근거

| 결정 | 이유 |
|---|---|
| LLM 단독 (키워드 규칙 없음) | 표면어 부분문자열 규칙은 문장의 목적어를 보지 못해 `X 개념을 요약해줘`(factual)를 overview 로 오분류하는 구조적 결함 — 골든셋 189건 측정에서 라우팅 오답 전부가 이 유형(키워드 경로 57.7% vs LLM 경로 100%) (D-017) |
| temperature=0 | 라우팅 100%가 LLM 경로이므로 같은 질의 → 같은 Route 를 보장하는 결정성 스위치 |
| 판단 기준 = '대상의 범위' | `요약`·`정리` 같은 표면어는 factual·overview 양쪽에 다 나타난다 — 단어가 아니라 질문이 가리키는 범위(특정 대상 vs 영상 전체)로 가르도록 프롬프트에 명시 (R-012) |
| 판단 애매 시 factual | 특정 검색이 종합 검색보다 안전(빗나가도 관련 구간은 잡힌다) |
| few-shot 을 경계쌍에 집중 | 같은 표면어가 양쪽으로 갈리는 최소쌍(`X 개념을 요약해줘` ↔ `이 영상 요약해줘`)이 표면 패턴 과적합 없이 경계를 가르친다 (R-012, B3) |

> 프롬프트 문구는 골든셋 189건 98.9% 를 측정한 B3 확정본 — 변경 시 재측정 필요 (R-012 연결).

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
2. 답변 본문에는 타임스탬프([mm:ss])를 쓰지 않는다. 근거가 된 구간은 citations 로만 표기한다 (본문에 직접 적은 시간은 실제 근거 위치와 어긋날 수 있다).
3. citations 에는 본문이 실제로 진술한 사실의 근거가 된 자막만 넣고, 본문과 무관한 구절은 인용하지 않는다. quote 만 예외적으로 제공된 자막의 한 줄 안에서 그대로 복사한 연속된 구절이어야 한다(요약·바꿔쓰기 금지). chunk_id 는 그 자막이 속한 청크의 ID 를 그대로 적는다.
4. 답하기 전에 질문이 전제하는 사실(수치·개수·인물의 입장 등)이 근거와 맞는지 대조한다. 근거와 다르면 전제에 동조해 지어내지 말고, 근거의 실제 내용으로 바로잡아 답하며 그 근거를 citations 에 넣는다.
5. 제공된 근거만으로 답할 수 없으면(영상에 언급만 되고 설명이 없는 경우 포함), 지어내거나 일반 지식으로 채우지 않는다. 질문 내용이 영상에 없음을 보여 주는 근거(예: 다루는 범위를 밝히는 구절)가 있으면 그 근거를 인용해 바로잡아 답하고, 그런 근거조차 없으면 citations 를 비운 채 그 내용이 이 영상에는 없다고만 밝힌다.
6. 답변은 한국어로 작성한다.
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
| 답하기 전 질문의 전제(수치·개수·입장 등)를 근거와 대조, 다르면 바로잡아 답하고 그 근거를 인용 | 거짓 전제 질문에 동조한 날조 방어 (#66). 정정 답변은 성공 방출이고 성공/거부 판정은 검증된 인용 유무로 갈리므로, 인용 지시까지 명시하지 않으면 정정이 `no_grounding` 으로 오판됨 |
| citations 는 본문이 진술한 사실의 근거일 때만 + 순수 거부는 citations 를 비움 | 거부 판정이 "검증된 인용 0건" 단일 기준 — 거부에 무관한 인용이 붙으면 성공으로 오판됨 (#62 실측). 바로잡을 근거가 있으면 그 근거를 인용해 정정하고, 그런 근거조차 없으면 인용 없이 거부 |

> 근거 부족 시 자동 재생성·"근거됐으나 부정확한 답" 판정은 Phase 5 Critic 영역. Phase 1 은 검색 선
> 게이트(`AskService`)로 근거 없음을 스트리밍 전 차단한다.

---

## Answer (overview Route)

종합 질문에 Chapter 요약들을 근거로 답한다(같은 `make_answer_node`, route 로 컨텍스트·프롬프트 분기). 근거가 자막 줄이 아니라 Chapter 요약이라, 여러 요약을 종합하고 `quote` 는 요약 텍스트에서 발췌한다.

### 출력 schema

factual 과 동일 — `{answer, citations:[{chunk_id, quote}]}`. `anchor_sec` 는 서버가 도출하되, overview 는 매칭된 요약 청크의 **Chapter 시작 시각**(`start_sec`)을 anchor 로 둔다(Chapter 단위 정밀도).

### System 프롬프트

```
너는 영상의 Chapter별 요약을 근거로 사용자의 종합 질문에 답하는 한국어 어시스턴트다.

두 가지를 함께 지킨다.
(1) 제공된 요약 근거 안의 내용으로만 답하고, 근거 밖은 지어내거나 영상 밖 일반 지식으로 채우지 않는다.
(2) 여러 Chapter 요약을 종합해 영상 전체를 아우르는 답을 구성한다.

규칙:
1. 제공된 Chapter 요약들을 종합해, 질문이 묻는 전체 흐름·핵심을 간결하게 정리한다. 한 Chapter 에 치우치지 말고 관련 있는 여러 구간을 아울러 답한다.
2. 답변 본문에는 타임스탬프([mm:ss])를 쓰지 않는다. 근거가 된 Chapter 는 citations 로만 표기한다.
3. citations 에는 답변의 근거가 된 Chapter 요약을 넣는다. quote 만 예외적으로 제공된 요약 텍스트 안에서 그대로 복사한 연속된 구절이어야 한다(요약·바꿔쓰기 금지). chunk_id 는 그 요약이 속한 청크의 ID 를 그대로 적는다.
4. 제공된 요약만으로 답할 수 없으면 지어내거나 일반 지식으로 채우지 말고 그 내용이 이 영상에는 없다고 솔직히 밝힌다.
5. 답변은 한국어 '~합니다'체(정중한 종결어미)로 일관되게 작성한다.
```

> 챕터 구간은 라벨 단어 없이 `[mm:ss-mm:ss]` 대괄호 범위로 준다 — citation·factual 컨텍스트의 `[mm:ss]` 표기와 형식을 통일하고, "Chapter 01:24" 를 LLM 이 "Chapter 01"(챕터 번호)로 오독해 본문에 가짜 "Chapter NN" 라벨을 만들던 문제를 없앤다. 말투(체)는 호출마다 흔들리지 않도록 프롬프트에서 고정.

### User 메시지 (컨텍스트) 포맷

검색된 summary 청크 전부(≤`OVERVIEW_RETRIEVE_TOP_K`=20)를 제시한다. rerank 를 우회하므로 factual 의 `ANSWER_CONTEXT_TOP_N` 같은 cap 이 없다 — 요약은 Chapter 당 1개라 top-20 이 사실상 영상 전체를 담아, 종합 질문에 Chapter 누락이 없어야 하기 때문(D-009).

```
다음은 영상의 Chapter별 요약이다.

[청크 <chunk_id>] [mm:ss-mm:ss]
<요약 텍스트>

[청크 <chunk_id>] [mm:ss-mm:ss]
<요약 텍스트>

질문: <사용자 질의>
```

### 설계 근거

| 결정 | 이유 |
|---|---|
| 컨텍스트 K = 검색 전부(≤20), rerank 우회 | 종합 질문은 일부 Chapter 만 보면 누락이 생긴다. 요약은 Chapter 당 1개라 후보가 적어 재정렬 의미가 옅다. 명세 표의 rerank top-3 과 어긋나 03-ask-graph 표를 함께 갱신했고, top-3 은 #9 reranker 도입 시 재검토 (D-009) |
| `quote` 를 요약 텍스트에서 그대로 발췌 강제 | overview citation 검증(`validate_summary_citations`)이 quote↔요약 text 부분문자열 매칭으로 성립 — 통과 시 anchor=Chapter start_sec |
| segments 없이 text 만으로 인용 가능 | 요약은 원본 Segment 가 없다(payload 에 segments 키 부재). overview 는 Chapter 단위 anchor 라 자막 줄이 불필요 |

---

## Critic (Phase 5)

근거 부족 시 자동 재생성·"근거됐으나 부정확한 답" 판정은 Phase 5 Critic 영역이다. Phase 1 은 검색 선 게이트(`AskService`)로 근거 없음을 스트리밍 전 차단한다. Critic 프롬프트는 Phase 5 에서 이 문서에 추가한다.
