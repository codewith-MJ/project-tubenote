#!/usr/bin/env python3
"""TDD 1:1 매핑 강제 hook.

규칙:
- `apps/api/src/domain/<path>/<name>.py` 변경 시
  `apps/api/tests/domain/<path>/test_<name>.py` 가 존재해야 함
- `apps/api/src/application/<path>/<name>.py` 변경 시
  `apps/api/tests/application/<path>/test_<name>.py` 가 존재해야 함

제외:
- `__init__.py`, `conftest.py`, `_smoke_test.py`
- 그 외 레이어(adapters / ports / graph / api)는 검사하지 않음
"""

from __future__ import annotations

import sys
from pathlib import Path, PurePosixPath

EXEMPT_NAMES = {"__init__.py", "conftest.py", "_smoke_test.py"}
ENFORCED_LAYERS = ("domain", "application")
SRC_ROOT = PurePosixPath("apps/api/src")
TESTS_ROOT = PurePosixPath("apps/api/tests")


def expected_test_path(src_path: PurePosixPath) -> PurePosixPath | None:
    """src 경로 → 기대 test 경로. 강제 대상이 아니면 None."""
    try:
        rel = src_path.relative_to(SRC_ROOT)
    except ValueError:
        return None
    parts = rel.parts
    if len(parts) < 2:
        return None
    layer = parts[0]
    if layer not in ENFORCED_LAYERS:
        return None
    inner = parts[1:]
    *middle, filename = inner
    test_filename = f"test_{filename}"
    return TESTS_ROOT.joinpath(layer, *middle, test_filename)


def check(file_paths: list[str]) -> list[tuple[str, str]]:
    """누락 항목 목록 반환: [(src, expected_test), ...]"""
    missing: list[tuple[str, str]] = []
    for raw in file_paths:
        src = PurePosixPath(raw)
        if src.name in EXEMPT_NAMES:
            continue
        if src.suffix != ".py":
            continue
        expected = expected_test_path(src)
        if expected is None:
            continue
        if not Path(str(expected)).exists():
            missing.append((str(src), str(expected)))
    return missing


def main(argv: list[str]) -> int:
    missing = check(argv)
    if missing:
        print(
            "TDD 매핑 위반: 다음 src 파일에 대응하는 테스트 파일이 없습니다.",
            file=sys.stderr,
        )
        for src, expected in missing:
            print(f"  - {src} → {expected} (누락)", file=sys.stderr)
        print(
            "테스트를 먼저 작성하거나 (TDD), 강제 대상이 아니라면 hook 사양을 검토하세요.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
