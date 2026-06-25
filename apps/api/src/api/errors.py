"""표준 에러 응답 계약 — 공유 모델 + 전역 exception handler (#36).

모든 REST 4xx/5xx 응답을 최상위 ``{error_code, message, retryable}`` 형태로 통일한다(FastAPI 기본
``{"detail": ...}`` 중첩 제거). SSE error 프레임도 같은 본문 빌더(:func:`error_body`)를 써서 REST 와
모양을 맞춘다(SSE 는 200 이 이미 나간 뒤라 핸들러가 못 잡으므로 라우터가 직접 프레임을 만든다).

도메인·애플리케이션 예외 → HTTP 코드 매핑을 :func:`register_exception_handlers` 한 곳에 모으고,
라우터는 도메인 예외를 throw 만 한다. 예상 못한 예외는 catch-all 이 ``internal_error`` 로 마감한다
(민감 정보 비노출 — 사용자엔 일반 메시지, 스택은 서버 로그로만).
"""

import logging
from enum import StrEnum
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from application.register_video_service import VideoTooLongError
from domain.url_parsing import InvalidYouTubeUrlError
from ports.transcript_source import MetadataUnavailableError, PrivateVideoError

logger = logging.getLogger(__name__)


class ErrorCode(StrEnum):
    """REST/SSE 응답으로 매핑되는 에러 코드.

    인덱싱 job 실패 코드(chapter_split_failed 등)는 application.indexing_pipeline 이 소유한다
    (job.error 데이터 필드라 이 핸들러를 안 탄다 — 소유권 분리). 알 수 없는 경로 404·405 등
    프레임워크 기본 응답은 HTTPStatus 이름에서 코드를 도출한다(:func:`_generic_code`)."""

    INVALID_URL = "invalid_url"
    INVALID_REQUEST = "invalid_request"
    PRIVATE_VIDEO = "private_video"
    NO_TRANSCRIPT = "no_transcript"
    VIDEO_TOO_LONG = "video_too_long"
    METADATA_UNAVAILABLE = "metadata_unavailable"
    AUTH_REQUIRED = "auth_required"
    VIDEO_NOT_FOUND = "video_not_found"
    INDEXING_INCOMPLETE = "indexing_incomplete"
    JOB_NOT_FOUND = "job_not_found"
    NO_GROUNDING = "no_grounding"
    INTERNAL_ERROR = "internal_error"


class ErrorResponse(BaseModel):
    """표준 에러 응답 스키마 (OpenAPI 노출용)."""

    error_code: str
    message: str
    retryable: bool


def error_body(code: str, message: str, *, retryable: bool) -> dict[str, Any]:
    """REST·SSE 공용 에러 본문 빌더. SSE 는 이 dict 를 그대로 ``data:`` 에 직렬화한다."""
    return {"error_code": code, "message": message, "retryable": retryable}


# 사용자 노출 메시지 — 내부 식별자·스택 비노출(일반화).
_MSG_INVALID_URL = "Invalid YouTube URL."
_MSG_METADATA_UNAVAILABLE = (
    "Video metadata is unavailable (live or upcoming streams are not supported)."
)
_MSG_INVALID_REQUEST = "Request validation failed."
_MSG_INTERNAL_ERROR = "Internal server error."
_MSG_PRIVATE_VIDEO = "This video is private or not available in your region."


def _generic_code(status_code: int) -> str:
    """프레임워크 기본 HTTP 에러(알 수 없는 경로 404·405 등)의 error_code 를 상태에서 도출."""
    try:
        return HTTPStatus(status_code).name.lower()
    except ValueError:
        return "http_error"


def register_exception_handlers(app: FastAPI) -> None:
    """도메인·HTTP·검증·예상외 예외를 표준 최상위 본문으로 변환하는 핸들러를 등록한다."""

    @app.exception_handler(InvalidYouTubeUrlError)
    async def _invalid_url(_request: Request, _exc: InvalidYouTubeUrlError) -> JSONResponse:
        return JSONResponse(
            status_code=HTTPStatus.BAD_REQUEST,
            content=error_body(ErrorCode.INVALID_URL, _MSG_INVALID_URL, retryable=False),
        )

    @app.exception_handler(VideoTooLongError)
    async def _video_too_long(_request: Request, exc: VideoTooLongError) -> JSONResponse:
        return JSONResponse(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            content=error_body(
                ErrorCode.VIDEO_TOO_LONG,
                f"Video duration {exc.duration_sec}s exceeds the 90-minute limit.",
                retryable=False,
            ),
        )

    @app.exception_handler(PrivateVideoError)
    async def _private_video(_request: Request, _exc: PrivateVideoError) -> JSONResponse:
        return JSONResponse(
            status_code=HTTPStatus.FORBIDDEN,
            content=error_body(ErrorCode.PRIVATE_VIDEO, _MSG_PRIVATE_VIDEO, retryable=False),
        )

    @app.exception_handler(MetadataUnavailableError)
    async def _metadata_unavailable(
        _request: Request, _exc: MetadataUnavailableError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            content=error_body(
                ErrorCode.METADATA_UNAVAILABLE, _MSG_METADATA_UNAVAILABLE, retryable=False
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        # 라우터가 표준 dict 를 detail 로 던졌으면 최상위로 풀어 반환. 문자열 detail(알 수 없는
        # 경로 404·405 Method Not Allowed 등 프레임워크 기본)은 표준 형태로 감싼다(비표준 누수 방지).
        detail = exc.detail
        if isinstance(detail, dict) and "error_code" in detail:
            body = detail
        else:
            body = error_body(
                _generic_code(exc.status_code),
                str(detail),
                retryable=exc.status_code >= HTTPStatus.INTERNAL_SERVER_ERROR,
            )
        return JSONResponse(status_code=exc.status_code, content=body)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        # 요청 body·쿼리 검증 실패. 어느 필드가 틀렸는지는 노출하지 않고 일반화한다.
        return JSONResponse(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            content=error_body(ErrorCode.INVALID_REQUEST, _MSG_INVALID_REQUEST, retryable=False),
        )

    @app.exception_handler(Exception)
    async def _unhandled(_request: Request, _exc: Exception) -> JSONResponse:
        # 최후 방어선: 매핑되지 않은 모든 예외 → 표준 internal_error. 스택은 서버 로그로만 남기고
        # (logger.exception) 사용자에겐 일반 메시지만(토큰·키·PII 비노출 — 루트 절대 규칙).
        logger.exception("Unhandled exception during request")
        return JSONResponse(
            status_code=HTTPStatus.INTERNAL_SERVER_ERROR,
            content=error_body(ErrorCode.INTERNAL_ERROR, _MSG_INTERNAL_ERROR, retryable=True),
        )
