"""벡터 스토어 포트 (PRD 0001 §Ports, ADR 0003).

dense 벡터 검색만 담당한다. BM25 류 희소 검색은 별도 SparseIndex 포트가 맡는다.
구체 벡터 DB(Qdrant 등)에 application 이 직접 의존하지 않도록 이 인터페이스만 본다.

ADR 0003: 단일 collection + payload `source` 필드로 caption/summary/ocr/vision/note 를
구분한다(collection 분리 금지). 이번 슬라이스는 source="caption" 만 적재.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

from domain.models import Segment

# payload 의 source 판별자 — ADR 0003 의 고정 값 집합(매직 문자열 방지).
Source = Literal["caption", "summary", "ocr", "vision", "note"]


class VectorStoreError(Exception):
    """벡터 스토어 연산 실패 — 연결 불가·차원 불일치·API 오류.

    외부 의존(Qdrant) 실패를 사일런트로 삼키지 않고 명시적으로 throw 하기 위한 도메인 에러.
    """


@dataclass(frozen=True)
class VectorPoint:
    """upsert 단위 1개 = 결정적 chunk_id + dense 벡터 + payload.

    segments 는 Anchor 정밀도 확보용 원본 Segment 묶음(Chunk.segments 재사용).
    summary 등 자막 Segment 가 없는 chunk 는 None — payload 에 키를 적재하지 않는다.
    """

    chunk_id: str
    vector: list[float]
    video_id: str
    chapter_index: int
    start_sec: int
    end_sec: int
    text: str
    source: Source
    segments: tuple[Segment, ...] | None


@dataclass(frozen=True)
class SearchHit:
    """search 결과 1건 = payload + 유사도 score.

    segments 는 payload 에 키가 없으면(summary 등) None.
    """

    chunk_id: str
    video_id: str
    chapter_index: int
    start_sec: int
    end_sec: int
    text: str
    source: Source
    segments: tuple[Segment, ...] | None
    score: float


class VectorStore(Protocol):
    def ensure_collection(self) -> None:
        """collection(고정 차원·거리) 존재를 보장한다. 이미 있으면 no-op."""
        ...

    def upsert(self, points: list[VectorPoint]) -> None:
        """points 를 적재한다. 동일 chunk_id 재upsert 는 덮어쓰기(멱등)."""
        ...

    def search(
        self,
        query_vector: list[float],
        *,
        video_id: str,
        source: Source,
        top_k: int,
    ) -> list[SearchHit]:
        """video_id + source 로 필터링한 top_k 유사 청크를 score 내림차순으로 반환."""
        ...

    def list_chunk_texts(self, video_id: str, *, source: Source) -> list[tuple[str, str]]:
        """video_id + source 의 모든 chunk 를 (chunk_id, text) 로 반환한다(순서 무관).

        search(top_k 유사도)와 달리 영상 전체를 훑는다. BM25 SparseIndex 의 lazy rebuild
        용도다 — 인메모리 인덱스가 비는 서버 재시작 후, 검색 시점에 이 텍스트로 재구성한다.
        """
        ...
