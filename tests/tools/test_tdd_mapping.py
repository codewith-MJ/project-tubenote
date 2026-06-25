"""tools/pre_commit/tdd_mapping hook 단위 테스트."""

from __future__ import annotations

from pathlib import Path

import pytest
import tdd_mapping


def _touch(base: Path, rel: str) -> None:
    target = base / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("", encoding="utf-8")


def test_domain_added_without_test_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """a) 도메인 파일 추가 + 대응 테스트 없음 → missing 1건."""
    monkeypatch.chdir(tmp_path)
    missing = tdd_mapping.check(["apps/api/src/domain/chunking.py"])
    assert len(missing) == 1
    src, expected = missing[0]
    assert src == "apps/api/src/domain/chunking.py"
    assert expected == "apps/api/tests/domain/test_chunking.py"


def test_domain_added_with_test_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """b) 도메인 파일 추가 + 대응 테스트 있음 → 통과."""
    monkeypatch.chdir(tmp_path)
    _touch(tmp_path, "apps/api/tests/domain/test_chunking.py")
    assert tdd_mapping.check(["apps/api/src/domain/chunking.py"]) == []


def test_domain_modified_with_existing_test_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """c) 도메인 파일 수정 (테스트 이미 존재, 중첩 경로) → 통과."""
    monkeypatch.chdir(tmp_path)
    _touch(tmp_path, "apps/api/tests/domain/sub/test_x.py")
    assert tdd_mapping.check(["apps/api/src/domain/sub/x.py"]) == []


def test_application_added_without_test_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """d) 애플리케이션 파일 추가 + 테스트 없음 → missing 1건."""
    monkeypatch.chdir(tmp_path)
    missing = tdd_mapping.check(["apps/api/src/application/pipeline.py"])
    assert len(missing) == 1
    assert missing[0][1] == "apps/api/tests/application/test_pipeline.py"


def test_init_file_is_exempt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """e) __init__.py 만 추가 → 예외 처리되어 통과."""
    monkeypatch.chdir(tmp_path)
    assert tdd_mapping.check(["apps/api/src/domain/__init__.py"]) == []


def test_adapters_and_ports_are_not_enforced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """f) 어댑터/포트 파일 변경 → 강제 대상 아님, 통과."""
    monkeypatch.chdir(tmp_path)
    paths = [
        "apps/api/src/adapters/openai_client.py",
        "apps/api/src/ports/llm.py",
    ]
    assert tdd_mapping.check(paths) == []
