"""VectorStore 포트의 Qdrant 구현 (단일 collection, dim 1024, cosine — ADR 0003).

point id 매핑: Qdrant point id 는 부호없는 정수·UUID 만 허용한다. chunk_id
("{video_id}:caption:{chapter_index}:{offset}") 는 문자열이라 그대로 쓸 수 없으므로
uuid5(고정 네임스페이스, chunk_id) 로 결정적 변환해 point id 로 쓴다. 동일 chunk_id 는
항상 동일 point id 가 되어 재upsert 가 덮어쓰기(멱등)된다. chunk_id 원본은 payload 에 보존.

테스트·배선 유연성을 위해 QdrantClient 를 주입받는다(ollama 어댑터와 동일 패턴).
운영 배선은 from_url 이 클라이언트를 만들어 넘긴다.

실패는 사일런트로 삼키지 않는다(루트 절대 규칙):
- 벡터 차원이 기대(dim)와 다름 → VectorStoreError
- 연결 불가 / API 오류(ResponseHandlingException·UnexpectedResponse) → VectorStoreError 로 wrap
"""

import uuid

from langsmith import traceable
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    ScoredPoint,
    VectorParams,
)

from domain.models import Segment
from ports.vector_store import SearchHit, Source, VectorPoint, VectorStoreError

_DEFAULT_URL = "http://localhost:6333"
_DEFAULT_COLLECTION = "chunks"
_DEFAULT_DIM = 1024
# chunk_id 문자열 → 결정적 point id 변환용 고정 네임스페이스(임의 고정 UUID).
_POINT_NAMESPACE = uuid.UUID("6f2a1e7c-9b4d-5a3e-8c1f-2d4b6a8e0c13")
# search 가 항상 필터하는 payload 키 — collection 생성 시 keyword 인덱스를 건다.
_FILTERED_KEYS = ("video_id", "source")
# list_chunk_texts scroll 의 페이지 크기 — 한 영상 chunk 수가 이를 넘으면 여러 번 긁는다.
_SCROLL_PAGE_SIZE = 256

_QdrantError = (ResponseHandlingException, UnexpectedResponse)


class QdrantVectorStore:
    def __init__(
        self,
        *,
        client: QdrantClient,
        collection: str = _DEFAULT_COLLECTION,
        dim: int = _DEFAULT_DIM,
    ) -> None:
        self._client = client
        self._collection = collection
        self._dim = dim

    @classmethod
    def from_url(
        cls,
        url: str = _DEFAULT_URL,
        *,
        collection: str = _DEFAULT_COLLECTION,
        dim: int = _DEFAULT_DIM,
        api_key: str | None = None,
    ) -> "QdrantVectorStore":
        # api_key 는 Qdrant Cloud 인증용. 로컬 docker 는 키가 없으므로 None(QdrantClient 기본값과 동일).
        return cls(client=QdrantClient(url=url, api_key=api_key), collection=collection, dim=dim)

    @property
    def collection(self) -> str:
        return self._collection

    def ensure_collection(self) -> None:
        try:
            if self._client.collection_exists(self._collection):
                return
            self._client.create_collection(
                self._collection,
                vectors_config=VectorParams(size=self._dim, distance=Distance.COSINE),
            )
            for key in _FILTERED_KEYS:
                self._client.create_payload_index(
                    self._collection,
                    field_name=key,
                    field_schema=PayloadSchemaType.KEYWORD,
                )
        except _QdrantError as exc:
            raise VectorStoreError(f"collection 보장 실패({self._collection}): {exc}") from exc

    @traceable(run_type="tool", name="qdrant_upsert")
    def upsert(self, points: list[VectorPoint]) -> None:
        if not points:
            return
        structs = [self._to_struct(point) for point in points]
        try:
            self._client.upsert(self._collection, points=structs)
        except _QdrantError as exc:
            raise VectorStoreError(f"upsert 실패({len(structs)}개): {exc}") from exc

    def search(
        self,
        query_vector: list[float],
        *,
        video_id: str,
        source: Source,
        top_k: int,
    ) -> list[SearchHit]:
        try:
            response = self._client.query_points(
                self._collection,
                query=query_vector,
                query_filter=self._video_source_filter(video_id, source),
                limit=top_k,
                with_payload=True,
            )
        except _QdrantError as exc:
            raise VectorStoreError(
                f"search 실패(video_id={video_id}, source={source}): {exc}"
            ) from exc
        return [self._to_hit(point) for point in response.points]

    def list_chunk_texts(self, video_id: str, *, source: Source) -> list[tuple[str, str]]:
        query_filter = self._video_source_filter(video_id, source)
        results: list[tuple[str, str]] = []
        offset: str | int | None = None
        try:
            while True:
                # BM25 재구성엔 chunk_id·text 만 필요 — segments 등 무거운 payload·벡터는 제외.
                points, offset = self._client.scroll(
                    self._collection,
                    scroll_filter=query_filter,
                    with_payload=["chunk_id", "text"],
                    with_vectors=False,
                    limit=_SCROLL_PAGE_SIZE,
                    offset=offset,
                )
                results.extend(
                    (point.payload["chunk_id"], point.payload["text"])
                    for point in points
                    if point.payload is not None
                )
                if offset is None:  # 다음 페이지 없음 = 마지막 페이지
                    break
        except _QdrantError as exc:
            raise VectorStoreError(
                f"list_chunk_texts 실패(video_id={video_id}, source={source}): {exc}"
            ) from exc
        return results

    def _to_struct(self, point: VectorPoint) -> PointStruct:
        if len(point.vector) != self._dim:
            raise VectorStoreError(
                f"벡터 차원 불일치(chunk_id={point.chunk_id}): 기대 {self._dim}, 실제 {len(point.vector)}"
            )
        payload: dict[str, object] = {
            "chunk_id": point.chunk_id,
            "video_id": point.video_id,
            "chapter_index": point.chapter_index,
            "start_sec": point.start_sec,
            "end_sec": point.end_sec,
            "text": point.text,
            "source": point.source,
        }
        # segments 없는 chunk(summary 등)는 키 자체를 생략한다 — 읽을 때 부재 → None.
        if point.segments is not None:
            payload["segments"] = [
                {"start_sec": s.start_sec, "end_sec": s.end_sec, "text": s.text}
                for s in point.segments
            ]
        return PointStruct(
            id=self._point_id(point.chunk_id),
            vector=point.vector,
            payload=payload,
        )

    @staticmethod
    def _video_source_filter(video_id: str, source: Source) -> Filter:
        """search·list_chunk_texts 공통 필터 — video_id + source 로 chunk 를 좁힌다."""
        return Filter(
            must=[
                FieldCondition(key="video_id", match=MatchValue(value=video_id)),
                FieldCondition(key="source", match=MatchValue(value=source)),
            ]
        )

    @staticmethod
    def _point_id(chunk_id: str) -> str:
        return str(uuid.uuid5(_POINT_NAMESPACE, chunk_id))

    @staticmethod
    def _to_hit(point: ScoredPoint) -> SearchHit:
        payload = point.payload or {}
        raw_segments = payload.get("segments")
        segments = (
            None
            if raw_segments is None
            else tuple(
                Segment(start_sec=s["start_sec"], end_sec=s["end_sec"], text=s["text"])
                for s in raw_segments
            )
        )
        return SearchHit(
            chunk_id=payload["chunk_id"],
            video_id=payload["video_id"],
            chapter_index=payload["chapter_index"],
            start_sec=payload["start_sec"],
            end_sec=payload["end_sec"],
            text=payload["text"],
            source=payload["source"],
            segments=segments,
            score=point.score,
        )
