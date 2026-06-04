"""broker 단위 테스트는 순수 인메모리 → 부모 adapters conftest 의 DB truncate 무력화.

같은 이름 autouse 픽스처를 더 가까운 conftest 에서 재정의하면 부모 것을 가린다.
DB 미가용 시에도 broker 테스트가 skip 되지 않고 실제로 돌도록 보장한다.
"""

import pytest


@pytest.fixture(autouse=True)
def _truncate() -> None:  # type: ignore[override]
    return None
