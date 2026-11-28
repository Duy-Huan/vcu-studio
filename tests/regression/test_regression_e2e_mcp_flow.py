"""Regression: the full agent flow through the service layer (news -> brief -> script -> render -> canon -> upload)."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tests.helpers import FakeFfmpeg

from vcu_studio.core.lore_manager import LoreManager
from vcu_studio.service import StudioService

RSS = (Path(__file__).parents[1] / "fixtures" / "sample_rss.xml").read_text(encoding="utf-8")
NOW = datetime(2026, 11, 28, 12, 0, tzinfo=UTC)


class Fetcher:
    def fetch(self, url: str) -> str:
        return RSS


class Uploader:
    def upload(self, job: Any) -> None:
        pass


def test_full_flow_two_linked_episodes(root: Path, lore: LoreManager, sample_script: dict[str, Any]) -> None:
    for loc in lore.load_bible().locations:
        (root / loc.scene_image).parent.mkdir(parents=True, exist_ok=True)
        (root / loc.scene_image).write_bytes(b"png")
    svc = StudioService(root, runner=FakeFfmpeg("72.5"), uploader=Uploader(), fetcher=Fetcher(), now=lambda: NOW)
    assert svc.news()["items"]
    assert svc.brief(topic="giá vàng", characters="cau_vang,meo_muop,ba_tam", scene_id="quan_tra_da_dau_ngo")["ok"]

    saved = svc.save_script(json.dumps(sample_script))
    assert saved["ok"]
    produced = svc.produce(saved["path"], dry_run=True)
    assert produced["ok"] and produced["result"]["duration_sec"] > 60
    video = produced["result"]["video"]
    assert svc.commit_lore(saved["path"], video)["episode"] == 1
    assert svc.upload(video, "Giá vàng", "#anhemvuoncua", dry_run=True)["visibility"] == "private"

    # episode 2 must pay off the setup created by episode 1 and cannot be shorter than a minute
    brief2 = svc.brief(characters="cau_vang,meo_muop")["brief"]
    assert brief2["episode"] == 2 and brief2["pay_off_setup"]["id"] == "setup-001"
    unpaid = svc.save_script(json.dumps(sample_script))
    assert not unpaid["ok"] and unpaid["errors"][0]["code"] == "MUST_PAY_OFF_SETUP"
    sample_script["pays_off_setup_id"] = "setup-001"
    assert svc.save_script(json.dumps(sample_script))["ok"]
