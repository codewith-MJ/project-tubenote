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


def test_spacing_only_difference_rescued_second_pass() -> None:
    """띄어쓰기만 다른 인용은 1차 부분문자열 대조에 실패하지만 2차 유연 심사로 구제된다
    (#68 — LLM 이 자막의 어색한 띄어쓰기를 다듬어 적어도 실재 인용을 버리지 않는다)."""
    candidates = [
        _candidate(
            "c_ml",
            (Segment(start_sec=140, end_sec=150, text="머신러닝 모델을 학습시키는 과정입니다"),),
        )
    ]
    raw = [RawCitation(chunk_id="c_ml", quote="머신 러닝 모델을 학습 시키는 과정입니다")]

    result = validate_citations(raw, candidates)

    assert result == [
        Citation(
            chunk_id="c_ml",
            quote="머신 러닝 모델을 학습 시키는 과정입니다",
            anchor_sec=140,
        )
    ]


def test_quote_spanning_segment_boundary_rescued() -> None:
    """조각 경계를 걸친 인용은 조각 하나하나와 대보면 절반만 겹쳐 1차·조각별 점수 모두 실패하지만,
    조각을 이어붙인 연속 텍스트 위에서는 온전히 존재해 구제된다 (FOee-headlights 실측 자막)."""
    candidates = [
        _candidate(
            "FOee3zb98wI:caption:6:1",
            (
                Segment(start_sec=359, end_sec=361, text="뜻이에요. 피드백의 속도가 곧 너의"),
                Segment(start_sec=361, end_sec=363, text="속도 제한이다. 사람이 운전할 때도"),
            ),
        )
    ]
    quote = "피드백의 속도가 곧 너의 속도 제한이다."
    raw = [RawCitation(chunk_id="FOee3zb98wI:caption:6:1", quote=quote)]

    result = validate_citations(raw, candidates)

    # anchor 는 인용이 시작되는 조각(359) — 뒤 조각(361)이 아니다.
    assert result == [Citation(chunk_id="FOee3zb98wI:caption:6:1", quote=quote, anchor_sec=359)]


def test_asr_variant_quote_spanning_boundary_rescued() -> None:
    """ASR 표기차("이전에는" vs 인용 "이전에")까지 겹친 조각 걸침 인용도 만점이 아닌 근사 점수로
    구제된다 — 임계가 만점만 통과시키지 않음을 실측 자막으로 잠근다 (FOee-vercel)."""
    candidates = [
        _candidate(
            "FOee3zb98wI:caption:0:0",
            (
                Segment(start_sec=45, end_sec=47, text="분이에요. 이전에는 버셀에서 디벨로퍼"),
                Segment(start_sec=47, end_sec=48, text="애드보 했고 그 전에는 X스테이트"),
            ),
        )
    ]
    quote = "이전에 버셀에서 디벨로퍼 애드보 했고"
    raw = [RawCitation(chunk_id="FOee3zb98wI:caption:0:0", quote=quote)]

    result = validate_citations(raw, candidates)

    assert result == [Citation(chunk_id="FOee3zb98wI:caption:0:0", quote=quote, anchor_sec=45)]


def test_fabricated_long_quote_still_dropped_after_fuzzy() -> None:
    """길이 하한을 넉넉히 넘는 날조 인용은 2차 점수 심사에서 임계 미달로 여전히 탈락한다
    (유연화가 hallucination 방어를 무너뜨리지 않는다 — 점수 경로 엄격성)."""
    candidates = [
        _candidate(
            "c_react",
            (
                Segment(
                    start_sec=30,
                    end_sec=45,
                    text="리액트는 가상 DOM을 사용해 렌더링을 최적화합니다",
                ),
            ),
        )
    ]
    raw = [
        RawCitation(
            chunk_id="c_react",
            quote="이 강연에서는 블록체인 합의 알고리즘의 확장성 문제를 다룹니다",
        )
    ]

    assert validate_citations(raw, candidates) == []


def test_short_chunk_text_not_fuzzy_matched() -> None:
    """이어붙인 청크 텍스트가 길이 하한 미달이면 2차 심사에서 제외된다 — 가드가 없으면
    "그렇죠 맞아요" 같은 조각이 아무 인용문에나 만점으로 걸려 엉뚱한 anchor 를 만든다."""
    candidates = [_candidate("c_short", (Segment(start_sec=12, end_sec=14, text="그렇죠 맞아요"),))]
    raw = [RawCitation(chunk_id="c_short", quote="그렇죠맞아요라고 답했습니다")]

    assert validate_citations(raw, candidates) == []


def test_first_pass_short_segment_match_unaffected_by_rescue_guard() -> None:
    """1차에서 매칭되면 2차는 개입하지 않는다 — 초단문 Segment 는 2차 가드에 걸리지만
    1차 통과분에는 가드가 적용되지 않는다(기존 통과 동작 불변 리트머스)."""
    candidates = [_candidate("c_yes", (Segment(start_sec=42, end_sec=45, text="네 맞습니다"),))]
    raw = [RawCitation(chunk_id="c_yes", quote="네 맞습니다")]

    result = validate_citations(raw, candidates)

    assert result == [Citation(chunk_id="c_yes", quote="네 맞습니다", anchor_sec=42)]


