"""영상 등록 유즈케이스: URL → video_id → 3-state 분기 → 라이브러리 자동 추가.

DB 무지(無知). 모든 영속성은 포트 뒤에 있고 이 서비스는 순수 오케스트레이션만 한다.

3-state (PRD §API Contracts POST /videos):
  - 완료(indexed_at not null) → already_indexed=True (→200)
  - 진행 중 job 존재         → already_indexing=True (→202, 기존 job 공유)
  - 신규/과거 실패 재인덱싱   → 둘 다 False (→201, 새 job)
세 경우 모두 사용자 라이브러리에 자동 추가. 길이 초과는 부작용 전에 거부(→422).
"""

from dataclasses import dataclass

from application.indexing_pipeline import TOTAL_STAGES
from domain.url_parsing import extract_video_id
from ports.job_store import ActiveJobExists, JobStore
from ports.library_store import LibraryStore
from ports.transcript_source import TranscriptSource
from ports.video_store import VideoStore

MAX_DURATION_SEC = 5400  # 90분. 초과 영상은 등록 거부 (PRD §제약).
# TOTAL_STAGES 는 indexing_pipeline 이 단일 소유(=Stage 수). job 행에 같은 값을 저장해
# GET /jobs·SSE 진행도가 파이프라인과 어긋나지 않게 한다(PRD §API Contracts GET /jobs).


class VideoTooLongError(Exception):
    """영상 길이가 한도를 초과해 등록을 거부함 (→ HTTP 422 video_too_long)."""

    def __init__(self, duration_sec: int) -> None:
        super().__init__(f"영상 길이 {duration_sec}s 가 한도 {MAX_DURATION_SEC}s 초과")
        self.duration_sec = duration_sec


@dataclass(frozen=True)
class RegisterResult:
    video_id: str
    job_id: str | None
    already_indexed: bool
    already_indexing: bool
    newly_added: bool  # 라이브러리에 이번 등록으로 새로 담겼으면 True (이미 보유면 False)


class RegisterVideoService:
    def __init__(
        self,
        *,
        video_store: VideoStore,
        job_store: JobStore,
        library_store: LibraryStore,
        transcript_source: TranscriptSource,
    ) -> None:
        self._videos = video_store
        self._jobs = job_store
        self._library = library_store
        self._transcripts = transcript_source

    def register(self, user_id: str, url: str) -> RegisterResult:
        video_id = extract_video_id(url)  # 실패 시 InvalidYouTubeUrlError 전파 (→400)

        video = self._videos.get(video_id)
        if video is not None and video.indexed_at is not None:
            return self._add_and_result(user_id, video_id, None, indexed=True, indexing=False)

        running = self._jobs.find_running_by_video(video_id)
        if running is not None:
            return self._add_and_result(
                user_id, video_id, running.job_id, indexed=False, indexing=True
            )

        if video is None:  # 영상 row 없을 때만 메타 fetch·길이검사·생성
            metadata = self._transcripts.fetch_metadata(video_id)
            if metadata.duration_sec > MAX_DURATION_SEC:
                raise VideoTooLongError(metadata.duration_sec)
            self._videos.create(video_id, metadata.title, metadata.duration_sec)

        try:
            job = self._jobs.create(user_id, video_id, TOTAL_STAGES)
        except ActiveJobExists:  # 동시 등록 레이스 → 기존 job 재조회 후 202 로 전환
            running = self._jobs.find_running_by_video(video_id)
            if running is None:  # 사일런트 실패 금지: 충돌인데 진행 중 job 이 안 보이면 재throw
                raise
            return self._add_and_result(
                user_id, video_id, running.job_id, indexed=False, indexing=True
            )

        return self._add_and_result(user_id, video_id, job.job_id, indexed=False, indexing=False)

    def _add_and_result(
        self,
        user_id: str,
        video_id: str,
        job_id: str | None,
        *,
        indexed: bool,
        indexing: bool,
    ) -> RegisterResult:
        newly_added = self._library.add(user_id, video_id)
        return RegisterResult(
            video_id=video_id,
            job_id=job_id,
            already_indexed=indexed,
            already_indexing=indexing,
            newly_added=newly_added,
        )
