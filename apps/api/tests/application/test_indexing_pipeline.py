"""IndexingPipeline (Stage 1~7) 테스트 — 모든 포트는 fake.

검증 대상:
- 성공 경로의 JobStore 상태 전이 순서(7 Stage)·ChapterStore 적재·완주 처리
- 완주 시에만 job completed + video.indexed_at 기록(Stage 진행 중엔 아님)
- ProgressPublisher 이벤트 시퀀스(stage_started/stage_completed 7쌍 → completed)
- qdrant_upsert payload: caption 은 source="caption"·segments 채워짐, summary 는 source="summary"·segments None
- 요약(Stage 4) LLM 실패 시 indexing_failed(retryable=True)·재throw·미완주
- 동일 영상 재실행 시 동일 chunk_id 집합(결정성 → upsert 멱등)
- 외부 실패(임베딩·Qdrant) 시 job failed + error 이벤트(retryable=True)·미완료
- 자막 없음(no_transcript)·목차 없음(chapter_split_failed) 실패 분기와 부분 실패 시 미적재(멱등)
- 사용자 노출 error.message 에 video_id 가 새지 않음
"""

from datetime import UTC, datetime

import pytest

from application.indexing_pipeline import (
    ERROR_CHAPTER_SPLIT_FAILED,
    ERROR_EMBEDDING_FAILED,
    ERROR_INDEXING_FAILED,
    ERROR_NO_TRANSCRIPT,
    ERROR_PRIVATE_VIDEO,
    ERROR_VECTOR_UPSERT_FAILED,
    STAGE_BM25_BUILD,
    STAGE_CHAPTER_SPLIT,
    STAGE_CHAPTER_SUMMARIZE,
    STAGE_CHUNKING,
    STAGE_EMBEDDING,
    STAGE_QDRANT_UPSERT,
    STAGE_TRANSCRIPT_FETCH,
    TOTAL_STAGES,
    run_indexing,
)
from domain.models import Chapter, Segment
from ports.embedder import EmbeddingError
from ports.progress_publisher import ProgressEvent
from ports.transcript_source import NoTranscriptError, PrivateVideoError, Transcript
from ports.vector_store import VectorPoint, VectorStoreError
from ports.video_store import Video

VIDEO_ID = "dQw4w9WgXcQ"
JOB_ID = "job-1"
DURATION_SEC = 120


class _FakeTranscriptSource:
    def __init__(self, transcript: Transcript | None = None, raises: Exception | None = None):
        self._transcript = transcript
        self._raises = raises

    def fetch_transcript(self, video_id: str) -> Transcript:
        if self._raises is not None:
            raise self._raises
        assert self._transcript is not None
        return self._transcript


class _FakeLLM:
    """두 종류 호출을 처리한다 — chapter_split(chapters 필드)·chapter_summarize(summary 필드).

    schema.model_fields 로 분기해 알맞은 응답을 만든다. summary_raises 가 있으면 요약 호출
    에서만 예외를 던져(목차 호출은 정상) summarize Stage 실패를 재현한다."""

    def __init__(self, chapters: list[dict] | None, summary_raises: Exception | None = None):
        self._chapters = chapters
        self._summary_raises = summary_raises
        self.complete_calls: list[tuple] = []

    def complete(self, messages, schema=None):
        self.complete_calls.append((messages, schema))
        if "chapters" in schema.model_fields:
            return schema(chapters=self._chapters or [])
        if self._summary_raises is not None:
            raise self._summary_raises
        return schema(summary="요약 텍스트")


class _FakeChapterStore:
    def __init__(
        self, existing: list[Chapter] | None = None, insert_raises: Exception | None = None
    ) -> None:
        self.insert_all_calls: list[tuple[str, list]] = []
        self._existing = existing or []
        self._insert_raises = insert_raises

    def insert_all(self, video_id: str, chapters: list) -> None:
        if self._insert_raises is not None:
            raise self._insert_raises
        self.insert_all_calls.append((video_id, chapters))

    def list_for_video(self, video_id: str) -> list[Chapter]:
        return self._existing


