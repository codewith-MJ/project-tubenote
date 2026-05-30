"""OpenAI 어댑터 단위 테스트는 주입한 가짜 콜러블로만 돌아 DB 가 불필요.

부모 adapters conftest 의 DB truncate(autouse)를 무력화해 DB 미가용 시에도
skip 되지 않게 한다.
"""

import pytest


@pytest.fixture(autouse=True)
def _truncate() -> None:  # type: ignore[override]
    return None
