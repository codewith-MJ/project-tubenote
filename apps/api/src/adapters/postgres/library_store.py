"""LibraryStore 의 Postgres 구현 — 사용자 라이브러리 users_videos.

add 는 멱등(PK on conflict do nothing)이며 신규 추가 여부를 bool 로 반환. list_for_user 는 글로벌 videos 와 join 해서
한 번에 메타까지 반환(라이브러리 화면 N+1 회피). service_role(postgres) 연결이므로
RLS 우회 — 사용자 격리는 WHERE user_id=:uid 로 명시적으로 보장한다.
"""

from sqlalchemy import Engine, text

from ports.library_store import LibraryItem


class PostgresLibraryStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def add(self, user_id: str, video_id: str) -> bool:
        with self._engine.begin() as conn:
            row = conn.execute(
                text(
                    "insert into users_videos (user_id, video_id) values (:uid, :vid) "
                    "on conflict (user_id, video_id) do nothing returning 1"
                ),
                {"uid": user_id, "vid": video_id},
            ).first()
        return row is not None  # 충돌 시 returning 없음 → 이미 있던 영상

    def remove(self, user_id: str, video_id: str) -> bool:
        with self._engine.begin() as conn:
            row = conn.execute(
                text(
                    "delete from users_videos where user_id = :uid and video_id = :vid returning 1"
                ),
                {"uid": user_id, "vid": video_id},
            ).first()
        return row is not None  # returning 없음 → 원래 없던 영상(멱등)

    def list_for_user(self, user_id: str) -> list[LibraryItem]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    "select v.video_id, v.title, v.indexed_at, uv.added_at "
                    "from users_videos uv "
                    "join videos v on v.video_id = uv.video_id "
                    "where uv.user_id = :uid "
                    "order by uv.added_at desc"
                ),
                {"uid": user_id},
            ).all()
        return [
            LibraryItem(
                video_id=row.video_id,
                title=row.title,
                indexed_at=row.indexed_at,
                added_at=row.added_at,
            )
            for row in rows
        ]

    def contains(self, user_id: str, video_id: str) -> bool:
        with self._engine.connect() as conn:
            row = conn.execute(
                text("select 1 from users_videos where user_id = :uid and video_id = :vid limit 1"),
                {"uid": user_id, "vid": video_id},
            ).first()
        return row is not None
