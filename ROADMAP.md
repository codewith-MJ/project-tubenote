# Roadmap

## MVP Scope

단일 영상 깊게 학습 (A안). 한 영상에 대해 자막 RAG · LangGraph Router · Citation 기반 Ask · 평가 baseline까지.

다중 영상 cross-search(B안)·플레이리스트 인덱싱(C안)은 MVP에서 제외하되, 확장 시 재작업이 최소화되도록 다음 결정이 선반영되어 있다:

- 단일 Qdrant collection + `video_id` payload (ADR 0003) → 다중 영상 검색은 필터만 풀면 가능
- 노트도 RAG 인덱스에 포함 (ADR 0008) → cross-video 노트 검색 자연 연결
- `Reranker` 인터페이스 추상화 (ADR 0001) → 트래픽 증가 시 모델 교체 경로 확보

## Phases

### Phase 1 — Text RAG MVP
yt-dlp 자막 수집, Chunking, bge-m3 + Qdrant, Hybrid retriever + bge-reranker, LangGraph Router(factual/overview) + Specialist, Citation 강제, Ask UI(Next.js + SSE), Supabase Auth, Railway + Vercel 배포.

### Phase 2 — Evaluation Baseline
Golden Set 영상 3×10 → 5×30 확장, LangSmith 트레이싱, Retrieval/Generation/Routing/Anchor Eval, Ablation(chunking·retriever·reranker·**BM25 형태소 토큰화** ← Deferred 참조).

reranker Ablation 세부: **고정 top-K(=#9의 5) vs 동적 점수 컷오프(threshold)** 비교를 포함한다. `Reranker` 포트가 score를 반환하므로 Phase 2에서 노드 필터만 추가하면 되며, 컷오프 도입 여부는 Golden Set 측정 후 결정한다.

이슈 #8 수동 E2E 관찰(`docs/ai-quality-log/results.md` R-002)을 Eval 항목에 **반드시 포함**:
- **Routing Eval**: "요약" 키워드 오탐 — "X 개념 요약해줘"가 overview 로 단락됨(`정리`는 키워드 제외라 LLM→factual 인데 `요약`은 포함이라 LLM 닿기 전 overview). "요약"이 특정 개념과 함께 오는 빈도를 측정해 키워드 강등(LLM 위임) 또는 few-shot "X 개념 요약해줘→factual" 보강 결정.
- **Generation Eval**: 답변 개념 윤색 — 근거엔 없는 내용을 매끄럽게 끼워 넣는 경향(예: 소프트웨어 2.0 설명에 "LLM" 혼입, 실제론 3.0) 정확도 측정.

### Phase 3 — Differentiators
대화형 Ask(멀티턴) — 대화 이력 기반 후속 질문(`/ask` 요청에 이력 포함·검색 전 질의 재작성 노드·Answer 프롬프트 이력 반영). 핵심 Ask 루프 심화라 인접 기능보다 앞서며 Phase 2 Eval 선행(질의 재작성의 Retrieval 회귀 측정 후 도입). 이어 Chapter 분할 정교화, Note 자동 생성·누적, Note RAG 인덱스 포함, Importance ★, Search(BM25 재사용), Critic 노드, 영상 밖 지식 분리 답변.

### Phase 4 — UI Polish
재생 위치 추적, 목차·노트 양방향 하이라이트, **Ask citation↔답변 양방향 하이라이트·점프**(Deferred 참조), native Marker 기반 영상 챕터 네비게이션, Note 인라인 편집, 라이브러리 화면.

### Phase 5 — Multimodal
자막 품질 분기, faster-whisper 폴백, ffmpeg scene-change, OCR, Vision caption, 멀티모달 인덱스 통합, 평가 재실행.

자막 품질 분기·STT 폴백의 근거(이슈 #8 수동 E2E, R-002): 자동 자막이 핵심 용어를 깨뜨려(바이브 코딩→"바코링", Karpathy→"칼파디", AI native→"AI 네이브", 3.0→"3점명") factual 검색이 그 용어를 못 찾고 grounded 거절(예: "바이브 코딩이 뭐야"). **factual 답변 품질의 상한이 자막 품질**임을 실증 — STT 폴백/캡션 정제가 이를 푼다.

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
- **Ask citation 인라인 하이라이트·점프 UX — Phase 4.** Phase 1은 답변 아래 `[mm:ss]` citation 칩 목록을 보여주지만, 사용자가 "이 시각이 답변의 어느 부분 근거인지" 알기 어렵다(이슈 #8 수동 E2E, R-002). 목표: ① 원시 citation(근거 텍스트·anchor)은 **사용자 비노출** — 개발자 디버깅·테스트·eval 용으로 API 응답에만 유지. ② 채팅에선 답변의 **근거가 된 부분만** 인터랙티브 — citation 에 hover → 답변 중 그 근거 구간이 연한 형광으로 강조 / 답변 문장에 hover → 대응 citation 강조 / 클릭 → 해당 구간 영상 점프(답변 전체 문장이 아니라 근거 있는 일부만). **선행조건**: 현재 `quote`는 원본 자막/요약에서 발췌한 것이라 답변 본문의 부분문자열이 아니다(답변은 재구성 — D-004). 따라서 "답변의 어느 span ↔ 어느 citation" 매핑이 없다 → 답변 생성 시 **인라인 citation 마커**(answer span↔citation 링크)를 내도록 Answer 출력 스키마·프롬프트를 확장해야 한다(백엔드+프론트 동반). 기존 "citation 칩에 quote 표시·citation 시간순 정렬" 개선안을 이 방향으로 흡수. 근거 R-002 🅐
