"""ask_history 접근 포트 — Ask 1회 결과(성공·근거부족·인프라오류)를 영속화한다.

저장은 service_role 어댑터가 RLS(user_id = auth.uid())를 우회한다(쓰기는 신뢰된 백엔드만 수행,
클라이언트는 읽기만 — videos/chapters 와 동일). 조회 메서드(list_by_video/get)는 후속 단위(U3)에서 추가한다.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class AskHistoryRecord:
    """ask_history 한 행. 세 결과 경로 모두 이 DTO 로 저장한다.

    answer/citations/route 는 결과 경로에 따라 None 일 수 있다(인프라오류는 답변 생성 전 실패 →
    answer/route None, citations 는 성공 외 None). latency_ms 는 모든 경로에서 측정해 채운다.
    created_at 은 DB default(now())가 채우므로 저장 시 미지정(None) — 조회 시에만 값이 실린다.
    """

    ask_id: str
    user_id: str
    video_id: str
    query: str
    answer: str | None  # 인프라오류(답변 생성 전 실패) 시 None
    citations: list[dict[str, object]] | None  # asdict(Citation) 직렬화, 성공 외 None
    route: str | None  # 인프라오류 시 None(라우팅 전/도중 실패)
    latency_ms: int
    error_code: str | None  # None=성공 / "no_grounding" / "internal_error"
    created_at: datetime | None = None  # 저장 시 미지정(DB now()), 조회 시 채워짐


class AskHistoryStore(Protocol):
    def save(self, record: AskHistoryRecord) -> None:
        """Ask 결과 한 건을 저장한다. ask_id 는 호출자가 생성(앱 측 멱등 키)."""
        ...

    def list_by_video(self, user_id: str, video_id: str, limit: int) -> list[AskHistoryRecord]:
        """본인·해당 영상 기록을 created_at DESC 로 최대 limit 건 반환.

        소유권은 user_id 필터로 보장한다(service_role 로 RLS 를 우회하므로 WHERE 로 격리).
        """
        ...
