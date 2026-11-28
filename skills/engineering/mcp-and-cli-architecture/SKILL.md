---
name: mcp-and-cli-architecture
description: Kỹ năng mcp-and-cli-architecture của dự án VCU Studio (Anh em Vườn Cừa). Đọc trước khi làm việc liên quan.
---
# mcp-and-cli-architecture

## Quy tắc cốt lõi
- Video luôn 61–90s (xem `core/duration_policy.py`).
- Test trước, 100% coverage, thực thi trong devapp.

## Evolution Log & Pitfalls
- (khởi tạo Phase 0)
- CLI tests monkeypatch module attributes (`news_scraper.default_fetcher`, `image_gen.make_backend`), so CLI code must call them via the module, never `from x import f`.
- `shutil.which` must be looked up at call time (not as a default arg) so tests can monkeypatch it.
