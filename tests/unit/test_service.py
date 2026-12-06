import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from tests.helpers import FakeFfmpeg

from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.engines.news_scraper import FeedError
from vcu_studio.service import StudioService

NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)
SAMPLE = Path(__file__).parents[1] / "fixtures" / "sample_ep01.json"
RSS = (Path(__file__).parents[1] / "fixtures" / "sample_rss.xml").read_text(encoding="utf-8")


class Fetcher:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail

    def fetch(self, url: str) -> str:
        if self.fail:
            raise FeedError("offline")
        return RSS


class Uploader:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def upload(self, job: Any) -> None:
        self.calls.append(job.model_dump())


def make(root: Path, lore: LoreManager, duration: str = "72.5", fail_feed: bool = False) -> StudioService:
    for loc in lore.load_bible().locations:
        (root / loc.scene_image).parent.mkdir(parents=True, exist_ok=True)
        (root / loc.scene_image).write_bytes(b"png")
    return StudioService(
        root, runner=FakeFfmpeg(duration), uploader=Uploader(), fetcher=Fetcher(fail_feed), now=lambda: NOW
    )


@pytest.fixture
def svc(root: Path, lore: LoreManager) -> StudioService:
    return make(root, lore)


def test_news(svc: StudioService, root: Path, lore: LoreManager) -> None:
    r = svc.news(limit=3)
    assert r["ok"] and len(r["items"]) == 3 and r["errors"] == []
    assert make(root, lore, fail_feed=True).news()["errors"]


def test_brief(svc: StudioService, root: Path) -> None:
    r = svc.brief(topic="giá vàng")
    assert r["ok"] and r["brief"]["episode"] == 1 and "186" in r["prompt"] and (root / r["path"]).exists()
    assert svc.brief(use_news=True)["brief"]["news"]
    assert [c["id"] for c in svc.brief(characters="cau_vang,meo_muop")["brief"]["characters"]] == [
        "cau_vang",
        "meo_muop",
    ]
    bad = svc.brief(scene_id="mars")
    assert not bad["ok"] and bad["code"] == "BriefError"


def test_save_script(svc: StudioService, sample_script: dict[str, Any]) -> None:
    r = svc.save_script(json.dumps(sample_script))
    assert r["ok"] and r["path"].endswith("ep_001/script.json") and 61 <= r["estimated_seconds"] <= 90
    sample_script["banter"] = sample_script["banter"][:1]
    bad = svc.save_script(json.dumps(sample_script))
    assert not bad["ok"] and bad["errors"][0]["code"] == "DURATION_TOO_SHORT"


def test_produce_and_job_status(svc: StudioService, root: Path) -> None:
    r = svc.produce(str(SAMPLE), dry_run=True)
    assert r["ok"] and r["status"] == "done" and r["result"]["duration_sec"] == 72.5
    st = svc.job_status(r["job_id"])
    assert st["ok"] and st["job"]["status"] == "done"
    assert not svc.job_status(999)["ok"]


def test_produce_failure_is_reported(root: Path, lore: LoreManager) -> None:
    r = make(root, lore, duration="58.0").produce(str(SAMPLE), dry_run=True)
    assert not r["ok"] and r["status"] == "failed" and "shorter" in r["error"]


