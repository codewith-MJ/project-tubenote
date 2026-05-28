"""Postgres 어댑터 계약 테스트 — 실제 로컬 Supabase 로 포트 시그니처·ActiveJobExists 검증.

핵심: 부분 UNIQUE 인덱스(indexing_jobs_active_video_uq) 충돌 시 두 번째 create 가
ActiveJobExists 로 변환되는지(동시 등록 → 202 공유의 DB 레벨 보증).
"""

from collections.abc import Callable

import pytest
from sqlalchemy import Engine, text

from adapters.postgres.job_store import PostgresJobStore
from adapters.postgres.library_store import PostgresLibraryStore
from adapters.postgres.video_store import PostgresVideoStore
from ports.job_store import ActiveJobExists

VIDEO_ID = "dQw4w9WgXcQ"
TOTAL_STAGES = 7


def _mark_completed(engine: Engine, video_id: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("update indexing_jobs set status='completed' where video_id=:vid"),
            {"vid": video_id},
        )


# --- VideoStore -------------------------------------------------------------


def test_video_get_returns_none_when_absent(db_engine: Engine) -> None:
    store = PostgresVideoStore(db_engine)
    assert store.get(VIDEO_ID) is None


def test_video_create_then_get_roundtrips_fields(db_engine: Engine) -> None:
    store = PostgresVideoStore(db_engine)
    store.create(VIDEO_ID, "제목", 600)

    video = store.get(VIDEO_ID)
    assert video is not None
    assert video.video_id == VIDEO_ID
    assert video.title == "제목"
    assert video.duration_sec == 600
    assert video.indexed_at is None  # 미인덱싱 기본값


# --- LibraryStore -----------------------------------------------------------


def test_library_add_is_idempotent(db_engine: Engine, make_user: Callable[[], str]) -> None:
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    library = PostgresLibraryStore(db_engine)

    library.add(user_id, VIDEO_ID)
    library.add(user_id, VIDEO_ID)  # 중복 호출 — 충돌 없이 무시(멱등)

    with db_engine.connect() as conn:
        count = conn.execute(
            text("select count(*) from users_videos where user_id=:uid and video_id=:vid"),
            {"uid": user_id, "vid": VIDEO_ID},
        ).scalar_one()
    assert count == 1


def test_library_list_returns_empty_for_user_with_no_videos(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    assert PostgresLibraryStore(db_engine).list_for_user(make_user()) == []


def test_library_list_returns_only_caller_rows_joined_with_video_meta(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """사용자 격리(다른 사용자 row 비노출) + videos join(title·indexed_at 동반) 검증."""
    me = make_user()
    other = make_user()
    videos = PostgresVideoStore(db_engine)
    videos.create("vid_mine_aaa", "내 영상", 600)
    videos.create("vid_other_bb", "남의 영상", 600)
    library = PostgresLibraryStore(db_engine)
    library.add(me, "vid_mine_aaa")
    library.add(other, "vid_other_bb")

    items = library.list_for_user(me)

    assert len(items) == 1
    assert items[0].video_id == "vid_mine_aaa"
    assert items[0].title == "내 영상"
    assert items[0].indexed_at is None  # 미인덱싱이어도 라이브러리엔 보임
    assert items[0].added_at is not None


def test_library_list_orders_by_added_at_desc(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    user_id = make_user()
    videos = PostgresVideoStore(db_engine)
    videos.create("vid_first_aa", "먼저 담은 영상", 600)
    videos.create("vid_second_a", "나중에 담은 영상", 600)
    library = PostgresLibraryStore(db_engine)
    # added_at default=now() 이므로 명시적으로 시간차를 둔 row 를 직접 insert (now() 충돌 회피).
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "insert into users_videos (user_id, video_id, added_at) values "
                "(:uid, 'vid_first_aa', now() - interval '1 hour'),"
                "(:uid, 'vid_second_a', now())"
            ),
            {"uid": user_id},
        )

    items = library.list_for_user(user_id)

    assert [item.video_id for item in items] == ["vid_second_a", "vid_first_aa"]


# --- JobStore ---------------------------------------------------------------


def test_job_create_returns_pending_job(db_engine: Engine, make_user: Callable[[], str]) -> None:
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    jobs = PostgresJobStore(db_engine)

    job = jobs.create(user_id, VIDEO_ID, TOTAL_STAGES)

    assert job.video_id == VIDEO_ID
    assert job.user_id == user_id
    assert job.status == "pending"
    assert job.job_id  # uuid 문자열


def test_find_running_returns_none_when_no_active_job(db_engine: Engine) -> None:
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    assert PostgresJobStore(db_engine).find_running_by_video(VIDEO_ID) is None


def test_find_running_returns_active_job_of_any_user(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    owner = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    jobs = PostgresJobStore(db_engine)
    created = jobs.create(owner, VIDEO_ID, TOTAL_STAGES)

    # 타 사용자도 진행 중 job 을 조회할 수 있어야 함(202 공유, service_role RLS 우회).
    found = jobs.find_running_by_video(VIDEO_ID)
    assert found is not None
    assert found.job_id == created.job_id
    assert found.user_id == owner


def test_find_running_ignores_completed_job(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    jobs = PostgresJobStore(db_engine)
    jobs.create(user_id, VIDEO_ID, TOTAL_STAGES)
    _mark_completed(db_engine, VIDEO_ID)  # pending|running 만 active

    assert jobs.find_running_by_video(VIDEO_ID) is None


def test_second_active_create_raises_active_job_exists(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """핵심: 부분 UNIQUE 충돌 → ActiveJobExists (다른 무결성 위반 아님)."""
    first_user = make_user()
    second_user = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    jobs = PostgresJobStore(db_engine)
    jobs.create(first_user, VIDEO_ID, TOTAL_STAGES)

    with pytest.raises(ActiveJobExists) as exc_info:
        jobs.create(second_user, VIDEO_ID, TOTAL_STAGES)
    assert exc_info.value.video_id == VIDEO_ID


def test_create_allowed_after_previous_job_completed(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    jobs = PostgresJobStore(db_engine)
    jobs.create(user_id, VIDEO_ID, TOTAL_STAGES)
    _mark_completed(db_engine, VIDEO_ID)  # 부분 인덱스에서 빠짐 → 재인덱싱 허용

    reindex = jobs.create(user_id, VIDEO_ID, TOTAL_STAGES)
    assert reindex.status == "pending"


def test_non_unique_integrity_error_is_not_swallowed(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """다른 무결성 위반(FK: 없는 user_id)은 ActiveJobExists 로 변환하지 않고 그대로 전파."""
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    jobs = PostgresJobStore(db_engine)

    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        jobs.create("00000000-0000-0000-0000-000000000000", VIDEO_ID, TOTAL_STAGES)
