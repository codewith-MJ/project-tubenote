"""골든셋 라벨링 보조 — 영상 자막을 [mm:ss] 텍스트 줄로 stdout 덤프(#52 U2).

작성자가 타임라인을 보고 expected_spans·expected_anchor_sec 를 실제 Segment 시각에서 고르게 한다.
인덱싱과 동일한 YtDlpTranscriptSource 를 써, 라벨이 평가 시스템의 자막 시간축과 같은 초를 가리키게 한다.

실행: cd apps/api && PYTHONPATH=src uv run python -m eval.dump_transcript <video_id>
"""

import argparse

from adapters.ytdlp.transcript_source import YtDlpTranscriptSource
from ports.transcript_source import Transcript, TranscriptSource


def _format_mmss(sec: int) -> str:
    """초 정수를 mm:ss 로. graph.nodes 의 동명 헬퍼와 같은 표기지만, eval 도구가 graph 내부
    private 에 의존하지 않도록 여기 인라인한다(2줄 중복 < 레이어 간 결합)."""
    minutes, seconds = divmod(sec, 60)
    return f"{minutes:02d}:{seconds:02d}"


def format_transcript(transcript: Transcript) -> str:
    """Segment 들을 '[mm:ss] 텍스트' 줄로(start_sec 오름차순 그대로)."""
    return "\n".join(f"[{_format_mmss(s.start_sec)}] {s.text}" for s in transcript.segments)


def dump_transcript(video_id: str, source: TranscriptSource | None = None) -> str:
    """video_id 자막을 가져와 덤프 문자열로. source 미주입 시 실 yt-dlp 어댑터(인덱싱 경로와 동일)."""
    src = source or YtDlpTranscriptSource()
    return format_transcript(src.fetch_transcript(video_id))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m eval.dump_transcript")
    parser.add_argument("video_id", help="YouTube video id (예: mhnZOuN1xLk)")
    args = parser.parse_args(argv)
    # NoTranscriptError·PrivateVideoError 등은 잡지 않고 전파한다(사일런트 금지, 절대 규칙).
    print(dump_transcript(args.video_id))


if __name__ == "__main__":
    main()