class _FakeEmbedder:
    """텍스트마다 dense 벡터 1개를 입력 순서대로 돌려준다(차원은 fake 에선 무의미)."""

    def __init__(self, raises: Exception | None = None) -> None:
        self._raises = raises
        self.embed_calls: list[list[str]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self._raises is not None:
            raise self._raises
        self.embed_calls.append(texts)
        return [[float(i)] for i in range(len(texts))]


class _FakeVectorStore:
    def __init__(self, raises: Exception | None = None) -> None:
        self._raises = raises
        self.ensure_collection_calls = 0
        self.upserted: list[VectorPoint] = []

    def ensure_collection(self) -> None:
        self.ensure_collection_calls += 1

    def upsert(self, points: list[VectorPoint]) -> None:
        if self._raises is not None:
            raise self._raises
        self.upserted.extend(points)


class _FakeSparseIndex:
    def __init__(self, raises: Exception | None = None) -> None:
        self._raises = raises
        self.build_calls: list[tuple[str, list[tuple[str, str]]]] = []

    def build(self, video_id: str, docs: list[tuple[str, str]]) -> None:
        if self._raises is not None:
            raise self._raises
        self.build_calls.append((video_id, docs))


class _FakeVideoStore:
    def __init__(self) -> None:
        self._indexed_at: datetime | None = None
        self.mark_indexed_calls: list[str] = []

    def get(self, video_id: str) -> Video | None:
        return Video(
            video_id=video_id,
            title="t",
            duration_sec=DURATION_SEC,
            indexed_at=self._indexed_at,
        )

    def mark_indexed(self, video_id: str) -> None:
        self.mark_indexed_calls.append(video_id)
        self._indexed_at = datetime.now(UTC)


class _FakeJobStore:
    def __init__(self) -> None:
        self.start_stage_calls: list[tuple[str, str, int]] = []
        self.completed: list[str] = []
        self.failed: list[tuple[str, str, str, bool]] = []

    def start_stage(self, job_id: str, stage: str, stage_index: int) -> None:
        self.start_stage_calls.append((job_id, stage, stage_index))

    def mark_completed(self, job_id: str) -> None:
        self.completed.append(job_id)

    def mark_failed(self, job_id: str, error_code: str, message: str, retryable: bool) -> None:
        self.failed.append((job_id, error_code, message, retryable))


class _FakePublisher:
    def __init__(self) -> None:
        self.events: list[tuple[str, ProgressEvent]] = []

    def publish(self, job_id: str, event: ProgressEvent) -> None:
        self.events.append((job_id, event))

    @property
    def event_names(self) -> list[str]:
        return [e.event for _, e in self.events]


def _segments() -> list[Segment]:
    # 0~120초에 걸친 자막 — chapter 2개(0-60, 60-120) 안에서 chunk 가 생긴다.
    return [Segment(start_sec=s, end_sec=s + 5, text=f"seg{s}") for s in range(0, 120, 15)]


def _run(
    *,
    transcript_source,
    llm,
    chapter_store,
    embedder,
    vector_store,
    sparse_index,
    video_store,
    job_store,
    publisher,
):
    run_indexing(
        JOB_ID,
        VIDEO_ID,
        DURATION_SEC,
        transcript_source=transcript_source,
        llm=llm,
        chapter_store=chapter_store,
        embedder=embedder,
        vector_store=vector_store,
        sparse_index=sparse_index,
        video_store=video_store,
        job_store=job_store,
        progress=publisher,
    )


def _happy_deps():
    return {
        "transcript_source": _FakeTranscriptSource(Transcript(kind="manual", segments=_segments())),
        "llm": _FakeLLM([{"title": "Intro", "start_sec": 0}, {"title": "Body", "start_sec": 60}]),
        "chapter_store": _FakeChapterStore(),
        "embedder": _FakeEmbedder(),
        "vector_store": _FakeVectorStore(),
        "sparse_index": _FakeSparseIndex(),
        "video_store": _FakeVideoStore(),
        "job_store": _FakeJobStore(),
        "publisher": _FakePublisher(),
    }


def test_happy_path_stage_transitions():
    deps = _happy_deps()
    _run(**deps)

    assert deps["job_store"].start_stage_calls == [
        (JOB_ID, STAGE_TRANSCRIPT_FETCH, 1),
        (JOB_ID, STAGE_CHAPTER_SPLIT, 2),
        (JOB_ID, STAGE_CHUNKING, 3),
        (JOB_ID, STAGE_CHAPTER_SUMMARIZE, 4),
        (JOB_ID, STAGE_EMBEDDING, 5),
        (JOB_ID, STAGE_QDRANT_UPSERT, 6),
        (JOB_ID, STAGE_BM25_BUILD, 7),
    ]
    assert len(deps["chapter_store"].insert_all_calls) == 1
    assert deps["chapter_store"].insert_all_calls[0][0] == VIDEO_ID
    assert deps["job_store"].completed == [JOB_ID]
    assert deps["job_store"].failed == []
    # 완주 시에만 video.indexed_at 기록
    assert deps["video_store"].mark_indexed_calls == [VIDEO_ID]


def test_happy_path_event_sequence():
    deps = _happy_deps()
    _run(**deps)

    assert deps["publisher"].event_names == [
        "stage_started",
        "stage_completed",
        "stage_started",
        "stage_completed",
        "stage_started",
        "stage_completed",
        "stage_started",
        "stage_completed",
        "stage_started",
        "stage_completed",
        "stage_started",
        "stage_completed",
        "stage_started",
        "stage_completed",
        "completed",
    ]
    first = deps["publisher"].events[0][1]
    assert first.data == {
        "stage": STAGE_TRANSCRIPT_FETCH,
        "stage_index": 1,
        "total_stages": TOTAL_STAGES,
    }
    assert TOTAL_STAGES == 7
    completed = deps["publisher"].events[-1][1]
    assert completed.data["job_id"] == JOB_ID
    # 완주: 임베딩·적재까지 끝나 영상이 indexed → indexed_at 채워짐(DB video.indexed_at 출처)
    assert completed.data["indexed_at"] is not None


def test_upsert_payload_has_caption_source_and_segments():
    deps = _happy_deps()
    _run(**deps)

    points = deps["vector_store"].upserted
    assert deps["vector_store"].ensure_collection_calls == 1
    caption_points = [p for p in points if p.source == "caption"]
    summary_points = [p for p in points if p.source == "summary"]
    assert len(caption_points) > 0
    for point in caption_points:
        assert len(point.segments) > 0  # Anchor 정밀도용 원본 Segment 묶음 전달
        assert isinstance(point.segments[0], Segment)
    for point in summary_points:
        assert point.segments is None  # 요약 chunk 는 원본 Segment 가 없음
    # BM25 는 caption chunk 만 build (요약 미포함)
    video_id, docs = deps["sparse_index"].build_calls[0]
    assert video_id == VIDEO_ID
    assert {chunk_id for chunk_id, _ in docs} == {p.chunk_id for p in caption_points}


def test_summary_chunks_loaded_with_summary_source():
    """Chapter 요약이 source="summary"·segments None 으로 적재되고 BM25 에는 빠진다.

    요약 chunk_id 는 결정적(f"{video_id}:summary:{chapter_index}")이라 재인덱싱 upsert 멱등.
    임베딩 입력에 요약 텍스트가 실제로 포함됐는지도 upsert 결과와 별개로 고정한다."""
    deps = _happy_deps()
    _run(**deps)

    points = deps["vector_store"].upserted
    caption_points = [p for p in points if p.source == "caption"]
    summary_points = [p for p in points if p.source == "summary"]
    assert len(summary_points) > 0
    for point in summary_points:
        assert point.segments is None
        assert point.chunk_id == f"{VIDEO_ID}:summary:{point.chapter_index}"
    # 임베딩 입력 = caption + summary 텍스트 합 (요약이 실제 임베딩됐음을 고정)
    embedded_texts = deps["embedder"].embed_calls[0]
    assert len(embedded_texts) == len(caption_points) + len(summary_points)
    # BM25 docs 에는 요약 chunk_id 가 없음
    _, docs = deps["sparse_index"].build_calls[0]
    summary_ids = {p.chunk_id for p in summary_points}
    assert summary_ids.isdisjoint({chunk_id for chunk_id, _ in docs})


def test_summary_llm_failure_marks_failed_and_reraises():
    """요약(Stage 4) LLM 실패는 전용 에러 코드 없이 최후 방어선으로 마감된다.

    chapter_summarize 는 fallback 없이 예외를 전파하고, 파이프라인의 indexing_failed 분기가
    job 을 failed(retryable=True)로 닫은 뒤 재throw 한다. 임베딩(Stage 5)·적재는 진입하지
    않는다(부분 실패 멱등)."""
    deps = _happy_deps()
    deps["llm"] = _FakeLLM(
        [{"title": "Intro", "start_sec": 0}, {"title": "Body", "start_sec": 60}],
        summary_raises=RuntimeError("요약 LLM 호출 실패"),
    )

    with pytest.raises(RuntimeError):
        _run(**deps)

    assert deps["job_store"].failed[0][:2] == (JOB_ID, ERROR_INDEXING_FAILED)
    assert deps["job_store"].failed[0][3] is True  # 일시적일 수 있음 → retryable
    assert deps["job_store"].completed == []
    assert deps["video_store"].mark_indexed_calls == []
    # 요약에서 멈춤 — 임베딩·upsert·bm25 미진입
    assert deps["embedder"].embed_calls == []
    assert deps["vector_store"].upserted == []
    assert deps["sparse_index"].build_calls == []
    error = deps["publisher"].events[-1][1]
    assert error.event == "error"
    assert error.data["error_code"] == ERROR_INDEXING_FAILED


def test_chapter_split_reuses_existing_chapters_on_retry():
    """장애 복구 재인덱싱: 이미 목차가 있으면 LLM 재생성·insert 없이 재사용한다.

    비싼 목차(LLM 호출)를 보존하고, 같은 영상에 insert 가 두 번 도는 충돌도 막는다.
    재사용해도 이후 단계(chunking·embedding·upsert·bm25)는 정상 진행해 완주한다."""
    deps = _happy_deps()
    existing = [
        Chapter(chapter_index=0, title="기존 인트로", start_sec=0, end_sec=60),
        Chapter(chapter_index=1, title="기존 본론", start_sec=60, end_sec=120),
    ]
    deps["chapter_store"] = _FakeChapterStore(existing=existing)
    _run(**deps)

    # 목차 재사용: split LLM 미호출(요약 호출은 정상 진행) + insert 미호출
    assert all("chapters" not in schema.model_fields for _, schema in deps["llm"].complete_calls)
    assert deps["chapter_store"].insert_all_calls == []
    # 그래도 완주: 기존 목차로 chunking → embedding → upsert → bm25 진행
    assert deps["job_store"].completed == [JOB_ID]
    assert deps["job_store"].failed == []
    assert len(deps["vector_store"].upserted) > 0
    assert deps["video_store"].mark_indexed_calls == [VIDEO_ID]


def test_rerun_same_video_yields_same_chunk_ids_idempotent():
    deps1 = _happy_deps()
    _run(**deps1)
    ids1 = {p.chunk_id for p in deps1["vector_store"].upserted}

    deps2 = _happy_deps()
    _run(**deps2)
    ids2 = {p.chunk_id for p in deps2["vector_store"].upserted}

    assert ids1 == ids2
    assert len(ids1) > 0  # 결정적 chunk_id → 재upsert 시 동일 point 덮어쓰기(멱등)


def test_embedding_failure_marks_failed_and_does_not_complete():
    deps = _happy_deps()
    deps["embedder"] = _FakeEmbedder(raises=EmbeddingError("Ollama 연결 실패"))
    _run(**deps)

    assert deps["job_store"].failed[0][:2] == (JOB_ID, ERROR_EMBEDDING_FAILED)
    assert deps["job_store"].failed[0][3] is True  # 인프라 실패 → retryable
    assert deps["job_store"].completed == []
    assert deps["video_store"].mark_indexed_calls == []
    # 임베딩에서 멈춤 — upsert·bm25 미진입
    assert deps["vector_store"].upserted == []
    assert deps["sparse_index"].build_calls == []
    error = deps["publisher"].events[-1][1]
    assert error.event == "error"
    assert error.data["error_code"] == ERROR_EMBEDDING_FAILED
    assert error.data["retryable"] is True
    assert VIDEO_ID not in str(error.data["message"])


def test_vector_upsert_failure_marks_failed_and_does_not_complete():
    deps = _happy_deps()
    deps["vector_store"] = _FakeVectorStore(raises=VectorStoreError("Qdrant 연결 실패"))
    _run(**deps)

    assert deps["job_store"].failed[0][:2] == (JOB_ID, ERROR_VECTOR_UPSERT_FAILED)
    assert deps["job_store"].failed[0][3] is True
    assert deps["job_store"].completed == []
    assert deps["video_store"].mark_indexed_calls == []
    assert deps["sparse_index"].build_calls == []  # upsert 실패 → bm25 미진입
    assert deps["publisher"].events[-1][1].data["error_code"] == ERROR_VECTOR_UPSERT_FAILED


def test_bm25_build_failure_at_final_stage_does_not_complete():
    """마지막 Stage(7, bm25_build) 실패도 완주로 보지 않는다 — 완주 경계 회귀 고정.

    Stage 1~6(transcript→chapter→chunking→summarize→embedding→upsert)가 모두 성공해 마지막
    단계까지 진입했더라도, bm25_build 가 실패하면 job 은 completed 가 되지 않고 video.indexed_at
    도 채워지지 않는다. 'status=completed/indexed_at 은 7-Stage 전부 통과한 뒤에만'을 못박는다.
    SparseIndex.build 의 예외는 4종 분기에 안 잡혀 최후 방어선(indexing_failed)으로 마감 후
    재throw 된다(사일런트 running 고착 방지)."""
    deps = _happy_deps()
    deps["sparse_index"] = _FakeSparseIndex(raises=RuntimeError("BM25 인덱스 구축 실패"))

    with pytest.raises(RuntimeError):
        _run(**deps)

    # 마지막 Stage 까지 진입했음을 확인(앞 6단계는 모두 성공·진입)
    assert (JOB_ID, STAGE_BM25_BUILD, 7) in deps["job_store"].start_stage_calls
    assert len(deps["vector_store"].upserted) > 0  # Stage 6(upsert)까지는 성공
    # 그럼에도 완주 처리 안 됨 — completed·indexed_at 미기록
    assert deps["job_store"].failed[0][:2] == (JOB_ID, ERROR_INDEXING_FAILED)
    assert deps["job_store"].completed == []
    assert deps["video_store"].mark_indexed_calls == []
    error = deps["publisher"].events[-1][1]
    assert error.event == "error"
    assert error.data["error_code"] == ERROR_INDEXING_FAILED


@pytest.mark.parametrize(
    "transcript_source",
    [
        _FakeTranscriptSource(Transcript(kind="manual", segments=[])),
        _FakeTranscriptSource(raises=NoTranscriptError(VIDEO_ID)),
    ],
)
def test_no_transcript_marks_failed(transcript_source):
    deps = _happy_deps()
    deps["transcript_source"] = transcript_source
    _run(**deps)

    assert deps["job_store"].failed == [
        (JOB_ID, ERROR_NO_TRANSCRIPT, deps["job_store"].failed[0][2], False)
    ]
    # 부분 실패: chapter 미적재·미완료·indexed 안 됨 — 멱등(중복 row 없음)
    assert deps["chapter_store"].insert_all_calls == []
    assert deps["job_store"].completed == []
    assert deps["video_store"].mark_indexed_calls == []
    assert deps["vector_store"].upserted == []
    assert deps["sparse_index"].build_calls == []
    assert deps["job_store"].start_stage_calls == [(JOB_ID, STAGE_TRANSCRIPT_FETCH, 1)]

    error = deps["publisher"].events[-1][1]
    assert error.event == "error"
    assert error.data["error_code"] == ERROR_NO_TRANSCRIPT
    assert error.data["retryable"] is False


def test_unexpected_error_marks_failed_and_reraises():
    """예상 못한 예외(4종 분기에 안 잡힘, 예: DB 무결성 위반)도 job 을 failed 로 마감한다.

    삼키지 않고 재throw 해 서버 로그에 스택트레이스를 남기되, job 은 failed 로 닫아
    running 고착(사일런트 실패)을 막는다. 사용자 메시지에 video_id 가 새지 않는다."""
    deps = _happy_deps()
    boom = RuntimeError("예상 못한 DB 무결성 위반")
    deps["chapter_store"] = _FakeChapterStore(insert_raises=boom)

    with pytest.raises(RuntimeError):
        _run(**deps)

    assert deps["job_store"].failed[0][:2] == (JOB_ID, ERROR_INDEXING_FAILED)
    assert deps["job_store"].failed[0][3] is True  # 일시적일 수 있음 → retryable
    assert deps["job_store"].completed == []
    assert deps["video_store"].mark_indexed_calls == []
    error = deps["publisher"].events[-1][1]
    assert error.event == "error"
    assert error.data["error_code"] == ERROR_INDEXING_FAILED
    assert VIDEO_ID not in str(error.data["message"])


def test_private_video_marks_failed():
    """비공개·지역제한 영상(PrivateVideoError) → private_video 로 마감(자막 없음과 동일 패턴).

    재시도해도 동일하므로 retryable=False. transcript_fetch 단계에서만 진입하고 미완주."""
    deps = _happy_deps()
    deps["transcript_source"] = _FakeTranscriptSource(raises=PrivateVideoError(VIDEO_ID))
    _run(**deps)

    assert deps["job_store"].failed == [
        (JOB_ID, ERROR_PRIVATE_VIDEO, deps["job_store"].failed[0][2], False)
    ]
    assert deps["job_store"].completed == []
    assert deps["video_store"].mark_indexed_calls == []
    assert deps["job_store"].start_stage_calls == [(JOB_ID, STAGE_TRANSCRIPT_FETCH, 1)]

    error = deps["publisher"].events[-1][1]
    assert error.event == "error"
    assert error.data["error_code"] == ERROR_PRIVATE_VIDEO
    assert error.data["retryable"] is False
    assert VIDEO_ID not in str(error.data["message"])


def test_no_chapters_marks_failed():
    deps = _happy_deps()
    deps["llm"] = _FakeLLM([])  # LLM 이 목차를 못 만듦 → NoChaptersError
    _run(**deps)

    assert deps["job_store"].failed[0][:2] == (JOB_ID, ERROR_CHAPTER_SPLIT_FAILED)
    assert deps["chapter_store"].insert_all_calls == []
    assert deps["job_store"].completed == []
    assert deps["video_store"].mark_indexed_calls == []
    # chunking(stage 3) 이후 단계 진입 안 함
    assert (JOB_ID, STAGE_CHUNKING, 3) not in deps["job_store"].start_stage_calls
    assert deps["publisher"].event_names[-1] == "error"


def test_error_message_does_not_leak_video_id():
    deps = _happy_deps()
    deps["transcript_source"] = _FakeTranscriptSource(Transcript(kind="manual", segments=[]))
    _run(**deps)

    error = deps["publisher"].events[-1][1]
    assert VIDEO_ID not in str(error.data["message"])
