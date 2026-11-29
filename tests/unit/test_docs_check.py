from pathlib import Path

from vcu_studio.core import docs_check
from vcu_studio.core.docs_check import check_docs

MD = "# T\n\n## 1. Một\n\ntext\n\n```mermaid\nflowchart LR\n  a --> b\n```\n\n## 2. Hai\n"
HTML = """<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>T</title></head><body>
<nav class="toc"><a href="#mot">Một</a> <a href="{other}.html">other</a></nav>
<h2 id="mot">1. Một</h2><svg viewBox="0 0 10 10"></svg><h2 id="hai">2. Hai</h2></body></html>"""


def _write(d: Path, name: str, other: str, md: str = MD, html: str = HTML) -> None:
    (d / f"{name}.md").write_text(md, encoding="utf-8")
    (d / f"{name}.html").write_text(html.replace("{other}", other), encoding="utf-8")


def _docs(root: Path) -> Path:
    d = root / "docs"
    d.mkdir(parents=True)
    _write(d, "architecture", "user-guide")
    _write(d, "user-guide", "architecture")
    return d


def test_clean_docs_pass(tmp_path: Path) -> None:
    _docs(tmp_path)
    assert check_docs(tmp_path) == []
    assert docs_check.DOC_NAMES == ("architecture", "user-guide")


def test_missing_file(tmp_path: Path) -> None:
    d = _docs(tmp_path)
    (d / "user-guide.html").unlink()
    assert set(check_docs(tmp_path)) == {
        "docs/user-guide.html: missing",
        "docs/architecture.html: broken link user-guide.html",  # the switcher now points nowhere
    }


def test_section_drift_between_md_and_html(tmp_path: Path) -> None:
    d = _docs(tmp_path)
    (d / "architecture.md").write_text(MD + "\n## 3. Ba\n", encoding="utf-8")
    assert any("sections differ" in p for p in check_docs(tmp_path))


def test_broken_anchor_and_relative_link(tmp_path: Path) -> None:
    d = _docs(tmp_path)
    html = HTML.replace('href="#mot"', 'href="#nowhere"').replace("{other}.html", "ghost.html")
    (d / "architecture.html").write_text(html, encoding="utf-8")
    problems = check_docs(tmp_path)
    assert "docs/architecture.html: broken anchor #nowhere" in problems
    assert "docs/architecture.html: broken link ghost.html" in problems
    assert "docs/architecture.html: no link to user-guide.html" in problems


def test_structure_requirements(tmp_path: Path) -> None:
    d = _docs(tmp_path)
    bare = (
        "<html><body><h2>1. Một</h2><h2>2. Hai</h2><a href='https://x.y/'>x</a><a href='mailto:a@b'>m</a></body></html>"
    )
    (d / "architecture.html").write_text(bare, encoding="utf-8")
    (d / "architecture.md").write_text(MD.replace("```mermaid", "```text"), encoding="utf-8")
    problems = check_docs(tmp_path)
    for expected in (
        "no <title>",
        "no <nav> table of contents",
        "no inline <svg> diagram",
        "no link to user-guide.html",
    ):
        assert f"docs/architecture.html: {expected}" in problems
    assert "docs/architecture.md: no mermaid diagram" in problems
    assert not any("broken" in p for p in problems)  # external links are not checked


def test_markdown_relative_links(tmp_path: Path) -> None:
    d = _docs(tmp_path)
    (tmp_path / "AGENT.md").write_text("x", encoding="utf-8")
    md = MD + "\nSee [agent](../AGENT.md), [web](https://a.b), [sec](#1-một) and [gone](../nope.md).\n"
    (d / "user-guide.md").write_text(md, encoding="utf-8")
    assert check_docs(tmp_path) == ["docs/user-guide.md: broken link ../nope.md"]
