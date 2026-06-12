"""POST /ask 요청 스키마 (Pydantic).

질문에 대한 답변을 SSE 로 스트리밍하는 엔드포인트의 입력. 응답은 JSON 본문이 아니라
text/event-stream 이라 응답 스키마는 두지 않는다(delta/done/error 프레임은 라우터가 직렬화).
"""

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    video_id: str
    query: str = Field(min_length=1)  # 빈 질의는 검색·생성 대상이 아님 → 422
