"""YouTube URL → video_id 정규화 (도메인 모듈, 외부 의존 0)."""

import re
from urllib.parse import parse_qs, urlparse

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_YOUTUBE_HOSTS = {"youtube.com", "youtu.be"}
_PATH_ID_PREFIXES = ("embed", "shorts", "v")


class InvalidYouTubeUrlError(ValueError):
    """URL을 YouTube video_id로 정규화할 수 없을 때 발생."""


def extract_video_id(url: str) -> str:
    """YouTube URL을 11자 video_id로 정규화한다. 실패 시 InvalidYouTubeUrlError."""
    parsed = urlparse(url if "://" in url else f"https://{url}")
    host = parsed.netloc.lower().removeprefix("www.").removeprefix("m.").removeprefix("music.")
    if host not in _YOUTUBE_HOSTS:
        raise InvalidYouTubeUrlError(f"지원하지 않는 host: {parsed.netloc!r}")

    segments = [seg for seg in parsed.path.split("/") if seg]
    if host == "youtu.be":
        candidate = segments[0] if segments else None
    elif segments and segments[0] in _PATH_ID_PREFIXES:
        candidate = segments[1] if len(segments) > 1 else None
    else:
        candidate = parse_qs(parsed.query).get("v", [None])[0]

    if candidate is None or not _VIDEO_ID_RE.match(candidate):
        raise InvalidYouTubeUrlError(f"video_id를 추출할 수 없음: {url!r}")
    return candidate
