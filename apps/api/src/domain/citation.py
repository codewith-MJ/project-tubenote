"""Citation 검증·anchor 서버 도출 (도메인 모듈, 외부 의존 0, 순수 함수).

LLM 은 {chunk_id, quote} 만 출력하고 anchor_sec 는 내지 않는다. LLM 은 정확한 초(sec) 정수를
복사하는 데 약하고, 범위 검증만으로는 Chunk 내부 어느 Segment 인지 특정하지 못해 Segment 단위
정밀도(수용 기준)를 보장할 수 없기 때문이다. 따라서 anchor 는 quote 를 그 chunk 의 Segment 와
매칭해 서버가 도출한다 (anchor_sec = 매칭 Segment.start_sec). 이로써 "보이는 [mm:ss] = 클릭 점프
위치" 단일 진실 원천과 결정성(ADR 0005)을 확보한다.

overview(요약) citation 은 별도 경로다(validate_summary_citations). 요약은 Chapter 당 1개라
자막 Segment 가 없어 Segment 매칭으로 anchor 를 특정할 수 없고, quote 를 요약 텍스트와 정규화
매칭해 통과시키되 anchor 는 그 Chapter 의 시작 시각(start_sec)으로 도출한다.

검증 대상은 citation 의 quote 한정이며, answer 본문은 자유 패러프레이즈라 검증하지 않는다
(PRD User Story #15). quote 는 Answer 프롬프트에서 원문 발췌(extractive)로 강제되므로 단어가
원문과 일치하고, 표기 노이즈(공백·대소문자·문장부호)만 정규화로 흡수한다. 의미 유사도 매칭은
원문에 없는 말도 통과시켜 hallucination 방어를 무너뜨리므로 쓰지 않는다.

빈 결과(=검증 실패 신호)는 빈 리스트로 돌려준다. "0 건이면 no_grounding" 이라는 정책 판단은
application(AskService) 책임이라 여기서 throw 하지 않는다.
"""

import unicodedata
from dataclasses import dataclass

from domain.models import Segment


@dataclass(frozen=True)
class RawCitation:
    """LLM 출력 citation 1건. anchor_sec 는 LLM 이 내지 않는다 (서버 도출)."""

    chunk_id: str
    quote: str


@dataclass(frozen=True)
class CitationCandidate:
    """검증 대상 후보 chunk. quote 매칭·anchor 도출에 필요한 최소 정보만 보유."""

    chunk_id: str
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class SummaryCitationCandidate:
    """overview(요약) 인용 후보. 요약은 Chapter당 1개라 Segment 가 없고, anchor 는 Chapter 시작."""

    chunk_id: str
    text: str
    start_sec: int


@dataclass(frozen=True)
class Citation:
    """검증·보정 완료 citation. anchor_sec 는 매칭 Segment.start_sec (서버 도출)."""

    chunk_id: str
    quote: str
    anchor_sec: int


def validate_citations(
    raw_citations: list[RawCitation],
    candidates: list[CitationCandidate],
) -> list[Citation]:
    """LLM citation 을 검증·보정해 유효한 Citation 목록을 돌려준다 (빈 리스트 가능).

    quote 가 어느 후보 chunk 의 Segment 와 정규화 후 매칭될 때만 통과하며, anchor 는 가장 이른
    매칭 Segment.start_sec 로 도출된다. chunk_id 는 신고값이 아니라 실제 매칭 청크 기준이다:
    LLM 이 신고한 chunk_id 의 청크를 먼저 시도하고, 거기서 매칭 실패하면 나머지 후보를 리스트
    순서(랭킹 순)대로 스캔해 구제한다(#66 U5b — LLM 이 chunk_id 를 잘못 적어도 verbatim 실존하는
    quote 를 버리지 않는다). quote 가 어느 후보에도 없으면 여전히 탈락(엄격성 불변).
    """
    validated: list[Citation] = []
    for raw in raw_citations:
        citation = _validate_one(raw, candidates)
        if citation is not None:
            validated.append(citation)
    return validated


def _validate_one(raw: RawCitation, candidates: list[CitationCandidate]) -> Citation | None:
    """citation 1건을 신고 청크 우선 → 나머지 후보 랭킹 순으로 매칭한다. 매칭 없으면 None."""
    claimed = [c for c in candidates if c.chunk_id == raw.chunk_id]
    others = [c for c in candidates if c.chunk_id != raw.chunk_id]
    for candidate in claimed + others:
        anchor_sec = _derive_anchor(raw.quote, candidate.segments)
        if anchor_sec is not None:
            return Citation(chunk_id=candidate.chunk_id, quote=raw.quote, anchor_sec=anchor_sec)
    return None


def validate_summary_citations(
    raw_citations: list[RawCitation],
    candidates: list[SummaryCitationCandidate],
) -> list[Citation]:
    """overview 요약 citation 을 검증·보정해 유효 목록을 돌려준다 (빈 리스트 가능).

    각 citation 은 ① chunk_id 가 후보에 실재하고 ② quote 가 그 요약 텍스트와 정규화 후
    매칭될 때만 통과하며, anchor 는 그 Chapter 의 start_sec 로 도출된다(매칭 Segment 가 아님).
    """
    candidate_by_chunk = {c.chunk_id: c for c in candidates}

    validated: list[Citation] = []
    for raw in raw_citations:
        candidate = candidate_by_chunk.get(raw.chunk_id)
        if candidate is None:
            continue
        if not _texts_overlap(_normalize(raw.quote), _normalize(candidate.text)):
            continue
        validated.append(
            Citation(chunk_id=raw.chunk_id, quote=raw.quote, anchor_sec=candidate.start_sec)
        )
    return validated


def _derive_anchor(quote: str, segments: tuple[Segment, ...]) -> int | None:
    """quote 와 정규화 후 매칭되는 가장 이른 Segment 의 start_sec 을 돌려준다. 매칭 없으면 None."""
    normalized_quote = _normalize(quote)
    matched_starts = [
        segment.start_sec
        for segment in segments
        if _texts_overlap(normalized_quote, _normalize(segment.text))
    ]
    return min(matched_starts) if matched_starts else None


def _texts_overlap(normalized_quote: str, normalized_segment: str) -> bool:
    """한쪽이 다른 쪽의 부분문자열인지 (quote 가 Segment 안 / Segment 가 quote 안 모두 수용)."""
    if not normalized_quote or not normalized_segment:
        return False
    return normalized_quote in normalized_segment or normalized_segment in normalized_quote


def _normalize(text: str) -> str:
    """표기 노이즈만 제거: 소문자화 + 문장부호 제거 + 공백 축약. 단어 자체는 바꾸지 않는다."""
    casefolded = text.casefold()
    without_punctuation = "".join(
        " " if unicodedata.category(char).startswith("P") else char for char in casefolded
    )
    return " ".join(without_punctuation.split())
