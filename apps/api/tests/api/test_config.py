from pathlib import Path

import pytest

from api.config import ENV_FILE, Settings


def test_env_file_is_absolute() -> None:
    assert ENV_FILE.is_absolute()


def test_env_file_resolves_next_to_api_package() -> None:
    assert (ENV_FILE.parent / "src" / "api" / "config.py").is_file()


def test_env_file_path_is_independent_of_cwd(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    import importlib

    import api.config

    reloaded = importlib.reload(api.config)
    assert reloaded.ENV_FILE == ENV_FILE


def test_openai_chat_model_defaults_to_4o_mini() -> None:
    # 코드 수정 없이 모델 교체·비교가 가능하도록 설정값으로 노출(기본은 비용 효율 mini).
    settings = Settings()  # type: ignore[call-arg]
    assert settings.OPENAI_CHAT_MODEL == "gpt-4o-mini"


def test_openai_chat_model_overridable_via_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_CHAT_MODEL", "gpt-4o")
    settings = Settings()  # type: ignore[call-arg]
    assert settings.OPENAI_CHAT_MODEL == "gpt-4o"
