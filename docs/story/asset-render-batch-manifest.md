# DANH SÁCH GOM RENDER 1 ĐỢT SAU KHI TẬP 2 HOÀN THÀNH (ALL 4 PHASES: S1 – S35)

> **Tổng kho Asset đã đăng ký trong `data/world_bible.json`:** **40 nhân vật** & **39 bối cảnh**.  
> **Đã render sẵn (Gốc S1–S3):** 10 nhân vật gốc + 14 bối cảnh làng gốc.  
> **Cần render mới chung 1 đợt sau khi Tập 2 xong:** **30 nhân vật mới** + **25 bối cảnh mới** (bao trọn Phase 1, Phase 2, Phase 3 & Phase 4!).

---

## 1. 30 Nhân Vật Mới Cần Render Master (`--only masters` → Duyệt → `vcu assets lock` → `--only model`)

### Phase 1 (16 nhân vật — Season 4 đến Season 20)
1. `tam_coi` (Anh Tám Còi — Chó Lạp Xưởng)
2. `bay_lanh` (Chị Bảy Lanh — Mèo Tam Thể)
3. `be_bi` (Bé Bi — Cún con lai)
4. `cau_vu` (Vũ Mèo Rừng / "Cậu Vũ" — Báo Gấm lai Mèo Rừng)
5. `ong_cao_quy_hoach` (Ông Cáo Quy Hoạch — Cáo bạc)
6. `ong_trau_mong` (Ông Trâu Mộng — Trâu đực)
7. `ong_tac_ke` (Ông Tắc Kè — Tắc kè hoa)
8. `ong_bec_gie_nghiem` (Ông Béc-giê Nghiêm — Chó Béc-giê)
9. `cu_ho_gia` (Cụ Hổ Già — Hổ già)
10. `ba_cong_do` (Bà Công Đỏ — Chim Công cái)
11. `ong_cu_meo` (Ông Cú Mèo — Cú mèo)
12. `cau_am_poodle` (Cậu Ấm Poodle — Chó Poodle)
13. `khi_kinh_can` (Cán Bộ Trẻ Khỉ Kính Cận — Khỉ con)
14. `sao_may_40` (Sáo Máy 4.0 — Chim Sáo cơ khí/AI)
15. `mr_meo_anh` (Mr. Mèo Anh "Việt Kiều" — Mèo Anh lông dài)
16. `ech_xanh_carbon` (Chuyên Viên Ếch Xanh — Ếch xanh)

### Phase 2 (8 nhân vật — Season 21 đến Season 25)
17. `lao_hac_den` (Lão Hạc Đen — Chim Hạc cổ trụi lông)
18. `thu_ky_meo_xiem` (Cô Thư Ký Mèo Xiêm — Mèo Xiêm mắt xanh)
19. `ba_thanh_tra_cho_san` (Bà Thanh Tra Chó Săn — Chó Săn Bloodhound)
20. `chuyen_vien_lua` (Anh Chuyên Viên Lừa — Chú Lừa nhỏ)
21. `chuot_tui_cong_nhan` (Chú Chuột Túi Công Nhân — Chuột túi)
22. `bo_cap_tin_dung` (Gã Bò Cạp Tín Dụng — Bò cạp)
23. `meo_munchkin` (Cô Bé Mèo Munchkin — Mèo chân ngắn Munchkin)
24. `tien_si_bach_tuoc` (Tiến Sĩ Bạch Tuộc — Bạch tuộc 4 kính)

### Phase 3 & Phase 4 (6 nhân vật — Season 27 đến Season 35)
25. `ong_quan` (Ông Quân "Người Phán Xử Hồng Lư" — Chó Ngao Tây Tạng xám bạc)
26. `cau_hai` (Cậu Hải — Chó Doberman trẻ)
27. `lao_luong` (Lão Lương "Quân Sư Quân Thị" — Mèo Xiêm già gầy)
28. `bao_ngao` (Bảo "Ngáo" — Chó Phú Quốc tai vểnh)
29. `tuan_seo` (Tuấn "Sẹo" — Mèo Mướp to xác)
30. `ba_lan` (Bà Lan "Phu Nhân Tập Đoàn" — Mèo Ba Tư trắng quý phái)

---

## 2. 25 Bối Cảnh Mới Cần Render + Sinh 5 Góc Máy (`--only scenes` → `--only angles`)

### Phase 1 (12 bối cảnh — `SC_08` đến `SC_19`)
`biet_phu_cau_vu`, `nha_tro_tam_bay`, `phong_vip_huong_bien`, `khu_hanh_chinh_do_thi`, `dai_loa_phuong`, `san_bds_goc_da`, `bai_dat_phan_lo_tam_ky`, `hoi_truong_toa_dam`, `phong_hop_tinh_gon`, `tram_hanh_chinh_so`, `trung_tam_tai_chinh`, `tram_carbon_vuon_cau`.

### Phase 2 (8 bối cảnh — `SC_20` đến `SC_27`)
`quan_com_chi_bay`, `day_tro_cong_nhan`, `phong_thanh_tra_kin`, `sanh_chung_cu_cao_cap`, `cong_truong_chuyen`, `trung_tam_du_lieu_ngam`, `tiem_cam_do_vay_nhanh`, `ca_phe_san_thuong`.

### Phase 3 & Phase 4 (5 bối cảnh — `SC_28` đến `SC_32`)
`biet_phu_hong_lu`, `ben_cat_ven_song`, `tiem_cam_do_quan_thi`, `cau_noi_huong_tra_hong_lu`, `san_khau_tu_thien_lang_tren`.

---

## 3. Lệnh Chạy 1 Đợt Trong Container (Sau Khi Tập 2 Hoàn Thành)

```bash
# 1. Đảm bảo container dev đang chạy (ưu tiên podman-mnt)
scripts/vcu-container.sh --podman-mnt up

# 2. Sinh master cho 30 nhân vật mới (không ghi đè 10 nhân vật gốc đã khóa)
scripts/vcu-container.sh exec vcu assets generate --backend comfyui --only masters

# 3. Sinh 25 bối cảnh mới + 5 góc máy cho từng bối cảnh
scripts/vcu-container.sh exec vcu assets generate --backend comfyui --only scenes
scripts/vcu-container.sh exec vcu assets generate --backend comfyui --only angles

# 4. Sau khi duyệt ảnh master → khóa từng nhân vật rồi sinh bộ 24 ảnh Kontext
# scripts/vcu-container.sh exec vcu assets lock <character_id>
# scripts/vcu-container.sh exec vcu assets generate --backend comfyui --only model
```
