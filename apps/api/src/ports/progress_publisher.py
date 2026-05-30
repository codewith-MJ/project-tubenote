"""인덱싱 진행 이벤트 발행 포트 (SSE 출구).

IndexingPipeline 은 Stage 전이를 이 포트로만 흘려보낸다(아키텍처 02 §2).
구현체(Phase 1: 인메모리 큐, Phase 6: Redis pub/sub)는 adapters 에서 주입하고,
SSE 엔드포인트가 같은 큐를 구독해 클라이언트로 전달한다.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ProgressEvent:
    """SSE 한 건. event 는 stage_started | stage_completed | completed | error,
    data 는 이벤트별 페이로드(stage·stage_index·error_code 등)."""

    event: str
    data: dict[str, object]


class ProgressPublisher(Protocol):
    def publish(self, job_id: str, event: ProgressEvent) -> None: ...
