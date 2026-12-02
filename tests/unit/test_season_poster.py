"""Season posters: GTA loading-screen art from the locked masters, never redrawn once made."""

import json
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from tests.unit.test_talk_video import FakeClient

from vcu_studio.core.html_parser import parse_proposal
from vcu_studio.core.models import WorldBible
from vcu_studio.engines import season_poster as sp


class PosterClient(FakeClient):
    def run(self, workflow: dict[str, Any]) -> bytes:
        super().run(workflow)
        return b"png"


@pytest.fixture
def setup(tmp_path: Path, proposal_html: str) -> tuple[WorldBible, Path]:
    bible = parse_proposal(proposal_html, universe_name="U", village_name="V", channel_name="C")[0]
    for c in bible.characters:
        for rel in (f"assets/characters/{c.id}/model/master.png", f"assets/wardrobe/outfits/{c.id}/rain.png"):
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (8, 8)).save(tmp_path / rel)
    for loc in bible.locations:
        (tmp_path / loc.scene_image).parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (8, 8)).save(tmp_path / loc.scene_image)
    return bible, tmp_path


def _spec(bible: WorldBible, cast: list[str], outfit: str | None = None) -> sp.PosterSpec:
    return sp.PosterSpec(name="a", location_id=bible.locations[0].id, cast=cast, outfit=outfit, scene="they pose")


def test_specs_are_read_from_the_data_folder(tmp_path: Path) -> None:
    folder = tmp_path / "data" / "posters"
    folder.mkdir(parents=True)
    spec = {"name": "a", "location_id": "x", "cast": ["cau_vang", "ba_tam"], "scene": "pose"}
    (folder / "season_02.json").write_text(json.dumps([spec]))
    assert sp.load_specs(tmp_path, "season_02")[0].cast == ["cau_vang", "ba_tam"]
    (folder / "season_03.json").write_text(json.dumps([{"name": "a"}]))
    for bad in ("season_03", "season_09", "../x"):
        with pytest.raises(sp.PosterError) as ei:
            sp.load_specs(tmp_path, bad)
        assert ei.value.code == "POSTER_INVALID"


def test_the_shipped_season_two_list_is_valid_and_known_to_the_bible(setup: tuple[WorldBible, Path]) -> None:
    bible, _ = setup
    specs = sp.load_specs(Path(__file__).parents[2], "season_02")
    assert 3 <= len(specs) <= 4 and all(2 <= len(s.cast) <= 4 for s in specs)
    known = {c.id for c in bible.characters}
    assert all(set(s.cast) <= known for s in specs)


def test_poster_is_built_in_passes_and_copied(setup: tuple[WorldBible, Path], tmp_path: Path) -> None:
    bible, root = setup
    ids = [c.id for c in bible.characters][:4]
    client = PosterClient()
    drive = tmp_path / "drive" / "season_02" / "poster"
    made = sp.generate(root, "season_02", [_spec(bible, ids, "rain")], bible, client, drive)
    assert made == [root / "output/posters/season_02/season_02_a.png"] and made[0].read_bytes() == b"png"
    assert (drive / "season_02_a.png").exists()
    assert len(client.graphs) == 3  # two figures in the first pass, one more character per further pass
    assert len(set(client.uploads)) == len(client.uploads)  # equally named outfit files must not overwrite each other
    first = json.dumps(client.graphs[0])
    assert "Grand Theft Auto" in first and "No text" in first and "wearing exactly the clothes" in first
    sp.generate(root, "season_02", [_spec(bible, ids)], bible, client)  # an existing poster is never redrawn
    assert len(client.graphs) == 3


def test_missing_outfit_falls_back_to_the_master_and_two_characters_need_one_pass(
    setup: tuple[WorldBible, Path],
) -> None:
    bible, root = setup
    ids = [c.id for c in bible.characters][:2]
    client = PosterClient()
    sp.generate(root, "season_02", [_spec(bible, ids, "no_such_outfit")], bible, client)
    assert len(client.graphs) == 1 and len(client.uploads) == 3


def test_bad_specs_are_refused_before_the_gpu_is_used(setup: tuple[WorldBible, Path]) -> None:
    bible, root = setup
    ids = [c.id for c in bible.characters]
    client = PosterClient()
    bad_loc = _spec(bible, ids[:2]).model_copy(update={"location_id": "moon"})
    (root / f"assets/characters/{ids[1]}/model/master.png").unlink()
    for spec, word in (
        (_spec(bible, ["ghost", ids[0]]), "ghost"),
        (bad_loc, "moon"),
        (_spec(bible, ids[:2]), "no locked master"),
    ):
        with pytest.raises(sp.PosterError, match=word):
            sp.generate(root, "season_02", [spec], bible, client)
    assert client.graphs == []
