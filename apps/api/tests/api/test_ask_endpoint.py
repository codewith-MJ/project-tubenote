"""POST /ask 풀스택 E2E — 실 Postgres·Qdrant·Ollama, fake 는 LLM 만.

리포지토리 최초의 cross-stack 통합 테스트. 인덱싱 완료 영상을 실 파이프라인(run_indexing)으로
seed 해 Qdrant 적재 + BM25 build + video.indexed_at 을 채운 뒤, /ask 로 SSE 를 수신한다.
검증 핵심: 답변이 delta 로 흐르고 done 에 route=factual·citation 이 붙으며, citation.anchor_sec 이
실제 Segment.start_sec 와 일치(서버 도출 anchor = Segment 단위 정밀도 수용 기준).

LLM 만 fake 인 이유: 실 OpenAI 호출은 비결정적·과금·CI 키 필요. fake LLM 은 answer_node 가
컨텍스트로 준 프롬프트에서 실제 [청크 <id>] 와 [mm:ss] <text> 줄을 파싱해, 그 chunk_id 와
원문 quote 로 citation 을 만든다(검증 통과 = 실제 적재된 Segment 와 매칭). 인프라 미가용 시 skip.
"""

import functools
import json
import re
import uuid
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import OperationalError

from adapters.bm25.sparse_index import Bm25SparseIndex
from adapters.ollama.embedder import OllamaEmbedder
from adapters.postgres.library_store import PostgresLibraryStore
from adapters.postgres.video_store import PostgresVideoStore
from adapters.qdrant.vector_store import QdrantVectorStore
from api.config import get_settings
from api.dependencies import get_ask_service
from api.main import create_app
from application.ask_service import ask
from application.indexing_pipeline import run_indexing
from domain.models import Segment
from graph.build import build_ask_graph
from graph.nodes import AnswerOutput
from ports.embedder import EmbeddingError
from ports.llm_client import Message
from ports.reranker import RerankResult
from ports.transcript_source import Transcript

VIDEO_ID = "dQw4w9WgXcQ"
DURATION_SEC = 120
EMBEDDING_DIM = 1024
QUERY = "데코레이터란 무엇인가"
# router LLM(fake)이 질의 분기로 overview 를 반환하는 질의 (아래 _FakeStreamingLLM.complete).
OVERVIEW_QUERY = "이 영상 요약해줘"

# seed 자막. quote 매칭·anchor 도출의 원천 — text 로 start_sec 을 역인덱싱해 anchor 를 단언한다.
_SEGMENTS = [
    Segment(start_sec=0, end_sec=10, text="오늘은 파이썬 데코레이터를 알아보겠습니다"),
    Segment(start_sec=10, end_sec=20, text="데코레이터는 함수를 감싸는 함수입니다"),
    Segment(start_sec=20, end_sec=30, text="로깅이나 캐싱에 자주 쓰입니다"),
]
_START_SEC_BY_TEXT = {s.text: s.start_sec for s in _SEGMENTS}

# Stage 4(chapter_summarize)가 LLM 에 요구하는 요약. overview quote↔요약 text 매칭의 원천.
_SUMMARY_TEXT = "이 영상은 파이썬 데코레이터의 개념과 활용을 설명한다"


# --- fake (LLM·인덱싱 진행 추적만 — /ask 가 읽지 않는 부품) -----------------------------


class _FakeTranscriptSource:
    def fetch_transcript(self, video_id: str) -> Transcript:
        return Transcript(kind="manual", segments=_SEGMENTS)


class _FakeChapterLLM:
    """인덱싱 LLM. Stage 2(chapter_split)·Stage 4(chapter_summarize)가 같은 LLM 을 서로 다른
    schema 로 부르므로 출력 필드로 분기한다 — summary 필드가 있으면 요약(목차 1개당 1회),
    아니면 목차 초안(목차 1개)을 돌려준다."""

    def complete(
        self,
        messages: list[Message],
        schema: type | None = None,
        *,
        temperature: float | None = None,
    ):  # type: ignore[no-untyped-def]
        if "summary" in schema.model_fields:  # type: ignore[union-attr]
            return schema(summary=_SUMMARY_TEXT)  # type: ignore[misc]
        return schema(chapters=[{"title": "인트로", "start_sec": 0}])  # type: ignore[misc]


class _FakeChapterStore:
    def insert_all(self, video_id: str, chapters: list) -> None:  # type: ignore[type-arg]
        pass

    def list_for_video(self, video_id: str) -> list:  # type: ignore[type-arg]
        return []


class _FakeJobStore:
    def start_stage(self, job_id: str, stage: str, stage_index: int) -> None:
        pass

    def mark_completed(self, job_id: str) -> None:
        pass

    def mark_failed(self, job_id: str, error_code: str, message: str, retryable: bool) -> None:
        pass


