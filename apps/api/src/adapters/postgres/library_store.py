"""LibraryStore 의 Postgres 구현 — 사용자 라이브러리 users_videos.

add 는 멱등(PK on conflict do nothing)이며 신규 추가 여부를 bool 로 반환. remove 는 users_videos 행과
해당 사용자의 그 영상 ask_history 를 한 트랜잭션으로 함께 삭제한다("내 라이브러리에서 제거 = 내 흔적 제거").
list_for_user 는 글로벌 videos 와 join 해서 한 번에 메타까지 반환(라이브러리 화면 N+1 회피).
service_role(postgres) 연결이므로 RLS 우회 — 사용자 격리는 WHERE user_id=:uid 로 명시적으로 보장한다.
"""

from datetime import datetime

from sqlalchemy import Engine, text

from ports.library_store import LibraryItem, LibraryStatus


def _derive_status(indexed_at: datetime | None, latest_job_status: str | None) -> LibraryStatus:
    """라이브러리 항목의 사용자 노출 상태를 도출한다.

    indexed_at 이 있으면 완료된 인덱스가 있는 것이므로 최신 job status 와 무관하게 ready
    (재인덱싱 중 실패해도 기존 인덱스로 질문 가능 — 단 Phase 1 엔 완료 후 재인덱싱 경로 없음).
    미완료면 최신 job 이 failed 일 때만 failed, 그 외(pending|running|job 없음)는 진행 중으로 본다.
    SQL 조인이 원시값을 가져오고 enum 매핑만 이 순수 함수가 맡아 DB 없이 단위 검증한다.
    """
    if indexed_at is not None:
        return "ready"
    if latest_job_status == "failed":
        return "failed"
    return "indexing"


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
        # 영상별 전역 최신 job(상태 무관) 1개를 LATERAL 로 붙여 status 도출 재료를 함께 가져온다.
        # 전역(user 무관)인 이유: videos·indexed_at 이 전역이고 상세 페이지·find_latest_by_video
        # 도 전역 최신 job 을 노출 → user 스코프하면 상세 화면과 status 가 어긋난다.
        with self._engine.connect() as conn:
            rows = conn.execute(
                text(
                    "select v.video_id, v.title, v.indexed_at, uv.added_at, "
                    "       j.status as latest_job_status, j.job_id as latest_job_id "
                    "from users_videos uv "
                    "join videos v on v.video_id = uv.video_id "
                    "left join lateral ("
                    "    select status, job_id from indexing_jobs ij "
                    "    where ij.video_id = v.video_id "
                    "    order by ij.created_at desc limit 1"
                    ") j on true "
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
                status=_derive_status(row.indexed_at, row.latest_job_status),
                # DB uuid → 포트 계약(str). job 없으면 None.
                job_id=str(row.latest_job_id) if row.latest_job_id is not None else None,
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
