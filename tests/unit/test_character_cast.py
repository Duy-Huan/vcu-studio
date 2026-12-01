"""Master pictures of the new characters: one animal, empty paws, studio backdrop, a style that fits who they are."""

import re
from pathlib import Path

from vcu_studio.core import character_looks
from vcu_studio.core.models import WorldBible
from vcu_studio.engines import image_gen

BIBLE = WorldBible.model_validate_json((Path(__file__).parents[2] / "data" / "world_bible.json").read_text("utf-8"))
MASTERS = {r.id: r.prompt for r in image_gen.build_requests(BIBLE, only="masters")}
FIRST_CAST = [c.id for c in BIBLE.characters[:10]]


def test_every_character_has_a_curated_look() -> None:
    assert set(image_gen.CHARACTER_APPEARANCE) == {c.id for c in BIBLE.characters}
    assert set(character_looks.LOOKS) == set(MASTERS) - set(FIRST_CAST)


def test_new_looks_describe_only_the_character() -> None:
    banned = ("holding", "carrying", "clutching", "hovering", "pixar", "lighting", "kiosk", "room", "microphone", "3d ")
    for cid, look in character_looks.LOOKS.items():
        assert look.isascii() and look.startswith("anthropomorphic "), cid
        assert not [word for word in banned if re.search(rf"\b{word.strip()}\b", look.lower())], cid
        assert look in MASTERS[cid], cid


def test_new_characters_are_not_forced_into_the_villager_body() -> None:
    for cid in character_looks.LOOKS:
        assert character_looks.CAST_STYLE in MASTERS[cid] and "pot belly" not in MASTERS[cid].replace(
            character_looks.LOOKS[cid], ""
        ), cid
    for cid in FIRST_CAST:  # locked masters keep the prompt they were made from
        assert image_gen.CHARACTER_STYLE in MASTERS[cid], cid
