import json
from pathlib import Path

import pytest

from vcu_studio.core.runner import CommandError
from vcu_studio.factory.shots import ShotBuilder, build_script, call_names, plain, strip_shots
from vcu_studio.factory.stories import StoryCatalog, StoryError

BIBLE = [
    {"id": "be_na", "name": "Bé Na", "species": "cat"},
    {"id": "ba_tam", "name": "Bà Tám", "species": "Corgi"},
    {"id": "ong_vit", "name": 'Ông Vịt (the "Duck")', "species": "duck"},
    {"id": "bo_cap", "name": "Bò", "species": ""},
]


def _story() -> dict:  # type: ignore[type-arg]
    line = lambda cid, action, **kw: {"character_id": cid, "text": "t", "action": action, **kw}  # noqa: E731
    return {
        "title": "T",
        "location_id": "quan_tra_da_dau_ngo",
        "hook": [
            line(
                "be_na",
                "looks at Ba Tam's phone in the scorching sun",
                shot={"location_id": "xuong_moi", "location_name": "A workshop", "background": "tools"},
            )
        ],
        "banter": [
            line("ba_tam", "talks to Ong Vit and Bo", beat={"description": "Ong Vit's hat falls"}),
            line("be_na", "nods", beat={"description": "A bell rings"}),
            line("ba_tam", "waves", beat={"description": "Be Na and Ba Tam laugh"}),
        ],
        "twist": [line("ong_vit", "smiles", shot={"location_id": "xuong_moi"})],
        "post_credit": [line("be_na", "grins")],
        "new_setup": "s",
        "location_id_x": 1,
    }


def test_plain_drops_vietnamese_accents() -> None:
    assert plain("Bé Đa Ông") == "Be Da Ong"


def test_strip_shots_removes_old_shots_everywhere() -> None:
    node = {"a": {"shot": 1, "b": [{"shot": 2, "c": 3}]}}
    strip_shots(node)
    assert node == {"a": {"b": [{"c": 3}]}}


def test_shots_describe_every_character_and_the_place() -> None:
    builder = ShotBuilder(BIBLE)
    story = builder.build(_story(), 13)
    assert story["pays_off_setup_id"] == "setup-012"
    hook = story["hook"][0]["shot"]
    assert hook["characters"] == ["be_na", "ba_tam"] and hook["framing"] == "two_shot"
    assert (
        "village tea stall" in hook["staging"] and "sunny" in hook["staging"] and "Picture 2's phone" in hook["staging"]
    )
    assert story["post_credit"][0]["shot"]["framing"] == "close_up"
    banter = story["banter"][0]
    assert banter["shot"]["characters"] == ["ba_tam", "ong_vit", "bo_cap"]  # bible names, species fallback for "Bò"
    assert "duck of Picture 2" in banter["shot"]["staging"]
    assert banter["beat"]["shot"]["characters"] == ["ong_vit"] and banter["beat"]["shot"]["framing"] == "medium"
    assert story["banter"][1]["beat"]["shot"]["characters"] == ["be_na"]  # nobody named: the speaker is on screen
    assert story["banter"][2]["beat"]["shot"]["characters"] == ["be_na", "ba_tam"]
    assert builder.describe("bo_cap")[0] == "bo_cap" and "species: duck" in builder.describe("ong_vit")[1]
    assert builder.location("xuong_moi").startswith("Setting: A workshop. tools")  # kept from the old shot
    assert builder.location("nowhere") == "Setting: nowhere. "


def test_the_first_ten_episodes_keep_their_own_setup_pointer() -> None:
    story = ShotBuilder(BIBLE).build(_story(), 5)
    assert "pays_off_setup_id" not in story


class GitFake:
    def __init__(self, tree: str, story: str = "") -> None:
        self.tree, self.story, self.calls = tree, story, []

    def run(self, cmd: list[str]) -> str:
        self.calls.append(cmd)
        if "ls-tree" in cmd:
            if self.tree == "boom":
                raise CommandError("no ref")
            return self.tree
        if self.story == "boom":
            raise CommandError("no file")
        return self.story