def test_rescue_anchor_maps_window_start_to_owning_segment() -> None:
    """2차 anchor 는 최적 창이 **시작되는** 조각이다. 인용 대부분이 뒤 조각에 있어도, 인용이 걸치기
    시작하는 앞 조각(10)을 가리킨다 — "인용을 가장 많이 담은 조각"(50)을 고르면 클릭 점프가 인용
    시작점을 지나쳐 버린다."""
    quote = "인공지능모델의 학습에는 대량의 데이터가 필요합니다"
    candidates = [
        _candidate(
            "c_ai",
            (
                Segment(start_sec=10, end_sec=50, text="그래서 결론은 인공지능"),
                Segment(
                    start_sec=50,
                    end_sec=60,
                    text="모델의 학습에는 대량의 데이터가 필요합니다 라고",
                ),
            ),
        )
    ]
    raw = [RawCitation(chunk_id="c_ai", quote=quote)]

    result = validate_citations(raw, candidates)

    assert result == [Citation(chunk_id="c_ai", quote=quote, anchor_sec=10)]


def test_quote_longer_than_chunk_anchors_to_first_segment() -> None:
    """인용이 청크 텍스트보다 길면 창 이동 방향이 뒤집혀 오프셋이 인용 기준이 되므로, anchor 는
    청크 시작 조각으로 둔다 (청크 전체가 인용에 덮인 경우)."""
    quote = "인공지능모델의 학습에는 대량의 데이터가 반드시 필요합니다"
    candidates = [
        _candidate(
            "c_short_chunk",
            (Segment(start_sec=300, end_sec=310, text="인공지능 모델의 학습에는 대량의 데이터가"),),
        )
    ]
    raw = [RawCitation(chunk_id="c_short_chunk", quote=quote)]

    result = validate_citations(raw, candidates)

    assert result == [Citation(chunk_id="c_short_chunk", quote=quote, anchor_sec=300)]


def test_rescue_tie_prefers_claimed_chunk() -> None:
    """2차 동점이면 신고 chunk_id 청크가 랭킹상 앞선 후보를 이긴다 (1차 우선순위와 동일)."""
    duplicate = "머신러닝 파이프라인을 구축하는 방법"
    quote = "머신 러닝 파이프라인을 구축하는 방법"
    candidates = [
        _candidate("c_rank1", (Segment(start_sec=7, end_sec=17, text=duplicate),)),
        _candidate("c_claimed", (Segment(start_sec=77, end_sec=87, text=duplicate),)),
    ]
    raw = [RawCitation(chunk_id="c_claimed", quote=quote)]

    result = validate_citations(raw, candidates)

    assert result == [Citation(chunk_id="c_claimed", quote=quote, anchor_sec=77)]


def test_rescue_tie_falls_back_to_candidate_order() -> None:
    """신고 chunk_id 가 후보에 없고 2차 동점이면 후보 리스트 순서(랭킹 순) 첫 번째로 결정된다."""
    duplicate = "머신러닝 파이프라인을 구축하는 방법"
    quote = "머신 러닝 파이프라인을 구축하는 방법"
    candidates = [
        _candidate("c_rank1", (Segment(start_sec=100, end_sec=110, text=duplicate),)),
        _candidate("c_rank2", (Segment(start_sec=300, end_sec=310, text=duplicate),)),
    ]
    raw = [RawCitation(chunk_id="ghost", quote=quote)]

    result = validate_citations(raw, candidates)

    assert result == [Citation(chunk_id="c_rank1", quote=quote, anchor_sec=100)]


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


def test_summary_spacing_difference_rescued() -> None:
    """요약 인용도 띄어쓰기 차이로 1차 실패하면 2차 유연 심사로 구제되고, anchor 는 현행대로
    Chapter 시작 시각이다 (#68)."""
    candidates = [
        _summary(
            "dQw:summary:2",
            text="이 챕터에서는 상태관리의 핵심개념과 패턴을 설명합니다",
            start_sec=300,
        )
    ]
    quote = "상태 관리의 핵심 개념과 패턴"
    raw = [RawCitation(chunk_id="dQw:summary:2", quote=quote)]

    result = validate_summary_citations(raw, candidates)

    assert result == [Citation(chunk_id="dQw:summary:2", quote=quote, anchor_sec=300)]


def test_summary_fabricated_long_quote_still_dropped() -> None:
    """길이 하한을 넘는 날조 인용은 요약 경로 2차 점수 심사에서도 임계 미달로 탈락한다."""
    candidates = [
        _summary(
            "dQw:summary:0",
            text="이 챕터에서는 상태관리의 핵심개념과 패턴을 설명합니다",
            start_sec=0,
        )
    ]
    raw = [
        RawCitation(
            chunk_id="dQw:summary:0",
            quote="이 챕터에서는 블록체인 합의 알고리즘의 확장성 문제를 다룹니다",
        )
    ]

    assert validate_summary_citations(raw, candidates) == []


def test_summary_wrong_chunk_not_cross_rescued() -> None:
    """요약 경로 2차는 신고 청크의 텍스트와만 비교한다 — 인용이 다른 요약 청크에 실재해도
    교차 청크 구제는 하지 않는다(chunk_id 실재 요건 유지, 교차 구제는 factual 한정)."""
    candidates = [
        _summary(
            "dQw:summary:0",
            text="이 챕터에서는 상태관리의 핵심개념과 패턴을 설명합니다",
            start_sec=0,
        ),
        _summary(
            "dQw:summary:1",
            text="이 챕터에서는 서버 렌더링과 캐싱 전략을 비교해 설명합니다",
            start_sec=500,
        ),
    ]
    raw = [RawCitation(chunk_id="dQw:summary:1", quote="상태 관리의 핵심 개념과 패턴")]

    assert validate_summary_citations(raw, candidates) == []
