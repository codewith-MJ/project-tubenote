"""평가 데이터 계약 — EvalCase(정답지 한 항목) + EvalRunRecord(실행 결과) + GoldenSetError.

CONTEXT.md §Evaluation 의 EvalCase 필드를 그대로 따른다. #48 은 expected_route 만 채점하므로
나머지 필드는 정의만 하고 선택(기본값)으로 둔다 — #50(검색)·#51(생성) 평가가 채울 자리.
"""

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from domain.routing import Route

Expectation = Literal["grounded", "refuse-expected", "ambiguous", "correction-expected"]
"""케이스의 거부 타입 — 답이 있나(grounded)/거부가 정답(refuse-expected)/질문이 모호(ambiguous)/
전제가 틀렸고 자막의 인접 사실로 바로잡은 정정 답변이 정답(correction-expected, #66).

라우팅 채점에서 ambiguous 는 의도 불명이라 제외하고, refuse-expected·correction-expected 는
의도가 명확해 포함한다. 필드 자체의 채점(거부·정정 준수 등)은 후속 평가 단위가 소비한다."""


class GoldenSetError(Exception):
    """평가 정답지(golden-set.json) 로드 실패 — 데이터 검증 도구 에러.

    깨진 JSON·배열이 아닌 top-level·스키마 위반을 조용히 넘기지 않고 명시적으로 던진다.
    원인 예외는 `from e` 로 체이닝하고, 어떤 파일에서 났는지 `path` 로 보존한다.
    """

    def __init__(self, message: str, *, path: str) -> None:
        super().__init__(message)
        self.path = path


class ExpectedSpan(BaseModel):
    """정답이 든 영상 시간 구간 — 검색·앵커 채점의 1차 진실 (초 단위, 경계 포함).

    chunk_id 는 청크 크기 Ablation 재인덱싱 시 바뀌므로, 정답을 시간 구간으로 두면
    재인덱싱해도 시간겹침으로 정답 판정이 살아남는다(#50 설계 핵심).
    """

    start_sec: int
    end_sec: int
    note: str | None = None  # 이 구간이 왜 정답인지 (라벨러 메모)


class EvalCase(BaseModel):
    """평가 데이터셋 한 항목 (CONTEXT.md §Evaluation).

    expected_route 가 #48 의 유일한 채점 대상이다. 나머지 expected_* 필드는 정의만 두고
    선택(기본값)으로 둬서 #50·#51 메트릭이 나중에 채운다.
    """

    case_id: str
    video_id: str  # YouTube 11자 ID
    question: str = Field(min_length=1)  # 빈 질문은 평가 대상이 아님
    expected_route: Route  # 질문 의도 기준 사람이 라벨한 정답 Route (#48 채점 대상)
    expectation: Expectation = "grounded"  # 거부 타입 (#52). 미지정 시 grounded
    expected_answer: str | None = None  # #51 생성 평가용 (미채점)
    expected_anchor_sec: int | None = None  # 초 단위 정수, #(Anchor 평가)용 (미채점)
    anchor_tolerance_sec: int | None = None  # 앵커 허용 오차 (초), expected_anchor_sec 와 짝
    expected_chunk_ids: list[str] = Field(default_factory=list)  # #50 검색 baseline 보조 매칭
    expected_spans: list[ExpectedSpan] = Field(default_factory=list)  # #50 검색·앵커 1차 진실
    notes: str | None = None  # 케이스 자기설명 — 무엇을 검증하는지

    @model_validator(mode="after")
    def _refuse_or_ambiguous_has_no_evidence(self) -> "EvalCase":
        """거부/모호 케이스는 정답 구간이 없어야 한다 — 채워지면 검색·앵커 채점을 오염시키므로 거부.

        refuse-expected(영상에 답 없음)·ambiguous(질문 모호)는 정답 시각·구간이 존재할 수 없는데,
        작성자가 실수로 채우면 그 케이스가 검색·앵커 채점에 잘못 끼어 점수가 조용히 틀어진다.
        로드 시점에 명시적으로 막는다(절대 규칙: 조용한 실패 금지). correction-expected 는 정정
        근거 구간이 존재할 수 있어 허용한다(#66). grounded 의 구간 필수 여부는 route 와의 조합이
        복잡해 여기서 강제하지 않고 작성 가이드(docs/evaluation.md)로만 둔다.
        """
        if self.expectation in ("refuse-expected", "ambiguous") and (
            self.expected_spans or self.expected_anchor_sec is not None
        ):
            raise ValueError(
                f"expectation={self.expectation} 케이스는 정답 구간이 없어야 함 "
                f"(expected_spans·expected_anchor_sec 비움): case_id={self.case_id}"
            )
        return self


