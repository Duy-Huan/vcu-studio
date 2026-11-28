from pathlib import Path

import pytest

from vcu_studio.engines.text_normalizer import (
    DEFAULT_PRONUNCIATIONS,
    PronunciationDict,
    add_pronunciation,
    load_pronunciations,
    normalize_for_tts,
    number_to_words,
    spoken_word_count,
)


@pytest.mark.parametrize(
    ("n", "words"),
    [
        (0, "không"),
        (5, "năm"),
        (10, "mười"),
        (11, "mười một"),
        (14, "mười bốn"),
        (15, "mười lăm"),
        (20, "hai mươi"),
        (21, "hai mươi mốt"),
        (24, "hai mươi bốn"),
        (25, "hai mươi lăm"),
        (91, "chín mươi mốt"),
        (100, "một trăm"),
        (101, "một trăm linh một"),
        (105, "một trăm linh năm"),
        (110, "một trăm mười"),
        (115, "một trăm mười lăm"),
        (300, "ba trăm"),
        (1000, "một nghìn"),
        (1005, "một nghìn không trăm linh năm"),
        (1234, "một nghìn hai trăm ba mươi bốn"),
        (15000, "mười lăm nghìn"),
        (2_000_000, "hai triệu"),
        (1_000_000_000, "một tỷ"),
        (2_500_300, "hai triệu năm trăm nghìn ba trăm"),
        (10**12, "một không không không không không không không không không không không không"),
    ],
)
def test_number_to_words(n: int, words: str) -> None:
    assert number_to_words(n) == words


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("15k", "mười lăm nghìn"),
        ("500k", "năm trăm nghìn"),
        ("2tr", "hai triệu"),
        ("2 triệu", "hai triệu"),
        ("1 tỷ", "một tỷ"),
        ("0đ", "không đồng"),
        ("5.000đ", "năm nghìn đồng"),
        ("15K", "mười lăm nghìn"),
        ("100%", "một trăm phần trăm"),
        ("50m2", "năm mươi mét vuông"),
        ("50 m²", "năm mươi mét vuông"),
        ("40°C", "bốn mươi độ xê"),
        ("3km", "ba ki lô mét"),
        ("2kg", "hai ki lô gam"),
        ("3,5 điểm", "ba phẩy năm điểm"),
        ("2.5 tỷ", "hai phẩy năm tỷ"),
        ("15.000 đồng", "mười lăm nghìn đồng"),
        ("1.250.000", "một triệu hai trăm năm mươi nghìn"),
    ],
)
def test_numbers_money_units(text: str, expected: str) -> None:
    assert normalize_for_tts(text, "cau_vang") == expected


def test_pronunciation_dictionary_defaults() -> None:
    assert normalize_for_tts("Livestream bán iPhone", "be_na") == "lai chim bán ai phôn"
    assert normalize_for_tts("KPI và AI và FOMO", "x") == "kây pi ai và ây ai và phô mô"
    assert normalize_for_tts("deadline, startup, voucher, booking", "x") == "đét lai, sờ tát ắp, vâu chờ, búc kinh"
    assert normalize_for_tts("trend review drama Gucci sale CEO", "x") == "chen ri viu đờ ra ma gu chì sêu xi i ô"
    assert normalize_for_tts("hai", "x") == "hai"  # no match inside words


def test_dictionary_applies_before_numbers() -> None:
    assert normalize_for_tts("iPhone 15 giá 15k", "den_dat_dai") == "ai phôn mười lăm giá mười lăm nghìn"


def test_character_specific_overrides() -> None:
    d = PronunciationDict(words={"wifi": "quai phai"}, characters={"be_na": {"chốt đơn": "chốt đơn nha"}})
    assert normalize_for_tts("chốt đơn wifi", "be_na", d) == "chốt đơn nha quai phai"
    assert normalize_for_tts("chốt đơn wifi", "cau_vang", d) == "chốt đơn quai phai"


def test_emoji_removed_but_punctuation_kept() -> None:
    assert normalize_for_tts("Hay quá 😂🔥 luôn!", "x") == "Hay quá luôn!"
    assert normalize_for_tts("Ừ, được. Còn gì nữa?", "x") == "Ừ, được. Còn gì nữa?"


def test_pacing_punctuation() -> None:
    assert normalize_for_tts("Ờ... thì...", "x") == "Ờ, ... thì, ..."
    assert normalize_for_tts("Trời ơi!!!", "x") == "Trời ơi!"
    assert normalize_for_tts("Sao vậy???", "x") == "Sao vậy?"
    assert normalize_for_tts("Nghe   này\n\nnhé", "x") == "Nghe này nhé"
    assert normalize_for_tts("Ờ… thì", "x") == "Ờ, ... thì"


def test_load_add_persist(tmp_path: Path) -> None:
    assert load_pronunciations(tmp_path).words == DEFAULT_PRONUNCIATIONS
    d = add_pronunciation(tmp_path, "Wifi", "quai phai")
    assert d.words["wifi"] == "quai phai"
    again = load_pronunciations(tmp_path)
    assert again.words["wifi"] == "quai phai" and again.words["ai"] == "ây ai"
    assert (tmp_path / "data" / "pronunciation_dict.json").exists()


def test_spoken_word_count() -> None:
    assert spoken_word_count("Nợ 15k nha") == 5  # nợ mười lăm nghìn nha
    assert spoken_word_count("Nợ nha", PronunciationDict(words={}, characters={})) == 2
