"""Integrity check for the shipped docs: architecture + user guide, each as Markdown and standalone HTML.

Used by the test suite, CI and `vcu docs check`. Every problem is one readable line; an empty list means OK.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

DOC_NAMES = ("architecture", "user-guide")
_MD_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
_MD_H2 = re.compile(r"^## (.+?)\s*$", re.MULTILINE)
_EXTERNAL = ("http://", "https://", "mailto:")


class _Scan(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.ids: set[str] = set()
        self.hrefs: list[str] = []
        self.h2: list[str] = []
        self.tags: set[str] = set()
        self._in_h2 = False
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.add(tag)
        for key, value in attrs:
            if key == "id" and value:
                self.ids.add(value)
            if key == "href" and value and tag == "a":
                self.hrefs.append(value)
        if tag == "h2":
            self._in_h2, self._text = True, []

    def handle_endtag(self, tag: str) -> None:
        if tag == "h2" and self._in_h2:
            self._in_h2 = False
            self.h2.append(" ".join("".join(self._text).split()))

    def handle_data(self, data: str) -> None:
        if self._in_h2:
            self._text.append(data)


def _local(link: str) -> str | None:
    """Relative file part of a link, or None for anchors and external URLs."""
    if link.startswith(_EXTERNAL) or link.startswith("#"):
        return None
    return link.split("#", 1)[0] or None


def _check_html(path: Path, label: str, other: str, md_sections: list[str]) -> list[str]:
    scan = _Scan()
    scan.feed(path.read_text(encoding="utf-8"))
    problems: list[str] = []
    for tag, what in (
        ("title", "no <title>"),
        ("nav", "no <nav> table of contents"),
        ("svg", "no inline <svg> diagram"),
    ):
        if tag not in scan.tags:
            problems.append(f"{label}: {what}")
    if f"{other}.html" not in scan.hrefs:
        problems.append(f"{label}: no link to {other}.html")
    for href in scan.hrefs:
        if href.startswith("#") and href[1:] not in scan.ids:
            problems.append(f"{label}: broken anchor {href}")
        target = _local(href)
        if target and not (path.parent / target).exists():
            problems.append(f"{label}: broken link {href}")
    if scan.h2 != md_sections:
        problems.append(f"{label}: sections differ from the .md ({len(scan.h2)} vs {len(md_sections)})")
    return problems


def check_docs(root: Path) -> list[str]:
    docs = root / "docs"
    problems: list[str] = []
    for name in DOC_NAMES:
        other = next(n for n in DOC_NAMES if n != name)
        md, html = docs / f"{name}.md", docs / f"{name}.html"
        missing = [p for p in (md, html) if not p.exists()]
        problems += [f"docs/{p.name}: missing" for p in missing]
        if missing:
            continue
        text = md.read_text(encoding="utf-8")
        if "```mermaid" not in text:
            problems.append(f"docs/{md.name}: no mermaid diagram")
        for link in _MD_LINK.findall(text):
            target = _local(link)
            if target and not (docs / target).exists():
                problems.append(f"docs/{md.name}: broken link {link}")
        problems += _check_html(html, f"docs/{html.name}", other, _MD_H2.findall(text))
    return problems
