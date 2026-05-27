from pathlib import Path

import pytest

from api.config import ENV_FILE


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
