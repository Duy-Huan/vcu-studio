# Changelog
## [Chưa phát hành]
## [1.13.0] - 2026-12-06
- **Đăng TikTok qua TikTok Studio:** luồng mới điều khiển trang Studio hiện tại bằng cookie (`engines/tiktok_studio.py`, Playwright chromium): chọn file, chờ tải xong, chèn mô tả một lần và đọc lại, chọn chế độ hiển thị, bật công tắc "AI-generated content" trong "Show more", bấm Post, chờ Studio chuyển về danh sách bài. Mọi bước lỗi đều báo lỗi thật (thư viện `tiktok-uploader` cũ nuốt lỗi nên báo thành công giả; đã bỏ).
- **Nhà máy tự đăng:** mỗi tick đăng một tập đã chốt theo thứ tự (`tiktok_auto`, `tiktok_public`, `tiktok_from`, `tiktok_daily_max`; mặc định tắt), caption và hashtag lấy từ kịch bản (không có thì `[Hồi NN] [Tập N] Tiêu đề`), luôn bật nhãn AI.
- **Thoại mới từ `stories`:** khi nhánh `stories` có commit mới, tập chưa render và chưa chạy dở bị dựng lại script và vẽ lại storyboard từ thoại mới (ảnh shot không đổi được giữ); render tự dựng lại script nếu bị mất (lỗi làm tập 39, 74, 76 hỏng).
- **Tự đăng TikTok:** nhà máy đăng tập đã chốt theo thứ tự (`tiktok_auto`, từ `tiktok_from`, tối đa `tiktok_daily_max` mỗi 24 giờ), caption/hashtag lấy từ kịch bản (không có thì dùng tiêu đề + hashtag kênh), luôn bật nhãn AI; chỉ đăng công khai khi `tiktok_public` bật rõ ràng; đăng lỗi thì cảnh báo và thử lại sau 1 giờ. Mặc định tắt.

## [1.12.1] - 2026-12-05
- **TikTok API chính thức:** `tiktok_backend: api` trong `config.yaml` dùng Content Posting API (`data/tiktok_api.json` chứa `access_token`; ứng dụng chưa được TikTok duyệt chỉ đăng riêng tư). Vẫn mặc định riêng tư, nhãn AI, cổng > 61s, `--dry-run`; backend cookie không đổi.
- **Reviewer AI:** `factory_retake` nhận thêm `staging` (sửa cách dàn cảnh khi vẽ lại); công cụ MCP `factory_set_action` đổi hành động của một dòng trước khi vẽ (không đổi thoại; nhật ký ghi lại).
- **Poster mùa:** hết mùa mà chưa có poster thì nhà máy báo (nêu cần viết `data/posters/season_NN.json` hay chỉ cần chạy `vcu poster`).
- **Dữ liệu `stories`:** sửa máy móc 72 tập preflight báo lỗi (id nhân vật/địa điểm, `beat` sai kiểu, cast thiếu, hook tách sang banter); không viết lại thoại; preflight về 0 lỗi.
- **Colab:** phiên cũ hơn `colab_max_session_hours` (22 giờ) được đóng giữa hai job và thuê lại, trước giới hạn 24 giờ của Colab. Đã chạy thật `scripts/drive-sync.sh` (Drive tới tập 34/34, ghi `data/drive_sync.json`).
## [1.12.0] - 2026-12-05
- **Kiểm tra trước kịch bản (P1):** `vcu factory preflight` và công cụ MCP `factory_preflight` đưa từng tập qua đúng các luật sản xuất không tốn GPU (dựng shot, validate, người nói, nhân vật/địa điểm, hook, `beat`, cảnh báo `action` lệch); nhà máy tự chạy khi nhánh `stories` đổi và giữ tập lỗi gần tới lượt; thẻ "Sức khỏe kịch bản" trên dashboard. Nhà máy tự lấy `origin/stories` mỗi 5 phút và dựng lại kịch bản chưa vẽ khi có commit mới.
- **Soát hình bằng AI (P2):** `scripts/factory-reviewer.py` (Claude Code hoặc Antigravity qua MCP) xem storyboard, `retake` shot lỗi hoặc duyệt; `review_boards` kèm `review_wait_sec` (không ai duyệt thì vẫn render sau thời hạn); công cụ MCP `factory_storyboard_map` cho biết ảnh nào của contact sheet ứng với dòng thoại nào.
- **Colab tự chủ (P3):** `colab_idle_close_sec` đóng phiên rảnh; `colab_fallback` (vd. L4, T4) khi 503; `colab_daily_budget`; ETA tới mùa/tập cuối; `tries`/`retry_at` lưu qua lần khởi động lại.
- **Giám sát (P4):** `scripts/factory-watch.sh` (và `vcu-factory.service` `Restart=always`) dựng lại nhà máy khi chết hoặc treo; cảnh báo `data/factory_alerts.jsonl` + webhook `alert_webhook` (tập bị giữ, số dư thấp, ngân sách, ComfyUI, Drive trễ); công cụ MCP `factory_alerts`; dashboard có thẻ cảnh báo, tốc độ tập/ngày và xem log từng job.
- **Giao hàng (P5):** `scripts/drive-sync.sh` ghi `data/drive_sync.json`; dashboard hiện Drive đã chép tới tập nào và cảnh báo khi trễ. Đăng TikTok qua API chính thức chưa làm (chờ người dùng quyết).
- **Quy trình kịch bản (P6):** AGENT.md quy ước chạy preflight trước khi đẩy `stories`.

