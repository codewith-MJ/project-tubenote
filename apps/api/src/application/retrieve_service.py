"""HybridRetrieve — dense(VectorStore) + sparse(SparseIndex) 후보를 RRF 로 융합 (ADR 0001).

query 를 임베딩해 Qdrant dense 검색과 BM25 sparse 검색을 각각 top_k 만큼 받고, domain 의
reciprocal_rank_fusion 으로 하나의 순위로 합쳐 상위 top_k 를 반환한다. reranker 는 적용하지
않는다(#9). Route 별 Specialist 설정은 retrieve_for_route 가 분기한다 — factual 은
caption·dense+sparse, overview 는 summary·dense-only(sparse 는 caption 만 색인).

payload(text·start_sec·end_sec·chapter_index)는 dense SearchHit 에서만 취득한다. sparse 는
chunk_id 와 점수만 돌려주므로(인메모리 BM25), dense top_k 에 없고 sparse 에만 잡힌 chunk 는
payload 출처가 없어 해당 필드를 None 으로 둔다. 이는 영상 chunk 수 > top_k 일 때의 꼬리
케이스이며, 의도적으로 명시적 None 으로 남긴다(사일런트로 빈 문자열 등으로 위장하지 않음).
sparse-only chunk 의 payload 완비(Qdrant native sparse 이전)는 Phase 2 retriever ablation
에서 다룬다 — docs/ai-quality-log/decisions.md D-002.

dense_score/sparse_score 는 각 인덱스의 원점수(코사인·BM25)다. 해당 인덱스에 등장하지 않은
chunk 는 그 인덱스 점수를 None 으로 둔다(0 은 실제 0점과 구분되지 않아 미등장 표현에 부적합).
RRF 총점은 score 필드(순위만으로 계산, 원점수와 무관).
"""

from dataclasses import dataclass

from domain.models import Segment
from domain.retrieval import reciprocal_rank_fusion
from domain.routing import Route
from ports.embedder import Embedder
from ports.sparse_index import SparseIndex
from ports.vector_store import SearchHit, Source, VectorStore

# Route 별 retrieve top-K (PRD Specialist 설정). reranker 미적용(#9).
FACTUAL_RETRIEVE_TOP_K = 50
OVERVIEW_RETRIEVE_TOP_K = 20

# payload source 판별자 (ADR 0003 단일 collection + source 필드).
# factual=caption(자막 조각) / overview=summary(Chapter 요약).
_SOURCE_CAPTION: Source = "caption"
_SOURCE_SUMMARY: Source = "summary"


@dataclass(frozen=True)
class RetrievedChunk:
    """융합 후 결과 1건. payload 는 dense SearchHit 에서 채우며, sparse-only 는 None.

    score 는 RRF 총점(정렬 기준). dense_score/sparse_score 는 각 인덱스 원점수(미등장 시 None).
    segments 는 chunk 내부 자막 줄(Anchor 정밀도 원천). text 등 다른 payload 와 마찬가지로
    sparse-only chunk 는 출처(dense SearchHit)가 없어 None(D-002 일관, 사일런트 위장 금지).
    """

    chunk_id: str
    score: float
    dense_score: float | None
    sparse_score: float | None
    text: str | None
    start_sec: int | None
    end_sec: int | None
    chapter_index: int | None
    segments: tuple[Segment, ...] | None


def hybrid_retrieve(
    video_id: str,
    query: str,
    *,
    embedder: Embedder,
    vector_store: VectorStore,
    sparse_index: SparseIndex,
    top_k: int = FACTUAL_RETRIEVE_TOP_K,
    source: Source = _SOURCE_CAPTION,
    use_sparse: bool = True,
) -> list[RetrievedChunk]:
    """query 에 대해 dense+sparse 를 RRF 로 융합한 상위 top_k 청크를 반환한다.

    use_sparse=False 면 sparse_index 를 건너뛰고 dense 만 사용한다(overview 처럼 sparse
    인덱스가 해당 source 를 색인하지 않는 경우 — caption 누수 차단). RRF 는 빈 sparse 를
    안전하게 처리해 dense 순위만으로 융합한다.
    """
    query_vector = embedder.embed([query])[0]

    dense_hits = vector_store.search(query_vector, video_id=video_id, source=source, top_k=top_k)
    sparse_results = sparse_index.search(video_id, query, top_k) if use_sparse else []

    dense_by_id: dict[str, SearchHit] = {hit.chunk_id: hit for hit in dense_hits}
    sparse_score_by_id: dict[str, float] = dict(sparse_results)

    fused = reciprocal_rank_fusion(
        [hit.chunk_id for hit in dense_hits],
        [chunk_id for chunk_id, _ in sparse_results],
        top_k=top_k,
    )

    return [
        _to_result(ranked.chunk_id, ranked.score, dense_by_id, sparse_score_by_id)
        for ranked in fused
    ]


def retrieve_for_route(
    route: Route,
    video_id: str,
    query: str,
    *,
    embedder: Embedder,
    vector_store: VectorStore,
    sparse_index: SparseIndex,
) -> list[RetrievedChunk]:
    """Route 별 Specialist 검색 설정으로 hybrid_retrieve 를 호출한다.

    overview: summary chunk 를 top-20 dense-only 로 검색한다. sparse 인덱스는 caption 만
    색인하므로(BM25 포트 명세) 융합하면 caption 이 누수된다 — use_sparse=False 로 차단.
    overview 외(factual)는 기존 기본값(caption·50·dense+sparse) 그대로 위임한다.
    Route 가 늘어나면(예: note_recall/visual) 이 분기도 함께 확장해야 한다.
    """
    if route == "overview":
        return hybrid_retrieve(
            video_id,
            query,
            embedder=embedder,
            vector_store=vector_store,
            sparse_index=sparse_index,
            top_k=OVERVIEW_RETRIEVE_TOP_K,
            source=_SOURCE_SUMMARY,
            use_sparse=False,
        )
    return hybrid_retrieve(
        video_id,
        query,
        embedder=embedder,
        vector_store=vector_store,
        sparse_index=sparse_index,
    )


def _to_result(
    chunk_id: str,
    score: float,
    dense_by_id: dict[str, SearchHit],
    sparse_score_by_id: dict[str, float],
) -> RetrievedChunk:
    """RRF 결과 1건에 dense payload·원점수와 sparse 원점수를 붙인다."""
    hit = dense_by_id.get(chunk_id)
    return RetrievedChunk(
        chunk_id=chunk_id,
        score=score,
        dense_score=hit.score if hit is not None else None,
        sparse_score=sparse_score_by_id.get(chunk_id),
        text=hit.text if hit is not None else None,
        start_sec=hit.start_sec if hit is not None else None,
        end_sec=hit.end_sec if hit is not None else None,
        chapter_index=hit.chapter_index if hit is not None else None,
        segments=hit.segments if hit is not None else None,
    )