class _FakePublisher:
    def publish(self, job_id: str, event: object) -> None:
        pass


class _FakeAskHistoryStore:
    """SSE 프레임만 검증하는 통합 테스트라 영속화는 no-op fake 로 둔다(ask_history 미오염)."""

    def save(self, record: object) -> None:
        pass


class _FakeStreamingLLM:
    """answer_node 가 준 프롬프트에서 실제 chunk_id·원문을 뽑아 citation 을 만든다.

    실 LLM 의 비결정성을 피하면서, 검증(quote↔원문 매칭·anchor 도출)이 실제 적재 데이터로
    돌아가게 한다. Route 별 컨텍스트 포맷이 달라 분기한다 — factual 은 `[mm:ss] 자막` 줄에서,
    overview 는 `[청크 id] [mm:ss-mm:ss] 요약` 줄에서 quote 를 뽑는다. answer_node 가 emit=None 으로
    호출하므로(#62 U5 전면 버퍼링) 여기선 스트리밍하지 않고 결과만 반환한다 — 델타는 검증 통과
    후 validate 노드가 통짜 1건으로 흘린다."""

    def complete(
        self,
        messages: list[Message],
        schema: type | None = None,
        *,
        temperature: float | None = None,
    ):  # type: ignore[no-untyped-def]
        # router 의 LLM 분류용 — 한 fake 를 factual·overview 테스트가 공유하므로 질의로 분기.
        # answer 는 stream_structured 만 사용.
        route = "overview" if "요약" in messages[-1].content else "factual"
        return schema(route=route)

    def stream_structured(
        self,
        messages: list[Message],
        schema: type[AnswerOutput],
        *,
        emit: Callable[[str], None] | None = None,
        text_field: str = "answer",
        temperature: float | None = None,
    ) -> AnswerOutput:
        user_content = messages[-1].content
        if "Chapter별 요약" in user_content:  # overview 컨텍스트
            match = re.search(r"\[청크 ([^\]]+)\](?: \[[^\]]+\])?\n(.+)", user_content)
            assert match is not None, "overview 프롬프트에 [청크 id] + 요약 줄이 없음"
            chunk_id, quote = match.group(1), match.group(2)
            answer = f"{quote} 라는 것이 이 영상의 핵심입니다."
        else:  # factual 컨텍스트
            match = re.search(r"\[청크 ([^\]]+)\]\n\[\d{2}:\d{2}\] (.+)", user_content)
            assert match is not None, "프롬프트에 [청크 id] + [mm:ss] 줄이 없음"
            chunk_id, quote = match.group(1), match.group(2)
            answer = f"{quote} 라고 자막에 나옵니다."
        return schema(answer=answer, citations=[{"chunk_id": chunk_id, "quote": quote}])


# --- 실 인프라 fixture (미가용 시 skip — 기존 conftest 패턴) ---------------------------


@pytest.fixture(scope="session")
def db_engine(require_local_db: None) -> Iterator[Engine]:
    engine = create_engine(get_settings().DATABASE_URL)
    try:
        with engine.connect() as conn:
            conn.execute(text("select 1"))
    except OperationalError as exc:
        engine.dispose()
        pytest.skip(f"로컬 Supabase DB 미가용(supabase start 필요): {exc}")
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def qdrant_client() -> Iterator[QdrantClient]:
    client = QdrantClient(url=get_settings().QDRANT_URL)
    try:
        client.get_collections()
    except ResponseHandlingException as exc:
        client.close()
        pytest.skip(f"로컬 Qdrant 미가용(docker compose up -d qdrant 필요): {exc}")
    yield client
    client.close()


@pytest.fixture(scope="session")
def embedder() -> OllamaEmbedder:
    settings = get_settings()
    emb = OllamaEmbedder.from_url(
        settings.OLLAMA_URL, model=settings.EMBEDDING_MODEL, dim=settings.EMBEDDING_DIM
    )
    try:
        emb.embed(["healthcheck"])
    except EmbeddingError as exc:
        pytest.skip(f"Ollama 미가용(docker compose up ollama + pull 필요): {exc}")
    return emb


@pytest.fixture
def vector_store(qdrant_client: QdrantClient) -> Iterator[QdrantVectorStore]:
    collection = f"chunks_test_{uuid.uuid4().hex}"
    store = QdrantVectorStore(client=qdrant_client, collection=collection, dim=EMBEDDING_DIM)
    store.ensure_collection()
    yield store
    qdrant_client.delete_collection(collection)


