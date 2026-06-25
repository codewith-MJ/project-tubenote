# Chapter는 LLM 의미 분할로 생성 (native·시간 윈도우 미사용)

영상의 학습 단위인 **Chapter**는 `chapter_split` Stage에서 자막을 LLMClient에 넘겨 의미 단위로 분할해 생성한다. 제작자가 YouTube에 단 native chapter나 고정 시간 윈도우(예: 10분) 분할은 Chapter의 출처로 사용하지 않는다. Chapter는 chapter_summarize·Note(Phase 5)·검색의 기준이 되므로, 출처·제작자에 따라 들쭉날쭉한 굵기보다 일관된 의미 단위 굵기가 품질에 직접적이다.

LLM 호출 실패는 삼키지 않고 전파하여 IndexingJob을 명시적으로 실패시키고, LLM이 빈 결과를 주면 `NoChaptersError`로 throw한다. 임의의 시간 윈도우로 가르는 fallback을 두지 않는 이유는, 저품질 분할이 조용히 요약·노트·검색 품질을 갉아먹는 것보다 명시적 실패가 낫기 때문이다. native YouTube chapter는 목적이 다른 별개 개념인 **Marker**(영상 이동 지점, UI "챕터")의 출처로 Phase 5 영상 네비게이션에서 활용한다.

## Considered Options

- native chapter 우선 사용: 제작자별로 굵기·유무가 들쭉날쭉해 요약·노트의 기준 단위로 일관성이 없음. 대신 영상 이동용 Marker로 분리(Phase 5)
- 시간 윈도우(10분) fallback: 의미 경계를 무시한 기계적 분할이라 요약·노트·검색 품질을 저하시킴. 명시적 실패로 대체
