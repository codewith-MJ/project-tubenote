"""dump_transcript 테스트 — 순수 포맷터는 정확 문자열로, wiring 은 가짜 source 주입으로 검증.

네트워크(yt-dlp) 없이: format_transcript 는 Transcript 를 직접 만들어 단언하고,
dump_transcript 는 fetch_transcript 만 가진 가짜 source 를 주입해 fetch→format 연결을 확인한다.
실 네트워크 덤프는 라이브 검증(스크립트 직접 실행)으로 따로 본다.
"""

from domain.models import Segment
from eval.dump_transcript import dump_transcript, format_transcript
from ports.transcript_source import Transcript


class _FakeSource:
    """fetch_transcript 만 흉내내는 가짜 — dump_transcript 는 이 메서드만 쓴다(덕타이핑)."""

    def __init__(self, transcript: Transcript) -> None:
        self._transcript = transcript

    def fetch_transcript(self, video_id: str) -> Transcript:
        return self._transcript


def test_format_transcript_renders_mmss_lines() -> None:
    """각 Segment 를 '[mm:ss] 텍스트' 한 줄로 — 분/초 경계와 zero-pad 확인."""
    transcript = Transcript(
        kind="manual",
        segments=[
            Segment(start_sec=5, end_sec=8, text="안녕"),
            Segment(start_sec=83, end_sec=87, text="세계"),
        ],
    )

    assert format_transcript(transcript) == "[00:05] 안녕\n[01:23] 세계"


def test_dump_transcript_uses_injected_source() -> None:
    """주입한 source 의 fetch_transcript 결과를 포맷해 돌려준다(fetch→format wiring)."""
    transcript = Transcript(kind="auto", segments=[Segment(start_sec=0, end_sec=2, text="시작")])

    assert dump_transcript("vid", source=_FakeSource(transcript)) == "[00:00] 시작"
