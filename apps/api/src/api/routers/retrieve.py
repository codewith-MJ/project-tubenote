"""POST /retrieve — dense+sparse 융합 검색 결과를 원점수와 함께 반환하는 내부 디버그 엔드포인트.

# TODO(#7): 내부 디버그 전용 — #7 머지 시 비공개 또는 admin only로 잠금

retrieve 품질을 눈으로 확인하기 위한 것이라 인증된 사용자 누구에게나 열려 있다. #7(Ask
그래프) 머지 시 비공개 또는 admin only 로 잠근다. 미인덱싱 영상은 BM25 인메모리 인덱스도
없고 dense 적재도 없어 검색이 무의미하므로 404 로 막는다(빈 결과 위장 금지 — 루트 절대 규칙).
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status

from api.auth.dependencies import get_current_user
from api.dependencies import RetrieveService, get_retrieve_service, get_video_store
from api.schemas.retrieve import RetrieveRequest, RetrieveResultItem
from ports.video_store import VideoStore

router = APIRouter()


@router.post("/retrieve", response_model=list[RetrieveResultItem])
def retrieve(
    body: RetrieveRequest,
    user: Annotated[dict[str, Any], Depends(get_current_user)],
    video_store: Annotated[VideoStore, Depends(get_video_store)],
    service: Annotated[RetrieveService, Depends(get_retrieve_service)],
) -> list[RetrieveResultItem]:
    video = video_store.get(body.video_id)
    if video is None or video.indexed_at is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error_code": "video_not_indexed",
                "message": "Video is not indexed.",
                "retryable": False,
            },
        )

    results = service(body.video_id, body.query, top_k=body.top_k, source=body.source)
    return [
        RetrieveResultItem(
            chunk_id=chunk.chunk_id,
            score=chunk.score,
            dense_score=chunk.dense_score,
            sparse_score=chunk.sparse_score,
            text=chunk.text,
            start_sec=chunk.start_sec,
            end_sec=chunk.end_sec,
            chapter_index=chunk.chapter_index,
        )
        for chunk in results
    ]
