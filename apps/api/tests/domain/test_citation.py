"""Citation 검증 순수 함수 테스트 (외부 의존 0).

LLM 은 {chunk_id, quote} 만 내고 anchor_sec 는 내지 않는다 (서버 도출). validate_citations 는
quote 를 후보 chunk 의 Segment 와 정규화 후 매칭해 anchor = 매칭 Segment.start_sec 로 도출한다.
신고 chunk_id 청크를 우선 시도하고 실패 시 나머지 후보를 랭킹 순으로 스캔해 구제하며(#66 U5b),
quote 가 어느 후보에도 없는 citation 은 탈락시킨다. 빈 결과(=검증 실패 신호)는
빈 리스트로 돌려주고, no_grounding 판단은 application(AskService) 책임이라 여기서 throw 하지 않는다.
"""

from domain.citation import (
    Citation,
    CitationCandidate,
    RawCitation,
    SummaryCitationCandidate,
    validate_citations,
    validate_summary_citations,
)
from domain.models import Segment


def _candidate(chunk_id: str, segments: tuple[Segment, ...]) -> CitationCandidate:
    return CitationCandidate(chunk_id=chunk_id, segments=segments)


def test_valid_citation_derives_anchor_from_matching_segment() -> None:
    """정상 citation 1건 → anchor 가 매칭 Segment.start_sec 로 도출된다 (LLM 은 anchor 안 냄)."""
    candidates = [
        _candidate(
            "c_12",
            (
                Segment(start_sec=140, end_sec=148, text="리액트는 가상 DOM을 사용합니다"),
                Segment(start_sec=148, end_sec=155, text="그래서 렌더링을 최적화해요"),
            ),
        )
    ]
    raw = [RawCitation(chunk_id="c_12", quote="리액트는 가상 DOM을 사용합니다")]

    result = validate_citations(raw, candidates)

    assert result == [
        Citation(chunk_id="c_12", quote="리액트는 가상 DOM을 사용합니다", anchor_sec=140)
    ]


def test_empty_input_returns_empty_list() -> None:
    """빈 citation 입력 → 빈 리스트 (검증 실패 신호, throw 는 AskService 가 판단)."""
    candidates = [_candidate("c_1", (Segment(start_sec=0, end_sec=5, text="hello"),))]

    assert validate_citations([], candidates) == []


def test_nonexistent_chunk_id_is_dropped_others_survive() -> None:
    """후보에 없는 chunk_id 인용은 탈락하고, 유효한 다른 citation 은 그대로 생존한다."""
    candidates = [_candidate("c_real", (Segment(start_sec=10, end_sec=20, text="실재하는 문장"),))]
    raw = [
        RawCitation(chunk_id="c_ghost", quote="환각으로 만든 인용"),
        RawCitation(chunk_id="c_real", quote="실재하는 문장"),
    ]

    result = validate_citations(raw, candidates)

    assert result == [Citation(chunk_id="c_real", quote="실재하는 문장", anchor_sec=10)]


def test_quote_matches_after_normalization() -> None:
    """공백 축약·대소문자·끝 구두점 차이는 정규화로 흡수돼 매칭되고 anchor 가 도출된다."""
    candidates = [
        _candidate(
            "c_en",
            (Segment(start_sec=30, end_sec=37, text="React uses a virtual DOM"),),
        )
    ]
    raw = [RawCitation(chunk_id="c_en", quote="  react   USES a Virtual dom.  ")]

    result = validate_citations(raw, candidates)

    assert len(result) == 1
    assert result[0].chunk_id == "c_en"
    assert result[0].anchor_sec == 30


def test_unmatched_quote_is_dropped() -> None:
    """chunk_id 는 맞아도 quote 가 어느 Segment 에도 없으면 탈락한다 (날조 차단)."""
    candidates = [_candidate("c_1", (Segment(start_sec=0, end_sec=5, text="원문에 있는 말"),))]
    raw = [RawCitation(chunk_id="c_1", quote="원문에 없는 지어낸 말")]

    assert validate_citations(raw, candidates) == []


def test_multi_segment_match_picks_earliest_start_sec() -> None:
    """quote 가 여러 Segment 에 걸쳐 매칭되면 가장 이른 start_sec 을 anchor 로 채택한다."""
    candidates = [
        _candidate(
            "c_span",
            (
                Segment(start_sec=200, end_sec=205, text="첫 문장입니다"),
                Segment(start_sec=205, end_sec=210, text="둘째 문장입니다"),
            ),
        )
    ]
    # quote 가 두 Segment 텍스트를 모두 포함 → 둘 다 매칭, 가장 이른 200 채택.
    raw = [RawCitation(chunk_id="c_span", quote="첫 문장입니다 그리고 둘째 문장입니다")]

    result = validate_citations(raw, candidates)

    assert result == [
        Citation(
            chunk_id="c_span",
            quote="첫 문장입니다 그리고 둘째 문장입니다",
            anchor_sec=200,
        )
    ]


def test_wrong_chunk_id_rescued_when_quote_exists_in_candidate() -> None:
    """chunk_id 가 후보에 없어도(U5 실측: 영상 ID 만 기재) quote 가 어느 후보 Segment 에
    verbatim 존재하면 그 청크로 구제된다 — chunk_id·anchor 는 실제 매칭 청크 기준(#66 U5b)."""
    candidates = [
        _candidate(
            "vid:caption:0:0", (Segment(start_sec=10, end_sec=20, text="버셀에서 일했습니다"),)
        ),
        _candidate("vid:caption:0:1", (Segment(start_sec=20, end_sec=30, text="전혀 다른 문장"),)),
    ]
    raw = [RawCitation(chunk_id="vid", quote="버셀에서 일했습니다")]

    result = validate_citations(raw, candidates)

    assert result == [
        Citation(chunk_id="vid:caption:0:0", quote="버셀에서 일했습니다", anchor_sec=10)
    ]


