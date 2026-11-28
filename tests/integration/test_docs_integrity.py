"""The shipped docs (architecture + user guide, .md and .html) must exist, be valid and stay in sync."""

from pathlib import Path

from vcu_studio.core.docs_check import check_docs

REPO = Path(__file__).resolve().parents[2]


def test_repository_docs_are_complete_and_in_sync() -> None:
    assert check_docs(REPO) == []


def test_docs_cover_the_spec_topics() -> None:
    arch = (REPO / "docs" / "architecture.md").read_text(encoding="utf-8")
    for topic in (
        "vcu-studio",
        "ai-agents",
        "StudioService",
        "FastMCP",
        "world_bible.json",
        "jobs.db",
        "VramGuard",
        "JoyVASA",
        "FLUX",
        "character_locks.json",
        "-14 LUFS",
        "tiktok",
        "WebGUI",
    ):
        assert topic in arch, topic
    guide = (REPO / "docs" / "user-guide.md").read_text(encoding="utf-8")
    for topic in (
        "claude-cli",
        "agy-cli",
        "/vcu-episode",
        "install-mcp-sandbox.sh",
        "vcu assets lock",
        "tiktok_cookies.txt",
        "Troubleshooting",
        "--dry-run",
    ):
        assert topic in guide, topic
