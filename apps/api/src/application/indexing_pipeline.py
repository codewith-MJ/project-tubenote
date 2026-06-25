"""IndexingPipeline — Stage 1~7 오케스트레이션 (아키텍처 02).

transcript_fetch → chapter_split → chunking → chapter_summarize → embedding → qdrant_upsert →
bm25_build 를 순차 실행하며, 각 Stage 진입 시 JobStore 상태 전이 + ProgressPublisher 이벤트
(stage_started/stage_completed)를 발행한다. 완주 시 job completed + video.indexed_at 기록.

실패는 fallback 없이 Job failed + error 이벤트로 명시 기록한다:
- 자막 없음(NoTranscriptError)·목차 없음(NoChaptersError): 재시도해도 동일 → retryable=False.
- 임베딩(EmbeddingError)·벡터 적재(VectorStoreError): 네트워크·타임아웃 등 일시 장애 가능 →
  retryable=True. 예외를 삼키면 job 이 running 으로 남아 SSE 가 종료 이벤트를 못 보내고
  사용자 화면이 영원히 진행 중으로 매달리므로(사일런트 실패), 반드시 잡아 failed 로 전이한다.
- 그 외 예상 못한 예외(indexing_failed): job 을 failed 로 마감한 뒤 재throw 한다. 삼키지
  않으면서(스택트레이스는 서버 로그로) running 고착도 막는 최후 방어선이다.

source of truth 는 영속 저장소다: chapters→ChapterStore, dense 벡터→VectorStore(Qdrant,
source="caption"·"summary"), 키워드 인덱스→SparseIndex(BM25, caption 만), 완료 시각→videos.indexed_at.
"""

from langsmith import traceable

from application.chapter_split_service import split_chapters
from application.chapter_summarize_service import summarize_chapters
from domain.chapter_split import NoChaptersError
from domain.chunking import chunk
from domain.models import Chunk, SummaryChunk
from ports.chapter_store import ChapterStore
from ports.embedder import Embedder, EmbeddingError
from ports.job_store import JobStore
from ports.llm_client import LLMClient
from ports.progress_publisher import ProgressEvent, ProgressPublisher
from ports.sparse_index import SparseIndex
from ports.transcript_source import NoTranscriptError, PrivateVideoError, TranscriptSource
from ports.vector_store import Source, VectorPoint, VectorStore, VectorStoreError
from ports.video_store import VideoStore

# Stage 이름·1-based 인덱스 (PRD GET /jobs). Phase 1 활성 Stage 는 7개.
STAGE_TRANSCRIPT_FETCH = "transcript_fetch"
STAGE_CHAPTER_SPLIT = "chapter_split"
STAGE_CHUNKING = "chunking"
STAGE_CHAPTER_SUMMARIZE = "chapter_summarize"
STAGE_EMBEDDING = "embedding"
STAGE_QDRANT_UPSERT = "qdrant_upsert"
STAGE_BM25_BUILD = "bm25_build"
TOTAL_STAGES = 7

# 적재하는 payload source (ADR 0003 단일 collection + source 필드).
# caption=자막 청크, summary=Chapter 요약. BM25 는 caption 만 색인한다.
_SOURCE_CAPTION: Source = "caption"
_SOURCE_SUMMARY: Source = "summary"

# 실패 error_code (SSE error 이벤트·indexing_jobs.error 에 기록).
ERROR_NO_TRANSCRIPT = "no_transcript"
ERROR_PRIVATE_VIDEO = "private_video"
ERROR_CHAPTER_SPLIT_FAILED = "chapter_split_failed"
ERROR_EMBEDDING_FAILED = "embedding_failed"
ERROR_VECTOR_UPSERT_FAILED = "vector_upsert_failed"
# 예상하지 못한 예외(위 4종에 안 잡힘) 마감용 — job 을 failed 로 닫는 최후 방어선.
ERROR_INDEXING_FAILED = "indexing_failed"