class RetrievedSpan(BaseModel):
    """검색된 청크 1건의 시간 정보 — 시간겹침 매칭(재인덱싱 견고)에 쓴다.

    sparse-only chunk 는 payload(dense SearchHit)가 없어 start/end 가 None(D-002 일관),
    시간매칭 불가하므로 검색 채점에선 정확일치만 인정된다.
    """

    chunk_id: str
    start_sec: int | None  # 기본값 없음 → U4 러너가 명시적으로 None/값 구성
    end_sec: int | None


class EvalRunRecord(BaseModel):
    """EvalCase 를 그래프로 실행한 결과 계약. U2 메트릭이 소비하고 U3 러너가 채운다.

    근거 0건으로 grounding_gate 가 조기 종료하면 answer·reranked_chunks 가 비어 있을 수 있어
    채점 외 필드는 모두 기본값(None / 빈 리스트)을 둔다.
    """

    case_id: str
    predicted_route: Route | None = (
        None  # 라우터 원 분류 (#48 채점 대상). #62: fallback 시 original_route
    )
    # #62: fallback 이 route 를 교정하면 실제 답 만든 경로(factual)를 여기 따로 남긴다(채점 아님, 기록·증거용).
    # fallback 미발동이면 predicted_route 와 같다. 라우터-only 그래프에선 route 그대로.
    answer_route: Route | None = None
    fallback_used: bool = False  # #62: overview→factual fallback 재검색이 발동했는지
    retrieved_chunk_ids: list[str] = Field(default_factory=list)
    reranked_chunk_ids: list[str] = Field(default_factory=list)
    # 검색 순위 순서(index 0 = top-1) — MRR·nDCG·Recall@K 가 이 순서에 의존. U4 매핑은
    # retrieved_chunk_ids 와 같은 순위 순서를 보존해야 한다(비순서 자료로 매핑 금지).
    # chunk_ids 는 #48 호환·baseline exact_recall 보조용으로 유지(spans 가 chunk_id 를 포함).
    retrieved_spans: list[RetrievedSpan] = Field(default_factory=list)
    reranked_spans: list[RetrievedSpan] = Field(default_factory=list)
    answer: str | None = None  # graph state 의 draft_answer
    citations: list[dict[str, object]] = Field(
        default_factory=list
    )  # raw {chunk_id, quote, anchor_sec}
    predicted_anchor_secs: list[int] = Field(
        default_factory=list
    )  # U4 가 validate_for_route 로 도출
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

    total: int  # 채점한 케이스 수 (ambiguous 제외 후)
    correct: int  # expected == predicted 인 케이스 수
    errors: int  # predicted_route is None (실행 크래시) 인 케이스 수
    accuracy: float  # correct / total (total==0 이면 0.0)
    per_route: list[RouteScore]  # expected_route 에 등장한 route 만
    mismatches: list[RoutingMismatch]  # 틀렸거나 크래시난 케이스
    excluded_ambiguous: int = 0  # 의도 불명(ambiguous)이라 채점에서 뺀 케이스 수 (건수만 노출)


class RetrievalEvalError(Exception):
    """Retrieval Eval 채점 입력 무결성 위반 — 조용히 넘기지 않고 명시적으로 던진다.

    정답지↔실행결과의 짝(case_id)이 맞지 않으면(레코드 없는 케이스·고아 레코드·중복 case_id·빈 입력)
    채점 숫자를 믿을 수 없으므로 채점 전에 throw 한다. RoutingEvalError 와 같은 정직성 패턴.
    """


