"""IndexingPipeline — Stage 1~3 오케스트레이션 (아키텍처 02).

transcript_fetch → chapter_split → chunking 을 순차 실행하며, 각 Stage 진입 시
JobStore 상태 전이 + ProgressPublisher 이벤트(stage_started/stage_completed)를 발행한다.
실패는 fallback 없이 Job failed + error 이벤트로 명시 기록(NoTranscriptError·NoChaptersError).
그 외 예외는 삼키지 않고 전파한다(catch-all 금지).

Stage 결과의 source of truth 는 영속 저장소: chapters 는 ChapterStore 가 적재,
chunk 는 #6 에서 Qdrant 적재(이번 슬라이스는 메모리에서만 산출).

임시: Stage 4~7 미구현이라 Stage 3 완료 후 job 만 completed 로 표시한다(무한 running 회피).
      video.indexed_at 은 임베딩까지 끝나는 #6 에서 찍는다 — 검색 인덱스 0 인 상태로 영상을
      indexed 표시하면 Ask 가 거짓 활성화되기 때문(User Story 10). 이 임시 동작은 #6 에서 제거.
"""

from application.chapter_split_service import split_chapters
from domain.chapter_split import NoChaptersError
from domain.chunking import chunk
from ports.chapter_store import ChapterStore
from ports.job_store import JobStore
from ports.llm_client import LLMClient
from ports.progress_publisher import ProgressEvent, ProgressPublisher
from ports.transcript_source import NoTranscriptError, TranscriptSource

# Stage 이름·1-based 인덱스 (PRD GET /jobs). total_stages 는 전체 7개 중 현재 슬라이스가 1~3.
STAGE_TRANSCRIPT_FETCH = "transcript_fetch"
STAGE_CHAPTER_SPLIT = "chapter_split"
STAGE_CHUNKING = "chunking"
TOTAL_STAGES = 7

# 실패 error_code (SSE error 이벤트·indexing_jobs.error 에 기록).
ERROR_NO_TRANSCRIPT = "no_transcript"
ERROR_CHAPTER_SPLIT_FAILED = "chapter_split_failed"

# 사용자 노출 메시지 — video_id 등 내부 식별자 비노출(일반화).
_MSG_NO_TRANSCRIPT = "자막이 없어 인덱싱할 수 없습니다."
_MSG_CHAPTER_SPLIT_FAILED = "목차를 생성하지 못했습니다."


def run_indexing(
    job_id: str,
    video_id: str,
    duration_sec: int,
    *,
    transcript_source: TranscriptSource,
    llm: LLMClient,
    chapter_store: ChapterStore,
    job_store: JobStore,
    progress: ProgressPublisher,
) -> None:
    """job_id 에 대해 Stage 1~3 을 실행한다. 실패는 Job failed + error 이벤트로 기록."""
    try:
        _enter_stage(job_store, progress, job_id, STAGE_TRANSCRIPT_FETCH, 1)
        transcript = transcript_source.fetch_transcript(video_id)
        if not transcript.segments:
            raise NoTranscriptError(video_id)
        _exit_stage(progress, job_id, STAGE_TRANSCRIPT_FETCH, 1)

        _enter_stage(job_store, progress, job_id, STAGE_CHAPTER_SPLIT, 2)
        chapters = split_chapters(duration_sec, transcript.segments, llm)
        chapter_store.insert_all(video_id, chapters)
        _exit_stage(progress, job_id, STAGE_CHAPTER_SPLIT, 2)

        _enter_stage(job_store, progress, job_id, STAGE_CHUNKING, 3)
        chunk(video_id, transcript.segments, chapters)  # 메모리 산출만(#6 에서 Qdrant 적재)
        _exit_stage(progress, job_id, STAGE_CHUNKING, 3)
    except NoTranscriptError:
        _fail(job_store, progress, job_id, ERROR_NO_TRANSCRIPT, _MSG_NO_TRANSCRIPT)
        return
    except NoChaptersError:
        _fail(job_store, progress, job_id, ERROR_CHAPTER_SPLIT_FAILED, _MSG_CHAPTER_SPLIT_FAILED)
        return

    _temp_mark_complete(job_store, progress, job_id)


def _enter_stage(
    job_store: JobStore,
    progress: ProgressPublisher,
    job_id: str,
    stage: str,
    stage_index: int,
) -> None:
    job_store.start_stage(job_id, stage, stage_index)
    progress.publish(
        job_id,
        ProgressEvent(
            "stage_started",
            {"stage": stage, "stage_index": stage_index, "total_stages": TOTAL_STAGES},
        ),
    )


def _exit_stage(progress: ProgressPublisher, job_id: str, stage: str, stage_index: int) -> None:
    progress.publish(
        job_id,
        ProgressEvent("stage_completed", {"stage": stage, "stage_index": stage_index}),
    )


def _fail(
    job_store: JobStore,
    progress: ProgressPublisher,
    job_id: str,
    error_code: str,
    message: str,
) -> None:
    # Phase 1 의 두 실패(자막·목차)는 재시도해도 동일 결과 → retryable=False.
    job_store.mark_failed(job_id, error_code, message, retryable=False)
    progress.publish(
        job_id,
        ProgressEvent(
            "error",
            {"error_code": error_code, "message": message, "retryable": False},
        ),
    )


def _temp_mark_complete(
    job_store: JobStore,
    progress: ProgressPublisher,
    job_id: str,
) -> None:
    """임시 완료 처리 — job 만 completed. video.indexed_at 은 #6(임베딩 후)에서 찍는다.

    아직 검색 인덱스가 없어 indexed_at 을 NULL 로 둬야 Ask 가 거짓 활성화되지 않는다.
    completed 이벤트의 indexed_at 도 그래서 null."""
    job_store.mark_completed(job_id)
    progress.publish(
        job_id,
        ProgressEvent("completed", {"job_id": job_id, "indexed_at": None}),
    )
