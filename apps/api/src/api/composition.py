"""구성 루트 공유 팩토리 — 런타임 env 에 따라 어댑터를 선택해 만든다(ADR 0014).

api.main(HTTP 앱 구성)과 eval.cli(평가 CLI)가 같은 어댑터 선택 로직을 공유한다. eval 이
api.main 을 import 하면 모듈 로드 시 create_app() 부작용(FastAPI 앱 전체 조립·Supabase 의존)을
타므로, 선택 로직만 이 얇은 모듈로 분리해 양쪽이 부작용 없이 가져다 쓰게 한다.
"""

from collections.abc import Callable

from adapters.cohere.reranker import CohereReranker
from adapters.huggingface.embedder import HuggingFaceEmbedder
from api.config import Settings
from ports.embedder import Embedder
from ports.reranker import Reranker
from ports.vector_store import VectorStore


def make_embedder(settings: Settings) -> Embedder:
    """EMBEDDING_RUNTIME 에 따라 임베더 어댑터를 선택한다(ADR 0014). 로컬 dev=ollama,
    배포=huggingface(호스팅 추론으로 무거운 로컬 모델을 박스에서 분리). 알 수 없는 값은
    사일런트 폴백 없이 명시적으로 실패한다(루트 절대 규칙)."""
    runtime = settings.EMBEDDING_RUNTIME
    if runtime == "ollama":
        # ollama 는 optional 그룹 local 에만 있다(배포는 미설치). 최상위가 아닌 분기 내부에서
        # import 해, huggingface 런타임으로 띄우는 얇은 배포 박스가 ollama 부재로 죽지 않게 한다.
        from adapters.ollama.embedder import OllamaEmbedder

        return OllamaEmbedder.from_url(
            settings.OLLAMA_URL, model=settings.EMBEDDING_MODEL, dim=settings.EMBEDDING_DIM
        )
    if runtime == "huggingface":
        return HuggingFaceEmbedder.from_token(
            settings.HF_API_KEY, model=settings.HF_EMBEDDING_MODEL, dim=settings.EMBEDDING_DIM
        )
    raise ValueError(f"알 수 없는 EMBEDDING_RUNTIME: {runtime!r} (ollama|huggingface)")


def make_reranker(settings: Settings) -> Reranker:
    """RERANKER_RUNTIME 에 따라 리랭커 어댑터를 선택한다(ADR 0014). 로컬 dev=sentence_transformers
    (인프로세스 cross-encoder), 배포=cohere(호스팅 추론으로 무거운 로컬 모델을 박스에서 분리).
    알 수 없는 값은 사일런트 폴백 없이 명시적으로 실패한다(루트 절대 규칙)."""
    runtime = settings.RERANKER_RUNTIME
    if runtime == "sentence_transformers":
        # sentence-transformers(→torch) 는 optional 그룹 local 에만 있다(배포는 미설치). 최상위가
        # 아닌 분기 내부에서 import 해, cohere 런타임으로 띄우는 얇은 배포 박스가 죽지 않게 한다.
        from adapters.sentence_transformers.reranker import SentenceTransformersReranker

        return SentenceTransformersReranker.from_model_name(
            settings.RERANKER_MODEL, device=settings.RERANKER_DEVICE
        )
    if runtime == "cohere":
        return CohereReranker.from_api_key(
            settings.COHERE_API_KEY, model=settings.COHERE_RERANK_MODEL
        )
    raise ValueError(f"알 수 없는 RERANKER_RUNTIME: {runtime!r} (sentence_transformers|cohere)")


def make_bm25_rebuild(vector_store: VectorStore) -> Callable[[str], list[tuple[str, str]]]:
    """BM25 SparseIndex 의 lazy rebuild 콜백 — caption chunk 텍스트를 VectorStore 에서 읽는다.

    인덱싱이 build() 로 인메모리 인덱스를 채우므로 같은 프로세스 생애에선 호출되지 않는다.
    서버 재시작 후 첫 검색 시점에 인덱스가 비어 호출되며, Qdrant 에 적재된 caption chunk
    전체를 (chunk_id, text) 로 돌려줘 BM25 를 재구성한다. provider 예외는 전파한다(SparseIndex
    가 빈 결과로 위장하지 않음 — 루트 절대 규칙)."""

    def rebuild(video_id: str) -> list[tuple[str, str]]:
        return vector_store.list_chunk_texts(video_id, source="caption")

    return rebuild
