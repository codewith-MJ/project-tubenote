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
