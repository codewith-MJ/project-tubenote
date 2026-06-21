"""통합 테스트 전역 설정.

통합 테스트는 실제 Postgres 테이블을 truncate 한다(테스트 간 격리). 따라서 절대로
dev/운영 DB(`.env` 의 클라우드 `DATABASE_URL`)를 가리켜선 안 된다 — 가리키면 테스트가
실데이터를 삭제한다.

여기서 `DATABASE_URL` 을 로컬 테스트 DB 로 강제한다. 환경변수가 `.env` 파일값보다 우선하므로
(pydantic-settings 우선순위), 이 한 줄이 `create_app()` 과 db_engine 픽스처가 **모두** 같은
격리된 로컬 DB 를 보게 만든다. CI·다른 격리 DB 는 `TEST_DATABASE_URL` 로 지정한다.
로컬 DB 가 안 떠 있으면 db_engine 픽스처가 skip 한다(기존 동작).

import 시점에 설정해야 get_settings() 가 처음 읽기 전에 적용된다.
"""

import os

import pytest
from sqlalchemy.engine import make_url

_LOCAL_TEST_DB = "postgresql+psycopg://postgres:postgres@127.0.0.1:54322/postgres"
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", _LOCAL_TEST_DB)

# 테스트는 절대 LangSmith 로 trace 를 업로드하지 않는다. 개발자 .env 에 실제 키와
# LANGSMITH_TRACING=true 가 있으면, create_app()→init_tracing 이 프로세스 전역으로 트레이싱을
# 켜 이후의 모든 테스트(고의 실패 경로 포함)가 실제 대시보드로 새어 나간다. 환경변수가 .env
# 보다 우선하므로(pydantic-settings) 이 한 줄이 전 테스트에서 트레이싱 off 를 강제한다.
os.environ["LANGSMITH_TRACING"] = "false"


@pytest.fixture(scope="session")
def require_local_db() -> None:
    """통합 테스트 DB 가 로컬인지 확인한다. 비로컬이면 truncate 전에 즉시 실패시킨다.

    벨트-앤-서스펜더: DATABASE_URL/TEST_DATABASE_URL 을 원격으로 잘못 두더라도
    truncate 가 실데이터를 지우는 사고를 막는다. db_engine 픽스처가 이 가드에 의존한다.
    """
    from api.config import get_settings

    host = make_url(get_settings().DATABASE_URL).host
    if host not in _LOCAL_HOSTS:
        pytest.fail(
            f"통합 테스트가 비로컬 DB({host})를 가리킵니다 — truncate 가 실데이터를 삭제합니다. "
            "로컬 Supabase(supabase start) 또는 TEST_DATABASE_URL(로컬)로 분리하세요.",
            pytrace=False,
        )
