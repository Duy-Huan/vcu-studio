import pytest
from pydantic import ValidationError

from vcu_studio.core.duration_policy import HARD_MIN_FLOOR, DurationError, DurationPolicy


def test_defaults_are_above_one_minute() -> None:
    p = DurationPolicy()
    assert p.min_sec > 60 and HARD_MIN_FLOOR == 60.0
    assert (p.min_sec, p.max_sec) == (61.0, 90.0)


@pytest.mark.parametrize("bad", [60.0, 59.0, 0.0])
def test_min_cannot_be_one_minute_or_less(bad: float) -> None:
    with pytest.raises(ValidationError):
        DurationPolicy(min_sec=bad)


def test_max_must_exceed_min_with_margin() -> None:
    with pytest.raises(ValidationError):
        DurationPolicy(min_sec=70, max_sec=72)


def test_target_inside_window() -> None:
    with pytest.raises(ValidationError):
        DurationPolicy(target_min_sec=50)
    with pytest.raises(ValidationError):
        DurationPolicy(target_max_sec=95)
    with pytest.raises(ValidationError):
        DurationPolicy(target_min_sec=80, target_max_sec=70)


def test_words_per_sec_positive() -> None:
    with pytest.raises(ValidationError):
        DurationPolicy(words_per_sec=0)


def test_word_range_derived() -> None:
    assert DurationPolicy().word_range() == (186, 252)


def test_estimate_seconds() -> None:
    assert DurationPolicy().estimate_seconds(290, 5.0) == pytest.approx(105.0)


@pytest.mark.parametrize(
    ("sec", "verdict"), [(60.0, "too_short"), (60.99, "too_short"), (61.0, "ok"), (90.0, "ok"), (90.01, "too_long")]
)
def test_classify(sec: float, verdict: str) -> None:
    assert DurationPolicy().classify(sec) == verdict


def test_check_passes_inside_window() -> None:
    DurationPolicy().check(75.0)


def test_check_short_has_code_and_hint() -> None:
    with pytest.raises(DurationError) as ei:
        DurationPolicy().check(55.0)
    assert ei.value.code == "DURATION_TOO_SHORT"
    assert ei.value.words_delta == 18  # ceil(6*2.9)
    assert "55.0" in str(ei.value) and "61" in str(ei.value)


def test_check_long_has_code_and_hint() -> None:
    with pytest.raises(DurationError) as ei:
        DurationPolicy().check(100.0)
    assert ei.value.code == "DURATION_TOO_LONG"
    assert ei.value.words_delta == 29


def test_extension_needed() -> None:
    p = DurationPolicy()
    assert p.extension_needed(55.0) == pytest.approx(6.5)
    assert p.extension_needed(70.0) == 0.0
