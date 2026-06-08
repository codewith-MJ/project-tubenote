"""질의 → Route 분류 (도메인 모듈, 외부 의존 0).

Phase 1 슬라이스는 요약(summary)이 아직 없어 모든 질의를 factual로 분류한다.
overview 분기·키워드 규칙·LLM fallback은 #8(요약 생성 이후)에서 추가한다.
"""

from typing import Literal

Route = Literal["factual", "overview"]


def classify_route(query: str) -> Route:
    """질의를 Route로 분류한다. Phase 1 최소 구현은 무조건 factual."""
    return "factual"
