"""Route 타입 정의 (도메인 모듈, 외부 의존 0).

질의를 Route 로 분류하는 일 자체는 application 레이어(routing_service)가 LLM 으로 수행한다.
"""

from typing import Literal

Route = Literal["factual", "overview"]