## [1.11.3] - 2026-12-05- **Giọng đọc:** `edge-tts>=7.4.2` (bản 7.3.1 nhận "không có âm thanh" từ dịch vụ cho nhiều tổ hợp giọng/câu); bộ tạo giọng hạ cao độ rồi tốc độ khi giọng bị từ chối.
- **Lore:** nhân vật có trong bible tự vào trạng thái vũ trụ khi tập đầu tiên dùng đến (nhân vật mới từ mùa 4).
- **Nhà máy:** dòng thoại không có `action` (do bản viết lại thêm vào) có hành động mặc định; lỗi khi dựng kịch bản chỉ là một lần thử thất bại, không làm sập nhà máy.
- **MCP:** kiểm chứng thật với Antigravity (`agy -p`): đọc trạng thái, tạm dừng và chạy lại nhà máy (nhật ký ghi `mcp`); cần quy tắc `mcp(vcu-factory/<công cụ>)` khi chạy không tương tác.
- **Kết nối Colab:** thử thật với Google (T4 ra phiên sau 16 giây và kiểm tra GPU; G4 treo hơn 5 phút trạng thái chờ hiện đúng); test cho nhánh 503 dùng đúng chữ lỗi thật của Google.

## [1.11.2] - 2026-12-05
- **Nhà máy tự chữa lỗi gặp khi chạy thật:**
  - ComfyUI cục bộ không trả lời 3 lần liên tiếp thì được khởi động lại (tối đa 5 phút một lần) và làn GPU giữ việc cho tới khi nó chạy;
  - GPU máy render tập *muộn nhất* đã sẵn sàng, để tập sớm nhất (tập lore đang chờ) về làn Colab nhanh hơn;
  - tập đã được người hoặc AI xem rồi cho chạy tiếp (`release`) không bị cổng chất lượng giữ lại vì cùng các clip đó (vẫn bị giữ nếu sai thời lượng);
  - kịch bản sao thô từ `stories` chưa có `shot` được dựng shot trước khi vẽ storyboard.
- **Cấu hình `finale_full_cast`** (mặc định bật cho soạn kịch bản): tập cuối giai đoạn (12, 24, 36...) phải có mọi nhân vật của bible; dây chuyền
  sản xuất tắt vì bible có 40 nhân vật và kịch bản trên `stories` dùng 4.
- **Kiểm chứng thật:** Claude Code nối vào cổng MCP `/mcp` bằng token, đọc trạng thái, đơn vị Colab và tạm dừng nhà máy; nhật ký ghi `mcp`.

