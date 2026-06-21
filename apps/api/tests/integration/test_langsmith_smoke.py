"""LangSmith 통합 smoke 테스트 — 키 설정 시에만 실행(일상 pytest·CI 는 skip).

지금까지의 단위 테스트는 "키 없이 꺼진 상태(no-op)"만 검증한다. 이 테스트는 반대로 키가 있을 때
트레이싱이 실제로 켜지는지를 본다: init_tracing 이 True 를 돌려주고, @traceable 함수 안에서
get_current_run_tree() 가 None 이 아닌(= 실제 기록 중인) 것을 확인한다. 외부 업로드 성공·대시보드
노출·토큰 캡처의 눈 확인은 수동 종단 검증 몫(네트워크·과금 의존이라 자동화하지 않는다).
"""

import os

import pytest
from langsmith import get_current_run_tree, traceable

from api.config import Settings
from api.tracing import init_tracing

pytestmark = pytest.mark.skipif(
    not os.getenv("LANGSMITH_API_KEY"),
    reason="LANGSMITH_API_KEY 미설정 — 키 있는 환경에서만 수동 실행",
)


def test_traceable_records_run_when_enabled() -> None:
    settings = Settings(  # type: ignore[call-arg]
        SUPABASE_URL="https://test.supabase.co",
        SUPABASE_ANON_KEY="test-key",
        LANGSMITH_TRACING="true",
        LANGSMITH_API_KEY=os.environ["LANGSMITH_API_KEY"],
    )
    assert init_tracing(settings) is True

    captured: dict[str, object] = {}

    @traceable(name="smoke")
    def _double(value: int) -> int:
        captured["run"] = get_current_run_tree()
        return value * 2

    assert _double(21) == 42
    run = captured["run"]
    assert run is not None  # 표식이 통과만 하지 않고 실제 trace 를 기록 중
    assert run.name == "smoke"  # 지정한 라벨로 span 이 잡힘
