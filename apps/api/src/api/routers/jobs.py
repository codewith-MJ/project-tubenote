"""GET /jobs/{job_id} (단건 조회) · GET /jobs/{job_id}/stream (SSE 진행률).

소유자 검사 없음: 한 영상의 진행 중 job 은 1개라 여러 사용자가 같은 job_id 를 공유한다
(202, User Story 14). job_id 는 서버 생성 UUID 라 등록한 사용자만 받는다 — Phase 1 에선
이 점유를 인가로 본다.

SSE 구독 모델(스냅샷 후 라이브):
- 엔드포인트가 먼저 JobStore.get 으로 없으면 404(스트림 시작 전 깔끔히 매핑).
- 제너레이터는 broker.subscribe 를 먼저 등록한 뒤 스냅샷을 다시 읽는다(구독 전에 발행된
  종료 이벤트 유실 방지). 스냅샷이 terminal 이면 종료 이벤트 1건만 보내고 닫고(새로고침·
  뒤늦은 구독이 영원히 매달리지 않도록), 진행 중이면 현재 stage 를 첫 이벤트로 보낸 뒤
  라이브 이벤트를 잇는다.
- 라이브 공백이 길면 스냅샷으로 종료 여부를 재확인해(유실된 종료 이벤트 보완) keepalive.
"""

import asyncio
import json
import queue
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from adapters.progress.broker import InMemoryProgressBroker, Subscription
from api.auth.dependencies import get_current_user
from api.dependencies import get_job_store, get_progress_broker, get_video_store
from api.errors import ErrorCode, error_body
from api.schemas.jobs import JobStatusResponse
from ports.job_store import IndexingJob, JobStore
from ports.progress_publisher import ProgressEvent
from ports.video_store import VideoStore

router = APIRouter()

# 라이브 이벤트 공백 시 종료 여부를 재확인하는 주기(초). keepalive 주석도 이 주기로 흘린다.
_HEARTBEAT_SEC = 15.0
_TERMINAL_STATUSES = frozenset({"completed", "failed"})
_TERMINAL_EVENTS = frozenset({"completed", "error"})

_JOB_NOT_FOUND = error_body(ErrorCode.JOB_NOT_FOUND, "Job not found.", retryable=False)


@router.get("/jobs/{job_id}", response_model=JobStatusResponse)
def get_job_status(
    job_id: str,
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    job_store: Annotated[JobStore, Depends(get_job_store)],
) -> JobStatusResponse:
    job = job_store.get(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_JOB_NOT_FOUND)
    return JobStatusResponse(
        status=job.status,
        stage=job.stage,
        stage_index=job.stage_index,
        total_stages=job.total_stages,
        error=job.error,
    )


@router.get("/jobs/{job_id}/stream")
async def stream_job_progress(
    job_id: str,
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    job_store: Annotated[JobStore, Depends(get_job_store)],
    broker: Annotated[InMemoryProgressBroker, Depends(get_progress_broker)],
    video_store: Annotated[VideoStore, Depends(get_video_store)],
) -> StreamingResponse:
    snapshot = await asyncio.to_thread(job_store.get, job_id)
    if snapshot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_JOB_NOT_FOUND)
    return StreamingResponse(
        _event_stream(job_id, job_store, broker, video_store),
        media_type="text/event-stream",
        # 프록시 버퍼링 방지(SSE 즉시 전달).
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _format_sse(event: ProgressEvent) -> str:
    return f"event: {event.event}\ndata: {json.dumps(event.data, ensure_ascii=False)}\n\n"


def _snapshot_event(job: IndexingJob, indexed_at: str | None) -> ProgressEvent | None:
    """JobStore 현재 상태 → SSE 첫 이벤트. terminal 이면 종료 이벤트, 진행 중이면 현재
    stage 의 stage_started, pending(stage 없음)이면 None(보낼 첫 이벤트 없음).

    completed 의 indexed_at 은 호출자가 videos.indexed_at 에서 읽어 넘긴다(라이브 완료
    이벤트와 동일 정보원)."""
    if job.status == "completed":
        return ProgressEvent("completed", {"job_id": job.job_id, "indexed_at": indexed_at})
    if job.status == "failed":
        return ProgressEvent("error", job.error or {})
    if job.stage is not None:
        return ProgressEvent(
            "stage_started",
            {
                "stage": job.stage,
                "stage_index": job.stage_index,
                "total_stages": job.total_stages,
            },
        )
    return None


async def _completed_indexed_at(job: IndexingJob, video_store: VideoStore) -> str | None:
    """completed job 의 videos.indexed_at(ISO8601)을 읽는다. 그 외 상태면 None.

    DB 접근이라 to_thread 로 이벤트 루프를 막지 않는다."""
    if job.status != "completed":
        return None
    video = await asyncio.to_thread(video_store.get, job.video_id)
    return video.indexed_at.isoformat() if video and video.indexed_at else None


async def _event_stream(
    job_id: str,
    job_store: JobStore,
    broker: InMemoryProgressBroker,
    video_store: VideoStore,
) -> AsyncIterator[str]:
    with broker.subscribe(job_id) as sub:  # 스냅샷보다 먼저 구독해 종료 이벤트 유실 방지
        snapshot = await asyncio.to_thread(job_store.get, job_id)
        if snapshot is None:  # 경합으로 사라졌으면(Phase 1 엔 삭제 없음) 조용히 종료
            return
        initial = _snapshot_event(snapshot, await _completed_indexed_at(snapshot, video_store))
        if initial is not None:
            yield _format_sse(initial)
            if initial.event in _TERMINAL_EVENTS:
                return
        async for chunk in _live(job_id, sub, job_store, video_store):
            yield chunk


async def _live(
    job_id: str,
    sub: Subscription,
    job_store: JobStore,
    video_store: VideoStore,
) -> AsyncIterator[str]:
    while True:
        try:
            event = await asyncio.to_thread(sub.get, _HEARTBEAT_SEC)
        except queue.Empty:
            # 라이브 이벤트 공백 → 스냅샷으로 종료 여부 재확인(유실된 종료 이벤트 보완).
            snapshot = await asyncio.to_thread(job_store.get, job_id)
            if snapshot is not None and snapshot.status in _TERMINAL_STATUSES:
                term = _snapshot_event(snapshot, await _completed_indexed_at(snapshot, video_store))
                if term is not None:
                    yield _format_sse(term)
                return
            yield ": keepalive\n\n"
            continue
        yield _format_sse(event)
        if event.event in _TERMINAL_EVENTS:
            return
