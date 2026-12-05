from pathlib import Path

import pytest

from vcu_studio.config import StudioConfig
from vcu_studio.core.duration_policy import DurationError
from vcu_studio.core.lore_manager import LoreError, LoreManager, is_phase_finale
from vcu_studio.core.models import DebtChange, EpisodeCommit


@pytest.fixture
def lm(root: Path, proposal_path: Path) -> LoreManager:
    m = LoreManager(root)
    m.init_from_html(proposal_path, StudioConfig())
    return m


def commit(**kw: object) -> EpisodeCommit:
    base: dict[str, object] = dict(
        title="Giá vàng",
        summary="Cậu Vàng chém gió",
        characters=["cau_vang", "meo_muop"],
        location_id="quan_tra_da_dau_ngo",
        duration_sec=72.0,
    )
    base.update(kw)
    return EpisodeCommit(**base)  # type: ignore[arg-type]


def test_init_writes_files(lm: LoreManager, root: Path) -> None:
    assert (root / "data" / "world_bible.json").exists()
    assert (root / "data" / "universe_state.json").exists()
    assert len(lm.load_bible().characters) == 10
    assert lm.load_state().episode_count == 0


def test_init_refuses_overwrite_without_force(lm: LoreManager, proposal_path: Path) -> None:
    with pytest.raises(LoreError, match="already exist"):
        lm.init_from_html(proposal_path, StudioConfig())
    lm.init_from_html(proposal_path, StudioConfig(), force=True)


def test_load_missing(root: Path) -> None:
    m = LoreManager(root)
    with pytest.raises(LoreError, match="init"):
        m.load_bible()
    with pytest.raises(LoreError, match="init"):
        m.load_state()
    with pytest.raises(LoreError, match="init"):
        m.reset_state()


def test_init_missing_html(root: Path) -> None:
    with pytest.raises(LoreError, match="not found"):
        LoreManager(root).init_from_html(root / "nope.html", StudioConfig())


def test_commit_updates_everything(lm: LoreManager) -> None:
    s = lm.commit_episode(
        commit(
            easter_eggs=["nợ 15k"],
            new_setup="Đen tặng Bé Na iPhone",
            new_setup_characters=["den_dat_dai", "be_na"],
            debt_changes=[
                DebtChange(character_id="cau_vang", delta=-5000, note="trả bớt"),
                DebtChange(character_id="ba_tam", delta=2000, note="ghi sổ lạ"),
            ],
            status_updates={"cau_vang": "Đang trốn vợ"},
            canon_events=["Quán trà đá bị kiểm tra"],
        )
    )
    assert s.episode_count == 1 and s.current_phase == 1
    assert s.characters["cau_vang"].debt_to_ba_tam == 10000
    assert s.characters["ba_tam"].debt_to_ba_tam == 2000
    assert s.characters["cau_vang"].status == "Đang trốn vợ"
    assert s.character_appearances == {"cau_vang": 1, "meo_muop": 1}
    assert s.debt_ledger[0].balance == 10000 and s.debt_ledger[0].episode == 1
    assert s.open_setups[0].id == "setup-001" and s.open_setups[0].characters == ["den_dat_dai", "be_na"]
    assert s.canon_events[0].episode == 1
    assert s.episode_history_summary[0].easter_eggs == ["nợ 15k"]
    assert lm.load_state() == s


def test_debt_never_negative(lm: LoreManager) -> None:
    s = lm.commit_episode(commit(debt_changes=[DebtChange(character_id="meo_muop", delta=-99999, note="x")]))
    assert s.characters["meo_muop"].debt_to_ba_tam == 0


def test_pay_off_setup_flow(lm: LoreManager) -> None:
    lm.commit_episode(commit(new_setup="S1"))
    s = lm.commit_episode(commit(pays_off_setup_id="setup-001"))
    assert s.open_setups[0].resolved_ep == 2
    assert lm.oldest_open_setup(s) is None
    with pytest.raises(LoreError, match="setup-001"):
        lm.commit_episode(commit(pays_off_setup_id="setup-001"))


def test_pay_off_second_setup_leaves_first_open(lm: LoreManager) -> None:
    lm.commit_episode(commit(new_setup="S1"))
    lm.commit_episode(commit(new_setup="S2"))
    s = lm.commit_episode(commit(pays_off_setup_id="setup-002"))
    assert [x.resolved_ep for x in s.open_setups] == [None, 3]


def test_oldest_open_setup(lm: LoreManager) -> None:
    lm.commit_episode(commit(new_setup="S1"))
    s = lm.commit_episode(commit(new_setup="S2"))
    o = lm.oldest_open_setup(s)
    assert o is not None and o.id == "setup-001"


def test_unknown_characters_rejected(lm: LoreManager) -> None:
    with pytest.raises(LoreError, match="ghost"):
        lm.commit_episode(commit(characters=["ghost"]))
    with pytest.raises(LoreError, match="ghost"):
        lm.commit_episode(commit(debt_changes=[DebtChange(character_id="ghost", delta=1, note="")]))
    with pytest.raises(LoreError, match="ghost"):
        lm.commit_episode(commit(status_updates={"ghost": "x"}))
    with pytest.raises(LoreError, match="ghost"):
        lm.commit_episode(commit(new_setup="s", new_setup_characters=["ghost"]))


def test_unknown_location_rejected(lm: LoreManager) -> None:
    with pytest.raises(LoreError, match="location"):
        lm.commit_episode(commit(location_id="mars"))


def test_commit_enforces_duration_rule(lm: LoreManager) -> None:
    with pytest.raises(DurationError) as ei:
        lm.commit_episode(commit(duration_sec=60.0))
    assert ei.value.code == "DURATION_TOO_SHORT"
    assert lm.load_state().episode_count == 0


def test_phase_advances_every_12(lm: LoreManager) -> None:
    s = lm.load_state()
    s.episode_count = 11
    lm.save_state(s)
    s = lm.commit_episode(commit())
    assert s.episode_count == 12 and s.current_phase == 1
    s = lm.commit_episode(commit())
    assert s.current_phase == 2


def test_is_phase_finale() -> None:
    assert is_phase_finale(12) and is_phase_finale(36) and not is_phase_finale(11) and not is_phase_finale(0)


def test_reset_state(lm: LoreManager) -> None:
    lm.commit_episode(commit())
    s = lm.reset_state()
    assert s.episode_count == 0 and lm.load_state().episode_count == 0


def test_a_bible_character_meets_the_universe_when_an_episode_first_uses_it(lm: LoreManager) -> None:
    import json

    bible = lm.load_bible()
    bible.characters.append(
        bible.characters[0].model_copy(update={"id": "tam_coi", "name": "Anh Tám Còi", "faction": "nhap_cu"})
    )
    (lm.root / "data" / "world_bible.json").write_text(
        json.dumps(bible.model_dump(), ensure_ascii=False), encoding="utf-8"
    )
    assert "tam_coi" not in lm.load_state().characters  # the state only knows the first ten
    state = lm.commit_episode(
        commit(
            characters=["cau_vang", "tam_coi"],
            status_updates={"tam_coi": "vừa dọn về làng"},
            debt_changes=[DebtChange(character_id="tam_coi", delta=5000, note="mượn mì")],
        )
    )
    newcomer = state.characters["tam_coi"]
    assert (newcomer.faction, newcomer.status, newcomer.debt_to_ba_tam) == ("nhap_cu", "vừa dọn về làng", 5000)
    assert lm.load_state().character_appearances["tam_coi"] == 1