# 사용자 노출 메시지 — video_id 등 내부 식별자 비노출(일반화).
_MSG_NO_TRANSCRIPT = "자막이 없어 인덱싱할 수 없습니다."
_MSG_PRIVATE_VIDEO = "비공개이거나 접근할 수 없는 영상입니다."
_MSG_CHAPTER_SPLIT_FAILED = "목차를 생성하지 못했습니다."
_MSG_EMBEDDING_FAILED = "임베딩 생성에 실패했습니다. 잠시 후 다시 시도해 주세요."
_MSG_VECTOR_UPSERT_FAILED = "검색 색인 적재에 실패했습니다. 잠시 후 다시 시도해 주세요."
_MSG_INDEXING_FAILED = "인덱싱 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."


@traceable(name="run_indexing")
def run_indexing(
    job_id: str,
    video_id: str,
    duration_sec: int,
    *,
    transcript_source: TranscriptSource,
    llm: LLMClient,
    chapter_store: ChapterStore,
    embedder: Embedder,
    vector_store: VectorStore,
    sparse_index: SparseIndex,
    video_store: VideoStore,
    job_store: JobStore,
    progress: ProgressPublisher,
) -> None:
    """job_id 에 대해 Stage 1~7 을 실행한다. 실패는 Job failed + error 이벤트로 기록."""
    try:
        _enter_stage(job_store, progress, job_id, STAGE_TRANSCRIPT_FETCH, 1)
        transcript = transcript_source.fetch_transcript(video_id)
        if not transcript.segments:
            raise NoTranscriptError(video_id)
        _exit_stage(progress, job_id, STAGE_TRANSCRIPT_FETCH, 1)

        _enter_stage(job_store, progress, job_id, STAGE_CHAPTER_SPLIT, 2)
        # 장애 복구 재인덱싱: 이미 만든 목차가 있으면 재사용한다(LLM 재생성·중복 insert 회피).
        # 정상 흐름엔 완료 영상 재인덱싱이 register 에서 막혀 이 경로가 없고, 미완(indexed_at
        # null) 영상의 목차는 같은 코드·자막 산출물이라 재사용이 안전하다. 완료 영상 품질
        # 재처리(목차부터 재생성)는 force 경로로 Phase 2 에서 다룬다(ROADMAP Deferred).
        chapters = chapter_store.list_for_video(video_id)
        if not chapters:
            chapters = split_chapters(duration_sec, transcript.segments, llm)
            chapter_store.insert_all(video_id, chapters)
        _exit_stage(progress, job_id, STAGE_CHAPTER_SPLIT, 2)

        _enter_stage(job_store, progress, job_id, STAGE_CHUNKING, 3)
        chunks = chunk(video_id, transcript.segments, chapters)
        _exit_stage(progress, job_id, STAGE_CHUNKING, 3)

        # Chapter 별 요약(source="summary"). LLM 호출 실패는 fallback 없이 전파 →
        # 최후 방어선(indexing_failed, retryable=True)이 마감·재throw. 재실행 시 chunk_id 가
        # 결정적이라 upsert 멱등으로 Stage 단위 재시도가 충족된다.
        _enter_stage(job_store, progress, job_id, STAGE_CHAPTER_SUMMARIZE, 4)
        summaries = summarize_chapters(video_id, chapters, transcript.segments, llm)
        _exit_stage(progress, job_id, STAGE_CHAPTER_SUMMARIZE, 4)

        # caption + summary 를 한 번에 임베딩(같은 모델·1회 호출). 임베더가 입력 순서를
        # 보존하므로 슬라이스로 결정적 매핑한다.
        _enter_stage(job_store, progress, job_id, STAGE_EMBEDDING, 5)
        vectors = embedder.embed([c.text for c in chunks] + [s.text for s in summaries])
        caption_vectors = vectors[: len(chunks)]
        summary_vectors = vectors[len(chunks) :]
        _exit_stage(progress, job_id, STAGE_EMBEDDING, 5)

        _enter_stage(job_store, progress, job_id, STAGE_QDRANT_UPSERT, 6)
        vector_store.ensure_collection()
        vector_store.upsert(
            _to_points(chunks, caption_vectors) + _to_summary_points(summaries, summary_vectors)
        )
        _exit_stage(progress, job_id, STAGE_QDRANT_UPSERT, 6)

        # BM25 는 caption 청크만 색인한다(요약 미포함, 결정 #5).
        _enter_stage(job_store, progress, job_id, STAGE_BM25_BUILD, 7)
        sparse_index.build(video_id, [(c.chunk_id, c.text) for c in chunks])
        _exit_stage(progress, job_id, STAGE_BM25_BUILD, 7)
    except PrivateVideoError:
        _fail(job_store, progress, job_id, ERROR_PRIVATE_VIDEO, _MSG_PRIVATE_VIDEO, retryable=False)
        return
    except NoTranscriptError:
        _fail(job_store, progress, job_id, ERROR_NO_TRANSCRIPT, _MSG_NO_TRANSCRIPT, retryable=False)
        return
    except NoChaptersError:
        _fail(
            job_store,
            progress,
            job_id,
            ERROR_CHAPTER_SPLIT_FAILED,
            _MSG_CHAPTER_SPLIT_FAILED,
            retryable=False,
        )
        return
    except EmbeddingError:
        _fail(
            job_store,
            progress,
            job_id,
            ERROR_EMBEDDING_FAILED,
            _MSG_EMBEDDING_FAILED,
            retryable=True,
        )
        return
    except VectorStoreError:
        _fail(
            job_store,
            progress,
            job_id,
            ERROR_VECTOR_UPSERT_FAILED,
            _MSG_VECTOR_UPSERT_FAILED,
            retryable=True,
        )
        return
    except Exception:
        # 최후 방어선: 위 4종에 안 잡힌 예상 못한 예외(예: DB 무결성 위반)도 job 을 failed 로
        # 마감한다. 삼키지 않고(catch-all 흡수 금지) 재throw 해 서버 로그에 스택트레이스를
        # 남기되, job 이 running 으로 고착돼 SSE 가 종료 이벤트를 못 보내는 사일런트 실패를
        # 막는다(루트 절대 규칙).
        _fail(
            job_store, progress, job_id, ERROR_INDEXING_FAILED, _MSG_INDEXING_FAILED, retryable=True
        )
        raise

    _complete(job_store, video_store, progress, job_id, video_id)


