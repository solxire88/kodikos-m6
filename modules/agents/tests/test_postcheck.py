import pytest

from barn_agents.postcheck import Allowed, check, fmt, normalise

RESULT = {
    "cow_id": "C4127",
    "name": None,
    "items": [{"value": 41.5, "n": 612, "at": "2026-11-12T09:00:00Z", "big": 1200.0}],
}
ALLOWED = Allowed.from_results([RESULT])
SOURCES = {1, 2}


def kinds(text: str) -> list[str]:
    return [str(v) for v in check(text, ALLOWED, SOURCES)]


def test_text_made_of_tool_values_passes():
    text = "Cow C4127 lay 612 minutes, 41.5 on the index [S1]. On 2026-11-12 it was 1,200 [S2]."
    assert kinds(text) == []


@pytest.mark.parametrize(
    ("raw", "clean"),
    [("٦١٢", "612"), ("۴۱٫۵", "41.5"), ("1,200", "1200"), ("12,5", "12,5")],
)
def test_normalise(raw, clean):
    assert normalise(raw) == clean


def test_arabic_indic_digits_are_checked_like_western_ones():
    assert kinds("استلقت ٦١٢ دقيقة [S1].") == []
    assert kinds("استلقت ٧٠٠ دقيقة [S1].") == ["number:700"]


@pytest.mark.parametrize(
    ("value", "text"), [(612, "612"), (612.0, "612"), (41.5, "41.5"), (2.25, "2.25"), (0.1, "0.1")]
)
def test_fmt(value, text):
    assert fmt(value) == text


def test_invented_number_is_rejected():
    assert kinds("She lay 700 minutes [S1].") == ["number:700"]


def test_invented_letter_id_is_reported_once_as_an_id():
    assert kinds("Cow C9999 is lame [S1].") == ["cow_id:C9999"]


def test_known_letter_id_passes():
    assert kinds("Cow C4127 is lame [S1].") == []


def test_markers_are_not_numbers_but_must_point_at_known_sources():
    assert kinds("She lay 612 minutes [S9].") == ["citation.unknown:S9"]


def test_no_marker_at_all():
    assert "citation.none:" in kinds("She is resting.")


def test_a_sentence_with_a_figure_needs_its_own_marker():
    got = kinds("She lay 612 minutes [S1]. Her index was 41.5.")
    assert got == ["citation.missing:Her index was 41.5."]


def test_sentences_without_figures_need_no_marker():
    assert kinds("She lay 612 minutes [S1]. Ask the vet.") == []


def test_numbers_in_params_do_not_count_only_results_do():
    allowed = Allowed.from_results([{"cow_id": "4127"}])
    assert [str(v) for v in check("Cow 4127 and 30 days [S1].", allowed, {1})] == ["number:30"]


def test_numbers_nested_in_lists_and_keys_are_collected():
    allowed = Allowed.from_results([{"a": [{"b": 7}], "k9": "x"}])
    assert "7" in allowed.numbers
    assert "k9" in allowed.ids


def test_a_date_is_one_value_and_must_appear_whole():
    assert kinds("On 2026-11-12 she was fine [S1].") == []
    assert kinds("On 2026-12-02 she was fine [S1].") == ["date:2026-12-02"]


def test_parts_of_a_date_do_not_allow_their_numbers():
    # 2026-11-12 is in the results, but that does not make a bare 11 or 12 valid.
    assert kinds("She had 12 visits [S1].") == ["number:12"]


def test_a_sentence_stating_a_date_needs_a_marker_too():
    assert kinds("The visit was on 2026-11-12 [S1].") == []
    assert kinds("The visit was on 2026-11-12. Ask the vet [S1].") == [
        "citation.missing:The visit was on 2026-11-12."
    ]