## [1.11.1] - 2026-12-05
- **Sửa CI:** `opentelemetry-api` ghim `<1.46` (bản 1.46.0 đổi chữ ký `_logs.get_logger`, `fastapi.telemetry` gọi bằng chữ ký cũ nên
  mọi request của dashboard và cổng MCP đều lỗi trên máy cài mới; FastAPI chỉ đòi `>=1.44`); test `poster` không còn cần ComfyUI thật. Không đổi chức năng.
  (Bản v1.11.0 có tag nhưng CI đỏ vì hai lỗi này, nên không có Release.)

## [1.11.0] - 2026-12-05
- **Nhà máy phim (`vcu factory`):** tự động hóa trọn chuỗi storyboard → render → QC → chép Drive → ghi lore theo thứ tự tập, trên GPU máy
  và một phiên Colab song song (`factory/engine.py`, bộ lập lịch `scheduler.py`, cổng chất lượng `quality.py`, dựng shot từ
  nhánh `stories` `shots.py`/`stories.py`). Dashboard `/factory` (hai làn GPU, đơn vị Colab, tiến độ mùa, hàng đợi, xem kịch bản và
  storyboard, giữ/thả/tạm dừng), lệnh `factory run|status|pause|resume|approve|release|hold`, `scripts/factory-up.sh` và
  `scripts/vcu-factory.service` để tự khởi động.
- **Điều khiển bằng nút bấm và bằng AI:** dashboard `/factory` dựng cả mùa/tới tập N/các tập đã chọn, xem kịch bản, storyboard, khung
  QC, vẽ lại một shot, giữ/thả/duyệt, cài đặt làn, ngưỡng đơn vị Colab, đóng phiên Colab. `factory/service.py` là lớp dịch vụ chung
  (web, CLI, MCP chỉ là vỏ) và ghi nhật ký `data/factory_audit.jsonl`. Cổng MCP `http://127.0.0.1:8765/mcp` (streamable HTTP + Bearer
  token) với 21 công cụ sản xuất cho Claude Code, Antigravity, Codex (không có đăng TikTok, khóa nhân vật, sửa stories); lệnh
  `vcu factory produce|cancel|retake|set|token|audit`. **Kết nối Colab từ dashboard** như Colab web (nút Kết nối, ba bước, đồng hồ, lý
  do chờ/thất bại, tự thử lại khi Google trả 503) và **bảng đơn vị tính toán** (số dư, tốc độ, biểu đồ 24 giờ, giờ và số tập còn
  làm được); AI dùng được qua `factory_colab_connect|status|usage`. Nhà máy nhận lại việc đang chạy (`adopt`) và tự dừng làn Colab dưới
  `colab_min_balance`.
- **Colab:** mọi lệnh `colab` có giới hạn thời gian thực (một lệnh `exec` từng treo 2 giờ 15 phút); biến `COLAB_CLI_*` mặc định
  cho cấp phát chậm; phiên giữ lâu `VCU_COLAB_KEEP` dùng chung cho nhiều tập; `vcu storyboard --colab-gpu`;
  `scripts/colab-adopt.sh` nhận phiên mở từ web, `scripts/colab-tail.sh` theo dõi log VM.
- **Canon preview:** storyboard/farm của tập sau chạy được khi tập trước chưa commit lore (`engines/canon_preview.py`), kể cả
  số tập để tính "tập cuối giai đoạn".
- Thời lượng tối đa nâng từ 90 lên 120 giây (`config.yaml`).

## [1.10.0] - 2026-12-02
- **Poster mùa trong luồng chính thức:** `vcu poster --season season_NN [--copy-to DIR]` (`engines/season_poster.py`) dựng 3-4
  poster intro kiểu màn hình tải GTA từ master đã khóa (hoặc bộ đồ `outfit`) và ảnh bối cảnh thật, danh sách ở
  `data/posters/season_NN.json` (mùa 2 có sẵn). Ra `output/posters/season_NN/`, tùy chọn chép sang Drive; poster đã có
  không vẽ lại. Không có chữ trên ảnh.

## [1.9.0] - 2026-12-02
- **Trang phục trong storyboard:** nhân vật mặc bộ từ `assets/wardrobe/outfits/` (tự chọn theo sự kiện hoặc `wardrobe_overrides`)
  nay được mô tả trong prompt keyframe là "mặc đúng bộ trong ảnh" thay vì quần áo của master, nên không còn mâu thuẫn
  giữa ảnh tham chiếu và lời. Phần giống loài và đạo cụ giữ nguyên. Áp dụng từ tập 5.
