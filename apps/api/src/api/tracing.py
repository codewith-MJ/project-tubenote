"""LangSmith 트레이싱 부트스트랩 (ADR 0013).

LangSmith SDK(@traceable·LangGraph 자동계측)는 `os.environ` 을 직접 읽어 켜짐 여부를 판단한다.
그러나 pydantic Settings 는 `.env` 를 Settings 객체로만 읽고 os.environ 엔 넣지 않으므로, `.env` 에
LANGSMITH_TRACING=true 를 적어도 그대로는 동작하지 않는다. init_tracing 이 Settings 값을 os.environ
으로 옮기는 다리 역할을 한다(create_app 기동 시 1회 호출).

키가 없거나 스위치가 꺼진 환경(테스트·로컬)에서는 LANGSMITH_TRACING="false" 로 명시적으로 끈다 —
관측 계층은 부재 시 조용히 꺼지는 것이 올바른 동작이다(외부 호출 없음).
"""

import logging
import os

from api.config import Settings

logger = logging.getLogger(__name__)

# LANGSMITH_TRACING 스위치를 참으로 해석하는 값들. 빈 값·"false"·"0" 은 거짓.
_TRUTHY = {"1", "true", "yes", "on"}


def init_tracing(settings: Settings) -> bool:
    """Settings 의 LANGSMITH_* 값을 os.environ 으로 옮겨 트레이싱을 켜거나 끈다.

    반환값은 트레이싱 활성 여부(True=켜짐). 스위치가 꺼졌거나 API 키가 없으면 명시적으로 끄고
    False 를 반환한다. 스위치는 켰는데 키가 없는 설정 오류는 경고로 드러낸다(반쯤 켜진 채 침묵 금지).
    """
    enabled = settings.LANGSMITH_TRACING.strip().lower() in _TRUTHY
    if not enabled:
        os.environ["LANGSMITH_TRACING"] = "false"
        return False
    if not settings.LANGSMITH_API_KEY:
        # 키 값 자체는 로그에 남기지 않는다(민감 정보) — 비어 있다는 사실만 알린다.
        logger.warning(
            "LANGSMITH_TRACING 이 켜져 있으나 LANGSMITH_API_KEY 가 비어 트레이싱을 끕니다."
        )
        os.environ["LANGSMITH_TRACING"] = "false"
        return False
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = settings.LANGSMITH_API_KEY
    os.environ["LANGSMITH_PROJECT"] = settings.LANGSMITH_PROJECT
    if settings.LANGSMITH_ENDPOINT:
        os.environ["LANGSMITH_ENDPOINT"] = settings.LANGSMITH_ENDPOINT
    logger.info("LangSmith 트레이싱 활성화: project=%s", settings.LANGSMITH_PROJECT)
    return True
