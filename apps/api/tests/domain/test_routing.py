import pytest

from domain.routing import Route, classify_route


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
    """Phase 1 최소 Router: 모든 질의를 factual로 분류한다.

    overview 분기·키워드 규칙·LLM fallback은 #8(요약 생성 이후).
    """
    route: Route = classify_route(query)
    assert route == "factual"