- **Một bộ đồ cho cả tập:** kế hoạch trang phục tính một lần trên cả kịch bản, không tính lại theo từng shot (shot đổi địa điểm
  trước đây có thể rơi vào sự kiện khác nên cùng một nhân vật mặc hai bộ trong một tập).

## [1.8.1] - 2026-12-02
- RAM ComfyUI: đo thực tế `/free` đưa tiến trình từ 14,9 GB về 3 GB, nên cơ chế mới nhả model bằng `/free` trước, chỉ khởi động
  lại khi `/free` không đủ.

## [1.8.0] - 2026-12-02
- **Giải phóng RAM ComfyUI (`engines/comfy_memory.py`):** server ComfyUI giữ model trong RAM và phình dần (17,9 GB sau 3 ngày,
  hệ điều hành đã dừng một lượt render). Trước mỗi đồ thị GPU, nếu ComfyUI cục bộ giữ > 12 GB hoặc máy còn < 4 GB trống, nó
  được khởi động lại giữa hai đồ thị (an toàn vì đầu vào nằm trên đĩa). Chỉ áp dụng cho ComfyUI chạy trên máy này.
- Quy tắc: `stories` là nguồn kịch bản chuẩn; `output/` chỉ là sản phẩm dựng (ghi trong AGENT.md).

## [1.7.0] - 2026-12-02
- Âm thanh: bỏ tiếng môi trường lặp và lớp ồn nền; tiếng đạo cụ chỉ phát theo `action`/`beat`, tối đa 3 mỗi tập.
- 6 bộ trang phục thật cho mỗi nhân vật (Qwen-Image-Edit), video ưu tiên dùng thay cho lớp phủ phẳng cũ.
- `vcu farm`: render nhiều tập với `--mode gpu|colab|parallel`, chia theo tập qua hàng đợi chung, đầu ra nằm ở máy
  local. `google-colab-cli` có trong image (`vcu-colab`). Đường chạy Colab thật chưa nghiệm thu.
- Góc máy bối cảnh mặc định dùng lại Lightning 4 bước (nhanh hơn ~11 lần và giữ bố cục tốt hơn chế độ 32 bước).
- 25 bối cảnh mới trên bản đồ Tam Kỳ, 30 nhân vật mới đã khóa (đủ 40/40; master Bọ Cạp Tín Dụng được duyệt giữ nguyên, đầu còn giống thú tai tròn), giọng cố định cho 30 nhân vật mới.
- Asset dựng trọn một lượt (chưa duyệt): 312 góc máy bối cảnh, 234 trang phục, 195 góc xoay nhân vật; bảng xem nhanh ở `assets/review/`.
- Sửa lỗi bước ghép video cuối thất bại khi `--out-dir` là đường dẫn tương đối (`shots.txt` bị lặp đường dẫn).

## [1.6.0] - 2026-12-01
- **Storyboard điện ảnh (`vcu storyboard`):** mỗi shot có ảnh mở đầu riêng ghép từ master đã khóa + bối cảnh, duyệt
  bằng contact sheet trước khi render; chuyển cảnh theo nội dung tập (bỏ kiểu sitcom và giới hạn 1–2 lần).
- **Kiểm tra render không tốn token (`vcu qc`, `engines/clip_qc.py`):** loại clip đen ở bất kỳ khung nào, báo ngay và
  ghi `render_status.jsonl` khi loại clip, dừng sớm khi cùng lỗi lặp lại, gắn cờ clip đứng hình/giật/lệch màu.
- **Sửa lỗi video đen:** cảnh chỉ có một nhân vật nói dùng InfiniteTalk `single_speaker` thay vì mask rỗng.
- **Asset:** cổng chất lượng ảnh, `vcu assets coverage`, thêm 3 pose nhân vật và 3 góc máy bối cảnh, chế độ góc máy
  chính xác (32 bước).
