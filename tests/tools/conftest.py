"""tests/tools 하위 테스트가 tools/pre_commit 모듈을 import 하기 위한 sys.path 설정."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOK_DIR = REPO_ROOT / "tools" / "pre_commit"

if str(HOOK_DIR) not in sys.path:
    sys.path.insert(0, str(HOOK_DIR))
