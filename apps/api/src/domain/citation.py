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
원문과 일치하고, 표기 노이즈(공백·대소문자·문장부호)만 정규화로 흡수한다.

다만 LLM 은 자막을 복사하지 않고 재생성하므로, 자막의 어색한 띄어쓰기·조각 경계를 다듬어 적으면
내용이 실재해도 1차 부분문자열 대조가 실패한다(#68). 그래서 1차 엄격 매칭이 **전 후보에서** 실패한
quote 에 한해 2차 유연 심사를 둔다. 2차는 조각 단위로 대조하지 않는다 — 자막 조각은 2~3초로 짧아
인용문이 거의 항상 경계를 걸치고, 조각 하나와 대보면 절반만 겹쳐 점수가 임계에 닿지 못한다. 대신
청크의 조각을 공백까지 제거해 이어붙인 연속 텍스트를 만들고(_join_segments), 그 위에서 인용문
길이의 창을 밀어 최고 점수가 임계 이상이면 통과시킨 뒤, 창 시작 오프셋이 속한 조각을 되짚어
anchor 를 도출한다. 오프셋을 시각으로 되짚는 이 구조가 인용이 실제로 시작되는 지점을 준다.

이는 문자 단위 결정적 유사도이며 의미(임베딩) 유사도 매칭이 아니다 — 의미 매칭은 원문에 없는 말도
통과시켜 hallucination 방어를 무너뜨리므로 쓰지 않는다. 2차의 점수 임계와 짧은 쪽 길이 하한이
날조 인용 차단을 유지하는 장치다.

빈 결과(=검증 실패 신호)는 빈 리스트로 돌려준다. "0 건이면 no_grounding" 이라는 정책 판단은
application(AskService) 책임이라 여기서 throw 하지 않는다.
"""

import difflib
import unicodedata
from dataclasses import dataclass

from domain.models import Segment

# 2차 유연 심사 상수 (#68). 값은 U2 오프라인 리플레이 스윕으로 확정한다 (잠정값).
_RESCUE_SCORE_THRESHOLD = 0.90
"""2차 통과 최소 부분 정렬 점수 (difflib ratio 스케일 0.0~1.0).

U1 실측 기준: 억울한 탈락 6건이 0.9048~1.0, 같은 인용을 다른 영상 자막에 댄 우연 매칭은 0.4444 가
상한이라 여유가 크다. rapidfuzz 관행값(90~95)은 편집거리 기반이라 difflib 스케일로 그대로 옮겨오지
못하므로 이 값은 우리 지표 위에서 U2 가 재확정한다.
"""

_RESCUE_MIN_TIGHT_LEN = 10
"""2차 심사 대상의 짧은 쪽 최소 문자 수(공백 제거 후). 초단문 인용·초단문 청크의 오매칭 가드."""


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
    quote 를 버리지 않는다).

    이 1차 엄격 매칭이 전 후보에서 실패하면 2차 유연 심사로 한 번 더 구제한다(#68). 2차는 조각을
    이어붙인 연속 텍스트 위에서 대조하므로 조각 경계를 걸친 인용도 구제되며, anchor 는 1차의
    "가장 이른 매칭 Segment" 가 아니라 **최적 창이 시작되는 Segment** 다. 동점은 순회 순서(신고 청크
    → 후보 랭킹 순)로 결정된다. 2차에서도 임계 미달이면 탈락(엄격성 유지).
    """
    validated: list[Citation] = []
    for raw in raw_citations:
        citation = _validate_one(raw, candidates)
        if citation is not None:
            validated.append(citation)
    return validated


def _validate_one(raw: RawCitation, candidates: list[CitationCandidate]) -> Citation | None:
    """citation 1건을 신고 청크 우선 → 나머지 후보 랭킹 순으로 매칭한다. 매칭 없으면 None.

    1차(엄격) 매칭이 하나라도 성공하면 즉시 반환하므로 2차 유연 심사는 개입하지 않는다.
    """
    claimed = [c for c in candidates if c.chunk_id == raw.chunk_id]
    others = [c for c in candidates if c.chunk_id != raw.chunk_id]
    ordered = claimed + others
    for candidate in ordered:
        anchor_sec = _derive_anchor(raw.quote, candidate.segments)
        if anchor_sec is not None:
            return Citation(chunk_id=candidate.chunk_id, quote=raw.quote, anchor_sec=anchor_sec)
    return _rescue_fuzzy(raw, ordered)


def _rescue_fuzzy(raw: RawCitation, ordered: list[CitationCandidate]) -> Citation | None:
    """1차에서 전 후보 탈락한 quote 를 2차 유연 심사로 구제한다. 임계 미달이면 None (#68).

    후보마다 조각을 이어붙인 연속 텍스트를 만들어 그 위에서 최적 창을 찾고, 창 시작 오프셋이 속한
    조각의 start_sec 을 anchor 로 되짚는다. 동점은 엄격 초과 비교(>) 덕에 먼저 순회한 쪽이 이기므로
    호출부가 넘긴 순서(신고 청크 → 후보 랭킹 순)가 곧 동점 규칙이 된다 — 정렬 없이 결정적이다.
    """
    quote_tight = _normalize_tight(raw.quote)
    best_score = 0.0
    best: Citation | None = None
    for candidate in ordered:
        joined, index = _join_segments(candidate.segments)
        score, offset = _fuzzy_match(quote_tight, joined)
        if score > best_score:
            best_score = score
            best = Citation(
                chunk_id=candidate.chunk_id,
                quote=raw.quote,
                anchor_sec=_segment_at(index, offset),
            )
    return best if best_score >= _RESCUE_SCORE_THRESHOLD else None


def validate_summary_citations(
    raw_citations: list[RawCitation],
    candidates: list[SummaryCitationCandidate],
) -> list[Citation]:
    """overview 요약 citation 을 검증·보정해 유효 목록을 돌려준다 (빈 리스트 가능).

    각 citation 은 ① chunk_id 가 후보에 실재하고 ② quote 가 그 요약 텍스트와 정규화 후
    매칭될 때만 통과하며, anchor 는 그 Chapter 의 start_sec 로 도출된다(매칭 Segment 가 아님).
    ②가 1차 엄격 매칭에서 실패하면 2차 유연 심사로 한 번 더 판정한다(#68). 2차도 **신고 청크의**
    요약 텍스트와만 비교한다 — chunk_id 실재 요건은 유지되고, 교차 청크 구제는 factual 한정이다.
    """
    candidate_by_chunk = {c.chunk_id: c for c in candidates}

    validated: list[Citation] = []
    for raw in raw_citations:
        candidate = candidate_by_chunk.get(raw.chunk_id)
        if candidate is None:
            continue
        if not _texts_overlap(
            _normalize(raw.quote), _normalize(candidate.text)
        ) and not _fuzzy_pass(raw.quote, candidate.text):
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


def _normalize_tight(text: str) -> str:
    """2차 심사 전용 정규화: _normalize 결과에서 공백까지 전부 제거 (띄어쓰기 차이 완전 흡수)."""
    return _normalize(text).replace(" ", "")


def _join_segments(segments: tuple[Segment, ...]) -> tuple[str, tuple[tuple[int, int], ...]]:
    """조각들을 2차 비교용 연속 텍스트로 이어붙이고 (시작 오프셋, start_sec) 인덱스를 함께 만든다.

    조각 경계를 지우는 것이 2차의 핵심이다: 자막 조각은 2~3초로 짧아 인용문이 거의 항상 경계를
    걸치고, 조각 하나와 대조하면 절반만 겹쳐 점수가 임계에 닿지 못한다(#68 U1 실측). 함께 만드는
    오프셋 인덱스는 매칭된 위치를 다시 시각으로 되짚어 anchor 를 뽑는 데 쓴다.
    """
    parts: list[str] = []
    index: list[tuple[int, int]] = []
    cursor = 0
    for segment in segments:
        tight = _normalize_tight(segment.text)
        index.append((cursor, segment.start_sec))
        parts.append(tight)
        cursor += len(tight)
    return "".join(parts), tuple(index)


def _segment_at(index: tuple[tuple[int, int], ...], offset: int) -> int:
    """오프셋이 속한 조각의 start_sec — 인용이 시작되는 조각이 곧 anchor 다."""
    anchor = index[0][1]
    for start_offset, start_sec in index:
        if start_offset > offset:
            break
        anchor = start_sec
    return anchor


def _fuzzy_pass(quote: str, text: str) -> bool:
    """요약 경로 2차 판정. anchor 가 Chapter 시작이라 오프셋은 쓰지 않는다."""
    score, _ = _fuzzy_match(_normalize_tight(quote), _normalize_tight(text))
    return score >= _RESCUE_SCORE_THRESHOLD


def _fuzzy_match(quote_tight: str, text_tight: str) -> tuple[float, int]:
    """2차 점수와 최적 창의 text_tight 내 시작 오프셋. 짧은 쪽이 하한 미달이면 (0.0, 0).

    가드가 창 이동 앞에 있어야 한다: 문장부호만인 quote 는 정규화 후 빈 문자열이 되고, difflib 은
    빈 문자열끼리를 만점으로 보기 때문이다.
    """
    if min(len(quote_tight), len(text_tight)) < _RESCUE_MIN_TIGHT_LEN:
        return 0.0, 0
    if len(quote_tight) <= len(text_tight):
        return _best_window(quote_tight, text_tight)
    # 인용이 청크 텍스트보다 길면 창 이동 방향이 뒤집혀 오프셋이 인용 기준이 된다. 이때는 청크
    # 전체가 인용에 덮인 것이므로 anchor 를 청크 시작(오프셋 0)으로 둔다.
    score, _ = _best_window(text_tight, quote_tight)
    return score, 0


def _best_window(needle: str, haystack: str) -> tuple[float, int]:
    """needle 길이 창을 haystack 위에서 한 글자씩 밀며 얻은 최고 점수와 그 창의 시작 오프셋.

    autojunk=False 는 필수다 — 기본값은 200자 이상 입력에서 고빈도 문자를 junk 로 무시해
    한국어 조사·긴 청크 텍스트의 점수를 조용히 무너뜨린다.
    """
    # 전처리 캐시는 seq2 에 붙으므로 고정 문자열(needle)을 seq2 로 두고 창만 seq1 로 교체한다.
    matcher = difflib.SequenceMatcher(None, "", needle, autojunk=False)
    best_score, best_start = 0.0, 0
    for start in range(len(haystack) - len(needle) + 1):
        matcher.set_seq1(haystack[start : start + len(needle)])
        if matcher.quick_ratio() <= best_score:  # quick_ratio 는 ratio 의 상한 → 무손실 가지치기
            continue
        score = matcher.ratio()
        if score > best_score:
            best_score, best_start = score, start
        if best_score == 1.0:
            break
    return best_score, best_start