@pytest.fixture
def sparse_index(vector_store: QdrantVectorStore) -> Bm25SparseIndex:
    return Bm25SparseIndex(
        chunk_text_provider=lambda vid: vector_store.list_chunk_texts(vid, source="caption")
    )


@pytest.fixture
def make_user(db_engine: Engine) -> Iterator[Callable[[], str]]:
    created: list[str] = []

    def _make() -> str:
        user_id = str(uuid.uuid4())
        with db_engine.begin() as conn:
            conn.execute(text("insert into auth.users (id) values (:id)"), {"id": user_id})
        created.append(user_id)
        return user_id

    yield _make
    with db_engine.begin() as conn:
        conn.execute(text("delete from auth.users where id = any(:ids)"), {"ids": created})


@pytest.fixture(autouse=True)
def _truncate(db_engine: Engine) -> Iterator[None]:
    yield
    with db_engine.begin() as conn:
        conn.execute(text("truncate videos, users_videos, indexing_jobs, chapters cascade"))


# --- 헬퍼 -------------------------------------------------------------------------


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _parse_events(body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    name: str | None = None
    for line in body.splitlines():
        if line.startswith("event:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("data:") and name is not None:
            events.append((name, json.loads(line.split(":", 1)[1].strip())))
            name = None
    return events


def _seed_indexed_video(
    db_engine: Engine,
    embedder: OllamaEmbedder,
    vector_store: QdrantVectorStore,
    sparse_index: Bm25SparseIndex,
) -> None:
    """실 파이프라인으로 인덱싱 완료 영상을 만든다(Qdrant 적재 + BM25 build + indexed_at)."""
    video_store = PostgresVideoStore(db_engine)
    video_store.create(VIDEO_ID, "파이썬 강의", DURATION_SEC)
    run_indexing(
        "job-e2e",
        VIDEO_ID,
        DURATION_SEC,
        transcript_source=_FakeTranscriptSource(),
        llm=_FakeChapterLLM(),
        chapter_store=_FakeChapterStore(),
        embedder=embedder,
        vector_store=vector_store,
        sparse_index=sparse_index,
        video_store=video_store,
        job_store=_FakeJobStore(),
        progress=_FakePublisher(),
    )


class _IdentityReranker:
    """입력 순서를 유지하며 상위 top_k 를 돌려주는 가짜 reranker.

    엔드포인트 통합은 SSE 배선·done 프레임을 검증할 뿐 재정렬 품질은 보지 않으므로, 실모델
    (from_model_name 의 torch+가중치 로드, 느림)이 아니라 가짜를 주입해 pre-push pytest 를
    가볍게 유지한다. 실모델 재정렬 검증은 U2 계약 테스트(RUN_RERANKER_CONTRACT) 담당."""

    def rerank(self, query: str, documents: list[str], top_k: int) -> list[RerankResult]:
        ranked = [
            RerankResult(index=i, score=float(len(documents) - i)) for i in range(len(documents))
        ]
        return ranked[:top_k]


def _build_client(
    embedder: OllamaEmbedder,
    vector_store: QdrantVectorStore,
    sparse_index: Bm25SparseIndex,
) -> TestClient:
    """create_app 의 실 Postgres 가드는 그대로 두고, ask 서비스만 seed 한 부품 + fake LLM 으로
    바인딩한 그래프로 override(소유권·미인덱싱 가드는 같은 DB 라 seed 가 그대로 보임)."""
    app = create_app()
    graph = build_ask_graph(
        embedder=embedder,
        vector_store=vector_store,
        sparse_index=sparse_index,
        llm=_FakeStreamingLLM(),
        reranker=_IdentityReranker(),
    )
    app.dependency_overrides[get_ask_service] = lambda: functools.partial(
        ask, graph, history_store=_FakeAskHistoryStore()
    )
    return TestClient(app)


# --- 테스트 -----------------------------------------------------------------------


def test_ask_streams_answer_with_grounded_citation(
    db_engine: Engine,
    embedder: OllamaEmbedder,
    vector_store: QdrantVectorStore,
    sparse_index: Bm25SparseIndex,
    make_user: Callable[[], str],
    token_factory: Callable[..., str],
) -> None:
    user_id = make_user()
    _seed_indexed_video(db_engine, embedder, vector_store, sparse_index)
    PostgresLibraryStore(db_engine).add(user_id, VIDEO_ID)
    client = _build_client(embedder, vector_store, sparse_index)

    res = client.post(
        "/ask",
        json={"video_id": VIDEO_ID, "query": QUERY},
        headers=_auth(token_factory(sub=user_id)),
    )

    assert res.status_code == 200
    events = _parse_events(res.text)
    deltas = [data for name, data in events if name == "delta"]
    done = [data for name, data in events if name == "done"]
    assert len(deltas) >= 1  # 답변이 토큰 단위로 흘렀다
    assert len(done) == 1
    payload = done[0]
    assert isinstance(payload["ask_id"], str) and payload["ask_id"]  # 저장된 row 식별자 노출
    assert payload["route"] == "factual"
    assert len(payload["citations"]) >= 1
    citation = payload["citations"][0]
    # 서버 도출 anchor 가 실제 적재된 Segment.start_sec 와 일치(Segment 단위 정밀도 AC)
    assert citation["anchor_sec"] == _START_SEC_BY_TEXT[citation["quote"]]
    assert isinstance(payload["latency_ms"], int)
    assert payload["reranker_used"] is True  # factual 은 rerank 노드를 거친다
    assert payload["original_route"] is None  # 정상 경로는 fallback 미발동
    assert payload["fallback_used"] is False


def test_ask_streams_overview_answer(
    db_engine: Engine,
    embedder: OllamaEmbedder,
    vector_store: QdrantVectorStore,
    sparse_index: Bm25SparseIndex,
    make_user: Callable[[], str],
    token_factory: Callable[..., str],
) -> None:
    """overview 질의(요약 신호어)는 summary 청크를 검색해 답하고, anchor 는 Chapter 시작 시각."""
    user_id = make_user()
    _seed_indexed_video(db_engine, embedder, vector_store, sparse_index)
    PostgresLibraryStore(db_engine).add(user_id, VIDEO_ID)
    client = _build_client(embedder, vector_store, sparse_index)

    res = client.post(
        "/ask",
        json={"video_id": VIDEO_ID, "query": OVERVIEW_QUERY},
        headers=_auth(token_factory(sub=user_id)),
    )

    assert res.status_code == 200
    events = _parse_events(res.text)
    deltas = [data for name, data in events if name == "delta"]
    done = [data for name, data in events if name == "done"]
    assert len(deltas) >= 1
    assert len(done) == 1
    payload = done[0]
    assert payload["route"] == "overview"
    assert len(payload["citations"]) >= 1
    # overview anchor 는 매칭된 요약 청크의 Chapter 시작 시각(단일 Chapter "인트로" start_sec=0)
    assert payload["citations"][0]["anchor_sec"] == 0
    assert isinstance(payload["latency_ms"], int)
    assert payload["reranker_used"] is False  # overview 는 rerank 를 우회
    assert payload["original_route"] is None  # 정상 overview 경로도 fallback 미발동
    assert payload["fallback_used"] is False


def test_ask_unindexed_video_returns_409(
    db_engine: Engine,
    embedder: OllamaEmbedder,
    vector_store: QdrantVectorStore,
    sparse_index: Bm25SparseIndex,
    make_user: Callable[[], str],
    token_factory: Callable[..., str],
) -> None:
    user_id = make_user()
    # 영상은 라이브러리에 있으나 인덱싱 미완료(indexed_at None)
    PostgresVideoStore(db_engine).create(VIDEO_ID, "대기 영상", DURATION_SEC)
    PostgresLibraryStore(db_engine).add(user_id, VIDEO_ID)
    client = _build_client(embedder, vector_store, sparse_index)

    res = client.post(
        "/ask",
        json={"video_id": VIDEO_ID, "query": QUERY},
        headers=_auth(token_factory(sub=user_id)),
    )

    assert res.status_code == 409
    assert res.json()["error_code"] == "indexing_incomplete"


def test_ask_unowned_video_returns_404(
    db_engine: Engine,
    embedder: OllamaEmbedder,
    vector_store: QdrantVectorStore,
    sparse_index: Bm25SparseIndex,
    make_user: Callable[[], str],
    token_factory: Callable[..., str],
) -> None:
    user_id = make_user()
    PostgresVideoStore(db_engine).create(VIDEO_ID, "남의 영상", DURATION_SEC)
    # 라이브러리에 담지 않음 → 소유권 없음
    client = _build_client(embedder, vector_store, sparse_index)

    res = client.post(
        "/ask",
        json={"video_id": VIDEO_ID, "query": QUERY},
        headers=_auth(token_factory(sub=user_id)),
    )

    assert res.status_code == 404
    assert res.json()["error_code"] == "video_not_found"


def test_ask_requires_auth(
    embedder: OllamaEmbedder,
    vector_store: QdrantVectorStore,
    sparse_index: Bm25SparseIndex,
) -> None:
    client = _build_client(embedder, vector_store, sparse_index)

    res = client.post("/ask", json={"video_id": VIDEO_ID, "query": QUERY})

    assert res.status_code == 401
    assert res.json()["error_code"] == "auth_required"