def test_existing_chunk_id_with_quote_elsewhere_rescued() -> None:
    """chunk_id 가 실재하는 다른 청크를 가리켜도, quote 가 실존하는 청크 쪽으로 구제된다
    (신고 청크에서 매칭 실패 → 나머지 후보 스캔)."""
    candidates = [
        _candidate("c_a", (Segment(start_sec=5, end_sec=9, text="A 청크의 문장"),)),
        _candidate("c_b", (Segment(start_sec=50, end_sec=55, text="B 청크의 문장"),)),
    ]
    raw = [RawCitation(chunk_id="c_a", quote="B 청크의 문장")]

    result = validate_citations(raw, candidates)

    assert result == [Citation(chunk_id="c_b", quote="B 청크의 문장", anchor_sec=50)]


def test_rescue_picks_first_matching_candidate_in_order() -> None:
    """quote 가 여러 후보에 매칭되면 후보 리스트 순서(랭킹 순) 첫 번째로 결정적으로 구제된다."""
    duplicate = "여러 청크에 반복되는 문장"
    candidates = [
        _candidate("c_rank1", (Segment(start_sec=100, end_sec=110, text=duplicate),)),
        _candidate("c_rank2", (Segment(start_sec=300, end_sec=310, text=duplicate),)),
    ]
    raw = [RawCitation(chunk_id="ghost", quote=duplicate)]

    result = validate_citations(raw, candidates)

    assert result == [Citation(chunk_id="c_rank1", quote=duplicate, anchor_sec=100)]


def test_claimed_chunk_wins_over_other_matching_candidates() -> None:
    """신고 chunk_id 청크에서 매칭되면, 같은 quote 가 다른 후보에 있어도 신고 청크가 우선된다
    (기존 통과 동작 불변 리트머스 — 랭킹상 앞선 청크가 있어도 신고가 이긴다)."""
    duplicate = "양쪽에 있는 문장"
    candidates = [
        _candidate("c_first", (Segment(start_sec=7, end_sec=12, text=duplicate),)),
        _candidate("c_claimed", (Segment(start_sec=77, end_sec=82, text=duplicate),)),
    ]
    raw = [RawCitation(chunk_id="c_claimed", quote=duplicate)]

    result = validate_citations(raw, candidates)

    assert result == [Citation(chunk_id="c_claimed", quote=duplicate, anchor_sec=77)]


def test_wrong_chunk_id_with_quote_nowhere_still_dropped() -> None:
    """chunk_id 도 틀리고 quote 가 어느 후보에도 없으면 여전히 탈락 — 구제는 verbatim 실존
    요건을 완화하지 않는다(검증 엄격성 불변)."""
    candidates = [
        _candidate("c_1", (Segment(start_sec=0, end_sec=5, text="원문 문장 하나"),)),
        _candidate("c_2", (Segment(start_sec=5, end_sec=10, text="원문 문장 둘"),)),
    ]
    raw = [RawCitation(chunk_id="ghost", quote="어디에도 없는 지어낸 말")]

    assert validate_citations(raw, candidates) == []


def _summary(chunk_id: str, *, text: str, start_sec: int) -> SummaryCitationCandidate:
    return SummaryCitationCandidate(chunk_id=chunk_id, text=text, start_sec=start_sec)


def test_summary_citation_anchors_to_chapter_start() -> None:
    """overview 요약 인용 → anchor 가 매칭 Segment 가 아니라 Chapter 시작 시각으로 도출된다."""
    candidates = [
        _summary(
            "dQw:summary:2",
            text="이 챕터에서는 상태 관리의 핵심 개념과 패턴을 설명합니다",
            start_sec=300,
        )
    ]
    raw = [RawCitation(chunk_id="dQw:summary:2", quote="상태 관리의 핵심 개념과 패턴")]

    result = validate_summary_citations(raw, candidates)

    assert result == [
        Citation(
            chunk_id="dQw:summary:2",
            quote="상태 관리의 핵심 개념과 패턴",
            anchor_sec=300,
        )
    ]


def test_summary_quote_mismatch_is_dropped() -> None:
    """chunk_id 는 맞아도 quote 가 요약 텍스트에 없으면 탈락한다 (날조 차단)."""
    candidates = [_summary("dQw:summary:0", text="요약 안에 있는 말", start_sec=0)]
    raw = [RawCitation(chunk_id="dQw:summary:0", quote="요약에 없는 지어낸 말")]

    assert validate_summary_citations(raw, candidates) == []


def test_summary_nonexistent_chunk_is_dropped() -> None:
    """후보에 없는 chunk_id 인용은 탈락한다."""
    candidates = [_summary("dQw:summary:1", text="실재하는 요약", start_sec=120)]
    raw = [RawCitation(chunk_id="dQw:summary:9", quote="실재하는 요약")]

    assert validate_summary_citations(raw, candidates) == []


def test_summary_quote_matches_after_normalization() -> None:
    """공백·대소문자·끝 구두점 차이는 정규화로 흡수돼 매칭되고 anchor 가 도출된다."""
    candidates = [_summary("c_en", text="This chapter covers virtual DOM", start_sec=45)]
    raw = [RawCitation(chunk_id="c_en", quote="  covers   Virtual dom.  ")]

    result = validate_summary_citations(raw, candidates)

    assert len(result) == 1
    assert result[0].anchor_sec == 45