def test_the_catalog_lists_and_reads_episodes_from_the_stories_branch() -> None:
    git = GitFake(
        "stories/season_02/ep_011.json\ndocs/story/seasons/season_36/ep_426.json\nREADME.md\nold/ep_011.json\n",
        '{"title": "x"}',
    )
    catalog = StoryCatalog(git)
    assert catalog.episodes() == [11, 426] and catalog.paths()[11] == "stories/season_02/ep_011.json"
    assert catalog.load(11) == {"title": "x"} and git.calls[-1] == [
        "git",
        "show",
        "origin/stories:stories/season_02/ep_011.json",
    ]
    catalog.refresh()
    assert catalog.episodes() == [11, 426]
    with pytest.raises(StoryError, match="not on"):
        catalog.load(12)
    with pytest.raises(StoryError, match="cannot list"):
        StoryCatalog(GitFake("boom")).episodes()
    with pytest.raises(StoryError, match="cannot read"):
        StoryCatalog(GitFake("x/ep_001.json", "boom")).load(1)
    with pytest.raises(StoryError, match="cannot read"):
        StoryCatalog(GitFake("x/ep_001.json", "not json")).load(1)


def test_build_script_writes_the_episode_folder(root: Path) -> None:
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "world_bible.json").write_text(json.dumps({"characters": BIBLE}))
    catalog = StoryCatalog(GitFake("stories/season_02/ep_011.json", json.dumps(_story())))
    assert build_script(root, 11, catalog) is True
    assert json.loads((root / "output" / "ep_011" / "script.json").read_text())["hook"][0]["shot"]["characters"]
    assert build_script(root, 99, catalog) is False


def test_the_catalog_can_read_another_repository(tmp_path: Path) -> None:
    git = GitFake("a/ep_001.json", "{}")
    StoryCatalog(git, repo=tmp_path).load(1)
    assert git.calls[0][:3] == ["git", "-C", str(tmp_path)]


def test_a_line_added_by_a_rewrite_has_no_action_and_still_gets_a_shot() -> None:
    story = _story()
    story["banter"].append({"character_id": "ba_tam", "text": "Câu thêm vào.", "action": None})
    built = ShotBuilder(BIBLE).build(story, 40)
    added = built["banter"][-1]["shot"]
    assert (
        added["characters"] == ["ba_tam"] and "expressive face" in added["staging"] and "others" not in added["staging"]
    )


def test_an_action_that_names_the_speaker_himself_is_stale_and_replaced() -> None:
    story = _story()
    story["banter"][0]["action"] = (
        "wipes a small table hurriedly, inviting Ba Tam to sit"  # said by ba_tam: somebody else's old action
    )
    story["banter"][1]["action"] = "nods slowly and folds his arms"  # fine: kept
    built = ShotBuilder(BIBLE).build(story, 40)
    assert (
        "expressive face" in built["banter"][0]["shot"]["staging"]
        and "inviting" not in built["banter"][0]["shot"]["staging"]
    )
    assert "nods slowly and folds his arms" in built["banter"][1]["shot"]["staging"]


def test_call_names_cover_how_the_stories_name_a_character() -> None:
    assert {"Cau Vu", "Vu Meo Rung"} <= set(call_names('Vũ Mèo Rừng ("Cậu Vũ")'))
    assert {"Tam Coi", "Anh Tam Coi"} <= set(call_names("Anh Tám Còi"))
    assert call_names("A") == []  # too short to be a name
    assert "Bay Lanh" in call_names("Chị Bảy Lanh") and "Be Bi" in call_names("Bé Bi")
    builder = ShotBuilder(
        [
            {"id": "cau_vu", "name": 'Vũ Mèo Rừng ("Cậu Vũ")', "species": "bobcat"},
            {"id": "bay_lanh", "name": "Chị Bảy Lanh", "species": "cat"},
        ]
    )
    assert builder.mentioned("Bay Lanh stands while Cau Vu's eyes flash", None) == ["bay_lanh", "cau_vu"]
    assert builder.fresh_action(
        {"character_id": "cau_vu", "action": "wipes a table inviting Cau Vu to sit"}
    ).startswith("talks with")