## [1.5.0] - 2026-11-29
- **Thư viện Trang phục dùng chung (`assets/wardrobe/`) & Cơ chế Event Overlays (`engines/wardrobe.py`, 0 token LLM, 0 GPU re-render, kích hoạt từ Tập 3+):**
  - Sinh sẵn bằng CPU **172 trang phục & phụ kiện nền trong suốt RGBA** gồm **12 overlay dùng chung toàn vũ trụ** (`assets/wardrobe/overlays/`) + **4 bộ đồ riêng phối màu theo phe/nhân vật cho toàn bộ 40 nhân vật (`40 × 4 = 160` bộ đồ `formal` / `rain` / `work` / `festival` trong `assets/wardrobe/characters/`)** kèm `assets/wardrobe/manifest.json`.
  - Hỗ trợ nạp ảnh PNG từ các thư viện open-source CC0 (Kenney, OpenGameArt, Twemoji, Fluent Emoji...) qua `vcu wardrobe import <id> <png> --anchor <head|neck|chest|torso> --source <url> --license CC0-1.0`.
  - Tự động suy luận trang phục theo bối cảnh/sự kiện hoàn toàn bằng luật deterministic (**0 token LLM**, tắt ở Tập 1–2, tự động bật từ **Tập 3 trở đi**), hỗ trợ ghi đè theo từng nhân vật qua `EpisodeScript.wardrobe_overrides` (nhận `"none"` để giữ nguyên gốc).
  - Tích hợp ghép alpha-composite CPU (< 15ms) trực tiếp vào `talk_video.cast_references()` với cache tại `assets/wardrobe/cache/`, giữ nguyên 100% khuôn mặt master đã khóa.
  - Thêm nhóm lệnh CLI: `vcu wardrobe init`, `vcu wardrobe import`, `vcu wardrobe plan`.
- **Hoàn thiện Vũ trụ Điện ảnh 4 Phase (`data/world_bible.json` & `docs/story/`):**
  - Đăng ký trọn bộ **40 nhân vật & 39 bối cảnh** (35 Phases: Season 1–35 = 409 tập + Modular Season 36+), kèm danh sách gom render 1 đợt sau Tập 2 tại `docs/story/asset-render-batch-manifest.md`.

## [1.4.0] - 2026-11-29
- **Chuyển cảnh 3D đồng nhất không gian & nhân vật theo từng góc máy (`engines/talk_video.py`):**
  - Sinh **1 master stage chuẩn duy nhất** bằng Phantom-Wan (hoặc dùng ảnh stage đã duyệt), cố định bố cục không gian 3D
    của cả nhóm nhân vật.
  - Mọi góc máy chuyển cảnh (`medium`, `side_left`, `side_right`, `low_angle`, `reverse`) được dựng bằng
    `stage_angle_workflow` (`Qwen-Image-Edit 2511` + `multiple-angles LoRA`, 4 bước) truyền đồng thời `image1` (master
    stage) và `image2` (`assets/scenes/<loc>/<angle>.png`), giúp đồng nhất nhân vật, trang phục và vị trí 3D giữa các
    stage khác nhau đồng thời rút ngắn thời gian dựng stage phụ từ ~45 phút xuống ~30 giây.
  - Hỗ trợ nhận đầu ra ảnh PNG trực tiếp trong `ComfyVideoClient` và cache `assets/stages/<loc>/stage_<key>@<angle>.png`
    để tái sử dụng giữa các tập.

## [1.3.0] - 2026-11-29
- **Hệ thống âm thanh môi trường & đạo cụ miễn phí (`engines/sfx_synth.py`):** tự động tổng hợp 12 file WAV không bản
  quyền bằng Python stdlib (0 VRAM) vào `assets/sfx/` — gồm gió tre, chim vườn, sông Tam Kỳ, mưa làng quê, xe máy chạy
  ngang, chuông ting-ting, rót trà, cắn hướng dương, ghế nhựa gãy, đập bàn, tia hàn xì, điện thoại rung.
- **Chèn foley tự động theo ngữ cảnh (`detect_context_foley`):** tự quét nội dung lời thoại, `action` và `beat` để đặt
  đúng tiếng đạo cụ/xe máy vào đúng mốc thời gian trong bước trộn 4 lớp âm thanh (-14 LUFS) của `pipeline.py`.

