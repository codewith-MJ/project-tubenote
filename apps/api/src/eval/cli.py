"""평가 하네스 CLI — 정답지를 실제 그래프로 돌려 라우팅 리포트를 출력한다(#48 U4).

`python -m eval` 의 본체. U1~U3 부품(로더·라우터 그래프·실행·채점·리포트)을 한 줄로 꿰어,
#48 이 요구하는 "데이터→실행→메트릭→리포트 종단 관통"을 실제 OpenAI 호출(라이브)로 증명한다.

evaluate_routing 은 그래프를 주입받는 순수 합성이라 가짜 LLM 으로 테스트되고, main 은 설정·실제 LLM 을
엮는 얇은 셸이라 라이브 실행으로 검증한다(라우터 전용 그래프라 Qdrant·임베딩 없이 OPENAI_API_KEY 만 필요).
"""

from langgraph.graph.state import CompiledStateGraph

from adapters.openai.llm_client import OpenAILLMClient
from api.config import get_settings
from api.tracing import init_tracing
from eval.golden_set import load_golden_set
from eval.report import format_routing_report
from eval.routing_eval import score_routing
from eval.runner import run_eval
from eval.schema import EvalCase
from graph.build import build_routing_graph
from graph.state import AgentState


def evaluate_routing(graph: CompiledStateGraph[AgentState], cases: list[EvalCase]) -> str:
    """라우팅 평가 파이프라인 합성: 실행 → 채점 → 리포트(마크다운 문자열).

    run_eval·score_routing·format_routing_report 의 연결 순서가 이 함수의 책임이다(각 부품은
    U2·U3 에서 개별 검증됨). graph 를 받으므로 라이브/가짜 LLM 양쪽에서 동일하게 쓴다.
    """
    records = run_eval(graph, cases)
    result = score_routing(cases, records)
    return format_routing_report(result)


def main() -> None:
    """라이브 진입점: 설정 로드 → 트레이싱 → 실제 OpenAI 라우터로 시드 라우팅 측정 → stdout 출력.

    init_tracing 을 그래프 빌드 전에 호출해(api.main 패턴) LANGSMITH_TRACING=true 이면 run_id 가
    실제 LangSmith run 으로 잡힌다. 빈 OPENAI_API_KEY 면 from_api_key 가 즉시 명시적으로 실패한다.
    GoldenSetError·RoutingEvalError 는 잡지 않고 전파해 비정상 종료시킨다(사일런트 금지).
    """
    settings = get_settings()
    init_tracing(settings)
    llm = OpenAILLMClient.from_api_key(settings.OPENAI_API_KEY, model=settings.OPENAI_CHAT_MODEL)
    cases = load_golden_set()
    graph = build_routing_graph(llm)
    print(evaluate_routing(graph, cases))
