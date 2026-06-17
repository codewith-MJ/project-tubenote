"""RLS 정책 통합 테스트 — Supabase 와 동일한 PostgREST 컨텍스트를 흉내 낸다.

어댑터(adapters/postgres/*) 는 service_role(postgres) 로 RLS 를 우회한다. 그러나
RLS 정책 자체는 살아있어야 한다 — 만약 클라이언트가 Supabase REST/JS SDK 로 직접 접근하거나,
미래에 anon 컨텍스트로 쿼리하는 경로가 생긴다면 본인 row 만 보여야 한다.

검증 방법: psycopg 세션 내 트랜잭션에서
  set_config('request.jwt.claims', '{"sub": "<uuid>", "role": "authenticated"}', true);
  set local role authenticated;
를 실행하면 `auth.uid()` 가 sub 를 반환한다(Supabase 표준 RLS 컨텍스트). `SET LOCAL ... TO`
는 prepared parameter 를 허용하지 않으므로 set_config 함수를 쓴다(세 번째 인자 true =
트랜잭션 local scope).
"""

import json
import uuid
from collections.abc import Callable

from sqlalchemy import Engine, text


def _select_users_videos_as(engine: Engine, user_id: str) -> list[str]:
    """authenticated 역할 + JWT claims 컨텍스트에서 본인이 볼 수 있는 video_id 목록."""
    claims = json.dumps({"sub": user_id, "role": "authenticated"})
    with engine.connect() as conn, conn.begin():
        conn.execute(
            text("select set_config('request.jwt.claims', :claims, true)"), {"claims": claims}
        )
        conn.execute(text("set local role authenticated"))
        rows = conn.execute(text("select video_id from users_videos")).all()
    return [row.video_id for row in rows]


def test_users_videos_select_returns_only_own_rows_under_rls(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    me = make_user()
    other = make_user()
    # service_role(postgres) 로 두 사용자 데이터 seed — RLS 우회 경로.
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "insert into videos (video_id, title, duration_sec) values "
                "('rls_mine_aaa', '내 영상', 600), ('rls_other_bb', '남의 영상', 600)"
            )
        )
        conn.execute(
            text(
                "insert into users_videos (user_id, video_id) values "
                "(:me, 'rls_mine_aaa'), (:other, 'rls_other_bb')"
            ),
            {"me": me, "other": other},
        )

    mine = _select_users_videos_as(db_engine, me)
    theirs = _select_users_videos_as(db_engine, other)

    assert mine == ["rls_mine_aaa"]
    assert theirs == ["rls_other_bb"]


def _select_ask_history_as(engine: Engine, user_id: str) -> list[str]:
    """authenticated 역할 + JWT claims 컨텍스트에서 본인이 볼 수 있는 ask_id 목록."""
    claims = json.dumps({"sub": user_id, "role": "authenticated"})
    with engine.connect() as conn, conn.begin():
        conn.execute(
            text("select set_config('request.jwt.claims', :claims, true)"), {"claims": claims}
        )
        conn.execute(text("set local role authenticated"))
        rows = conn.execute(text("select ask_id from ask_history")).all()
    return [str(row.ask_id) for row in rows]


def test_ask_history_select_returns_only_own_rows_under_rls(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    me = make_user()
    other = make_user()
    my_ask = str(uuid.uuid4())
    other_ask = str(uuid.uuid4())
    # service_role(postgres) 로 두 사용자 데이터 seed — RLS 우회 경로.
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "insert into videos (video_id, title, duration_sec) "
                "values ('rls_hist_vid', 'Ask 영상', 600)"
            )
        )
        conn.execute(
            text(
                "insert into ask_history (ask_id, user_id, video_id, query) values "
                "(:my_ask, :me, 'rls_hist_vid', '내 질문'), "
                "(:other_ask, :other, 'rls_hist_vid', '남의 질문')"
            ),
            {"my_ask": my_ask, "me": me, "other_ask": other_ask, "other": other},
        )

    mine = _select_ask_history_as(db_engine, me)
    theirs = _select_ask_history_as(db_engine, other)

    assert mine == [my_ask]
    assert theirs == [other_ask]
