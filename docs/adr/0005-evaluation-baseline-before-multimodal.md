# Evaluation Baseline Before Multimodal

구현 순서를 "텍스트 RAG → 평가 baseline 잠금 → 멀티모달(OCR + Vision) 확장 → 재평가"로 고정한다. 멀티모달을 먼저 도입하면 chunking·retriever·source 조합 등 변수가 동시에 늘어나 ablation이 불가능하고, 추가된 비용(GPU·Vision API)이 실제 품질 개선으로 이어졌는지 증명할 수 없는 상태가 된다.

평가 baseline을 먼저 확립하면 (1) 멀티모달 추가의 회귀·개선을 정량 측정 가능, (2) Golden Set 기반 ablation으로 Source 추가 효과를 layer별(Retrieval/Generation/Routing)로 분리 측정 가능, (3) 멀티모달 비용을 효과 검증 후에만 투입하여 운영비용 통제 가능. 평가 자동화 자체가 멀티모달보다 먼저 도입되어야 회귀 측정 도구가 갖춰진다.
