"""Vietnamese text normalisation for TTS: numbers, money, units, loan-words, emoji and pacing."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, Field

from vcu_studio.core.atomic import atomic_write_text

DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
SCALES = ["", "nghìn", "triệu", "tỷ"]
UNITS = {
    "%": "phần trăm",
    "°c": "độ xê",
    "m2": "mét vuông",
    "m²": "mét vuông",
    "km": "ki lô mét",
    "kg": "ki lô gam",
    "k": "nghìn",
    "tr": "triệu",
    "đ": "đồng",
}
DEFAULT_PRONUNCIATIONS = {
    "ai": "ây ai",
    "kpi": "kây pi ai",
    "fomo": "phô mô",
    "ceo": "xi i ô",
    "livestream": "lai chim",
    "sale": "sêu",
    "deadline": "đét lai",
    "startup": "sờ tát ắp",
    "voucher": "vâu chờ",
    "booking": "búc kinh",
    "trend": "chen",
    "review": "ri viu",
    "drama": "đờ ra ma",
    "iphone": "ai phôn",
    "gucci": "gu chì",
}
_EMOJI = re.compile("[\U0001f000-\U0001faff☀-➿⬀-⯿️‍]")
_THOUSANDS = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?")
_NUM = re.compile(
    r"(?<![\w.,])(?P<num>\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)"
    r"(?:(?P<sp>\s?)(?P<unit>%|°C|m2\b|m²|km\b|kg\b|k\b|tr\b|đ(?!\w)))?",
    re.IGNORECASE,
)


class PronunciationDict(BaseModel):
    words: dict[str, str] = Field(default_factory=lambda: dict(DEFAULT_PRONUNCIATIONS))
    characters: dict[str, dict[str, str]] = Field(default_factory=dict)

    def merged(self, character_id: str) -> dict[str, str]:
        return {**self.words, **self.characters.get(character_id, {})}


# ------------------------------------------------------------------------ numbers
def _below_1000(n: int, full: bool) -> str:
    h, rest = divmod(n, 100)
    t, u = divmod(rest, 10)
    parts: list[str] = []
    if h or full:
        parts += [DIGITS[h], "trăm"]
    if t == 0:
        if u:
            parts += (["linh"] if (h or full) else []) + [DIGITS[u]]
    elif t == 1:
        parts.append("mười")
        if u:
            parts.append("lăm" if u == 5 else DIGITS[u])
    else:
        parts += [DIGITS[t], "mươi"]
        if u:
            parts.append("mốt" if u == 1 else "lăm" if u == 5 else DIGITS[u])
    return " ".join(parts)


def number_to_words(n: int) -> str:
    if n >= 10**12:
        return " ".join(DIGITS[int(ch)] for ch in str(n))
    if n == 0:
        return DIGITS[0]
    groups: list[int] = []
    while n:
        n, g = divmod(n, 1000)
        groups.append(g)
    words: list[str] = []
    for i in range(len(groups) - 1, -1, -1):
        if groups[i]:
            words.append(" ".join(filter(None, [_below_1000(groups[i], full=bool(words)), SCALES[i]])))
    return " ".join(words)


def _number(match: re.Match[str]) -> str:
    raw = match["num"]
    clean = (raw.replace(".", "") if _THOUSANDS.fullmatch(raw) else raw).replace(",", ".")
    integer, _, frac = clean.partition(".")
    words = number_to_words(int(integer))
    if frac:
        words += " phẩy " + " ".join(DIGITS[int(ch)] for ch in frac)
    unit = match["unit"]
    if unit:
        words += " " + UNITS[unit.lower()]
    return words


# --------------------------------------------------------------------- dictionary
def _apply_words(text: str, words: dict[str, str]) -> str:
    if not words:
        return text
    keys = "|".join(re.escape(k) for k in sorted(words, key=len, reverse=True))
    pattern = re.compile(rf"(?<!\w)({keys})(?!\w)", re.IGNORECASE)
    return pattern.sub(lambda m: words[m.group(1).lower()], text)


def normalize_for_tts(text: str, character_id: str, pron: PronunciationDict | None = None) -> str:
    """Return the text to *speak*. Subtitles keep the original text."""
    dictionary = (pron or PronunciationDict()).merged(character_id)
    t = _EMOJI.sub("", text)
    t = _apply_words(t, {k.lower(): v for k, v in dictionary.items()})
    t = _NUM.sub(_number, t)
    t = re.sub(r"\s*(?:\.{2,}|…)\s*", ", ... ", t)
    t = re.sub(r"!{2,}", "!", t)
    t = re.sub(r"\?{2,}", "?", t)
    return re.sub(r"\s+", " ", t).strip()


def spoken_word_count(text: str, pron: PronunciationDict | None = None, character_id: str = "") -> int:
    return len(normalize_for_tts(text, character_id, pron).split())


# ------------------------------------------------------------------------ storage
def _path(root: Path) -> Path:
    return root / "data" / "pronunciation_dict.json"


def load_pronunciations(root: Path) -> PronunciationDict:
    path = _path(root)
    if not path.exists():
        return PronunciationDict()
    return PronunciationDict.model_validate_json(path.read_text(encoding="utf-8"))


def save_pronunciations(root: Path, pron: PronunciationDict) -> None:
    atomic_write_text(_path(root), json.dumps(pron.model_dump(), ensure_ascii=False, indent=2) + "\n")


def add_pronunciation(root: Path, word: str, phonetic: str) -> PronunciationDict:
    pron = load_pronunciations(root)
    pron.words[word.lower()] = phonetic
    save_pronunciations(root, pron)
    return pron
