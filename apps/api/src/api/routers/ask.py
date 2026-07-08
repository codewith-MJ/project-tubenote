"""POST /ask — 질문에 대한 답변을 SSE 로 스트리밍하는 엔드포인트.

흐름:
1. 동기 가드(스트리밍 시작 전 = 정상 HTTP 상태) — 소유권(404)·미인덱싱(409). 스트림을 열기 전에
   걸러 화면 깜빡임/잘못된 스트림 시작을 막는다.
2. 통과하면 StreamingResponse 로 application.ask_service.ask 를 워커 스레드에서 실행하고,
   emit 콜백으로 흘러나오는 델타를 SSE delta 프레임으로 변환해 흘린다. 종료 시 결과에 따라
   done(성공) 또는 error(no_grounding) 프레임을 보낸다.

ask 는 동기(graph.invoke 로 블로킹)라 별도 스레드에서 돌리고, 델타는 thread-safe 큐로 받아
이벤트 루프를 막지 않는다(jobs.py 의 to_thread+queue 패턴과 동형). graph 실행 중 인프라 예외는
200 이 이미 나간 뒤라 HTTP 상태를 바꿀 수 없으므로 error 프레임으로 명시 전달한다(사일런트 금지 —
민감 정보는 노출하지 않고 일반 메시지만).
"""

import asyncio
import json
import queue
import threading
from collections.abc import AsyncIterator
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from api.auth.dependencies import get_current_user
from api.dependencies import AskService, get_ask_service, get_library_store, get_video_store
from api.errors import ErrorCode, error_body
from api.schemas.ask import AskRequest
from application.ask_service import AskNoGrounding, AskSuccess
from ports.library_store import LibraryStore
from ports.video_store import VideoStore

router = APIRouter()

# 델타 공백이 길면(LLM 첫 토큰까지의 지연 등) keepalive 주석을 흘려 프록시 idle 타임아웃을 막는다.
_HEARTBEAT_SEC = 15.0
# 워커 스레드 종료를 알리는 센티넬(큐에 마지막으로 넣는다).
_SENTINEL = object()

_VIDEO_NOT_FOUND = error_body(ErrorCode.VIDEO_NOT_FOUND, "Video not found.", retryable=False)
_INDEXING_INCOMPLETE = error_body(
    ErrorCode.INDEXING_INCOMPLETE, "Video indexing is not complete.", retryable=True
)


@router.post("/ask")
def ask_endpoint(
    body: AskRequest,
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    library: Annotated[LibraryStore, Depends(get_library_store)],
    video_store: Annotated[VideoStore, Depends(get_video_store)],
    service: Annotated[AskService, Depends(get_ask_service)],
) -> StreamingResponse:
    user_id = user["sub"]
    # 소유권 우선(존재 노출 최소화) — 담지 않은 영상은 존재 여부와 무관히 404.
    if not library.contains(user_id, body.video_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=_VIDEO_NOT_FOUND)
    video = video_store.get(body.video_id)
    if video is None or video.indexed_at is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=_INDEXING_INCOMPLETE)
    return StreamingResponse(
        _event_stream(service, user_id, body.video_id, body.query),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _terminal_frame(result: AskSuccess | AskNoGrounding) -> str:
    if isinstance(result, AskNoGrounding):
        return _format_sse(
            "error",
            error_body(
                result.error_code,
                "No grounded answer could be produced.",
                retryable=result.retryable,
            ),
        )
    return _format_sse(
        "done",
        {
            "ask_id": result.ask_id,  # 저장된 ask_history row 식별자(FE 히스토리 매핑·재현용)
            "route": result.route,
            "citations": [asdict(c) for c in result.citations],
            "latency_ms": result.latency_ms,
            "reranker_used": result.reranker_used,
            # fallback(overview→factual, #62) 노출 — 미발동이면 null/false(키는 항상 존재).
            "original_route": result.original_route,
            "fallback_used": result.fallback_used,
        },
    )


async def _event_stream(
    service: AskService,
    user_id: str,
    video_id: str,
    query: str,
) -> AsyncIterator[str]:
    q: queue.Queue[Any] = queue.Queue()
    holder: dict[str, Any] = {}

    def run() -> None:
        try:
            holder["result"] = service(
                user_id, video_id, query, emit=lambda text: q.put(("delta", text))
            )
        except Exception as exc:  # transport 경계: 인프라 예외도 error 프레임으로 명시 전달
            holder["error"] = exc
        finally:
            q.put(_SENTINEL)

    worker = threading.Thread(target=run)
    worker.start()
    try:
        while True:
            try:
                item = await asyncio.to_thread(q.get, True, _HEARTBEAT_SEC)
            except queue.Empty:
                yield ": keepalive\n\n"
                continue
            if item is _SENTINEL:
                break
            _, text = item
            yield _format_sse("delta", {"text": text})
        if "error" in holder:
            yield _format_sse(
                "error",
                error_body(
                    ErrorCode.INTERNAL_ERROR, "Failed to generate an answer.", retryable=True
                ),
            )
        else:
            yield _terminal_frame(holder["result"])
    finally:
        await asyncio.to_thread(worker.join)