## [1.2.0] - 2026-11-29
- **Đổi góc máy linh hoạt trên từng câu thoại (`DialogueLine.angle`):** mở rộng schema `core/script_models.py` và
  `engines/talk_video.py` cho phép đặt `angle` (`low_angle`, `reverse`, `side_left`, `side_right`, `medium`) trực tiếp
  trên cả câu thoại cao trào lẫn cảnh hành động `beat`.
- **Diễn xuất & tạo dáng linh hoạt hơn (`cast_prompt` & `talk_prompt`):** nhân vật có thể đứng, ngồi, tựa bàn, bước tới,
  xoay người tự nhiên theo tình huống hài hước thay vì bị cố định ngồi ghế suốt tập (vẫn giữ trật tự trái → phải cho
  mask người nói).

## [1.1.0] - 2026-11-29
- **Bố cục khung hình điện ảnh có chiều sâu (`engines/talk_video.py`):** nâng cấp `cast_prompt` sắp xếp nhân vật theo
  vòng cung tiền cảnh–trung cảnh, dáng nghiêng 3/4 tương tác tự nhiên với bối cảnh & đạo cụ — loại bỏ kiểu xếp hàng ngang
  máy móc (vẫn giữ quy ước trái → phải cho mask người nói).
- **Chuyển cảnh 1–2 lần mỗi tập trong flow chính (`script_builder.py`, `satire_craft.py`, `vcu-director`, `AGENT.md`,
  `README.md`):** cập nhật quy tắc tận dụng bộ 5 góc máy bối cảnh có sẵn (`assets/scenes/<id>/<angle>.png`) qua
  `beat.angle` ở các điểm chuyển hồi cao trào.
- **CI/CD & Gitignore:** đưa `assets/stages/` vào `.gitignore` và giới hạn GitHub Actions CI chỉ chạy khi có thay đổi
  trong codebase/config/tài liệu kiểm định.

## [1.0.1] - 2026-11-29
- **Fix cảnh không thoại (`beat` / `tail`) bị đen (`engines/talk_video.py`):** nhánh `speaker is None` chuyển sang dùng
  `WanImageToVideo` thuần (tránh lỗi `mask_2` toàn 0 gây NaN/khung đen trong `WanInfiniteTalkToVideo`).
- **Kiểm định chất lượng từng phân đoạn trước khi ghép (`verify_segment_clip`):** tự động kiểm tra dung lượng tối thiểu
  (≥ 50 KB) và độ sáng/tương phản khung hình (chặn ảnh đen tuyền hoặc đơn sắc) cho cả clip mới lẫn clip cache; tự xóa
  clip lỗi và retry seed khác trước khi vào `stage_edit`.

## [1.0.0] - 2026-11-29
- Phase 0: scaffolding, AGENT.md, skills, CI.
- Container: Podman `vcu-studio` (Containerfile + `scripts/vcu-container.sh`) thay cho `devapp`; bắt buộc mọi lệnh dev chạy trong container.
- Hình ảnh: nhân vật 3D trên bối cảnh thật làng Hương Trà (ComfyUI + FLUX), keyframe nhân vật theo bối cảnh, mùa sưa (spring_bloom/summer/winter) cho prompt + grade hậu kỳ; xuất prompt Midjourney.
- Nhân vật fix cứng kiểu studio 3D: master được duyệt rồi khóa (`vcu assets lock`, sha256), bộ diễn viên AI 24 ảnh (góc toàn thân, biểu cảm, cận mặt, khẩu hình) + hero/keyframe sinh bằng FLUX Kontext từ master, tự ghép model sheet + manifest; MCP `lock_character_master`/`unlock_character_master`.
- Bối cảnh làng mở rộng 7 → 14: quán nhậu ven sông, karaoke xóm, bến sông Tam Kỳ, chợ sáng Hương Trà, cà phê võng, quán mì Quảng & cơm gà, sân đình làng.
- Lip-sync Tầng B: backend `joyvasa` (JoyVASA + LivePortrait chế độ thú, paste-back vào keyframe 1080x1920), venv riêng `/opt/joyvasa-venv` trong image, `vcu-container.sh models joyvasa`.
- WebGUI Dashboard `vcu web` (FastAPI + HTMX): `/`, `/studio`, `/episodes`, `/lore`, `/settings`, `/docs/*`, log job real-time qua WebSocket.
- Tài liệu: `docs/architecture.{md,html}` + `docs/user-guide.{md,html}` (sơ đồ Mermaid/SVG), `scripts/docs_html.py`, `vcu docs list|check`, test toàn vẹn tài liệu.
- Bối cảnh nhiều góc máy: `--only angles` sinh 8 góc/bối cảnh (flycam, cao, thấp, ngược, hai bên, trung cảnh, cận chi tiết) bằng Kontext từ ảnh gốc vào `assets/scenes/<id>/` + sheet + manifest; shot director chèn cutaway đầu hồi twist/post-credit (lip-sync tua `-ss` đúng chỗ) và đoạn kết đổi góc ≤ 4s với chuyển động máy riêng.
- Biển cổng làng ghi đúng "HƯƠNG TRÀ" (cấm chữ Hán, vẽ lại chữ bằng Pillow).
- Bộ tool nghệ thuật (định vị: châm biếm xã hội từ tin thời sự chính thống): MCP `analyze_news_for_satire`, `plan_episode_story`, `get_dialogue_guide`, `review_script_craft`, `plan_shot_actions` + `vcu craft analyze|plan|voices|review|actions`; nguồn RSS chỉ báo chính thống (thêm VietnamPlus, Nhân Dân, VTV); kịch bản có `sources`, `fact_basis`, `action`.

