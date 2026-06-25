"""tools/pre_commit/commit_msg_format hook 단위 테스트."""

from __future__ import annotations

import commit_msg_format


def test_valid_message_passes() -> None:
    """a) feat(domain): chunking 구현 → 통과."""
    assert commit_msg_format.validate("feat(domain): chunking 구현") == []


def test_freeform_message_is_rejected() -> None:
    """b) 형식에 맞지 않는 자유 텍스트 → 거부."""
    errors = commit_msg_format.validate("잘못된 메시지")
    assert errors  # 비어있지 않음
    assert any("첫 줄 형식" in e for e in errors)


def test_missing_scope_is_rejected() -> None:
    """c) scope 누락 → 거부."""
    errors = commit_msg_format.validate("feat: subject")
    assert errors
    assert any("첫 줄 형식" in e for e in errors)


def test_co_authored_by_line_is_rejected() -> None:
    """d) Co-Authored-By 라인 포함 → 거부."""
    message = "feat(domain): ok\n\nCo-Authored-By: Claude <noreply@anthropic.com>"
    errors = commit_msg_format.validate(message)
    assert errors
    assert any("Co-Authored-By" in e for e in errors)


def test_korean_body_passes() -> None:
    """e) 한국어 본문 + 빈 줄 분리 → 통과."""
    message = "chore(infra): docker-compose 추가\n\n본문 한국어 설명"
    assert commit_msg_format.validate(message) == []
