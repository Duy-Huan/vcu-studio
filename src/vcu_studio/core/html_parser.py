"""Parse proposal-vu-tru-xom-lang.html into the world bible + initial universe state."""

from __future__ import annotations

import json
import re

from bs4 import BeautifulSoup, Tag
from pydantic import ValidationError

from vcu_studio.core.models import (
    Character,
    Conflict,
    Location,
    Phase,
    UniverseState,
    Voice,
    WorldBible,
)


class ParseError(Exception):
    pass


_NAM = "vi-VN-NamMinhNeural"
_HOAI = "vi-VN-HoaiMyNeural"
_FALLBACK_VOICE = (_NAM, "+0Hz", "+0%")
DEFAULT_VOICES: dict[str, tuple[str, str, str]] = {
    "cau_vang": (_NAM, "+4Hz", "+8%"),
    "meo_muop": (_NAM, "+10Hz", "+0%"),
    "ba_tam": (_HOAI, "-4Hz", "+0%"),
    "bac_truong_thon": (_NAM, "-8Hz", "-10%"),
    "anh_ba_shiper": (_NAM, "+0Hz", "+5%"),
    "den_dat_dai": (_NAM, "-3Hz", "+10%"),
    "cu_ti": (_NAM, "-6Hz", "-5%"),
    "thay_giao_hung": (_NAM, "+2Hz", "+0%"),
    "be_na": (_HOAI, "+8Hz", "+20%"),
    "chi_dau": (_HOAI, "+0Hz", "+0%"),
}
DEFAULT_CROPS: dict[str, list[int]] = {
    "left": [40, 760, 520, 1560],
    "center": [300, 700, 780, 1560],
    "right": [560, 760, 1040, 1560],
}


def _section(soup: BeautifulSoup, sid: str) -> Tag:
    node = soup.find(id=sid)
    if not isinstance(node, Tag):
        raise ParseError(f"section '{sid}' not found")
    return node


def _one(node: Tag, selector: str) -> Tag:
    found = node.select_one(selector)
    if found is None:
        raise ParseError(f"'{selector}' missing in {node.name}")
    return found


def _text(node: Tag, selector: str) -> str:
    return _one(node, selector).get_text(" ", strip=True)


def _field(card: Tag, label: str) -> str:
    for field in card.select(".char-field"):
        strong = field.find("strong")
        if isinstance(strong, Tag) and strong.get_text(strip=True).startswith(label):
            return field.get_text(" ", strip=True)[len(strong.get_text(strip=True)) :].strip()
    raise ParseError(f"field '{label}' missing")


def _parse_state(soup: BeautifulSoup, universe_name: str) -> UniverseState:
    pre = soup.select_one("pre.json-block")
    if pre is None:
        raise ParseError("'pre.json-block' not found")
    try:
        data = json.loads(pre.get_text())
    except json.JSONDecodeError as exc:
        raise ParseError(f"invalid state JSON: {exc}") from exc
    try:
        state = UniverseState.model_validate(data)
    except ValidationError as exc:
        raise ParseError(f"invalid universe state: {exc}") from exc
    return state.model_copy(update={"universe_name": universe_name})


def _parse_characters(section: Tag, state: UniverseState) -> list[Character]:
    cards = section.select("div.card")
    ids = list(state.characters)
    if len(cards) != len(ids):
        raise ParseError(f"characters: {len(cards)} cards but {len(ids)} state entries")
    out: list[Character] = []
    for cid, card in zip(ids, cards, strict=True):
        name = re.sub(r"^\d+\.\s*", "", _text(card, ".char-name"))
        species, _, role = _text(card, ".char-species").partition(" • ")
        voice, pitch, rate = DEFAULT_VOICES.get(cid, _FALLBACK_VOICE)
        out.append(
            Character(
                id=cid,
                name=name,
                species=species.strip(),
                role=role.strip(),
                faction=state.characters[cid].faction,
                faction_label=_text(card, ".faction-tag"),
                look=_field(card, "Tạo hình"),
                personality=_field(card, "Tính cách"),
                running_gag=_field(card, "Điểm yếu"),
                seed_prompt=_text(card, ".prompt-code"),
                voice=Voice(edge_voice=voice, pitch=pitch, rate=rate, ref_wav=f"assets/voices/{cid}.wav"),
                image=f"assets/characters/{cid}.png",
            )
        )
    return out


