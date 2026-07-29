"""load_golden_set 로더 단위 테스트.

정상 파싱 + 모든 비정상 입력(깨진 JSON·비-리스트 top-level·스키마 위반)을 조용히 넘기지 않고
GoldenSetError 로 명시적 throw 하는지 검증한다. 마지막으로 커밋된 시드 골든셋이 기본 경로로
로드되는지 종단 확인한다.
"""

import json
from pathlib import Path

import pytest

from eval.golden_set import load_golden_set
from eval.schema import GoldenSetError

_VALID_CASE = {
    "case_id": "c1",
    "video_id": "dQw4w9WgXcQ",
    "question": "이 영상 전체를 요약해줘",
    "expected_route": "overview",
}


def _write(tmp_path: Path, payload: str) -> Path:
    path = tmp_path / "golden-set.json"
    path.write_text(payload, encoding="utf-8")
    return path


def test_loads_valid_golden_set(tmp_path: Path) -> None:
    path = _write(tmp_path, json.dumps([_VALID_CASE]))

    cases = load_golden_set(path)

    assert len(cases) == 1
    assert cases[0].case_id == "c1"
    assert cases[0].expected_route == "overview"


def test_broken_json_raises(tmp_path: Path) -> None:
    path = _write(tmp_path, "{not valid json")

    with pytest.raises(GoldenSetError):
        load_golden_set(path)


def test_non_list_toplevel_raises(tmp_path: Path) -> None:
    path = _write(tmp_path, json.dumps(_VALID_CASE))  # 배열이 아니라 객체

    with pytest.raises(GoldenSetError):
        load_golden_set(path)


def test_schema_violation_raises(tmp_path: Path) -> None:
    bad = {**_VALID_CASE, "expected_route": "visual"}  # Phase 1 Route 아님
    path = _write(tmp_path, json.dumps([bad]))

    with pytest.raises(GoldenSetError):
        load_golden_set(path)


def test_integrity_violation_raises(tmp_path: Path) -> None:
    # refuse-expected 케이스에 정답 구간을 채우면 무결성 검증기가 로드부터 거부한다.
    bad = {
        **_VALID_CASE,
        "expectation": "refuse-expected",
        "expected_spans": [{"start_sec": 10, "end_sec": 20}],
    }
    path = _write(tmp_path, json.dumps([bad]))

    with pytest.raises(GoldenSetError):
        load_golden_set(path)


def test_committed_seed_loads_with_default_path() -> None:
    """커밋된 기본 시드(golden-set.json)가 검증을 통과한다 — 데이터 층 종단 증명."""
    cases = load_golden_set()

    assert len(cases) >= 2
    routes = {case.expected_route for case in cases}
    assert {"factual", "overview"} <= routes  # 두 route 모두 포함(라우팅 정확도 의미 확보)
    # 골든셋은 거부 타입 믹스를 싣는다(#52, correction-expected 는 #66): grounded 다수 +
    # refuse-expected·ambiguous·correction-expected 각 1건 이상.
    # (무결성 위반은 load_golden_set 이 GoldenSetError 로 던지므로, 무예외 로드 자체가 통과 증명이다.)
    expectations = {case.expectation for case in cases}
    assert "grounded" in expectations
    assert "refuse-expected" in expectations
    assert "ambiguous" in expectations
    assert "correction-expected" in expectations
