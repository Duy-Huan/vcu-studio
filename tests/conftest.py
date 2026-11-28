from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PROPOSAL = REPO_ROOT / "proposal-vu-tru-xom-lang.html"


@pytest.fixture
def proposal_path() -> Path:
    return PROPOSAL


@pytest.fixture
def proposal_html() -> str:
    return PROPOSAL.read_text(encoding="utf-8")


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("VCU_HOME", str(tmp_path))
    return tmp_path


FIXTURES = REPO_ROOT / "tests" / "fixtures"


@pytest.fixture
def lore(root: Path, proposal_path: Path):  # type: ignore[no-untyped-def]
    from vcu_studio.config import StudioConfig
    from vcu_studio.core.lore_manager import LoreManager

    lm = LoreManager(root)
    lm.init_from_html(proposal_path, StudioConfig())
    return lm


@pytest.fixture
def sample_script() -> dict:  # type: ignore[type-arg]
    import json

    return json.loads((FIXTURES / "sample_ep01.json").read_text(encoding="utf-8"))
