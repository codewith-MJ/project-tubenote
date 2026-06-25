"""init_tracing — Settings 의 LANGSMITH_* 를 os.environ 으로 옮기는 다리(ADR 0013) 검증.

os.environ 을 직접 쓰는 함수이므로 매 테스트에서 LANGSMITH_* 키를 monkeypatch 로 비워(격리) 누수 방지.
Settings 는 LANGSMITH_* 를 kwarg 로 명시해 .env·환경의 영향을 받지 않도록 한다.
"""

import logging
import os

import pytest

from api.config import Settings
from api.tracing import init_tracing

_LANGSMITH_KEYS = (
    "LANGSMITH_TRACING",
    "LANGSMITH_API_KEY",
    "LANGSMITH_PROJECT",
    "LANGSMITH_ENDPOINT",
)


@pytest.fixture(autouse=True)
def _isolate_langsmith_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """init_tracing 이 쓰는 os.environ 키를 비워 두고, 테스트 종료 시 monkeypatch 가 원복하게 한다."""
    for key in _LANGSMITH_KEYS:
        monkeypatch.delenv(key, raising=False)


def _settings(**langsmith: str) -> Settings:
    """필수 필드(SUPABASE_*)를 채우고 LANGSMITH_* 만 명시한 Settings 를 만든다."""
    base = {"SUPABASE_URL": "https://test.supabase.co", "SUPABASE_ANON_KEY": "test-key"}
    return Settings(**base, **langsmith)  # type: ignore[arg-type]


def test_disabled_when_switch_off_sets_env_false() -> None:
    result = init_tracing(_settings(LANGSMITH_TRACING="", LANGSMITH_API_KEY="sk-x"))
    assert result is False
    assert os.environ["LANGSMITH_TRACING"] == "false"
    # 키는 옮기지 않는다(꺼짐).
    assert "LANGSMITH_API_KEY" not in os.environ


@pytest.mark.parametrize("switch", ["false", "0", "no", "  False  "])
def test_falsey_switch_values_disable(switch: str) -> None:
    assert init_tracing(_settings(LANGSMITH_TRACING=switch, LANGSMITH_API_KEY="sk-x")) is False
    assert os.environ["LANGSMITH_TRACING"] == "false"


@pytest.mark.parametrize("switch", ["true", "1", "yes", "ON", "  True  "])
def test_truthy_switch_with_key_enables(switch: str) -> None:
    result = init_tracing(
        _settings(LANGSMITH_TRACING=switch, LANGSMITH_API_KEY="sk-abc", LANGSMITH_PROJECT="proj")
    )
    assert result is True
    assert os.environ["LANGSMITH_TRACING"] == "true"
    assert os.environ["LANGSMITH_API_KEY"] == "sk-abc"
    assert os.environ["LANGSMITH_PROJECT"] == "proj"


def test_endpoint_set_only_when_provided() -> None:
    init_tracing(
        _settings(LANGSMITH_TRACING="true", LANGSMITH_API_KEY="sk-x", LANGSMITH_ENDPOINT="")
    )
    assert "LANGSMITH_ENDPOINT" not in os.environ

    init_tracing(
        _settings(
            LANGSMITH_TRACING="true",
            LANGSMITH_API_KEY="sk-x",
            LANGSMITH_ENDPOINT="https://eu.api.smith.langchain.com",
        )
    )
    assert os.environ["LANGSMITH_ENDPOINT"] == "https://eu.api.smith.langchain.com"


def test_on_but_missing_key_warns_and_disables(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        result = init_tracing(_settings(LANGSMITH_TRACING="true", LANGSMITH_API_KEY=""))
    assert result is False
    assert os.environ["LANGSMITH_TRACING"] == "false"
    assert "LANGSMITH_API_KEY" in caplog.text  # 키 부재를 명시 경고(반쯤 켜진 채 침묵 금지)
    # 키 값 자체는 비어 있으므로 로그에 민감값 노출 위험 없음.
