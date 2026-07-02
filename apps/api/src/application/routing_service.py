"""질의 → Route 분류 (키워드 규칙 + LLM fallback).

domain 의 `classify_route_by_keywords`(보수적 부분문자열)를 먼저 적용해 명확한 overview 를
결정적으로 분기하고, 놓친 회색지대만 LLM few-shot 으로 분류한다. 키워드가 잡는 케이스는
LLM 도 거의 동의할 것들이라, 그 구간은 정확도 동급이면서 빠르고 결정적이다.

이 "키워드 우선 → LLM fallback" 은 측정용 베이스라인이다 — 결정 경로(keyword/llm)를 로그로
남겨, 두 경로의 정확도·기여를 eval 로 측정하고 키워드 목록 유지/확장/제거를 데이터로 정한다.

LLM few-shot 예시는 제외어(핵심·정리·중요·main)가 들어가되 의미가 갈리는 쌍에 집중한다.
LLM 이 실제로 받는 건 키워드를 놓친 질의뿐이라, 그 경계를 정확히 가르치는 게 목적이다.
'이 영상' 접두사를 factual·overview 양쪽에 두어 표면 패턴 과적합을 막는다.
LLM 호출 실패는 fallback 없이 전파한다.
"""

import logging
from typing import Literal

from pydantic import BaseModel

from domain.routing import Route, classify_route_by_keywords
from ports.llm_client import LLMClient, Message

logger = logging.getLogger(__name__)

# 라우터 판정은 결정적이어야 한다(같은 질의 → 같은 Route). 0 = 최빈 토큰만 선택.
_ROUTER_TEMPERATURE = 0.0


class _LlmRoute(BaseModel):
    route: Literal["factual", "overview"]


_SYSTEM_PROMPT = (
    "당신은 영상 Q&A 시스템의 라우터입니다. 사용자 질의를 정확히 두 갈래 중 하나로 분류하세요.\n\n"
    "- factual: 영상 속 특정 대상(용어·인물·사실·특정 개념·세부 내용)을 묻는 질문.\n"
    "- overview: 영상 전체를 종합·요약하는 질문. 전체 흐름이나 핵심을 한꺼번에 원함.\n\n"
    "핵심 판단: '특정 대상 하나'에 한정되면 factual, '전체를 아우르는 종합'이면 overview.\n"
    "'핵심', '정리', '중요' 같은 말이 있어도, 뒤에 특정 대상이 붙으면(예: \"핵심 개념 A\") factual입니다.\n"
    "판단이 애매하면 factual로 분류하세요(특정 검색이 더 안전합니다).\n\n"
    "예시:\n"
    '- "이 영상에서 추천한 책 제목이 뭐야?" → factual\n'
    '- "핵심 개념 A가 뭐야?" → factual\n'
    '- "X 개념 정리해줘" → factual\n'
    '- "정리해고가 뭐야?" → factual\n'
    '- "이 영상 핵심 3가지 알려줘" → overview\n'
    '- "결론이 뭐야?" → overview\n'
    '- "이 사람이 결국 하고 싶은 말이 뭐야?" → overview\n'
    '- "what\'s the key concept of X?" → factual\n'
    '- "what are the main points?" → overview'
)


def classify_route(query: str, llm: LLMClient) -> Route:
    """질의를 Route로 분류한다. 키워드 우선 → 놓치면 LLM few-shot."""
    if not query.strip():
        logger.info("route=factual path=blank")
        return "factual"

    by_keyword = classify_route_by_keywords(query)
    if by_keyword is not None:
        logger.info("route=%s path=keyword", by_keyword)
        return by_keyword

    result = llm.complete(_build_messages(query), _LlmRoute, temperature=_ROUTER_TEMPERATURE)
    logger.info("route=%s path=llm", result.route)
    return result.route


def _build_messages(query: str) -> list[Message]:
    return [Message("system", _SYSTEM_PROMPT), Message("user", query)]
