"""VideoStore 의 Postgres 구현 — 글로벌 videos 테이블.

videos 는 공개 읽기지만 쓰기는 service_role(=postgres 직접 연결) 이 RLS 를 우회한다.
연결당 짧은 트랜잭션으로 체크아웃·즉시 반납(느린 호출에 커넥션을 걸쳐두지 않음).
"""

from sqlalchemy import Engine, text

from ports.video_store import Video


class PostgresVideoStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def get(self, video_id: str) -> Video | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    "select video_id, title, duration_sec, indexed_at "
                    "from videos where video_id = :vid"
                ),
                {"vid": video_id},
            ).one_or_none()
        if row is None:
            return None
        return Video(
            video_id=row.video_id,
            title=row.title,
            duration_sec=row.duration_sec,
            indexed_at=row.indexed_at,
        )

    def create(self, video_id: str, title: str, duration_sec: int) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "insert into videos (video_id, title, duration_sec) values (:vid, :title, :dur)"
                ),
                {"vid": video_id, "title": title, "dur": duration_sec},
            )

    def mark_indexed(self, video_id: str) -> None:
        # 인덱싱 완료 표시. 이후 register 는 200(already_indexed)으로 분기한다.
        with self._engine.begin() as conn:
            conn.execute(
                text("update videos set indexed_at = now() where video_id = :vid"),
                {"vid": video_id},
            )