def _to_points(chunks: list[Chunk], vectors: list[list[float]]) -> list[VectorPoint]:
    """Chunk + dense 벡터 → upsert 단위. strict zip 으로 개수 불일치를 즉시 드러낸다."""
    return [
        VectorPoint(
            chunk_id=c.chunk_id,
            vector=vector,
            video_id=c.video_id,
            chapter_index=c.chapter_index,
            start_sec=c.start_sec,
            end_sec=c.end_sec,
            text=c.text,
            source=_SOURCE_CAPTION,
            segments=c.segments,
        )
        for c, vector in zip(chunks, vectors, strict=True)
    ]


def _to_summary_points(
    summaries: list[SummaryChunk], vectors: list[list[float]]
) -> list[VectorPoint]:
    """SummaryChunk + dense 벡터 → upsert 단위. 요약은 원본 Segment 가 없어 segments=None."""
    return [
        VectorPoint(
            chunk_id=s.chunk_id,
            vector=vector,
            video_id=s.video_id,
            chapter_index=s.chapter_index,
            start_sec=s.start_sec,
            end_sec=s.end_sec,
            text=s.text,
            source=_SOURCE_SUMMARY,
            segments=None,
        )
        for s, vector in zip(summaries, vectors, strict=True)
    ]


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
    *,
    retryable: bool,
) -> None:
    job_store.mark_failed(job_id, error_code, message, retryable=retryable)
    progress.publish(
        job_id,
        ProgressEvent(
            "error",
            {"error_code": error_code, "message": message, "retryable": retryable},
        ),
    )


def _complete(
    job_store: JobStore,
    video_store: VideoStore,
    progress: ProgressPublisher,
    job_id: str,
    video_id: str,
) -> None:
    """완주 처리 — job completed + video.indexed_at 기록 + completed 이벤트.

    indexed_at 은 videos.indexed_at 을 단일 정보원으로 읽는다(스냅샷 재구성 경로와 동일 값).
    검색 인덱스가 채워진 뒤에야 indexed 로 표시돼 Ask 가 정상 활성화된다(User Story 10)."""
    job_store.mark_completed(job_id)
    video_store.mark_indexed(video_id)
    video = video_store.get(video_id)
    indexed_at = video.indexed_at.isoformat() if video and video.indexed_at else None
    progress.publish(
        job_id,
        ProgressEvent("completed", {"job_id": job_id, "indexed_at": indexed_at}),
    )
