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
