---
name: vcu-director
description: Kỹ năng vcu-director của dự án VCU Studio (Anh em Vườn Cừa). Đọc trước khi làm việc liên quan.
---
# vcu-director

## Quy tắc cốt lõi
- Video luôn 61–90s (xem `core/duration_policy.py`).
- Test trước, 100% coverage, thực thi trong devapp.

## Evolution Log & Pitfalls
- (khởi tạo Phase 0)
- Rule #1: video > 60s (61–90s, target 68–78s, 186–252 words). Never write a script shorter than the policy word range.
- Script layers (73s target): hook 0–6s (≤10s hard) · banter ~45s · twist ~14s · post-credit ~8s. Budgets come from `build_director_brief().structure`.
- MCU linkage checks live in `validate_script`: MUST_PAY_OFF_SETUP (oldest open setup), NO_EASTER_EGG, FINALE_CAST_INCOMPLETE (ep 12/24/36 need all 10), new_setup mandatory.
- Debt Easter Eggs are formatted `15.000đ`; sample valid script: `tests/fixtures/sample_ep01.json` (~71.9s, 198 words).
