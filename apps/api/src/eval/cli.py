"""평가 하네스 CLI — 정답지를 실제 그래프로 돌려 리포트를 출력한다.

`python -m eval` 의 본체. 데이터(골든셋)→실행(run_eval)→메트릭→리포트를 한 줄로 꿰어, full ask
그래프(Router→Retrieve→Rerank?→Answer)를 실제로 돌린 라우팅·검색·앵커·기대준수 4리포트를
라이브로 낸다. `--expectation` 으로 골든셋을 라벨 부분집합으로 좁혀 돌릴 수 있다(#66 U2 —
temperature 표적 반복 실험용).

evaluate_routing·evaluate_full 은 그래프를 주입받는 순수 합성이라 가짜 그래프로 테스트되고, main 은
설정·실제 어댑터를 엮는 얇은 셸이라 라이브 실행으로 검증한다. 검색·앵커 점수는 골든셋에
expected_spans·expected_anchor_sec 라벨이 채워지기 전까지 skipped 로 렌더된다(라벨링은 후속 작업).
"""

import argparse
from typing import Literal, get_args

from langgraph.graph.state import CompiledStateGraph

from adapters.bm25.sparse_index import Bm25SparseIndex
from adapters.openai.llm_client import OpenAILLMClient
from adapters.qdrant.vector_store import QdrantVectorStore
from api.composition import make_bm25_rebuild, make_embedder, make_reranker
from api.config import get_settings
from api.tracing import init_tracing
from application.retrieve_service import FACTUAL_RETRIEVE_TOP_K
from eval.anchor_eval import score_anchors
from eval.expectation_eval import score_expectations
from eval.golden_set import load_golden_set
from eval.report import (
    format_anchor_report,
    format_expectation_report,
    format_retrieval_report,
    format_routing_report,
)
from eval.retrieval_eval import score_retrieval
from eval.routing_eval import score_routing
from eval.runner import run_eval
from eval.schema import EvalCase, Expectation
from graph.build import build_ask_graph
from graph.state import AgentState

# 검색 리포트 헤드라인 뷰 — overview 가 rerank 를 우회해 reranked 뷰 집계는 평균을 왜곡하므로,
# 모든 케이스가 거치는 retrieved(검색 직후 순위)만 헤드라인으로 채점한다. score_retrieval 의
# use="reranked" 능력은 남겨 두되 리포트는 쓰지 않는다(#50 스코프 결정).
_RETRIEVAL_VIEW: Literal["retrieved"] = "retrieved"


def evaluate_routing(graph: CompiledStateGraph[AgentState], cases: list[EvalCase]) -> str:
    """라우팅 평가 파이프라인 합성: 실행 → 채점 → 리포트(마크다운 문자열).

    run_eval·score_routing·format_routing_report 의 연결 순서가 이 함수의 책임이다(각 부품은
    개별 검증됨). graph 를 받으므로 라이브/가짜 그래프 양쪽에서 동일하게 쓴다.
    """
    records = run_eval(graph, cases)
    result = score_routing(cases, records)
    return format_routing_report(result)


def evaluate_full(graph: CompiledStateGraph[AgentState], cases: list[EvalCase], *, k: int) -> str:
    """full 그래프 합성: run_eval 1회로 routing·retrieval·anchor·expectation 4리포트를 잇는다.

    한 번의 실행 결과(records)를 네 채점기가 공유한다 — 검색·앵커는 같은 state 에서 나온
    retrieved/reranked_spans·predicted_anchor_secs 를, 기대준수는 predicted_anchor_secs 유무
    (답변/거부 판독)를 소비한다. 리포트는 \\n 으로 이어 붙인다.
    """
    records = run_eval(graph, cases)
    routing = format_routing_report(score_routing(cases, records))
    retrieval = format_retrieval_report(score_retrieval(cases, records, k=k, use=_RETRIEVAL_VIEW))
    anchor = format_anchor_report(score_anchors(cases, records))
    expectation = format_expectation_report(score_expectations(cases, records))
    return "\n".join([routing, retrieval, anchor, expectation])


def filter_cases_by_expectation(cases: list[EvalCase], labels: list[str]) -> list[EvalCase]:
    """골든셋을 expectation 라벨 부분집합으로 좁힌다(#66 U6 표적 반복 실험용).

    미지의 라벨(오타)·필터 결과 0건은 조용히 넘기지 않고 ValueError 로 즉시 거부한다 —
    오타가 빈 부분집합 실행으로 위장하거나 채점기의 빈 입력 에러로 뭉뚱그려지지 않게.
    """
    valid = set(get_args(Expectation))
    unknown = sorted(set(labels) - valid)
    if unknown:
        raise ValueError(f"미지의 expectation 라벨: {unknown} (유효값: {sorted(valid)})")
    subset = [case for case in cases if case.expectation in labels]
    if not subset:
        raise ValueError(f"expectation={labels} 필터 결과가 0건 — 채점할 케이스가 없음")
    return subset


def main(argv: list[str] | None = None) -> None:
    """라이브 진입점: 설정 로드 → 트레이싱 → full ask 그래프로 시드 측정 → 4리포트 stdout 출력.

    `--expectation grounded,refuse-expected` 처럼 쉼표 목록을 주면 해당 라벨 케이스만 돌린다.
    어댑터는 api.composition 공유 팩토리로 구성한다(api.main 을 import 하면 create_app 부작용을
    타므로 회피). init_tracing 을 그래프 빌드 전에 호출해(api.main 패턴) LANGSMITH_TRACING=true 면
    run_id 가 실제 LangSmith run 으로 잡힌다. 빈 OPENAI_API_KEY 면 from_api_key 가 즉시 명시적으로
    실패한다. GoldenSetError·ValueError(필터) 등은 잡지 않고 전파해 비정상 종료시킨다(사일런트 금지).
    """
    parser = argparse.ArgumentParser(prog="python -m eval", description="골든셋 평가 하네스")
    parser.add_argument(
        "--expectation",
        default=None,
        help="쉼표 구분 expectation 라벨 목록 — 해당 라벨 케이스만 실행 (예: refuse-expected,correction-expected)",
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    init_tracing(settings)
    llm = OpenAILLMClient.from_api_key(settings.OPENAI_API_KEY, model=settings.OPENAI_CHAT_MODEL)
    embedder = make_embedder(settings)
    vector_store = QdrantVectorStore.from_url(
        settings.QDRANT_URL,
        collection=settings.QDRANT_COLLECTION,
        dim=settings.EMBEDDING_DIM,
        api_key=settings.QDRANT_API_KEY or None,
    )
    sparse_index = Bm25SparseIndex(chunk_text_provider=make_bm25_rebuild(vector_store))
    reranker = make_reranker(settings)
    graph = build_ask_graph(
        embedder=embedder,
        vector_store=vector_store,
        sparse_index=sparse_index,
        llm=llm,
        reranker=reranker,
        answer_temperature=settings.OPENAI_ANSWER_TEMPERATURE,
    )
    cases = load_golden_set()
    if args.expectation is not None:
        labels = [label.strip() for label in args.expectation.split(",") if label.strip()]
        cases = filter_cases_by_expectation(cases, labels)
    print(evaluate_full(graph, cases, k=FACTUAL_RETRIEVE_TOP_K))
