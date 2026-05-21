# LangGraph Router + Specialist Pattern

질의 유형에 따라 필요한 Source(caption / summary / ocr / vision / note)와 retrieval 전략이 달라진다. 단일 ReAct 루프로 모든 질문에 동일 전략을 적용하면 비용·품질 모두 비효율적이다. LangGraph로 Router 노드가 질의를 Route(`factual` / `overview` / `visual` / `note_recall`)로 분류하고, 각 Route 전용 Specialist 서브그래프(retrieve → rerank → answer)가 처리하도록 한다.

이 구조는 두 가지 이점을 만든다. 첫째, Source별 retrieval 튜닝(필터·top-K·reranker on/off)이 독립적으로 가능하다. 둘째, Routing Eval이 별도 metric으로 분리되어 평가 체계가 깊어진다(Router accuracy, Specialist별 Retrieval/Generation 점수).

## Considered Options

- 단일 ReAct 루프: 단순하지만 Source별 전략 분기·평가 분리 불가
- Multi-agent supervisor: 현 단계엔 과한 설계, 평가·디버깅 복잡도 폭증
- 노드 기반 단일 그래프 (Specialist 서브그래프 X): 코드 응집도 낮음, Route별 격리 약함
