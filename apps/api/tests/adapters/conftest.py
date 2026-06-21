"""Postgres 어댑터 통합 테스트 인프라 (실제 로컬 Supabase, 모킹 금지).

- db_engine: 실제 DB 연결. 미가용이면 skip(통합 테스트 게이트 — push 시 DB 안 떠 있으면 통과).
- make_user: auth.users FK 충족용 user row seed (indexing_jobs·users_videos 가 참조).
- _truncate: 매 테스트 후 5개 테이블 비움 → 테스트 간 격리.
"""

import uuid
from collections.abc import Callable, Iterator

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError

from api.config import get_settings


@pytest.fixture(scope="session")
def db_engine(require_local_db: None) -> Iterator[Engine]:
    engine = create_engine(get_settings().DATABASE_URL)
    try:
        with engine.connect() as conn:
            conn.execute(text("select 1"))
    except OperationalError as exc:
        engine.dispose()
        pytest.skip(f"로컬 Supabase DB 미가용(supabase start 필요): {exc}")
    yield engine
    engine.dispose()


@pytest.fixture
def make_user(db_engine: Engine) -> Iterator[Callable[[], str]]:
    """auth.users 에 최소 user(id 만 필수) 를 seed 하고 그 uuid 를 반환한다."""
    created: list[str] = []

    def _make() -> str:
        user_id = str(uuid.uuid4())
        with db_engine.begin() as conn:
            conn.execute(text("insert into auth.users (id) values (:id)"), {"id": user_id})
        created.append(user_id)
        return user_id

    yield _make
    # on delete cascade 로 dependent row 도 정리됨.
    with db_engine.begin() as conn:
        conn.execute(text("delete from auth.users where id = any(:ids)"), {"ids": created})


@pytest.fixture(autouse=True)
def _truncate(db_engine: Engine) -> Iterator[None]:
    yield
    with db_engine.begin() as conn:
        conn.execute(
            text("truncate videos, users_videos, indexing_jobs, chapters, ask_history cascade")
        )
