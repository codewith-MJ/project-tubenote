#!/usr/bin/env python3
"""커밋 메시지 형식 검증 (pre-commit commit-msg 단계).

검증 규칙:
1. 첫 줄이 `<type>(<scope>): <subject>` 형식
   - type ∈ feat | fix | docs | refactor | test | chore
   - scope는 영문 소문자 / 숫자 / 하이픈
2. 본문이 있다면 제목 다음 줄은 빈 줄이어야 함
3. `Co-Authored-By` 시작 라인 금지
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SUBJECT_RE = re.compile(r"^(feat|fix|docs|refactor|test|chore)\([a-z0-9-]+\): .+$")
COAUTHOR_RE = re.compile(r"^Co-Authored-By", re.IGNORECASE)


def _strip_comments(lines: list[str]) -> list[str]:
    """Git의 주석 라인(#로 시작) 제거."""
    return [line for line in lines if not line.startswith("#")]


def validate(message: str) -> list[str]:
    """검증 위반 목록 반환. 빈 리스트면 통과."""
    errors: list[str] = []
    raw_lines = message.splitlines()
    lines = _strip_comments(raw_lines)

    # 빈 메시지 가드
    while lines and lines[-1].strip() == "":
        lines.pop()
    if not lines:
        errors.append("커밋 메시지가 비어 있습니다.")
        return errors

    # 1) 첫 줄 형식
    subject = lines[0]
    if not SUBJECT_RE.match(subject):
        errors.append(
            "커밋 메시지 첫 줄 형식 위반: '<type>(<scope>): <subject>' 형식이어야 합니다 "
            "(type ∈ feat|fix|docs|refactor|test|chore, scope는 [a-z0-9-]+). "
            f"입력값: {subject!r}"
        )

    # 2) 본문 분리
    if len(lines) >= 2 and lines[1].strip() != "":
        errors.append("제목과 본문 사이에 빈 줄이 필요합니다.")

    # 3) Co-Authored-By 차단
    for idx, line in enumerate(lines, start=1):
        if COAUTHOR_RE.match(line):
            errors.append(
                f"Co-Authored-By 라인은 허용되지 않습니다 (CLAUDE.md 코딩 컨벤션). "
                f"라인 {idx}: {line!r}"
            )

    return errors


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: commit_msg_format.py <commit-msg-file>", file=sys.stderr)
        return 2
    msg_file = Path(argv[1])
    try:
        message = msg_file.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"커밋 메시지 파일을 읽을 수 없습니다: {exc}", file=sys.stderr)
        return 2

    errors = validate(message)
    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
