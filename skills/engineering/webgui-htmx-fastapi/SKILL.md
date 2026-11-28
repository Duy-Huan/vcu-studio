---
name: webgui-htmx-fastapi
description: Kỹ năng webgui-htmx-fastapi của dự án VCU Studio (Anh em Vườn Cừa). Đọc trước khi làm việc liên quan.
---
# webgui-htmx-fastapi

## Quy tắc cốt lõi
- Video luôn 61–90s (xem `core/duration_policy.py`).
- Test trước, 100% coverage, thực thi trong container `vcu-studio` (`scripts/vcu-container.sh`).

## Evolution Log & Pitfalls
- (khởi tạo Phase 0)
- 2026-11-28: `web/app.py` `create_app(root, service, probe, poll_sec)` — vỏ mỏng gọi `StudioService` (giống CLI/MCP). Render qua `BackgroundTasks` (TestClient chạy task ngay sau response → test thấy job trong `jobs.db`). WebSocket `/ws/jobs/{id}` poll `job_logs` theo id tăng dần, flush lần cuối sau khi job `done|failed` rồi gửi `[status]` và đóng.
- Pitfall: ruff B020/B007 khi dùng biến con trỏ làm biến vòng lặp (`for cursor, line in logs(cursor)`) ⇒ tách hàm `flush(after) -> int`.
- `serve_web(root, host, port, run=None)`: test cả nhánh mặc định bằng `monkeypatch.setattr(uvicorn, "run", ...)` thay vì `# pragma` (AGENT.md chỉ cho pragma ở `__main__`/`TYPE_CHECKING`). Trong container phải bind `0.0.0.0` (`vcu-container.sh web`), cổng host chỉ publish 127.0.0.1.