### 2026-11-29 — Hoàn thiện phát hành v1.0.0
- **BREAKING — Studio tách biệt:** `vcu-container.sh studio build --output <thư mục>` dựng `vcu-studio-app` (Claude CLI, `agy`,
  Codex, MCP, mã nguồn; user thường; mô hình chỉ đọc). Container dev đổi tên `vcu-studio-dev`. MCP chỉ stdio trong container;
  bỏ SSE, MCP bundle `packaging/`, `install-mcp`, `.mcp.json`. Quyền thư mục video bằng ACL (`keep-id` không chạy cùng GPU).
- **Kho lưu:** `--podman` / `--podman-mnt` (mặc định ưu tiên `podman-mnt`); bổ sung quy tắc kiểm tra `podman-mnt ps` / `podman ps` trước khi build.
- **Mô hình 3 nhánh & MCP Hands-On:** tách biệt `main` (release), `dev` (tích hợp) và orphan branch `stories` (lịch sử câu chuyện, kịch bản, skill biên kịch cho Season 2–3); ghi đầy đủ hướng dẫn trong `README.md` và `AGENT.md`, xóa file tạm `docs/HANDOFF.md`.
- **Video sitcom nói chuyện (`engines/talk_video.py`):** Phantom-Wan dựng khung cả nhóm từ asset → Wan I2V + InfiniteTalk
  khớp miệng/cử chỉ theo từng lượt thoại, mặt nạ người nói, người nghe có biểu cảm riêng; cảnh hành động `beat` và
  `reactions` trong kịch bản; khung nhóm Tập 1 chốt tại `assets/stages/`; lỗi 3 lần → `I2V_FAILED`, không thay bằng ảnh tĩnh.
- **Góc máy:** hoàn tất 5 góc/bối cảnh cho đủ **14/14 bối cảnh (70 ảnh)** bằng Qwen-Image-Edit 2511 + LoRA đổi góc.
- **Giọng:** giữ `edge_tts` (retry 6 lần, không đòi VRAM khi ComfyUI đang nạp); 7 giọng nam cố định âm sắc riêng (`VoiceProfile.timbre`).
- **Nội dung:** cốt truyện mùa 1 (10 tập) đã chốt; nâng cấp rule biên kịch official (`script_builder.py`, `satire_craft.py`, `vcu-director`) ưu tiên hài hước + trào phúng trực diện kiểu *Số Đỏ / Chí Phèo*, bám trend thời sự & đời sống trong làng.
- **Mô hình:** `models flow` tải đủ bộ của flow chính; `build` tự chạy.
- Asset: bộ diễn viên AI 10 nhân vật đã khóa; biển cổng làng "HƯƠNG TRÀ"; đủ 70 ảnh góc máy cho 14 bối cảnh.
