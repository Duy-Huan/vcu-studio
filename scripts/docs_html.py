"""Render docs/<name>.md into a standalone docs/<name>.html (self-contained CSS, inline SVG, TOC, doc switcher).

The Markdown is the source of truth. Each ```mermaid block is replaced, in order, by the hand-drawn SVG
docs/diagrams/<name>-<n>.svg so the HTML works offline. Run inside the container:

    scripts/vcu-container.sh exec python scripts/docs_html.py

`vcu docs check` (and tests/integration/test_docs_integrity.py) then verifies both formats stay in sync.
"""

from __future__ import annotations

import html
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
TITLES = {"architecture": "Kiến trúc kỹ thuật", "user-guide": "Hướng dẫn sử dụng"}

CSS = """
:root{--bg:#f7f5ef;--panel:#fffdf8;--ink:#1f2a24;--muted:#5d6b62;--line:#d9d3c4;--accent:#b8452e;--accent2:#2f6f5e;
--code:#efeadf;--box:#fff7e6;--box2:#e7f2ec;--box3:#f3e8f5}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#151a17;--panel:#1c2420;--ink:#e8e4da;
--muted:#a3ada6;--line:#34403a;--accent:#e27b5f;--accent2:#6fc2a6;--code:#26302b;--box:#33291b;--box2:#1f3229;--box3:#2f2433}}
:root[data-theme="dark"]{--bg:#151a17;--panel:#1c2420;--ink:#e8e4da;--muted:#a3ada6;--line:#34403a;--accent:#e27b5f;
--accent2:#6fc2a6;--code:#26302b;--box:#33291b;--box2:#1f3229;--box3:#2f2433}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.65 "Be Vietnam Pro","Segoe UI",system-ui,sans-serif}
header.top{position:sticky;top:0;z-index:5;background:var(--panel);border-bottom:1px solid var(--line);
display:flex;gap:12px;align-items:center;padding:10px 16px;flex-wrap:wrap}
header.top strong{color:var(--accent);margin-right:auto}
.switch a{display:inline-block;padding:6px 12px;border:1px solid var(--line);border-radius:999px;color:var(--ink);
text-decoration:none;font-size:14px}.switch a.on{background:var(--accent);border-color:var(--accent);color:#fff}
.wrap{display:grid;grid-template-columns:260px minmax(0,1fr);gap:28px;max-width:1240px;margin:0 auto;padding:24px 16px}
nav.toc{position:sticky;top:70px;align-self:start;max-height:calc(100vh - 90px);overflow:auto;font-size:14px}
nav.toc a{display:block;padding:5px 10px;border-left:2px solid var(--line);color:var(--muted);text-decoration:none}
nav.toc a:hover{color:var(--accent);border-color:var(--accent)}
main{min-width:0}h1{font-size:30px;line-height:1.25;margin:.2em 0 .6em}
h2{font-size:23px;margin:2.2em 0 .6em;padding-top:.4em;border-top:1px solid var(--line);color:var(--accent2)}
h3{font-size:18px;margin:1.6em 0 .4em}a{color:var(--accent)}
code{background:var(--code);padding:1px 5px;border-radius:4px;font:14px/1.5 ui-monospace,"JetBrains Mono",monospace}
pre{background:var(--code);padding:14px 16px;border-radius:8px;overflow:auto;border:1px solid var(--line)}
pre code{background:none;padding:0}
blockquote{margin:1em 0;padding:10px 16px;border-left:4px solid var(--accent);background:var(--panel);border-radius:0 8px 8px 0}
table{border-collapse:collapse;width:100%;margin:1em 0;font-size:14.5px;display:block;overflow-x:auto}
th,td{border:1px solid var(--line);padding:7px 10px;text-align:left;vertical-align:top}th{background:var(--panel)}
figure.diagram{margin:1.2em 0;padding:14px;background:var(--panel);border:1px solid var(--line);border-radius:10px;overflow-x:auto}
figure.diagram svg{display:block;max-width:100%;height:auto;margin:0 auto;color:var(--ink)}
.d-box{fill:var(--box);stroke:var(--accent);stroke-width:1.5}.d-box2{fill:var(--box2);stroke:var(--accent2);stroke-width:1.5}
.d-box3{fill:var(--box3);stroke:var(--muted);stroke-width:1.5}.d-group{fill:none;stroke:var(--line);stroke-width:1.5;stroke-dasharray:6 4}
.d-text{fill:var(--ink);font:13px "Segoe UI",system-ui,sans-serif}.d-small{fill:var(--muted);font:11.5px "Segoe UI",system-ui,sans-serif}
.d-title{fill:var(--accent2);font:600 13px "Segoe UI",system-ui,sans-serif}
.d-line{stroke:var(--muted);stroke-width:1.6;fill:none}.d-dash{stroke:var(--muted);stroke-width:1.4;fill:none;stroke-dasharray:5 4}
.d-head{fill:var(--muted)}
@media (max-width:860px){.wrap{grid-template-columns:1fr}nav.toc{position:static;max-height:none}}
"""


def slug(text: str) -> str:
    base = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D"))
    base = "".join(ch for ch in base if not unicodedata.combining(ch)).lower()
    return re.sub(r"[^a-z0-9]+", "-", base).strip("-")