class RetrievalMetricSummary(BaseModel):
    """검색 지표 한 종의 매크로 평균 + scorable 분모.

    지표마다 채점 가능한 케이스가 다르다(어떤 케이스는 expected_spans, 어떤 케이스는
    expected_chunk_ids 만 라벨됨). 그래서 분모(scored_cases)를 지표별로 따로 들고, 채점된
    케이스가 0건이면 mean 은 None 으로 둬 0 나누기·가짜 0.0 을 피한다.
    """

    scored_cases: int  # 이 지표가 채점된 케이스 수 (매크로 평균의 분모)
    mean: float | None  # 케이스 평균. scored_cases==0 이면 None


class PerCaseRetrieval(BaseModel):
    """케이스(=질문) 한 건의 검색 지표 분해. None = 이 케이스에선 그 지표 채점 불가(분모 제외).

    라벨 둘 다 없는 미라벨 케이스도 전부 None 으로 여기에 남긴다(어느 케이스가 왜 빠졌는지
    보이게 — 사일런트 드롭 금지). video_id 를 동봉해 리포트가 result 만으로 per-video 표를
    그릴 수 있게 한다(format_routing_report 가 result 만 받는 컨벤션과 일치).
    """

    case_id: str
    video_id: str
    coverage_recall: float | None  # expected_spans 있을 때만
    exact_recall: float | None  # expected_chunk_ids 있을 때만 (baseline 보조)
    mrr: float | None  # expected_spans 있을 때만
    ndcg: float | None  # expected_spans 있을 때만 (span-coverage 버전)


class RetrievalEvalResult(BaseModel):
    """Retrieval Eval 채점 결과(한 view 분). report.py 가 사람이 읽는 리포트로 포맷한다.

    retrieved↔reranked 비교는 use 를 바꿔 두 번 채점한 결과를 리포트가 나란히 놓는다.
    """

    k: int  # top-K 절단 기준 (coverage·exact·ndcg 에 적용, MRR 은 전체 리스트)
    use: str  # "retrieved" | "reranked" — 어느 순위 리스트를 채점했나
    total_cases: int  # 짝지어 채점에 들어온 전체 케이스 수
    skipped_unlabeled: int  # expected_spans·expected_chunk_ids 둘 다 없어 어떤 지표도 못 낸 케이스
    coverage_recall: RetrievalMetricSummary  # 헤드라인 (config 불변)
    exact_recall: RetrievalMetricSummary  # baseline 보조 (재인덱싱 후 0 로 떨어지는 게 정상)
    mrr: RetrievalMetricSummary
    ndcg: RetrievalMetricSummary
    per_case: list[PerCaseRetrieval]  # 미라벨 포함 전체 케이스 분해


class ExpectationEvalError(Exception):
    """Expectation Eval 채점 입력 무결성 위반 — 조용히 넘기지 않고 명시적으로 던진다.

    정답지↔실행결과의 짝(case_id)이 맞지 않으면(레코드 없는 케이스·고아 레코드·중복 case_id·빈 입력)
    채점 숫자를 믿을 수 없으므로 채점 전에 throw 한다. Routing/Retrieval/AnchorEvalError 와 같은
    정직성 패턴.
    """


ExpectationOutcome = Literal["answered", "refused"]
"""시스템의 실제 행동 판독 — predicted_anchor_secs 가 있으면 answered(검증 인용 ≥1),
비면 refused(인용 0건 = no_grounding). crashed(predicted_route None)는 채점 전 제외라
위반 행동엔 등장하지 않는다(#66 U2)."""


class ExpectationViolation(BaseModel):
    """기대와 실제 행동이 어긋난 케이스 한 건 — 디버깅용(어느 질문이 어떻게 어긋났나)."""

    case_id: str
    expectation: Expectation  # 사람이 라벨한 기대
    outcome: ExpectationOutcome  # 실제 행동


class ExpectationScore(BaseModel):
    """expectation 이 이 라벨인 케이스들의 준수율 집계 (RouteScore 와 동형)."""

    expectation: Expectation
    total: int  # 이 라벨의 채점 대상 수 (crashed 제외, per_expectation 에는 등장 라벨만)
    compliant: int
    compliance: float  # compliant / total


