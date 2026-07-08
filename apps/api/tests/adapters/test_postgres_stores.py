"""Postgres 어댑터 계약 테스트 — 실제 로컬 Supabase 로 포트 시그니처·ActiveJobExists 검증.

핵심: 부분 UNIQUE 인덱스(indexing_jobs_active_video_uq) 충돌 시 두 번째 create 가
ActiveJobExists 로 변환되는지(동시 등록 → 202 공유의 DB 레벨 보증).
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, text

from adapters.postgres.ask_history_store import PostgresAskHistoryStore
from adapters.postgres.chapter_store import PostgresChapterStore
from adapters.postgres.job_store import PostgresJobStore
from adapters.postgres.library_store import PostgresLibraryStore, _derive_status
from adapters.postgres.video_store import PostgresVideoStore
from domain.models import Chapter
from ports.ask_history_store import AskHistoryRecord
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


def test_library_add_returns_true_when_newly_added_false_when_already_present(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """add 반환값으로 신규/기존을 구분(등록 토스트 분기의 DB 레벨 신호)."""
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    library = PostgresLibraryStore(db_engine)

    assert library.add(user_id, VIDEO_ID) is True  # 새로 담음
    assert library.add(user_id, VIDEO_ID) is False  # 이미 있었음(on conflict)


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
    assert items[0].status == "indexing"  # job 없음 → 보수적 indexing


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


# --- LibraryStore status (인덱싱 상태 노출) ---------------------------------
# status 도출은 두 층으로 나눈다: SQL 은 indexed_at·최신 job status 원시값만 조인하고,
# ready/indexing/failed enum 매핑은 순수 함수 _derive_status 가 맡는다(DB 없이 단위 검증).


def test_derive_status_ready_when_indexed() -> None:
    # indexed_at 이 있으면 최신 job status 와 무관하게 ready (완료된 인덱스가 우선).
    assert _derive_status(datetime.now(UTC), None) == "ready"
    assert _derive_status(datetime.now(UTC), "failed") == "ready"


def test_derive_status_failed_when_latest_job_failed() -> None:
    assert _derive_status(None, "failed") == "failed"


def test_derive_status_indexing_when_active_or_no_job() -> None:
    assert _derive_status(None, "running") == "indexing"
    assert _derive_status(None, "pending") == "indexing"
    assert _derive_status(None, None) == "indexing"  # job 없음 → 보수적 indexing


def test_library_list_status_ready_when_video_indexed(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    user_id = make_user()
    videos = PostgresVideoStore(db_engine)
    videos.create(VIDEO_ID, "제목", 600)
    videos.mark_indexed(VIDEO_ID)
    library = PostgresLibraryStore(db_engine)
    library.add(user_id, VIDEO_ID)

    items = library.list_for_user(user_id)

    assert items[0].status == "ready"


def test_library_list_status_indexing_when_job_running(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    jobs = PostgresJobStore(db_engine)
    job = jobs.create(user_id, VIDEO_ID, TOTAL_STAGES)
    jobs.start_stage(job.job_id, "transcript_fetch", 1)  # pending → running
    library = PostgresLibraryStore(db_engine)
    library.add(user_id, VIDEO_ID)

    items = library.list_for_user(user_id)

    assert items[0].status == "indexing"


def test_library_list_status_failed_when_latest_job_failed(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    jobs = PostgresJobStore(db_engine)
    job = jobs.create(user_id, VIDEO_ID, TOTAL_STAGES)
    jobs.mark_failed(job.job_id, "no_transcript", "자막 없음", retryable=False)
    library = PostgresLibraryStore(db_engine)
    library.add(user_id, VIDEO_ID)

    items = library.list_for_user(user_id)

    assert items[0].status == "failed"


def test_library_list_exposes_latest_job_id_when_job_exists(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """진행 중 항목은 최신 job 의 id 를 함께 노출한다(프론트 전역 SSE 구독에 사용)."""
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    job = PostgresJobStore(db_engine).create(user_id, VIDEO_ID, TOTAL_STAGES)
    library = PostgresLibraryStore(db_engine)
    library.add(user_id, VIDEO_ID)

    items = library.list_for_user(user_id)

    assert items[0].job_id == job.job_id


def test_library_list_job_id_none_when_no_job(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    library = PostgresLibraryStore(db_engine)
    library.add(user_id, VIDEO_ID)

    items = library.list_for_user(user_id)

    assert items[0].job_id is None


def test_library_list_status_reflects_only_latest_job(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """과거 실패 후 재인덱싱(더 최근 running job) → 최신 job 기준으로 indexing."""
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    library = PostgresLibraryStore(db_engine)
    library.add(user_id, VIDEO_ID)
    # 과거 failed + 더 최근 running 을 명시적 created_at 으로 삽입(now() 동시각 충돌 회피).
    # failed 는 active 아님 → 부분 UNIQUE 인덱스(active 1개) 위반 없음.
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "insert into indexing_jobs (user_id, video_id, status, total_stages, created_at) "
                "values (:uid, :vid, 'failed', :ts, now() - interval '1 hour'),"
                "(:uid, :vid, 'running', :ts, now())"
            ),
            {"uid": user_id, "vid": VIDEO_ID, "ts": TOTAL_STAGES},
        )

    items = library.list_for_user(user_id)

    assert items[0].status == "indexing"


def test_library_contains_true_when_owned(db_engine: Engine, make_user: Callable[[], str]) -> None:
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    library = PostgresLibraryStore(db_engine)
    library.add(user_id, VIDEO_ID)

    assert library.contains(user_id, VIDEO_ID) is True


def test_library_contains_false_when_not_owned(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    # 영상은 존재하지만 사용자가 담지 않음
    assert PostgresLibraryStore(db_engine).contains(user_id, VIDEO_ID) is False


def test_library_contains_false_for_other_users_video(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """다른 사용자가 담은 영상은 내게 보유로 잡히지 않는다(사용자 격리)."""
    me = make_user()
    other = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    library = PostgresLibraryStore(db_engine)
    library.add(other, VIDEO_ID)

    assert library.contains(me, VIDEO_ID) is False


def test_library_remove_returns_true_when_present_false_when_absent(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """remove 반환값으로 실삭제/이미없음을 구분(멱등). 제거 후 재등록도 막지 않는다."""
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    library = PostgresLibraryStore(db_engine)
    library.add(user_id, VIDEO_ID)

    assert library.remove(user_id, VIDEO_ID) is True  # 있던 영상 삭제
    assert library.remove(user_id, VIDEO_ID) is False  # 이미 없음(멱등)
    assert library.add(user_id, VIDEO_ID) is True  # 재등록 복원 가능


def test_library_remove_deletes_only_caller_row(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """같은 영상을 둘 다 담아도 내 remove 가 남의 보유를 지우지 않는다(사용자 격리)."""
    me = make_user()
    other = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    library = PostgresLibraryStore(db_engine)
    library.add(me, VIDEO_ID)
    library.add(other, VIDEO_ID)

    library.remove(me, VIDEO_ID)

    assert library.contains(me, VIDEO_ID) is False
    assert library.contains(other, VIDEO_ID) is True


def test_library_remove_purges_callers_ask_history_keeps_global_video(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """라이브러리 제거 = 본인 ask_history 도 함께 삭제(흔적 제거) — 단 전역 videos 는 유지."""
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    library = PostgresLibraryStore(db_engine)
    library.add(user_id, VIDEO_ID)
    history = PostgresAskHistoryStore(db_engine)
    _save_ask(history, user_id, VIDEO_ID)

    library.remove(user_id, VIDEO_ID)

    # GET /ask/history 가 빈 목록을 반환함을 backing 메서드로 검증(본인 기록 삭제)
    assert history.list_by_video(user_id, VIDEO_ID, 20).records == []
    with db_engine.connect() as conn:
        video_alive = conn.execute(
            text("select 1 from videos where video_id=:vid"), {"vid": VIDEO_ID}
        ).first()
    assert video_alive is not None  # 전역 영상은 유지


def test_library_remove_keeps_other_users_ask_history(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """내 제거는 내 흔적만 지운다 — 같은 영상에 대한 다른 사용자의 ask_history·보유는 유지."""
    me = make_user()
    other = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    library = PostgresLibraryStore(db_engine)
    library.add(me, VIDEO_ID)
    library.add(other, VIDEO_ID)
    history = PostgresAskHistoryStore(db_engine)
    _save_ask(history, me, VIDEO_ID)
    _save_ask(history, other, VIDEO_ID)

    library.remove(me, VIDEO_ID)

    assert history.list_by_video(me, VIDEO_ID, 20).records == []  # 내 기록은 삭제
    assert len(history.list_by_video(other, VIDEO_ID, 20).records) == 1  # 남의 기록은 유지
    assert library.contains(other, VIDEO_ID) is True  # 남의 보유도 유지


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


# --- JobStore: 영상별 최신 job 조회 (#5 새로고침 후 완료·실패 복구) -------------


def test_find_latest_returns_none_when_no_job(db_engine: Engine) -> None:
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    assert PostgresJobStore(db_engine).find_latest_by_video(VIDEO_ID) is None


def test_find_latest_returns_completed_job(db_engine: Engine, make_user: Callable[[], str]) -> None:
    # find_running 은 None 이지만, 새로고침 후 완료 표시를 위해 최신 job 을 봐야 함.
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    jobs = PostgresJobStore(db_engine)
    created = jobs.create(user_id, VIDEO_ID, TOTAL_STAGES)
    _mark_completed(db_engine, VIDEO_ID)

    found = jobs.find_latest_by_video(VIDEO_ID)
    assert found is not None
    assert found.job_id == created.job_id
    assert found.status == "completed"


def test_find_latest_returns_failed_job(db_engine: Engine, make_user: Callable[[], str]) -> None:
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    jobs = PostgresJobStore(db_engine)
    created = jobs.create(user_id, VIDEO_ID, TOTAL_STAGES)
    jobs.mark_failed(created.job_id, "no_transcript", "자막을 찾을 수 없음", retryable=False)

    found = jobs.find_latest_by_video(VIDEO_ID)
    assert found is not None
    assert found.job_id == created.job_id
    assert found.status == "failed"
    assert found.error == {
        "error_code": "no_transcript",
        "message": "자막을 찾을 수 없음",
        "retryable": False,
    }


def test_find_latest_returns_most_recent_of_multiple_jobs(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    # 재인덱싱 등으로 한 영상에 job 이 여러 개 쌓이면 created_at 최신 1개만.
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    jobs = PostgresJobStore(db_engine)
    older = jobs.create(user_id, VIDEO_ID, TOTAL_STAGES)
    _mark_completed(db_engine, VIDEO_ID)  # 이전 active job 을 비워 부분 UNIQUE 충돌 회피
    newer = jobs.create(user_id, VIDEO_ID, TOTAL_STAGES)

    found = jobs.find_latest_by_video(VIDEO_ID)
    assert found is not None
    assert found.job_id == newer.job_id
    assert found.job_id != older.job_id


# --- JobStore: 진행 상태 전이 (#5 IndexingPipeline) ---------------------------


def _create_job(db_engine: Engine, user_id: str) -> str:
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    return PostgresJobStore(db_engine).create(user_id, VIDEO_ID, TOTAL_STAGES).job_id


def test_get_returns_none_when_job_absent(db_engine: Engine) -> None:
    assert PostgresJobStore(db_engine).get("00000000-0000-0000-0000-000000000000") is None


def test_get_returns_full_state_of_pending_job(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    jobs = PostgresJobStore(db_engine)
    job_id = _create_job(db_engine, make_user())

    job = jobs.get(job_id)
    assert job is not None
    assert job.status == "pending"
    assert job.stage is None
    assert job.stage_index == 0  # 대기 중 기본값
    assert job.total_stages == TOTAL_STAGES
    assert job.error is None


def test_start_stage_sets_running_and_stage(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    jobs = PostgresJobStore(db_engine)
    job_id = _create_job(db_engine, make_user())

    jobs.start_stage(job_id, "transcript_fetch", 1)

    job = jobs.get(job_id)
    assert job is not None
    assert job.status == "running"  # 첫 Stage 진입 시 pending → running
    assert job.stage == "transcript_fetch"
    assert job.stage_index == 1


def test_mark_completed_sets_status(db_engine: Engine, make_user: Callable[[], str]) -> None:
    jobs = PostgresJobStore(db_engine)
    job_id = _create_job(db_engine, make_user())
    jobs.start_stage(job_id, "chunking", 3)

    jobs.mark_completed(job_id)

    job = jobs.get(job_id)
    assert job is not None
    assert job.status == "completed"


def test_mark_failed_records_error_jsonb(db_engine: Engine, make_user: Callable[[], str]) -> None:
    jobs = PostgresJobStore(db_engine)
    job_id = _create_job(db_engine, make_user())
    jobs.start_stage(job_id, "transcript_fetch", 1)

    jobs.mark_failed(job_id, "no_transcript", "자막을 찾을 수 없음", retryable=False)

    job = jobs.get(job_id)
    assert job is not None
    assert job.status == "failed"
    assert job.error == {
        "error_code": "no_transcript",
        "message": "자막을 찾을 수 없음",
        "retryable": False,
    }


# --- VideoStore: 인덱싱 완료 표시 (#5) ---------------------------------------


def test_mark_indexed_sets_indexed_at(db_engine: Engine) -> None:
    store = PostgresVideoStore(db_engine)
    store.create(VIDEO_ID, "제목", 600)
    assert store.get(VIDEO_ID).indexed_at is None  # type: ignore[union-attr]

    store.mark_indexed(VIDEO_ID)

    video = store.get(VIDEO_ID)
    assert video is not None
    assert video.indexed_at is not None  # 완료 표시 → register 가 200(already_indexed)로 분기


# --- ChapterStore: Stage 2 산출 저장 (#5) ------------------------------------


def test_insert_all_persists_chapters_in_order(db_engine: Engine) -> None:
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    store = PostgresChapterStore(db_engine)
    chapters = [
        Chapter(chapter_index=0, title="인트로", start_sec=0, end_sec=120),
        Chapter(chapter_index=1, title="본론", start_sec=120, end_sec=600),
    ]

    store.insert_all(VIDEO_ID, chapters)

    with db_engine.connect() as conn:
        rows = conn.execute(
            text(
                "select chapter_index, title, start_sec, end_sec from chapters "
                "where video_id = :vid order by chapter_index"
            ),
            {"vid": VIDEO_ID},
        ).all()
    assert [(r.chapter_index, r.title, r.start_sec, r.end_sec) for r in rows] == [
        (0, "인트로", 0, 120),
        (1, "본론", 120, 600),
    ]


def test_insert_all_with_empty_list_writes_nothing(db_engine: Engine) -> None:
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    PostgresChapterStore(db_engine).insert_all(VIDEO_ID, [])

    with db_engine.connect() as conn:
        count = conn.execute(
            text("select count(*) from chapters where video_id = :vid"),
            {"vid": VIDEO_ID},
        ).scalar_one()
    assert count == 0


def test_list_for_video_returns_empty_when_no_chapters(db_engine: Engine) -> None:
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    assert PostgresChapterStore(db_engine).list_for_video(VIDEO_ID) == []


def test_list_for_video_roundtrips_chapters_in_index_order(db_engine: Engine) -> None:
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    store = PostgresChapterStore(db_engine)
    # 일부러 역순으로 insert → 조회가 chapter_index 오름차순으로 정렬하는지 검증.
    store.insert_all(
        VIDEO_ID,
        [
            Chapter(chapter_index=1, title="본론", start_sec=120, end_sec=600),
            Chapter(chapter_index=0, title="인트로", start_sec=0, end_sec=120),
        ],
    )

    chapters = store.list_for_video(VIDEO_ID)

    assert chapters == [
        Chapter(chapter_index=0, title="인트로", start_sec=0, end_sec=120),
        Chapter(chapter_index=1, title="본론", start_sec=120, end_sec=600),
    ]


# --- AskHistoryStore --------------------------------------------------------


def test_ask_history_save_persists_success_row(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """성공 row 저장 — uuid 문자열 바인딩·citations jsonb 왕복을 실 DB 로 검증."""
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    ask_id = str(uuid.uuid4())
    citations = [{"chunk_id": "c1", "quote": "인용", "anchor_sec": 18}]
    PostgresAskHistoryStore(db_engine).save(
        AskHistoryRecord(
            ask_id=ask_id,
            user_id=user_id,
            video_id=VIDEO_ID,
            query="질문",
            answer="답변 [00:18]",
            citations=citations,
            route="factual",
            latency_ms=42,
            error_code=None,
        )
    )

    with db_engine.connect() as conn:
        row = conn.execute(
            text(
                "select user_id, video_id, query, answer, citations, route, latency_ms, error_code "
                "from ask_history where ask_id = :id"
            ),
            {"id": ask_id},
        ).one()
    assert str(row.user_id) == user_id
    assert row.video_id == VIDEO_ID
    assert row.query == "질문"
    assert row.answer == "답변 [00:18]"
    assert row.citations == citations  # jsonb → 파이썬 list/dict 로 왕복
    assert row.route == "factual"
    assert row.latency_ms == 42
    assert row.error_code is None


def test_ask_history_save_persists_error_row_with_nulls(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """인프라오류 row — answer/citations/route 가 SQL NULL 로 들어가는지 검증."""
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    ask_id = str(uuid.uuid4())
    PostgresAskHistoryStore(db_engine).save(
        AskHistoryRecord(
            ask_id=ask_id,
            user_id=user_id,
            video_id=VIDEO_ID,
            query="질문",
            answer=None,
            citations=None,
            route=None,
            latency_ms=10,
            error_code="internal_error",
        )
    )

    with db_engine.connect() as conn:
        row = conn.execute(
            text("select answer, citations, route, error_code from ask_history where ask_id = :id"),
            {"id": ask_id},
        ).one()
    assert row.answer is None
    assert row.citations is None
    assert row.route is None
    assert row.error_code == "internal_error"


def _set_created_at(engine: Engine, ask_id: str, ts: datetime) -> None:
    # save() 는 DB default now() 에 맡기므로, 정렬 검증용으로 알려진 시각을 직접 박는다
    # (같은 ms now() 충돌로 인한 DESC 정렬 flaky 회피).
    with engine.begin() as conn:
        conn.execute(
            text("update ask_history set created_at = :ts where ask_id = :id"),
            {"ts": ts, "id": ask_id},
        )


def _save_ask(
    store: PostgresAskHistoryStore,
    user_id: str,
    video_id: str,
    *,
    query: str = "질문",
    citations: list[dict[str, object]] | None = None,
) -> str:
    ask_id = str(uuid.uuid4())
    store.save(
        AskHistoryRecord(
            ask_id=ask_id,
            user_id=user_id,
            video_id=video_id,
            query=query,
            answer="답변",
            citations=citations,
            route="factual",
            latency_ms=10,
            error_code=None,
        )
    )
    return ask_id


def test_ask_history_list_by_video_returns_rows_newest_first(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """본인·해당 영상 기록을 created_at DESC 로, 답변 전문·근거·created_at 포함해 반환."""
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    store = PostgresAskHistoryStore(db_engine)
    citations = [{"chunk_id": "c1", "quote": "인용", "anchor_sec": 18}]
    older = _save_ask(store, user_id, VIDEO_ID, query="첫 질문", citations=citations)
    newer = _save_ask(store, user_id, VIDEO_ID, query="둘째 질문")
    _set_created_at(db_engine, older, datetime(2026, 6, 18, 10, 0, tzinfo=UTC))
    _set_created_at(db_engine, newer, datetime(2026, 6, 18, 11, 0, tzinfo=UTC))

    page = store.list_by_video(user_id, VIDEO_ID, 100)

    rows = page.records
    assert [r.ask_id for r in rows] == [newer, older]  # created_at DESC
    assert page.next_cursor is None  # 2건뿐이라 더 없음
    top = rows[0]
    assert top.query == "둘째 질문"
    assert top.answer == "답변"
    assert top.created_at == datetime(2026, 6, 18, 11, 0, tzinfo=UTC)
    assert rows[1].citations == citations  # jsonb → list/dict 왕복


def test_ask_history_round_trip_fallback_fields(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """fallback 발동 형상(route 교정 + original_route + 래치) 저장→조회 왕복 검증.

    어댑터 INSERT·SELECT·row→DTO 매핑 전 경로를 실 DB 로 통과시킨다.
    """
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    store = PostgresAskHistoryStore(db_engine)
    store.save(
        AskHistoryRecord(
            ask_id=str(uuid.uuid4()),
            user_id=user_id,
            video_id=VIDEO_ID,
            query="질문",
            answer="답변",
            citations=None,
            route="factual",  # fallback 으로 교정된 실제 경로
            latency_ms=42,
            error_code=None,
            original_route="overview",  # 라우터 원 분류
            fallback_used=True,
        )
    )

    record = store.list_by_video(user_id, VIDEO_ID, 100).records[0]

    assert record.route == "factual"
    assert record.original_route == "overview"
    assert record.fallback_used is True


def test_ask_history_round_trip_defaults(db_engine: Engine, make_user: Callable[[], str]) -> None:
    """fallback 필드 미지정 저장 → 조회 시 original_route=None·fallback_used=False 왕복."""
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    store = PostgresAskHistoryStore(db_engine)
    store.save(
        AskHistoryRecord(
            ask_id=str(uuid.uuid4()),
            user_id=user_id,
            video_id=VIDEO_ID,
            query="질문",
            answer="답변",
            citations=None,
            route="factual",
            latency_ms=10,
            error_code=None,
        )
    )

    record = store.list_by_video(user_id, VIDEO_ID, 100).records[0]

    assert record.original_route is None
    assert record.fallback_used is False


def test_ask_history_list_by_video_respects_limit(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    store = PostgresAskHistoryStore(db_engine)
    ids = []
    for i in range(3):
        ask_id = _save_ask(store, user_id, VIDEO_ID, query=f"q{i}")
        _set_created_at(db_engine, ask_id, datetime(2026, 6, 18, 10, i, tzinfo=UTC))
        ids.append(ask_id)

    page = store.list_by_video(user_id, VIDEO_ID, 2)

    assert [r.ask_id for r in page.records] == [ids[2], ids[1]]  # 최신 2건만
    assert page.next_cursor is not None  # 더 남았으니 커서 발급
    assert page.next_cursor.ask_id == ids[1]  # 마지막 반환 행 기준


def test_ask_history_list_by_video_excludes_other_users_and_videos(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    owner = make_user()
    other = make_user()
    other_video = "otherVid001"
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    PostgresVideoStore(db_engine).create(other_video, "다른 영상", 600)
    store = PostgresAskHistoryStore(db_engine)
    mine = _save_ask(store, owner, VIDEO_ID, query="내 질문")
    _save_ask(store, other, VIDEO_ID, query="남의 질문")  # 다른 사용자·같은 영상
    _save_ask(store, owner, other_video, query="다른 영상 질문")  # 같은 사용자·다른 영상

    page = store.list_by_video(owner, VIDEO_ID, 100)

    assert [r.ask_id for r in page.records] == [mine]


def test_ask_history_list_by_video_returns_empty_when_none(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    user_id = make_user()
    store = PostgresAskHistoryStore(db_engine)
    page = store.list_by_video(user_id, VIDEO_ID, 100)
    assert page.records == []
    assert page.next_cursor is None


def test_ask_history_list_by_video_cursor_traverses_all_without_gaps(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """next_cursor 로 묶음을 이어 받으면 전체를 끊김·중복 없이 최신순으로 순회하고, 끝에서 None."""
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    store = PostgresAskHistoryStore(db_engine)
    newest_first: list[str] = []
    for i in range(5):
        ask_id = _save_ask(store, user_id, VIDEO_ID, query=f"q{i}")
        _set_created_at(db_engine, ask_id, datetime(2026, 6, 18, 10, i, tzinfo=UTC))
        newest_first.insert(0, ask_id)  # i 가 클수록 최신 → 앞쪽

    seen: list[str] = []
    cursor = None
    pages = 0
    while True:
        page = store.list_by_video(user_id, VIDEO_ID, 2, cursor)
        seen.extend(r.ask_id for r in page.records)
        pages += 1
        cursor = page.next_cursor
        if cursor is None:
            break

    assert seen == newest_first  # 최신순, 누락·중복 없음
    assert len(set(seen)) == len(seen)
    assert pages == 3  # 2 + 2 + 1, 마지막 묶음 next_cursor=None


def test_ask_history_list_by_video_tiebreaks_on_equal_created_at(
    db_engine: Engine, make_user: Callable[[], str]
) -> None:
    """created_at 이 모두 동률이어도 ask_id 타이브레이크로 누락·중복 없이 전부 순회한다."""
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "제목", 600)
    store = PostgresAskHistoryStore(db_engine)
    same_ts = datetime(2026, 6, 18, 10, 0, tzinfo=UTC)
    ids = set()
    for i in range(4):
        ask_id = _save_ask(store, user_id, VIDEO_ID, query=f"q{i}")
        _set_created_at(db_engine, ask_id, same_ts)  # 전부 같은 시각
        ids.add(ask_id)

    seen: list[str] = []
    cursor = None
    while True:
        page = store.list_by_video(user_id, VIDEO_ID, 2, cursor)
        seen.extend(r.ask_id for r in page.records)
        cursor = page.next_cursor
        if cursor is None:
            break

    assert set(seen) == ids  # 4건 전부
    assert len(seen) == 4  # 중복 없음
