"""Turn a story from the stories branch into an episode script: add a `shot` (CameraShot) to every line and beat.

The story keeps its dialogue, characters, location and actions; only `shot` is added (any old `shot` is dropped, they were
written for an older schema). Each shot spells out the location and describes every character with its picture number, as
the image model needs (see cast_data)."""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.factory.cast_data import DESCRIPTIONS, LOCATIONS, NAMES, SAME
from vcu_studio.factory.stories import StoryCatalog, StoryError

SECTIONS = ("hook", "banter", "twist", "post_credit")
# Lines added by a rewrite have no action. Never mention "others": the image model then draws extra people (a human child in ep33).
DEFAULT_ACTION = "talks with an expressive face and one small natural hand gesture"
SOFTEN = (("scorching", "sunny"), ("blazing", "sunny"), ("fiery", "stern"), ("explod", "burst"))  # these drew fire
FALLBACK = (
    "the animal character of Picture {n} (an anthropomorphic animal, species: %s, with a furry animal head, animal ears, "
    "snout and a tail, absolutely not a human)"
)


def plain(text: str) -> str:
    """Vietnamese name without accents (the stories write 'Bé Na', the prompts say 'Be Na')."""
    text = text.replace("đ", "d").replace("Đ", "D")
    return "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")


def strip_shots(node: Any) -> None:
    if isinstance(node, dict):
        node.pop("shot", None)
        for value in node.values():
            strip_shots(value)
    elif isinstance(node, list):
        for value in node:
            strip_shots(value)


HONORIFICS = re.compile(
    r"^(anh|chị|ông|bà|cụ|cô|chú|bác|gã|lão|cậu|bé|cán bộ trẻ|chuyên viên|tiến sĩ|thầy|mr\.?)\s+", re.IGNORECASE
)


def call_names(name: str) -> list[str]:
    """Every way the stories call a character: the full name, what is in quotes or brackets (Vũ Mèo Rừng ("Cậu Vũ")), the name without
    its honorific (Anh Tám Còi -> Tám Còi) and the last two words, all without accents (the actions are written in English)."""
    inner = re.findall(r'"([^"]+)"|\(([^)]+)\)', name)
    parts = [re.sub(r'\(.*?\)|".*?"', "", name).strip(), *(a or b for a, b in inner)]
    found: set[str] = set()
    for part in parts:
        text = plain(re.sub(r'["()]', "", part).strip())
        bare = HONORIFICS.sub("", text).strip()
        for candidate in (text, bare, " ".join(text.split()[-2:])):
            if len(candidate) >= 2:
                found.add(candidate)
    return sorted(found, key=len, reverse=True)


class ShotBuilder:
    def __init__(self, characters: list[dict[str, Any]]) -> None:
        self.bible = {c["id"]: c for c in characters}
        self.names = {cid: list(alts) for cid, alts in NAMES.items()}
        for cid, c in self.bible.items():
            if cid not in self.names:
                self.names[cid] = call_names(c["name"])
        self.old_locations: dict[str, tuple[str, str]] = {}

    def describe(self, cid: str) -> tuple[str, str]:
        if cid in DESCRIPTIONS:
            return DESCRIPTIONS[cid]
        species = self.bible.get(cid, {}).get("species") or cid
        return species, FALLBACK % species

    def location(self, loc: str) -> str:
        if loc in LOCATIONS:
            return LOCATIONS[loc]
        old = self.old_locations.get(loc)
        return f"Setting: {old[0]}. {old[1]} " if old else f"Setting: {loc}. "

    def mentioned(self, text: str, exclude: str | None) -> list[str]:
        found: list[tuple[int, str]] = []
        for cid, alts in self.names.items():
            if cid == exclude:
                continue
            for name in alts:
                match = re.search(r"\b" + name + r"\b", text)
                if match:
                    found.append((match.start(), cid))
                    break
        return [cid for _, cid in sorted(found)]

    def shot(self, loc: str, speaker: str | None, text: str, framing: str | None = None) -> dict[str, Any]:
        for word, softer in SOFTEN:
            text = text.replace(word, softer)
        chars = ([speaker] if speaker else []) + self.mentioned(text, speaker)
        chars = chars[:3]
        body = text
        for i, cid in enumerate(chars, 1):
            species = self.describe(cid)[0]

            def swap(match: re.Match[str], species: str = species, i: int = i) -> str:
                return f"the {species} of Picture {i}" + ("'s" if match.group(0).endswith("'s") else "")

            for name in sorted(self.names[cid], key=len, reverse=True):
                body = re.sub(r"\b" + name + r"(?:'s)?\b", swap, body)
        if len(chars) == 1:
            staging = f"ONLY {self.describe(chars[0])[1].format(n=1)}{SAME}, {body}"
        else:
            people = "; ".join(self.describe(cid)[1].format(n=i) + SAME for i, cid in enumerate(chars, 1))
            staging = f"{people}. Action: {body}"
        return {
            "characters": chars,
            "staging": self.location(loc) + staging,
            "framing": framing or ("two_shot" if len(chars) > 1 else "medium"),
            "location": None,
            "angle": None,
            "take": 1,
        }

    def fresh_action(self, line: dict[str, Any]) -> str:
        """The action of a line, unless it is missing or stale: a rewrite keeps the action of the old line at the same place, so an
        action that names the speaker himself ("inviting Cau Vu to sit", said by Cau Vu) belongs to somebody else's old line."""
        action = str(line.get("action") or "")
        if not action or line["character_id"] in self.mentioned(action, None):
            return DEFAULT_ACTION
        return action

    def build(self, story: dict[str, Any], episode: int) -> dict[str, Any]:
        for section in SECTIONS:
            for line in story[section]:
                old = line.get("shot")
                if isinstance(old, dict) and old.get("location_id"):
                    self.old_locations.setdefault(
                        old["location_id"], (old.get("location_name", ""), old.get("background", ""))
                    )
        strip_shots(story)
        if episode >= 11:  # every later episode pays off the setup the one before it left
            story["pays_off_setup_id"] = f"setup-{episode - 1:03d}"
        loc = story["location_id"]
        for section in SECTIONS:
            for line in story[section]:
                line["shot"] = self.shot(
                    loc,
                    line["character_id"],
                    self.fresh_action(line),
                    "close_up" if section == "post_credit" else None,
                )
                beat = line.get("beat")
                if beat:
                    shot = self.shot(loc, None, beat["description"])
                    if len(shot["characters"]) <= 1:
                        shot["framing"] = "medium"
                    if not shot["characters"]:
                        shot["characters"] = [line["character_id"]]
                    beat["shot"] = shot
        return story


def build_script(root: Path, episode: int, catalog: StoryCatalog) -> bool:
    """Write output/ep_NNN/script.json for an episode of the stories branch. False if the story is not there."""
    bible = json.loads((root / "data" / "world_bible.json").read_text(encoding="utf-8"))["characters"]
    try:
        story = ShotBuilder(bible).build(catalog.load(episode), episode)
    except StoryError:
        return False
    atomic_write_text(
        root / "output" / f"ep_{episode:03d}" / "script.json", json.dumps(story, ensure_ascii=False, indent=2)
    )
    return True