def test_commit_lore(svc: StudioService, root: Path, tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    r = svc.commit_lore(str(SAMPLE), str(video))
    assert r["ok"] and r["episode"] == 1 and r["duration_sec"] == 72.5
    short = make(root, LoreManager(root), duration="60.0")
    bad = short.commit_lore(str(SAMPLE), str(video))
    assert not bad["ok"] and bad["code"] == "DURATION_TOO_SHORT"


def test_upload(svc: StudioService, tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    r = svc.upload(str(video), "Giá vàng", "#a #b, #c", dry_run=True)
    assert r["ok"] and r["dry_run"] and r["visibility"] == "private" and "#c" in r["description"]
    pub = svc.upload(str(video), "x", "", visibility="public", dry_run=True)
    assert not pub["ok"] and "public" in pub["error"]
    assert svc.upload(str(video), "x", "", visibility="public", allow_public=True, dry_run=True)["ok"]
    sched = svc.upload(str(video), "x", "", schedule_time="2026-11-30T19:30:00+07:00", dry_run=True)
    assert sched["ok"] and sched["schedule_time"].endswith("+07:00")
    assert not svc.upload(str(video), "x", "", schedule_time="not a date", dry_run=True)["ok"]
    no_cookie = svc.upload(str(video), "x", "")
    assert not no_cookie["ok"] and "cookie" in no_cookie["error"]


def test_upload_refuses_short_video(root: Path, lore: LoreManager, tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    r = make(root, lore, duration="45.0").upload(str(video), "x", "", dry_run=True)
    assert not r["ok"] and r["code"] == "DURATION_TOO_SHORT"


def test_update_config(svc: StudioService) -> None:
    r = svc.update_config("tts_engine", "f5_tts")
    assert r["ok"] and r["config"]["tts_engine"] == "f5_tts"
    assert not svc.update_config("duration.min_sec", "60")["ok"]


def test_generate_assets(svc: StudioService, root: Path) -> None:
    r = svc.generate_assets(only="scenes", ids="tap_hoa_ba_tam", backend="placeholder", overwrite=True)
    assert r["ok"] and r["generated"] == 1 and r["backend"] == "placeholder"
    assert (root / "assets/scenes/tap_hoa_ba_tam.png").stat().st_size > 100
    assert svc.generate_assets(only="scenes", ids="zzz")["ok"] is False
    assert svc.generate_assets(only="scenes", ids="", backend="placeholder")["ok"]


def test_lock_characters_then_derive_model_sheet(svc: StudioService, root: Path) -> None:
    r = svc.generate_assets(only="masters", ids="cau_vang", backend="placeholder")
    assert r["ok"] and r["generated"] == 1 and r["blocked"] == []
    blocked = svc.generate_assets(only="model", ids="cau_vang", backend="placeholder")
    assert blocked["ok"] and blocked["generated"] == 0 and blocked["blocked"] == ["cau_vang"]
    assert svc.lock_character("meo_muop")["code"] == "CHARACTER_LOCK"  # no master yet
    assert svc.lock_character("zzz")["ok"] is False
    lock = svc.lock_character("cau_vang")
    assert lock["ok"] and lock["lock"]["master"] == "assets/characters/cau_vang/model/master.png"
    assert svc.character_locks()["locks"]["cau_vang"]["sha256"] == lock["lock"]["sha256"]
    made = svc.generate_assets(only="model", ids="cau_vang", backend="placeholder")
    assert made["ok"] and made["generated"] == 27 and made["blocked"] == []  # 24 + low, high, walking poses
    assert (root / "assets/characters/cau_vang_sheet.png").exists()
    assert svc.unlock_character("cau_vang") == {"ok": True, "id": "cau_vang", "unlocked": True}
    assert svc.character_locks()["locks"] == {}


def test_generate_keyframes_for_a_location(svc: StudioService, root: Path) -> None:
    svc.generate_assets(only="masters", ids="cau_vang,meo_muop", backend="placeholder")
    assert svc.lock_character("cau_vang")["ok"] and svc.lock_character("meo_muop")["ok"]
    r = svc.generate_assets(
        only="keyframes", ids="cau_vang,meo_muop", locations="tap_hoa_ba_tam", backend="placeholder", season="winter"
    )
    assert r["ok"] and r["generated"] == 2 and r["season"] == "winter"
    assert (root / "assets/keyframes/tap_hoa_ba_tam/cau_vang.png").exists()
    assert svc.generate_assets(only="scenes", ids="tap_hoa_ba_tam", backend="placeholder")["season"] in (
        "spring_bloom",
        "summer",
        "winter",
    )
    assert svc.generate_assets(only="keyframes", locations="moon", backend="placeholder")["ok"] is False
    assert svc.generate_assets(only="scenes", season="monsoon", backend="placeholder")["ok"] is False


def test_resources_and_prompt(svc: StudioService) -> None:
    assert len(json.loads(svc.characters_json())) == 10
    assert len(json.loads(svc.locations_json())) == 14
    assert len(json.loads(svc.phases_json())) == 3
    assert json.loads(svc.lore_json())["episode_count"] == 0
    assert json.loads(svc.config_json())["duration"]["min_sec"] == 61.0
    assert "giá vàng" in svc.satire_prompt("giá vàng", "cau_vang,meo_muop")
    assert "Chuyện thường ngày" in svc.satire_prompt("", "")


def test_default_dependencies(root: Path, lore: LoreManager) -> None:
    s = StudioService(root)
    assert s.now().tzinfo is not None and s.runner is not None and s.uploader is not None and s.fetcher is not None


OFFICIAL = "https://vnexpress.net/sot-dat-1.html"


def test_satire_analysis(svc: StudioService) -> None:
    r = svc.satire_analysis("Sốt đất vùng ven, giá đất ảo", OFFICIAL)
    assert r["ok"] and r["analysis"]["angles"][0]["phenomenon_id"] == "sot_dat"
    bad = svc.satire_analysis("Giá vàng tăng", "https://blog.example/x")
    assert not bad["ok"] and bad["code"] == "SATIRE_BLOCKED" and "NO_OFFICIAL_SOURCE" in bad["error"]


def test_story_plan(svc: StudioService, root: Path) -> None:
    r = svc.story_plan("Sốt đất vùng ven, giá đất ảo", OFFICIAL)
    assert r["ok"] and r["plan"]["cast"] == ["den_dat_dai", "bac_truong_thon", "cau_vang"]
    assert r["plan"]["location"] == "bai_dat_quy_hoach_bo_de" and r["plan"]["sources"] == [OFFICIAL]
    assert [a["name"] for a in r["plan"]["acts"]] == ["hook", "banter", "twist", "post_credit"]
    assert [v["id"] for v in r["dialogue"]["voices"]] == r["plan"]["cast"]
    assert "186" in r["prompt"] and (root / r["path"]).exists()
    custom = svc.story_plan("Sốt đất", OFFICIAL, angle=9, characters="be_na,cu_ti", scene_id="ben_song_tam_ky")
    assert custom["plan"]["cast"] == ["be_na", "cu_ti"] and custom["plan"]["location"] == "ben_song_tam_ky"
    blocked = svc.story_plan("Thủ tướng nói về đất", OFFICIAL)
    assert not blocked["ok"] and blocked["code"] == "SATIRE_BLOCKED"


def test_dialogue_guide(svc: StudioService) -> None:
    r = svc.dialogue_guide("ba_tam,cu_ti")
    assert r["ok"] and [v["id"] for v in r["guide"]["voices"]] == ["ba_tam", "cu_ti"]
    assert not svc.dialogue_guide("zzz")["ok"]


def test_review_and_actions(svc: StudioService, sample_script: dict[str, Any]) -> None:
    weak = svc.review_script(json.dumps(sample_script))
    assert not weak["ok"] and weak["code"] == "CRAFT_REVIEW_FAILED" and weak["review"]["score"] < 70
    strong = dict(sample_script, sources=[OFFICIAL], fact_basis="Giá vàng vượt 90 triệu/lượng")
    strong["banter"] = [
        dict(strong["banter"][0], text=strong["banter"][0]["text"] + " răng rứa chừ"),
        *strong["banter"][1:],
    ]
    assert svc.review_script(json.dumps(strong))["ok"]
    acts = svc.shot_actions(json.dumps(sample_script))
    assert acts["ok"] and acts["actions"][0]["camera"] == "wide"
    assert not svc.review_script("{not json")["ok"]


def test_the_tiktok_backend_follows_the_config(root: Path) -> None:
    from vcu_studio.engines.tiktok_studio import TiktokStudioBrowser
    from vcu_studio.engines.tiktok_uploader import TiktokApiBackend

    assert isinstance(StudioService(root).uploader, TiktokStudioBrowser)
    (root / "config.yaml").write_text("tiktok_backend: api\n", encoding="utf-8")
    assert isinstance(StudioService(root).uploader, TiktokApiBackend)
