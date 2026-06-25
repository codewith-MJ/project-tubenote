import pytest

from domain.url_parsing import InvalidYouTubeUrlError, extract_video_id


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("https://m.youtube.com/watch?v=_-aBcDeF123&t=42s", "_-aBcDeF123"),
        ("youtu.be/dQw4w9WgXcQ?si=track", "dQw4w9WgXcQ"),
    ],
)
def test_extract_video_id_normalizes_supported_formats(url: str, expected: str) -> None:
    assert extract_video_id(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://vimeo.com/123456789",
        "https://www.youtube.com/",
        "",
        "not a url",
        "https://youtu.be/short",
    ],
)
def test_extract_video_id_rejects_invalid_urls(url: str) -> None:
    with pytest.raises(InvalidYouTubeUrlError):
        extract_video_id(url)
