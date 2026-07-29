# TubeNote

YouTube 영상을 자막 기반 RAG와 LangGraph Agent로 분석해 질의응답·타임스탬프 탐색·코넬식 학습 노트 자동 누적을 지원하는 학습 어시스턴트.

## Language

### Video Structure

**Segment**:
YouTube 자막 줄 1개. 가장 원자적인 시간 단위. 사용자에게 보이는 타임스탬프 인용·영상 점프의 기준 정밀도.
_Avoid_: Caption line, subtitle entry

**Chunk**:
검색·임베딩 단위. Segment N개를 시간 윈도우(60초 + overlap 10초)로 묶음. Hybrid retriever에 입력되는 단위.
_Avoid_: Window, Block

**Chapter**:
영상의 의미 단위 학습 블록. 요약·Note(Phase 5)·검색의 기준이며 Chunk N개의 상위 그룹. 자막을 LLM이 의미 단위로 분할해 생성한다(출처와 무관하게 일관된 굵기 확보). 영상 이동용 **Marker**와 목적·출처가 다르다. UI 라벨: "목차".
_Avoid_: Section, Topic, Part

**Marker** (Phase 5):
영상을 이동(seek)하기 위한 지점. 출처는 제작자가 YouTube에 단 native chapter. 학습 단위인 **Chapter**와 달리 일관된 굵기를 요구하지 않으며 노트·요약에 쓰이지 않는다. UI 라벨: "챕터". Phase 5 영상 네비게이션에서 도입.
_Avoid_: Chapter(우리 의미 단위), Waypoint

### Note

**Note**:
Chapter 1개에 대응하는 학습 노트. 코넬식 3단 구조. UI 표시는 한국어 ("영상이 말한 것 / 내가 궁금해한 것 / 내가 알게 된 것").
_Avoid_: Summary, Memo

**transcript_distilled**:
시스템(LLM)이 인덱싱 시 자동 추출한 Chapter 핵심 내용. 사용자 편집 가능. UI 라벨: "영상이 말한 것".

**learner_questions**:
사용자의 질문 누적. Q&A 시 자동 추가 + 사용자 수동 입력 가능. UI 라벨: "내가 궁금해한 것".

**learner_insights**:
사용자가 정리한 이해·통찰. Q&A 답변에서 자동 추출 + 사용자 수동 입력 가능. UI 라벨: "내가 알게 된 것".

### Index

**Source**:
Chunk의 출처 타입. 단일 Qdrant collection에 모든 Source의 Chunk를 적재하고 payload `source` 필드로 구분.
- `caption` — 자막 Segment 묶음 (텍스트 RAG 기본)
- `summary` — Chapter LLM 요약 (멀티스케일)
- `ocr` — 키프레임 OCR 텍스트 (Phase 4)
- `vision` — 키프레임 Vision caption (Phase 4)
- `note` — 사용자 Note 3필드 통합 (Phase 5)

**Hybrid Index**:
Dense (Qdrant 임베딩) + Sparse (BM25) 두 인덱스 결합. 같은 Chunk universe 공유, 다른 표현.

**Multi-indexing RAG**:
한 영상에 대해 복수 Source의 Chunk를 모두 적재 → LangGraph Router가 질의 유형에 맞는 Source 필터를 선택 후 Hybrid retrieve.
_Avoid_: Multi-index, Multi-vector

### Agent

**Route**:
질의 유형 분류 결과. LangGraph 그래프에서 어떤 Specialist 서브그래프로 분기할지 결정.
- `factual` — 특정 사실·발언 위치 찾기 → caption Source
- `overview` — 전체/Chapter 종합 요약 → summary Source
- `visual` — 시각 자료 위치 찾기 → ocr+vision Source (Phase 4)
- `note_recall` — 본인 노트에서 검색 → note Source (Phase 5)

**Router**:
질의를 Route로 분류하는 LangGraph 노드. LLM few-shot 분류(temperature=0) 단독.

**Specialist**:
Route별 서브그래프. 내부 노드 구성: retrieve → rerank → answer. Route마다 retrieval 전략(필터·top-K·reranker)이 다름.

**Critic**:
Answer 후 faithfulness 자체평가 노드. 점수 미달 시 재검색 루프(max 2 iter). Phase 5 진입 시점에 추가.

### Reference

**Citation**:
답변 본문에 삽입된 인용 표기. 형식 `[mm:ss]`. 한 Citation은 1개 이상 Anchor를 포함.

**Anchor**:
인용 대상 시각 점. 영상 점프 단위. 정밀도는 Source별로 다름.
- caption Source: Segment 시작 시각 (1~10초)
- summary Source: Chapter 시작 시각 (분 단위)
- ocr/vision Source: 키프레임 시각 (1초)
- note Source: Anchor 없음