def _parse_conflicts(section: Tag, characters: list[Character]) -> list[Conflict]:
    by_name = {c.name: c.id for c in characters}
    out: list[Conflict] = []
    for i, card in enumerate(section.select(".rel-card"), start=1):
        names_text = _text(card, "p:nth-of-type(1)").removeprefix("Nhân vật:").strip()
        ids: list[str] = []
        for raw in re.split(r"↔|\+", names_text):
            name = raw.strip()
            if name not in by_name:
                raise ParseError(f"conflict references unknown character '{name}'")
            ids.append(by_name[name])
        out.append(
            Conflict(
                id=f"conflict_{i}",
                title=re.sub(r"^\W+", "", _text(card, ".rel-title")),
                characters=ids,
                description=_text(card, "p:nth-of-type(2)"),
            )
        )
    return out


def _location(lid: str, name: str, freq: float, desc: str) -> Location:
    return Location(
        id=lid,
        name=name,
        frequency=freq,
        description=desc,
        scene_image=f"assets/scenes/{lid}.png",
        character_crops={k: list(v) for k, v in DEFAULT_CROPS.items()},
    )


def _parse_locations(section: Tag, ids: list[str]) -> list[Location]:
    raw: list[tuple[str, float, str]] = []
    for card in section.select("div.card"):
        match = re.search(r"Tần suất\s*(\d+(?:\.\d+)?)%", _text(card, ".loc-badge"))
        if match is None:
            raise ParseError("location badge lacks 'Tần suất N%'")
        raw.append((_text(card, "h3"), float(match.group(1)) / 100, _text(card, "p")))
    if len(raw) == len(ids):
        return [_location(lid, *r) for lid, r in zip(ids, raw, strict=True)]
    if len(raw) + 1 == len(ids):
        for i, (name, freq, desc) in enumerate(raw):
            if " & " in name and desc.startswith("Hai khu vực"):
                first, second = name.split(" & ", 1)
                expanded = [*raw[:i], (first, freq / 2, desc), (second, freq / 2, desc), *raw[i + 1 :]]
                return [_location(lid, *r) for lid, r in zip(ids, expanded, strict=True)]
    raise ParseError(f"locations: {len(raw)} cards cannot map to {len(ids)} location ids")


def _parse_phases(section: Tag) -> list[Phase]:
    out: list[Phase] = []
    for row in section.select("tbody tr"):
        cells = row.find_all("td")
        if len(cells) < 4:
            raise ParseError("phase row malformed (needs 4 cells)")
        label = cells[0].get_text(" ", strip=True)
        match = re.search(r"Phase\s*(\d+).*?Tập\s*(\d+)\s*[–-]\s*(\d+)", label)
        if match is None:
            raise ParseError(f"cannot parse phase label {label!r}")
        out.append(
            Phase(
                number=int(match.group(1)),
                first_episode=int(match.group(2)),
                last_episode=int(match.group(3)),
                arc_name=cells[1].get_text(" ", strip=True),
                summary=cells[2].get_text(" ", strip=True),
                finale=cells[3].get_text(" ", strip=True),
            )
        )
    return out


def parse_proposal(
    html: str, *, universe_name: str, village_name: str, channel_name: str
) -> tuple[WorldBible, UniverseState]:
    soup = BeautifulSoup(html, "html.parser")
    chars_sec = _section(soup, "characters")
    rel_sec = _section(soup, "relationships")
    loc_sec = _section(soup, "locations")
    phase_sec = _section(soup, "phases")
    state = _parse_state(soup, universe_name)
    characters = _parse_characters(chars_sec, state)
    bible = WorldBible(
        universe_name=universe_name,
        village_name=village_name,
        channel_name=channel_name,
        characters=characters,
        conflicts=_parse_conflicts(rel_sec, characters),
        locations=_parse_locations(loc_sec, state.locations),
        phases=_parse_phases(phase_sec),
    )
    return bible, state
