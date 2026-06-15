import pytest

from domain.routing import Route, classify_route, classify_route_by_keywords


@pytest.mark.parametrize(
    "query",
    [
        "이 영상에서 저자가 추천한 책은?",
        "What is the main argument at the start?",
        "",
        "   ",
        "전체 내용을 요약해줘",
    ],
)
def test_classify_route_always_factual_in_phase1(query: str) -> None:
    """stub Router: graph 배선 전까지 모든 질의를 factual로 분류한다(U6에서 제거)."""
    route: Route = classify_route(query)
    assert route == "factual"


@pytest.mark.parametrize(
    "query",
    [
        "전체 내용을 요약해줘",  # 요약
        "한눈에 보게 정리",  # 한눈에
        "이 영상 개요 알려줘",  # 개요
        "핵심 요점만",  # 요점 (핵심은 제외어지만 요점이 신호)
        "무슨 내용이야?",  # 무슨 내용
        "summarize this video",  # summarize
        "give me a tldr",  # tldr
        "what are the key takeaways?",  # key takeaways
    ],
)
def test_keyword_overview_signal_matches(query: str) -> None:
    """overview 신호어(KO·EN)가 들어있으면 overview로 분류한다."""
    assert classify_route_by_keywords(query) == "overview"


@pytest.mark.parametrize(
    "query",
    [
        "X 개념을 정리해줘",  # '정리'는 제외어 → 미매칭
        "핵심 개념 A가 뭐야?",  # '핵심'·'개념' 제외어 → 미매칭
        "정리해고가 뭐야?",  # '정리' 부분문자열이지만 제외어 → 미매칭
        "what's the key concept of X?",  # 'key' 제외어, 'key takeaways' 아님 → 미매칭
        "저자가 추천한 책은?",  # 신호어 없음
        "",  # 빈 질의
    ],
)
def test_keyword_miss_returns_none(query: str) -> None:
    """모호어(정리·핵심·개념·key)나 신호어 없는 질의는 None(LLM 위임)."""
    assert classify_route_by_keywords(query) is None