**Citation 강제**:
LLM 출력은 JSON 구조 `{ answer, citations: [{anchor_sec, chunk_id, quote}] }`. citations 배열 비면 Critic이 재시도.

### Evaluation

**EvalCase**:
평가 데이터셋 한 항목. 필드: case_id, video_id, question, expected_route, expectation, expected_answer, expected_anchor_sec (+tolerance), expected_chunk_ids, expected_spans. 3층 평가 모두에 사용.

**Expectation (거부 타입)**:
EvalCase 한 건의 정답 성격. `grounded`(영상에 답이 있음) / `refuse-expected`(영상에 답이 없어 거부가 정답) / `ambiguous`(질문이 모호해 의도 불명) / `correction-expected`(질문의 전제가 틀렸고 자막의 인접 사실로 바로잡을 수 있어 정정 답변+인용이 정답, #66). ambiguous만 라우팅 채점에서 제외(건수만 노출), 나머지는 의도가 명확해 포함. refuse-expected·ambiguous면 expected_spans·expected_anchor_sec는 비우고, correction-expected는 정정 근거 구간을 채울 수 있다.

**Golden Set**:
EvalCase 모음. MVP 시작 시 영상 3 × 10 cases, 확장 목표 영상 5 × 30 cases.

**Retrieval Eval**:
retriever + reranker 품질 평가. 지표: Recall@K, MRR, nDCG. expected_chunk_ids와 매칭.

**Generation Eval**:
답변 품질 평가. RAGAS metric: Faithfulness, Answer Relevance, Context Precision.

**Routing Eval**:
Router 분류 정확도. expected_route vs predicted_route accuracy.

**Anchor Eval**:
답변 Anchor 정확도. expected_anchor_sec 허용 오차 내 hit rate.

**Baseline**:
기준 구성 (Hybrid + bge-reranker + 60s chunk + GPT-4o-mini). 비교의 기준선.

**Variant**:
Baseline에서 1개 요소만 바꾼 구성. 예: "reranker off".

**Ablation**:
Baseline ↔ Variant 점수 비교 행위.

### Async Processing

**IndexingJob**:
1 Video 등록 = 1 IndexingJob. 외부에서 보면 "영상을 인덱스에 넣는 과정" 전체. 상태: pending → running → completed | failed.

**Stage**:
IndexingJob 내부 단계. 순서: transcript_fetch → chapter_split → chunking → chapter_summarize → embedding → qdrant_upsert → bm25_build → keyframe_extract (Phase 4) → ocr_vision (Phase 4) → note_init (Phase 5). 각 Stage 멱등, Stage 단위 재시도 + 부분 결과 보존. Phase 1은 1~7까지 활성.

- `chapter_summarize` (Phase 1, retrieval 최적화): Chapter별 간결·키워드 풍부한 요약 생성 → `summary` Source Chunk로 인덱싱.
- `note_init` (Phase 5, 학습 노트 최적화): Chapter별 서술형·맥락 포함 `transcript_distilled` 생성 → Note row 초기화 (`learner_questions=[]`, `learner_insights=[]`). 프롬프트·출력 형식이 `chapter_summarize`와 다르므로 분리 Stage 유지.

**Worker**:
IndexingJob 처리 백그라운드 실행자. MVP는 FastAPI BackgroundTasks, Phase 6는 Arq worker.

### User Action

**Ask**:
사용자가 자연어 질문을 입력하면 LangGraph + LLM이 답변 + Citation 생성. API: `POST /ask`. SSE 스트리밍.
_Avoid_: Q&A, Chat, Query

**Search** (Phase 5):
사용자가 키워드를 입력하면 BM25가 매칭 Segment 리스트 반환. LLM 호출 없음. API: `GET /search`. 결과 단위는 Segment (Chunk 아님). Phase 1에선 미제공 (ROADMAP / PRD 0001 line 248).
_Avoid_: Keyword query, Find

### Metadata

영상 제목·설명·태그·길이 등 정형 데이터는 Postgres에만 저장. Qdrant 인덱스에 미포함 (임베딩 가치 낮음, 영상 선정은 SQL 정형 검색).

### Relationships

- 1 Video → N Chapter → N Chunk → N Segment
- 1 Chapter → 1 Note (3 필드: transcript_distilled, learner_questions, learner_insights)
- Citation·영상 점프 정밀도 = Segment
- 검색 매칭 단위 = Chunk
- 코넬노트·중요도 표시 단위 = Chapter
- Note 텍스트 자체도 Chunk로 변환되어 RAG 인덱스에 포함 (payload `source: note`)
