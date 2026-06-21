"""LibraryStore 의 Postgres 구현 — 사용자 라이브러리 users_videos.

add 는 멱등(PK on conflict do nothing)이며 신규 추가 여부를 bool 로 반환. remove 는 users_videos 행과
해당 사용자의 그 영상 ask_history 를 한 트랜잭션으로 함께 삭제한다("내 라이브러리에서 제거 = 내 흔적 제거").
list_for_user 는 글로벌 videos 와 join 해서 한 번에 메타까지 반환(라이브러리 화면 N+1 회피).
service_role(postgres) 연결이므로 RLS 우회 — 사용자 격리는 WHERE user_id=:uid 로 명시적으로 보장한다.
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
        # 라이브러리에서 빼면 그 영상에 대한 "해당 사용자"의 ask_history 도 함께 지운다.
        # 한 engine.begin() = 한 트랜잭션 → 둘 다 커밋되거나 둘 다 롤백(원자적).
        # 전역 videos·다른 사용자 데이터·인덱싱은 건드리지 않는다(범위 한정 WHERE).
        # (이 프로젝트엔 unit-of-work 가 없어 두 삭제를 여기서 한 트랜잭션으로 묶는다.)
        with self._engine.begin() as conn:
            row = conn.execute(
                text(
                    "delete from users_videos where user_id = :uid and video_id = :vid returning 1"
                ),
                {"uid": user_id, "vid": video_id},
            ).first()
            conn.execute(
                text("delete from ask_history where user_id = :uid and video_id = :vid"),
                {"uid": user_id, "vid": video_id},
            )
        return row is not None  # users_videos 행 없었으면 False(멱등)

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
