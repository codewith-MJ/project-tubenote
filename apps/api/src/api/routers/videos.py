"""POST /videos — URL 등록 + 3-state 응답 + 도메인 예외 HTTP 매핑.

서비스 결과 플래그(already_indexed·already_indexing) → status code 분기:
  - already_indexed=True            → 200 (이미 인덱싱 완료, job_id null)
  - already_indexing=True           → 202 (진행 중 job 공유)
  - 둘 다 False                     → 201 (신규)

도메인 예외 → status code:
  - InvalidYouTubeUrlError          → 400 invalid_url
  - VideoTooLongError               → 422 video_too_long
  - MetadataUnavailableError        → 422 metadata_unavailable (라이브·예정 등)
"""

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status

from api.auth.dependencies import get_current_user
from api.dependencies import (
    get_chapter_store,
    get_indexing_worker,
    get_job_store,
    get_library_store,
    get_register_video_service,
    get_video_store,
)
from api.schemas.videos import (
    ChapterResponse,
    LibraryItemResponse,
    RegisterVideoRequest,
    RegisterVideoResponse,
    VideoDetailResponse,
    VideoJobInfo,
)
from application.register_video_service import RegisterVideoService, VideoTooLongError
from domain.url_parsing import InvalidYouTubeUrlError
from ports.chapter_store import ChapterStore
from ports.job_store import JobStore
from ports.library_store import LibraryStore
from ports.transcript_source import MetadataUnavailableError
from ports.video_store import VideoStore

router = APIRouter()


def _error_detail(code: str, message: str) -> dict[str, Any]:
    return {"error_code": code, "message": message, "retryable": False}


@router.post("/videos", response_model=RegisterVideoResponse)
def register_video(
    body: RegisterVideoRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    service: Annotated[RegisterVideoService, Depends(get_register_video_service)],
    worker: Annotated[Callable[[str, str], None], Depends(get_indexing_worker)],
) -> RegisterVideoResponse:
    try:
        result = service.register(user["sub"], body.url)
    except InvalidYouTubeUrlError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_error_detail("invalid_url", "Invalid YouTube URL."),
        ) from exc
    except VideoTooLongError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=_error_detail(
                "video_too_long",
                f"Video duration {exc.duration_sec}s exceeds the 90-minute limit.",
            ),
        ) from exc
    except MetadataUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=_error_detail(
                "metadata_unavailable",
                "Video metadata is unavailable (live or upcoming streams are not supported).",
            ),
        ) from exc

    if result.already_indexed:
        response.status_code = status.HTTP_200_OK
    elif result.already_indexing:
        response.status_code = status.HTTP_202_ACCEPTED
    else:
        response.status_code = status.HTTP_201_CREATED
        # 새 job 만 인덱싱 워커로 enqueue. 200(완료)·202(진행 중 공유)는 재실행 금지.
        if result.job_id is not None:
            background_tasks.add_task(worker, result.job_id, result.video_id)

    return RegisterVideoResponse(
        video_id=result.video_id,
        job_id=result.job_id,
        already_indexed=result.already_indexed,
        already_indexing=result.already_indexing,
        newly_added=result.newly_added,
    )


@router.get("/videos/{video_id}", response_model=VideoDetailResponse)
def get_video_detail(
    video_id: str,
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    video_store: Annotated[VideoStore, Depends(get_video_store)],
    chapter_store: Annotated[ChapterStore, Depends(get_chapter_store)],
    job_store: Annotated[JobStore, Depends(get_job_store)],
) -> VideoDetailResponse:
    video = video_store.get(video_id)
    if video is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=_error_detail("video_not_found", "Video not found."),
        )
    # 진행 중·실패 후 새로고침에도 상태 복구되도록 상태 무관 최신 job 을 함께 싣는다.
    job = job_store.find_latest_by_video(video_id)
    return VideoDetailResponse(
        video_id=video.video_id,
        title=video.title,
        duration_sec=video.duration_sec,
        indexed_at=video.indexed_at,
        chapters=[
            ChapterResponse(
                chapter_index=chapter.chapter_index,
                title=chapter.title,
                start_sec=chapter.start_sec,
                end_sec=chapter.end_sec,
            )
            for chapter in chapter_store.list_for_video(video_id)
        ],
        job=None
        if job is None
        else VideoJobInfo(
            job_id=job.job_id,
            status=job.status,
            stage=job.stage,
            stage_index=job.stage_index,
            total_stages=job.total_stages,
            error=job.error,
        ),
    )


@router.get("/videos", response_model=list[LibraryItemResponse])
def list_library(
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    library: Annotated[LibraryStore, Depends(get_library_store)],
) -> list[LibraryItemResponse]:
    items = library.list_for_user(user["sub"])
    return [
        LibraryItemResponse(
            video_id=item.video_id,
            title=item.title,
            indexed_at=item.indexed_at,
            added_at=item.added_at,
        )
        for item in items
    ]


@router.delete("/videos/{video_id}/library", status_code=status.HTTP_204_NO_CONTENT)
def remove_from_library(
    video_id: str,
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    library: Annotated[LibraryStore, Depends(get_library_store)],
) -> None:
    # 멱등: 담겨 있지 않았어도(다른 탭에서 이미 뺌·중복 클릭) 반환값과 무관히 204.
    # users_videos 행 + 해당 사용자의 그 영상 ask_history 를 함께 삭제(내 흔적 제거).
    # 전역 videos·다른 사용자 데이터는 유지.
    library.remove(user["sub"], video_id)
