# Hybrid Retrieval with Pluggable Reranker

자막 텍스트는 고유명사·코드·전문용어 비중이 높아 dense embedding 단독으로는 정확 매칭이 약하고, BM25 단독으로는 의미 유사 질의를 놓친다. Dense (bge-m3) + Sparse (BM25)를 RRF로 결합한 Hybrid retrieval을 기본으로 두고, 뒤에 reranker를 둔다.

Reranker는 `Reranker` 인터페이스로 추상화한다. 초기 구현은 무료·로컬·다국어 강점의 `bge-reranker-v2-m3`를 사용하고, 트래픽이 늘거나 다국어 SOTA가 필요해지는 시점에 Cohere Rerank 등으로 1줄 교체할 수 있도록 한다.

초기 호스팅은 앱 프로세스 내 `sentence-transformers` CrossEncoder로 실행한다(GPU 부재·arm64 개발 환경에 맞춤). 레이턴시·트래픽 요구가 커지면 같은 `Reranker` 인터페이스를 통해 전용 서빙(GPU)·호스팅 API로 교체한다.

## Considered Options

- Dense only (bge-m3): 자막 도메인 약점
- BM25 only: 의미 검색 약점
- API reranker (Cohere) 직접 사용: 비용·벤더락인
- LLM-as-reranker (GPT): 비싸고 일관성 낮음
