"""LibraryStore 의 Postgres 구현 — 사용자 라이브러리 users_videos.

add 는 멱등: 이미 담긴 영상을 다시 add 해도 PK 충돌 없이 무시한다.
"""

from sqlalchemy import Engine, text


class PostgresLibraryStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, user_id: str, video_id: str) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "insert into users_videos (user_id, video_id) values (:uid, :vid) "
                    "on conflict (user_id, video_id) do nothing"
                ),
                {"uid": user_id, "vid": video_id},
            )
