---
name: tdd-and-regression
description: Kỹ năng tdd-and-regression của dự án VCU Studio (Anh em Vườn Cừa). Đọc trước khi làm việc liên quan.
---
# tdd-and-regression

## Quy tắc cốt lõi
- Video luôn 61–90s (xem `core/duration_policy.py`).
- Test trước, 100% coverage, thực thi trong container `vcu-studio` (`scripts/vcu-container.sh`).

## Evolution Log & Pitfalls
- (khởi tạo Phase 0)
- Protocol stub bodies (`def f(...): ...`) are excluded from coverage via `exclude_lines` in pyproject (not `# pragma`).
- Mutating-fixture trick: derive error-path HTML from the real proposal with `str.replace` instead of hand-built HTML.
- Parser pitfall: the proposal has 6 location cards but 7 ids (card #05 = "Hai khu vực" = workshop + garden); split by description, not by " & " (card #03 also has " & ").
- Docs: `.md` là nguồn; `scripts/docs_html.py` sinh `.html` (CSS tự chứa, TOC, nút chuyển 2 tài liệu, mỗi khối ```mermaid thay bằng `docs/diagrams/<doc>-<n>.svg`). `core/docs_check.check_docs` (test + `vcu docs check`) bắt: thiếu file, thiếu title/nav/svg, link/anchor gãy, mục `##` của .md lệch `<h2>` của .html. Sửa .md ⇒ chạy lại `docs_html.py`.
