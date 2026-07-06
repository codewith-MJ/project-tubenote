"""질의 → Route 분류 (LLM few-shot 단독, temperature=0).

모든 질의를 LLM 2-class 분류 하나로 가른다(D-017) — 표면어 규칙(부분문자열)은 문장의
목적어를 보지 못해 "X 개념을 요약해줘" 류 factual 을 overview 로 오분류하는 구조적 결함이
있어 두지 않는다. temperature=0 으로 같은 질의 → 같은 Route 를 보장하고, 빈 질의만 LLM
호출 없이 factual 기본값.

프롬프트는 '대상의 범위'를 판단 기준으로 세우고 '요약'·'정리' 같은 표면어가 기준이 아님을
명시한다. few-shot 은 같은 표면어가 양쪽으로 갈리는 경계쌍(예: "X 개념을 요약해줘" ↔
"이 영상 요약해줘")에 집중한다(R-012, B3 확정 프롬프트 — 문구 변경 시 골든셋 재측정 필요).
LLM 호출 실패는 fallback 없이 전파한다.
"""

import logging
from typing import Literal

from pydantic import BaseModel

from domain.routing import Route
from ports.llm_client import LLMClient, Message

logger = logging.getLogger(__name__)

# 라우터 판정은 결정적이어야 한다(같은 질의 → 같은 Route). 0 = 최빈 토큰만 선택.
_ROUTER_TEMPERATURE = 0.0


class _LlmRoute(BaseModel):
    route: Literal["factual", "overview"]


_SYSTEM_PROMPT = (
    "당신은 영상 Q&A 시스템의 라우터입니다. 사용자 질의를 정확히 두 갈래 중 하나로 분류하세요.\n\n"
    "- factual: 영상 속 특정 대상(용어·인물·사실·특정 개념·세부 내용)을 묻는 질문.\n"
    "- overview: 영상 전체를 아우르는 종합을 원하는 질문. 전체 흐름이나 핵심을 한꺼번에 원함.\n\n"
    "핵심 판단: 질문이 가리키는 '대상의 범위'로 가르세요. "
    "특정 대상 하나에 한정되면 factual, 영상 전체를 아우르면 overview.\n"
    "'핵심', '정리', '중요', '요약' 같은 단어의 유무는 판단 기준이 아닙니다 — "
    "이 단어들은 factual·overview 양쪽 질문에 모두 나타납니다. "
    '대상이 특정되면(예: "핵심 개념 A", "X를 요약") factual, 영상 전체를 가리키면 overview입니다.\n'
    "판단이 애매하면 factual로 분류하세요(특정 검색이 더 안전합니다).\n\n"
    "예시:\n"
    '- "이 영상에서 추천한 책 제목이 뭐야?" → factual\n'
    '- "핵심 개념 A가 뭐야?" → factual\n'
    '- "X 개념 정리해줘" → factual\n'
    '- "X 개념을 요약해줘" → factual\n'
    '- "X가 말한 세 가지 원칙을 요약해줘" → factual\n'
    '- "정리해고가 뭐야?" → factual\n'
    '- "이 영상 핵심 3가지 알려줘" → overview\n'
    '- "이 영상 요약해줘" → overview\n'
    '- "결론이 뭐야?" → overview\n'
    '- "이 사람이 결국 하고 싶은 말이 뭐야?" → overview\n'
    '- "what\'s the key concept of X?" → factual\n'
    '- "what are the main points?" → overview'
)


def classify_route(query: str, llm: LLMClient) -> Route:
    """질의를 Route로 분류한다. 빈 질의는 factual 기본, 나머지는 LLM few-shot."""
    if not query.strip():
        logger.info("route=factual path=blank")
        return "factual"

    result = llm.complete(_build_messages(query), _LlmRoute, temperature=_ROUTER_TEMPERATURE)
    logger.info("route=%s path=llm", result.route)
    return result.route


def _build_messages(query: str) -> list[Message]:
    return [Message("system", _SYSTEM_PROMPT), Message("user", query)]
