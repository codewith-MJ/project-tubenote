"""Qdrant 벡터 스토어 어댑터 테스트 인프라 (실제 로컬 Qdrant, 모킹 금지).

- 부모 adapters conftest 의 DB truncate(autouse)를 무력화 — 이 테스트는 DB 가 불필요
  (ollama·llm 서브디렉토리와 동일). 무력화하지 않으면 DB 미가용 시까지 skip 된다.
- qdrant_client: 실제 Qdrant 연결. 미가용이면 skip(실 인프라 게이트 — postgres db_engine 패턴).
- store: 테스트마다 고유 collection 을 만들고 끝나면 삭제 → 테스트 간 격리(운영 chunks 미오염).
"""

import uuid
from collections.abc import Iterator

import pytest
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException

from adapters.qdrant.vector_store import QdrantVectorStore
from api.config import get_settings

_TEST_DIM = 1024


@pytest.fixture(autouse=True)
def _truncate() -> None:  # type: ignore[override]
    return None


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


@pytest.fixture
def store(qdrant_client: QdrantClient) -> Iterator[QdrantVectorStore]:
    collection = f"chunks_test_{uuid.uuid4().hex}"
    vector_store = QdrantVectorStore(client=qdrant_client, collection=collection, dim=_TEST_DIM)
    vector_store.ensure_collection()
    yield vector_store
    qdrant_client.delete_collection(collection)