class ExpectationEvalResult(BaseModel):
    """Expectation Eval 채점 결과. report.py 가 사람이 읽는 리포트로 포맷한다.

    ambiguous(채점 대상 아님)·crashed(판정 불가)는 분모에서 빼되 건수·목록으로 노출한다 —
    routing 의 excluded_ambiguous 관례와 같은 투명성(사일런트 드롭 금지).
    """

    total: int  # 채점한 케이스 수 (ambiguous·crashed 제외)
    compliant: int  # 기대 행동과 일치한 케이스 수
    compliance: float  # compliant / total (total==0 이면 0.0)
    per_expectation: list[ExpectationScore]  # Expectation 정의 순서, 등장 라벨만
    violations: list[ExpectationViolation]  # 기대와 어긋난 케이스
    excluded_ambiguous: int  # 채점 대상 아님 (건수만 노출)
    crashed_case_ids: list[str]  # 실행 크래시로 판정 불가 (건수 = len)


class AnchorEvalError(Exception):
    """Anchor Eval 채점 입력 무결성 위반 — 조용히 넘기지 않고 명시적으로 던진다.

    정답지↔실행결과의 짝(case_id)이 맞지 않으면(레코드 없는 케이스·고아 레코드·중복 case_id·빈 입력)
    채점 숫자를 믿을 수 없으므로 채점 전에 throw 한다. Routing/RetrievalEvalError 와 같은 정직성 패턴.
    """


class RouteAnchorScore(BaseModel):
    """expected_route 가 이 route 인 라벨된 케이스들의 anchor 적중 집계.

    factual anchor 는 매칭 Segment.start_sec(정밀)이고 overview 는 Chapter.start_sec(뭉툭)라
    Anchor Eval 은 주로 factual 에서 의미 있다 → route 별로 분리해 본다.
    """

    route: Route
    labeled: (
        int  # 이 route 의 expected_anchor_sec 라벨된 케이스 수 (>0, per_route 엔 등장 route 만)
    )
    hits: int
    errors: int  # 답변은 났는데 anchor 0건 (도출 실패)
    hit_rate: float  # hits / labeled


class PerCaseAnchor(BaseModel):
    """케이스(=질문) 한 건의 anchor 채점 분해. 미라벨 케이스도 남긴다(사일런트 드롭 금지).

    어느 케이스가 hit/miss/error 인지, 미라벨이라 왜 빠졌는지 보이게 한다. video_id 를 동봉해
    리포트가 result 만으로 per-video 표를 그릴 수 있게 한다(RetrievalEvalResult 와 같은 컨벤션).
    """

    case_id: str
    video_id: str
    expected_route: Route
    expected_anchor_sec: int | None  # None = 미라벨(outcome="skipped")
    predicted_anchor_secs: list[int]  # U4 가 validate_for_route 로 도출
    tolerance_sec: int | None  # 실제 적용한 허용오차 (skipped 면 None)
    outcome: Literal["hit", "miss", "error", "skipped"]


class AnchorEvalResult(BaseModel):
    """Anchor Eval 채점 결과. report.py(U5)가 사람이 읽는 리포트로 포맷한다.

    hit_rate 분모(labeled)에는 errors(답변 났는데 anchor 0건)도 포함한다 — 도출 실패도 anchor
    실패로 집계하는 정직한 기본값. errors 는 별도 필드로도 노출해 리포트에서 분리 표기한다.
    """

    total_cases: int  # 짝지어 채점에 들어온 전체 케이스 수
    labeled: int  # expected_anchor_sec 라벨된 케이스 수 = hit_rate 분모
    skipped_unlabeled: int  # expected_anchor_sec is None (분모 제외)
    hits: int
    misses: int  # labeled - hits - errors (명시 보관, RoutingEvalResult 와 같은 house style)
    errors: int  # 답변 났는데 anchor 0건 (도출 실패)
    hit_rate: float | None  # hits / labeled, labeled==0 이면 None (0 나누기 회피)
    per_route: list[RouteAnchorScore]  # expected_route 에 등장한 route 만
    per_case: list[PerCaseAnchor]  # 미라벨 포함 전체 케이스 분해
