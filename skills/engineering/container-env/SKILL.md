---
name: container-env
description: Môi trường thực thi container Podman `vcu-studio` của VCU Studio — build image, bật container, chạy test/CI/render/MCP bên trong. Đọc trước khi cài gói, chạy test hay đụng tới Containerfile.
---
# container-env

## Quy tắc cốt lõi
- Mọi lệnh cài đặt, test, lint, typecheck, render, MCP server chạy **trong container `vcu-studio`**. Không `pip install`, không chạy `pytest`/`ruff`/`mypy`/`vcu` trên host hay trong sandbox `ai-agents`.
- Một cổng vào duy nhất: `scripts/vcu-container.sh` (build | up | exec | shell | test | ci | mcp | status | logs | down | rm).
- **Kiểm tra trước khi dựng & ưu tiên `podman-mnt`:** Trước khi build hoặc dựng container, luôn kiểm tra bằng `podman-mnt ps` (và `-a`) cùng `podman ps` (và `-a`). Nếu container/môi trường đã được build sẵn thì tái sử dụng ngay, không build lại. Luôn ưu tiên `podman-mnt` vì đây là luồng lưu dữ liệu trên ổ mount (`/mnt/nvme1n1p1`).
- Image `vcu-studio:latest` chỉ chứa dependency (lấy từ `pyproject.toml`); repo được bind-mount vào `/workspace/vcu-studio` và cài editable lúc `up`, nên sửa code có hiệu lực ngay. Đổi dependency trong `pyproject.toml` → `scripts/vcu-container.sh rm && scripts/vcu-container.sh build && scripts/vcu-container.sh up`.
- Bên trong container có `VCU_CONTAINER=vcu-studio`; `scripts/ci_local.sh` dựa vào biến này để tự chuyển vào container khi gọi từ host.
- GPU qua CDI (`--device nvidia.com/gpu=all`). `VCU_GPU=auto` (mặc định) tự lùi về CPU nếu host chưa có CDI spec; `VCU_GPU=1` bắt buộc GPU.
- Cache model (HuggingFace, Whisper, pip) nằm trong volume `vcu-studio-cache` → giữ lại khi `rm` container.
- Port chỉ bind `127.0.0.1`: 8765 WebGUI, 8188 ComfyUI. MCP chạy stdio, không mở cổng.
- Video luôn 61–90s (xem `core/duration_policy.py`).

## Evolution Log & Pitfalls
- (khởi tạo Phase 0) Container ban đầu tên `devapp`; đổi thành `vcu-studio`, thay `setup_devapp.sh`/`devapp-exec.sh` bằng `vcu-container.sh`.
- Sandbox `ai-agents` (Fedora toolbox) gọi podman của host qua `flatpak-spawn --host`; đường dẫn repo `/mnt/sda1/...` giống nhau ở host và sandbox nên bind-mount dùng thẳng `PROJECT_DIR`.
- Thiếu CDI: `sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml` trên host.
- Phiên cloud không có Podman/GPU: ngoại lệ duy nhất, chạy `VCU_ALLOW_HOST=1 VCU_PY_BIN=/opt/vcu-venv/bin scripts/ci_local.sh`; code GPU nằm sau Protocol và được cover bằng fake.
- 2026-11-29: máy local lưu container ở ổ dữ liệu qua `podman-mnt` (`/mnt/nvme1n1p1`); script tự chọn, đổi bằng `VCU_PODMAN`.
  Chuyển volume mô hình: `podman volume export vcu-studio-cache | podman-mnt volume import vcu-studio-cache -`, đối chiếu
  sha256 rồi mới xóa bản cũ.
- 2026-11-29: luôn kiểm tra `podman-mnt ps` (`-a`) và `podman ps` (`-a`) trước khi build/up để tái sử dụng container sẵn có, tránh build lại thừa và đảm bảo dùng đúng luồng `podman-mnt` trên ổ mount.
- 2026-11-29: `--userns=keep-id` + GPU CDI → crun `mount_setattr ... Operation not permitted`. Studio dùng userns mặc định,
  thư mục video: ACL cho user host + `chown 1000:1000` qua `podman unshare`.
