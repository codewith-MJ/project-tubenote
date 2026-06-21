"""SparseIndex 포트의 rank_bm25 구현 (BM25Okapi, 영상별 in-memory).

키워드(희소) 검색을 담당한다. 의미(dense) 검색은 Qdrant VectorStore 가 맡는다.
대상은 caption Source 만이다(요약 등은 dense 에 의존).

저장: video_id 별로 독립된 BM25 인덱스를 메모리 dict 에 보관한다(Phase 1 비영속 —
서버 재시작 시 사라짐). 인덱스가 없는 video 를 검색하면 생성자에 주입된
chunk_text_provider 로 lazy rebuild 한다. provider 는 보통 DI 에서 VectorStore(Qdrant)
의 chunk 텍스트를 읽어오게 배선한다. 여기서 Qdrant 어댑터를 직접 import 하지 않는 이유는
결합을 막기 위함 — 이 어댑터는 "텍스트를 (chunk_id, text) 로 돌려주는 콜백"만 알면 된다.

실패 정책: lazy rebuild 시 provider 예외는 잡지 않고 전파한다(빈 결과로 위장 금지 —
루트 절대 규칙).
"""

from collections.abc import Callable
from dataclasses import dataclass

from langsmith import traceable
from rank_bm25 import BM25Okapi

# video_id -> [(chunk_id, text), ...] 를 돌려주는 lazy rebuild 콜백.
ChunkTextProvider = Callable[[str], list[tuple[str, str]]]


def _tokenize(text: str) -> list[str]:
    """Phase 1 단순 토큰화 — 소문자화 + 화이트스페이스 분리.

    BM25 는 "토큰(단어) 단위"로 점수를 매기므로 문자열을 토큰 리스트로 쪼개야 한다.
    한국어는 조사·어미가 붙어 화이트스페이스만으론 정밀도가 낮다(예: "배포를" 과 "배포"
    가 다른 토큰). 후속 개선 여지: 형태소 분석기(kiwi 등) 도입 — Phase 2 Ablation 으로
    화이트스페이스 baseline 대비 측정 후 결정(ROADMAP Deferred 참조).
    """
    return text.lower().split()


@dataclass
class _VideoIndex:
    """한 영상의 BM25 인덱스 1개.

    chunk_ids 는 BM25 내부 문서 순서(0..N-1)와 같은 순서로 정렬돼 있어, get_scores 가
    돌려주는 점수 배열의 i 번째가 chunk_ids[i] 에 대응한다. bm25 가 None 이면 빈 corpus
    (caption chunk 0건) — get_scores 가 0 나눗셈으로 깨지므로 인덱스를 만들지 않는다.
    """

    chunk_ids: list[str]
    bm25: BM25Okapi | None


class Bm25SparseIndex:
    def __init__(self, *, chunk_text_provider: ChunkTextProvider) -> None:
        self._provider = chunk_text_provider
        self._indexes: dict[str, _VideoIndex] = {}

    @traceable(run_type="tool", name="bm25_build")
    def build(self, video_id: str, docs: list[tuple[str, str]]) -> None:
        chunk_ids = [chunk_id for chunk_id, _ in docs]
        # corpus = 문서별 토큰 리스트. BM25Okapi 는 이 corpus 로 한 번에 통계를 계산한다:
        #   - 각 문서 길이, 전체 평균 문서 길이(avgdl) → 길이 보정용
        #   - 각 토큰이 몇 개 문서에 등장하는지(df) → IDF(희귀도) 계산용
        corpus = [_tokenize(text) for _, text in docs]
        bm25 = BM25Okapi(corpus) if corpus else None
        self._indexes[video_id] = _VideoIndex(chunk_ids=chunk_ids, bm25=bm25)

    def search(self, video_id: str, query: str, top_k: int) -> list[tuple[str, float]]:
        index = self._indexes.get(video_id)
        if index is None:
            # lazy rebuild: provider 예외는 전파(빈 결과 위장 금지). build 가 인덱스를 채운다.
            docs = self._provider(video_id)
            self.build(video_id, docs)
            index = self._indexes[video_id]

        if index.bm25 is None:
            return []

        # get_scores: 쿼리 토큰마다 모든 문서의 BM25 점수를 더해 문서별 합산 점수 배열을 반환.
        # 한 문서의 점수 = 쿼리 토큰별 [IDF(토큰) * 포화·길이보정된 TF(토큰, 문서)] 의 합.
        #   - IDF: 흔한 토큰일수록 작고, 희귀할수록 큼 → 변별력 있는 단어에 가중
        #   - TF 항: 같은 토큰이 많이 나와도 k1 로 천장에 수렴(포화), b 로 문서 길이 보정
        # 쿼리에 없는 토큰만 가진 문서는 0점이 된다.
        scores = index.bm25.get_scores(_tokenize(query))

        ranked = sorted(
            zip(index.chunk_ids, scores, strict=True),
            key=lambda pair: pair[1],
            reverse=True,
        )
        # 0점(쿼리와 한 토큰도 안 겹침)은 버린다 — 다음 단계 RRF 가 순위로 점수를 매기므로
        # 무관 문서를 끼우면 부당한 가산점이 된다. score>0 만 top_k 까지 반환.
        return [(chunk_id, float(score)) for chunk_id, score in ranked[:top_k] if score > 0]
