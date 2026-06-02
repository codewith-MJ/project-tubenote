"""ChapterStore 의 Postgres 구현 — 글로벌 chapters 테이블.

chapters 는 공개 읽기지만 쓰기는 service_role(=postgres 직접 연결) 이 RLS 를 우회한다.
chapter_index·title·start_sec·end_sec 는 도메인 Chapter 에서 오고, video_id 는 인자로 받는다.
"""

from sqlalchemy import Engine, text

from domain.models import Chapter


class PostgresChapterStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def insert_all(self, video_id: str, chapters: list[Chapter]) -> None:
        # 빈 목록이면 쓸 것이 없음 (도메인이 최소 1개를 보장하므로 정상 흐름엔 없음)
        if not chapters:
            return
        rows = [
            {
                "vid": video_id,
                "idx": c.chapter_index,
                "title": c.title,
                "start": c.start_sec,
                "end": c.end_sec,
            }
            for c in chapters
        ]
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "insert into chapters (video_id, chapter_index, title, start_sec, end_sec) "
                    "values (:vid, :idx, :title, :start, :end)"
                ),
                rows,  # executemany — 단일 트랜잭션에 N행 insert
            )

    def list_for_video(self, video_id: str) -> list[Chapter]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    "select chapter_index, title, start_sec, end_sec from chapters "
                    "where video_id = :vid order by chapter_index"
                ),
                {"vid": video_id},
            ).all()
        return [
            Chapter(
                chapter_index=r.chapter_index,
                title=r.title,
                start_sec=r.start_sec,
                end_sec=r.end_sec,
            )
            for r in rows
        ]
