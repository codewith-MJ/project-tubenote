# Roadmap

## MVP Scope

단일 영상 깊게 학습 (A안). 한 영상에 대해 자막 RAG · LangGraph Router · Citation 기반 Ask · 평가 baseline까지.

다중 영상 cross-search(B안)·플레이리스트 인덱싱(C안)은 MVP에서 제외하되, 확장 시 재작업이 최소화되도록 다음 결정이 선반영되어 있다:

- 단일 Qdrant collection + `video_id` payload (ADR 0003) → 다중 영상 검색은 필터만 풀면 가능
- 노트도 RAG 인덱스에 포함 (ADR 0008) → cross-video 노트 검색 자연 연결
- `Reranker` 인터페이스 추상화 (ADR 0001) → 트래픽 증가 시 모델 교체 경로 확보

## Phases

### Phase 1 — Text RAG MVP
yt-dlp 자막 수집, Chunking, bge-m3 + Qdrant, Hybrid retriever + bge-reranker, LangGraph Router(factual/overview) + Specialist, Citation 강제, Ask UI(Next.js + SSE), Supabase Auth, Fly.io + Vercel 배포.

### Phase 2 — Evaluation Baseline
Golden Set 영상 3×10 → 5×30 확장, Langfuse 트레이싱, Retrieval/Generation/Routing/Anchor Eval, Ablation(chunking·retriever·reranker·**BM25 형태소 토큰화** ← Deferred 참조).

### Phase 3 — Differentiators
대화형 Ask(멀티턴) — 대화 이력 기반 후속 질문(`/ask` 요청에 이력 포함·검색 전 질의 재작성 노드·Answer 프롬프트 이력 반영). 핵심 Ask 루프 심화라 인접 기능보다 앞서며 Phase 2 Eval 선행(질의 재작성의 Retrieval 회귀 측정 후 도입). 이어 Chapter 분할 정교화, Note 자동 생성·누적, Note RAG 인덱스 포함, Importance ★, Search(BM25 재사용), Critic 노드, 영상 밖 지식 분리 답변.

### Phase 4 — UI Polish
재생 위치 추적, 목차·노트 양방향 하이라이트, native Marker 기반 영상 챕터 네비게이션, Note 인라인 편집, 라이브러리 화면.

### Phase 5 — Multimodal
자막 품질 분기, faster-whisper 폴백, ffmpeg scene-change, OCR, Vision caption, 멀티모달 인덱스 통합, 평가 재실행.

### Phase 6 — Ops
Arq 전환, Rate limit, GitHub Actions CI(평가 자동화), 모니터링, 진행 알림 broker Redis pub/sub 전환(+ SSE `sse-starlette` 적용).

### Phase 7 — Extensions
다중 영상 cross-search(B), 플레이리스트(C), CLIP 시각 검색.

## Deferred Features

MVP에서 의도적으로 컷한 항목 (Phase 별 명시):
- STT (Phase 5)
- OCR + Vision (Phase 5)
- Critic 노드 (Phase 3)
- Note 자동 생성·동기화 UI (Phase 3·4)
- Importance Score (Phase 3)
- Search UI (Phase 3)
- Modal.com GPU 워커 (Phase 5)
- Arq (Phase 6)
- Rate limit (Phase 6)
- SSE `sse-starlette` 전환 + 진행 broker Redis pub/sub (Phase 6) — #5는 `StreamingResponse` 수동 구현 유지
- BM25 한국어 형태소 토큰화 (kiwi 등) — Phase 2 Ablation 항목. Phase 1은 화이트스페이스 토큰화로 baseline 확보, Golden Set Eval 구축 후 형태소 적용 전후 Retrieval 점수를 측정해 개선폭을 `docs/ai-quality-log/results.md`에 기록한 뒤 도입 여부 결정
- 완료 영상 강제 재처리(force re-index) — Phase 2. 장애 복구 재인덱싱은 이미 성공한 목차 단계를 보존(재사용)하지만, 품질 개선 목적의 재처리는 완료 영상을 목차부터 재생성해야 한다. Ablation(청킹·retriever·reranker 등 설정 변경 후 동일 영상 재처리)이 이 경로를 요구한다. 구현은 `ChapterStore` replace(delete+insert)와 `register`·`run_indexing`의 force 분기(완료 영상 `already_indexed` 가드 우회)로 한다
- 영상 밖 지식 분리 답변 — Phase 3. 영상에 언급만 되고 설명이 없는 용어를 물을 때, Phase 1은 grounded-only(인용 가능한 근거만 답, 그 외 "이 영상엔 없다" 거절)를 유지한다. 영상 밖 일반 지식을 제공하려면 영상 안/밖 판단(Router 확장)과 인용 없는 답을 구분해 보여주는 UI(면책 라벨·citation 칩 없음)가 필요하다. 절대 규칙: 영상 근거와 일반 지식을 한 답에 **섞지 않고** 시각적으로 분리한다(인용 신뢰 계약 보호). 근거 D-005
