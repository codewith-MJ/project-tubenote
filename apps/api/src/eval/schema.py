"""평가 데이터 계약 — EvalCase(정답지 한 항목) + EvalRunRecord(실행 결과) + GoldenSetError.

CONTEXT.md §Evaluation 의 EvalCase 필드를 그대로 따른다. #48 은 expected_route 만 채점하므로
나머지 필드는 정의만 하고 선택(기본값)으로 둔다 — #50(검색)·#51(생성) 평가가 채울 자리.
"""

from pydantic import BaseModel, Field

from domain.routing import Route


class GoldenSetError(Exception):
    """평가 정답지(golden-set.json) 로드 실패 — 데이터 검증 도구 에러.

    깨진 JSON·배열이 아닌 top-level·스키마 위반을 조용히 넘기지 않고 명시적으로 던진다.
    원인 예외는 `from e` 로 체이닝하고, 어떤 파일에서 났는지 `path` 로 보존한다.
    """

    def __init__(self, message: str, *, path: str) -> None:
        super().__init__(message)
        self.path = path


class EvalCase(BaseModel):
    """평가 데이터셋 한 항목 (CONTEXT.md §Evaluation).

    expected_route 가 #48 의 유일한 채점 대상이다. 나머지 expected_* 필드는 정의만 두고
    선택(기본값)으로 둬서 #50·#51 메트릭이 나중에 채운다.
    """

    case_id: str
    video_id: str  # YouTube 11자 ID
    question: str = Field(min_length=1)  # 빈 질문은 평가 대상이 아님
    expected_route: Route  # 질문 의도 기준 사람이 라벨한 정답 Route (#48 채점 대상)
    expected_answer: str | None = None  # #51 생성 평가용 (미채점)
    expected_anchor_sec: int | None = None  # 초 단위 정수, #(Anchor 평가)용 (미채점)
    anchor_tolerance_sec: int | None = None  # 앵커 허용 오차 (초), expected_anchor_sec 와 짝
    expected_chunk_ids: list[str] = Field(default_factory=list)  # #50 검색 평가용 (미채점)
    notes: str | None = None  # 케이스 자기설명 — 무엇을 검증하는지


class EvalRunRecord(BaseModel):
    """EvalCase 를 그래프로 실행한 결과 계약. U2 메트릭이 소비하고 U3 러너가 채운다.

    근거 0건으로 grounding_gate 가 조기 종료하면 answer·reranked_chunks 가 비어 있을 수 있어
    채점 외 필드는 모두 기본값(None / 빈 리스트)을 둔다.
    """

    case_id: str
    predicted_route: Route | None = None  # 라우터가 분류한 Route (#48 채점 대상)
    retrieved_chunk_ids: list[str] = Field(default_factory=list)
    reranked_chunk_ids: list[str] = Field(default_factory=list)
    answer: str | None = None  # graph state 의 draft_answer
    citations: list[dict[str, object]] = Field(
        default_factory=list
    )  # raw {chunk_id, quote, anchor_sec}
    langsmith_run_id: str | None = None  # best-effort 캡처 (없으면 None)


class RoutingEvalError(Exception):
    """Routing Eval 채점 입력 무결성 위반 — 조용히 넘기지 않고 명시적으로 던진다.

    정답지↔실행결과의 짝(case_id)이 맞지 않으면(레코드 없는 케이스·고아 레코드·중복 case_id)
    채점 숫자를 믿을 수 없으므로 채점 전에 throw 한다. 어느 case_id 가 문제인지 메시지에 남긴다.
    GoldenSetError 와 같은 자리(계약 모음)에 둔다.
    """


class RoutingMismatch(BaseModel):
    """라우팅이 빗나간 케이스 한 건 — 디버깅용(어느 질문이 어떻게 틀렸나)."""

    case_id: str
    expected_route: Route  # 사람이 라벨한 정답
    predicted_route: Route | None  # 라우터 예측. None 이면 실행 크래시(errors 로도 집계)


class RouteScore(BaseModel):
    """expected_route 가 이 route 인 케이스들의 정확도 집계."""

    route: Route
    total: int  # 이 route 를 정답으로 가진 케이스 수 (>0, per_route 에는 등장한 route 만 실음)
    correct: int
    accuracy: float  # correct / total


class RoutingEvalResult(BaseModel):
    """Routing Eval 채점 결과. report.py 가 사람이 읽는 리포트로 포맷한다.

    accuracy 분모(total)에는 errors(predicted=None)도 포함한다 — 실행 크래시도 라우팅 실패로
    집계하는 정직한 기본값. errors 는 별도 필드로도 노출해 리포트에서 분리 표기한다.
    """

    total: int  # 채점한 전체 케이스 수
    correct: int  # expected == predicted 인 케이스 수
    errors: int  # predicted_route is None (실행 크래시) 인 케이스 수
    accuracy: float  # correct / total
    per_route: list[RouteScore]  # expected_route 에 등장한 route 만
    mismatches: list[RoutingMismatch]  # 틀렸거나 크래시난 케이스
