"""_terminal_frame 단위 — SSE done/error 프레임의 필드 계약을 인프라 없이 검증한다.

done 프레임의 fallback 노출(original_route/fallback_used, #62 U6)은 실 Postgres/Qdrant 통합
테스트(test_ask_endpoint.py)로는 fallback 시나리오를 태우기 어렵고 인프라 미가용 시 skip 된다.
_terminal_frame 은 결과 객체 → SSE 문자열의 순수 함수라 여기서 직접 프레임 형상을 단언한다
(private import 는 저장소 관례 — tests/eval/test_runner.py 가 _record_from_state 를 import).
"""

import json

from api.routers.ask import _terminal_frame
from application.ask_service import AskNoGrounding, AskSuccess


def _parse_frame(frame: str) -> tuple[str, dict]:
    """`event: <name>\\ndata: <json>\\n\\n` 한 건을 (name, data) 로 판독한다."""
    event: str | None = None
    data: dict | None = None
    for line in frame.splitlines():
        if line.startswith("event:"):
            event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data = json.loads(line.split(":", 1)[1].strip())
    assert event is not None and data is not None
    return event, data


def test_done_frame_exposes_fallback_fields() -> None:
    result = AskSuccess(
        ask_id="ask-1",
        route="factual",
        citations=[],
        latency_ms=0,
        reranker_used=True,
        original_route="overview",
        fallback_used=True,
    )

    name, data = _parse_frame(_terminal_frame(result))

    assert name == "done"
    assert data["original_route"] == "overview"  # 라우터 원 분류 노출
    assert data["fallback_used"] is True


def test_done_frame_defaults_when_no_fallback() -> None:
    # 비fallback 성공 — 두 필드 미지정(기본값). 키는 null 이라도 항상 존재해 FE 스키마가 안정적.
    result = AskSuccess(
        ask_id="ask-1",
        route="factual",
        citations=[],
        latency_ms=0,
        reranker_used=True,
    )

    name, data = _parse_frame(_terminal_frame(result))

    assert name == "done"
    assert "original_route" in data and data["original_route"] is None
    assert "fallback_used" in data and data["fallback_used"] is False


def test_error_frame_omits_fallback_fields() -> None:
    # no_grounding 은 error 프레임 — fallback 필드가 새어 나가지 않아야 한다(전면 노출 방지).
    name, data = _parse_frame(_terminal_frame(AskNoGrounding()))

    assert name == "error"
    assert "original_route" not in data
    assert "fallback_used" not in data
    assert data["error_code"] == "no_grounding"
