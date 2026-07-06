"""domain.routing 테스트 — Route 타입 계약 검증.

eval 의 route별 분해 집계(score_routing)가 get_args(Route)에 의존하므로, Route 구성이
바뀌면 여기서 먼저 드러나야 한다. 분류 로직 자체는 application(test_routing_service)이 검증.
"""

from typing import get_args

from domain.routing import Route


def test_route_contract_is_factual_and_overview() -> None:
    assert get_args(Route) == ("factual", "overview")
