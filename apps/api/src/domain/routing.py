"""질의 → Route 분류 (도메인 모듈, 외부 의존 0).

키워드 규칙(`classify_route_by_keywords`)은 overview 신호어를 보수적 부분문자열로 잡는
순수 함수다. LLM fallback 은 application 레이어(routing_service)가 맡는다.

매칭이 까다로워서가 아니라 **단어 선택**으로 정밀도를 확보한다 — '정리'·'핵심'·'개념'처럼
뒤 명사에 따라 의미가 갈리는 모호어는 목록에서 빼서 LLM 판단에 위임한다(오탐 회피).

stub `classify_route`(무조건 factual)는 graph 배선이 키워드+LLM 라우팅으로 옮겨갈 때까지 유지한다.
"""

from typing import Literal

Route = Literal["factual", "overview"]

# overview(영상 전체 종합·요약) 를 거의 확정적으로 가리키는 신호어. 모호어는 일부러 제외.
_OVERVIEW_KEYWORDS: tuple[str, ...] = (
    # 한국어
    "요약",
    "총정리",
    "한눈에",
    "전반적",
    "전체적으로",
    "무슨 내용",
    "무슨 영상",
    "개요",
    "요점",
    # 영어 (소문자 정규화 후 매칭)
    "summary",
    "summarize",
    "overview",
    "tldr",
    "gist",
    "key takeaways",
)


def classify_route_by_keywords(query: str) -> Literal["overview"] | None:
    """overview 신호어가 들어있으면 "overview", 없으면 None(LLM 판단으로 위임).

    이 규칙은 overview 만 감지한다(factual 은 절대 반환 안 함) — 타입으로 그 불변식을 못박는다.
    """
    normalized = query.lower()
    if any(keyword in normalized for keyword in _OVERVIEW_KEYWORDS):
        return "overview"
    return None


def classify_route(query: str) -> Route:
    """질의를 Route로 분류한다. Phase 1 최소 구현은 무조건 factual."""
    return "factual"
