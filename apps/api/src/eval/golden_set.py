"""골든셋 로더 — golden-set.json 을 읽어 검증된 list[EvalCase] 로 반환.

깨진 JSON·배열이 아닌 top-level·스키마 위반을 조용히 넘기지 않고 GoldenSetError 로 명시적
throw 한다(원인 예외 체이닝). 기본 경로는 패키지 내 시드(golden-set.json).
"""

import json
from pathlib import Path

from pydantic import ValidationError

from eval.schema import EvalCase, GoldenSetError

_DEFAULT_GOLDEN_SET = Path(__file__).parent / "golden-set.json"


def load_golden_set(path: Path | None = None) -> list[EvalCase]:
    """golden-set.json 을 파싱·검증해 list[EvalCase] 로 반환한다.

    Args:
        path: 골든셋 파일 경로. None 이면 패키지 내 기본 시드를 읽는다.

    Raises:
        GoldenSetError: 파일 부재·깨진 JSON·top-level 이 배열이 아님·스키마 위반.
    """
    source = path if path is not None else _DEFAULT_GOLDEN_SET
    location = str(source)

    try:
        raw = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise GoldenSetError(f"골든셋 파일을 읽을 수 없음: {exc}", path=location) from exc

    try:
        data: object = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GoldenSetError(f"골든셋 JSON 파싱 실패: {exc}", path=location) from exc

    if not isinstance(data, list):
        raise GoldenSetError(
            f"골든셋 top-level 은 배열이어야 함 (got {type(data).__name__})", path=location
        )

    try:
        return [EvalCase.model_validate(item) for item in data]
    except ValidationError as exc:
        raise GoldenSetError(f"골든셋 케이스 스키마 위반: {exc}", path=location) from exc