def inline(text: str) -> str:
    codes: list[str] = []

    def stash(m: re.Match[str]) -> str:
        codes.append(f"<code>{html.escape(m.group(1).replace(chr(92) + '|', '|'))}</code>")
        return f"\x00{len(codes) - 1}\x00"

    esc = html.escape(re.sub(r"`([^`]+)`", stash, text), quote=False)
    esc = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc)
    esc = re.sub(r"(?<![*\w])\*([^*\s][^*]*?)\*(?![*\w])", r"<em>\1</em>", esc)
    esc = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{_href(m.group(2))}">{m.group(1)}</a>', esc)
    esc = re.sub("\x00(\\d+)\x00", lambda m: codes[int(m.group(1))], esc)
    return esc.replace("\\|", "|")


def _href(target: str) -> str:
    return target[:-3] + ".html" if target.endswith(".md") and "/" not in target else target


def _cells(row: str) -> list[str]:
    return [c.strip() for c in re.split(r"(?<!\\)\|", row.strip().strip("|"))]


def convert(md: str, name: str) -> tuple[str, list[tuple[str, str]], str]:
    lines = md.splitlines()
    out: list[str] = []
    toc: list[tuple[str, str]] = []
    title = name
    diagrams = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            lang = line[3:].strip()
            body = []
            i += 1
            while not lines[i].startswith("```"):
                body.append(lines[i])
                i += 1
            i += 1
            if lang == "mermaid":
                diagrams += 1
                svg = (DOCS / "diagrams" / f"{name}-{diagrams}.svg").read_text(encoding="utf-8").strip()
                out.append(f'<figure class="diagram">{svg}</figure>')
            else:
                out.append(f"<pre><code>{html.escape(chr(10).join(body))}</code></pre>")
            continue
        if line.startswith("# "):
            title = line[2:].strip()
            out.append(f"<h1>{inline(title)}</h1>")
        elif line.startswith("## "):
            text = line[3:].strip()
            anchor = slug(text)
            toc.append((anchor, text))
            out.append(f'<h2 id="{anchor}">{inline(text)}</h2>')
        elif line.startswith("### "):
            out.append(f"<h3>{inline(line[4:].strip())}</h3>")
        elif line.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].startswith(">"):
                quote.append(lines[i].lstrip(">").strip())
                i += 1
            paras = " ".join(q if q else "\n" for q in quote).split("\n")
            out.append(
                "<blockquote>" + "".join(f"<p>{inline(p.strip())}</p>" for p in paras if p.strip()) + "</blockquote>"
            )
            continue
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i])
                i += 1
            head, body_rows = _cells(rows[0]), rows[2:]
            table = "<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in head) + "</tr></thead><tbody>"
            for row in body_rows:
                table += "<tr>" + "".join(f"<td>{inline(c)}</td>" for c in _cells(row)) + "</tr>"
            out.append(table + "</tbody></table>")
            continue
        elif re.match(r"^(\s*)([-*]|\d+\.) ", line):
            ordered = bool(re.match(r"^\s*\d+\. ", line))
            items: list[str] = []
            while i < len(lines) and (re.match(r"^(\s*)([-*]|\d+\.) ", lines[i]) or lines[i].startswith("   ")):
                if re.match(r"^(\s*)([-*]|\d+\.) ", lines[i]):
                    items.append(re.sub(r"^(\s*)([-*]|\d+\.) ", "", lines[i]))
                else:
                    items[-1] += " " + lines[i].strip()
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{inline(it)}</li>" for it in items) + f"</{tag}>")
            continue
        elif line.strip():
            para = [line.strip()]
            i += 1
            while i < len(lines) and lines[i].strip() and not re.match(r"^(#|>|\||```|\s*([-*]|\d+\.) )", lines[i]):
                para.append(lines[i].strip())
                i += 1
            out.append(f"<p>{inline(' '.join(para))}</p>")
            continue
        i += 1
    return title, toc, "\n".join(out)


def page(name: str, title: str, toc: list[tuple[str, str]], body: str) -> str:
    switch = "".join(
        f'<a href="{n}.html"{" class=on" if n == name else ""}>{html.escape(t)}</a>' for n, t in TITLES.items()
    )
    nav = "".join(f'<a href="#{a}">{inline(t)}</a>' for a, t in toc)
    return f"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(TITLES[name])} · VCU Studio</title>
<meta name="description" content="{html.escape(title)}">
<style>{CSS}</style></head>
<body><header class="top"><strong>VCU Studio</strong><span class="switch">{switch}</span></header>
<div class="wrap"><nav class="toc" aria-label="Mục lục">{nav}</nav>
<main>
{body}
</main></div></body></html>
"""


def main() -> int:
    for name in TITLES:
        title, toc, body = convert((DOCS / f"{name}.md").read_text(encoding="utf-8"), name)
        (DOCS / f"{name}.html").write_text(page(name, title, toc, body), encoding="utf-8")
        print(f"docs/{name}.html: {len(toc)} sections")
    return 0


if __name__ == "__main__":
    sys.exit(main())
