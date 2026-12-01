"""The film's geography: one connected Tam Kỳ.

Every location belongs to a zone. A zone fixes the architecture and the landmarks that stay in sight, so two pictures of
neighbouring places look like parts of the same town. The 14 original village places keep their approved prompts in
`image_gen.SCENE_PROMPTS`; this module describes the places added later and how all of them connect.
"""

from __future__ import annotations

from typing import NamedTuple

# Landmarks that carry the viewer from one zone to the next. Only things a text-to-image model draws the same way every
# time: a one-off building (a signature tower was tried) comes out different in every picture and breaks the illusion.
GROVE = (
    "the grove of old sua trees of Huong Tra village, with very thick gnarled dark grey trunks and wide spreading bare "
    "limbs"
)
RIVER = "the wide calm dark-green Tam Ky river"
BRIDGE = (
    "a modern flat concrete beam road bridge: one straight horizontal deck resting on a few plain square concrete "
    "columns, with a thin painted metal pipe railing"
)

NO_TEXT = "Any signs, banners and screens are blank or show plain coloured shapes, with no readable lettering"
_COMMON_NEGATIVE = (
    "cartoon, anime, 3d render, CGI, plastic skin, blurry, distorted hands, extra limbs, watermark, logo, "
    "readable text, chinese characters, kanji, hanzi, chinese calligraphy, chinese temple gate"
)


class Zone(NamedTuple):
    title: str
    look: str
    negative: str
    outdoor: bool
    village_season: bool  # the village season (bare or blooming sua) is visible here


class Place(NamedTuple):
    zone: str
    prompt: str


ZONES: dict[str, Zone] = {
    "village_core": Zone(
        "Lõi làng Hương Trà",
        "set in the real Huong Tra village in Tam Ky, Quang Nam, Vietnam: lime-washed single-storey houses with mossy "
        "terracotta tiles, green wooden shutters, bare sandy lanes, areca palms, giant ancient sua trees",
        _COMMON_NEGATIVE + ", modern skyscrapers, wide asphalt highway, western architecture",
        outdoor=True,
        village_season=True,
    ),
    "village_edge": Zone(
        "Rìa làng đang đô thị hóa",
        "set on the urbanising edge of Huong Tra village in Tam Ky, Quang Nam, Vietnam: narrow concrete lanes, low "
        "brick and lime-washed houses next to newer two-storey houses with corrugated roofs, utility poles with tangled "
        "wires, banana clumps and areca palms",
        _COMMON_NEGATIVE + ", dense skyscraper skyline, wide western highway, western suburb",
        outdoor=True,
        village_season=True,
    ),
    "boundary_river": Zone(
        "Ranh giới sông Hương Trà – Hồng Lư",
        f"set on the boundary between two neighbourhoods of Tam Ky, Quang Nam, Vietnam, along {RIVER}: stone-faced "
        "embankments, fishing boats, low shopfronts and open building yards, hazy late-day light",
        _COMMON_NEGATIVE + ", dense skyscraper skyline, western architecture, snowy mountains",
        outdoor=True,
        village_season=True,
    ),
    "new_city": Zone(
        "Khu đô thị mới Tam Kỳ",
        "set in the new urban quarter of a small coastal Vietnamese provincial city, Tam Ky: mostly three to five storey buildings, pale "
        "stone and glass, young street trees, motorbikes, humid tropical haze",
        _COMMON_NEGATIVE + ", skyscrapers, high-rise skyline, dense megacity, tv tower, western street, snow",
        outdoor=True,
        village_season=False,
    ),
    "city_interior": Zone(
        "Không gian trong nhà ở đô thị",
        "an interior in the new urban quarter of Tam Ky, Vietnam: Vietnamese office and venue furnishing, tropical "
        "daylight or practical lamps",
        _COMMON_NEGATIVE + ", western log cabin, snowy window view",
        outdoor=False,
        village_season=False,
    ),
}

_V = "village_core"
_E = "village_edge"
_B = "boundary_river"
_C = "new_city"
_I = "city_interior"

PLACES: dict[str, Place] = {
    "san_bds_goc_da": Place(
        _V,
        (
            "The old roadside tea corner under a huge banyan beside the ancient sua trees, turned into a pop-up land sales "
            "floor: low plastic tables covered with large unlabelled zoning maps and coloured plot pins, plain red banners "
            "tied between the trunks, a few folding chairs, an aluminium tea kettle and glasses left among the paperwork."
        ),
    ),
    "tram_hanh_chinh_so": Place(
        _V,
        (
            "A modern glass self-service kiosk with a glowing blank touchscreen standing in the brick yard of the village "
            "communal house, its red-tiled roof behind it, a queue rail made of bamboo poles, a poster with only a square "
            "black-and-white code pattern, giant ancient sua trees framing the yard."
        ),
    ),
    "tram_carbon_vuon_cau": Place(
        _V,
        (
            "A quiet village areca palm garden with tall slender trunks in rows, metal air sensors on thin poles, small "
            "solar panels and thin cables strapped to the palms, a plain green sign board, a lime-washed house and the "
            "crowns of giant ancient sua trees beyond the garden wall."
        ),
    ),
    "biet_phu_cau_vu": Place(
        _E,
        (
            "A showy garden villa just outside the village: a high wall with an open iron gate, a koi pond with stone "
            "edging, a carved dark-wood gazebo with a tea table, a polished black sedan on the paved drive, clipped "
            f"ornamental trees, and rising just beyond the wall {GROVE}."
        ),
    ),
    "nha_tro_tam_bay": Place(
        _E,
        (
            "A modest rented family house with a corrugated tin roof in a tiny alley: a bamboo trellis heavy with green "
            "gourds, an old motorbike, plastic basins, school clothes on a line, a warm yellow bulb glowing in the open "
            f"doorway, and over the roof the tops of {GROVE}."
        ),
    ),
    "quan_com_chi_bay": Place(
        _E,
        (
            "A homely roadside rice eatery with an open front: stainless steel trays of braised dishes in a glass counter, "
            "a big steaming pot of soup, low plastic stools and folding tables, a ceiling fan, warm evening light, and "
            f"across the lane {GROVE} against the dusk sky."
        ),
    ),
    "day_tro_cong_nhan": Place(
        _E,
        (
            "A deep narrow alley between two long rows of workers' rented rooms: identical painted doors, laundry strung "
            "overhead, old motorbikes leaning on the walls, buckets and small gas stoves outside the doors, and at the far "
            "end of the alley a single old bare sua tree with a very thick gnarled trunk."
        ),
    ),
    "bai_dat_phan_lo_tam_ky": Place(
        _E,
        (
            "An overgrown subdivided lot at the edge of town: rows of short concrete marker posts in tall wild grass, "
            "unfinished gravel roads, a torn faded billboard frame flapping in the evening wind, grazing ground puddles, "
            f"{GROVE} along one side and the river bank on the other."
        ),
    ),
    "cau_noi_huong_tra_hong_lu": Place(
        _B,
        (
            f"Seen from the grassy earthen river bank at a side angle at sunset: {BRIDGE}, stretching across a wide "
            "natural river branch between two neighbourhoods, a few flickering street lamps on the deck, thin evening "
            f"mist on the water, on the near bank {GROVE}, on the far bank banana clumps and low new roofs."
        ),
    ),
    "ben_cat_ven_song": Place(
        _B,
        (
            "A dusty riverside sand and building-material yard: high cones of yellow sand and gravel, dump trucks, a small "
            "crane, a tin site office, a moored sand barge, and upstream "
            f"{BRIDGE} with {GROVE} across the water."
        ),
    ),
    "tiem_cam_do_quan_thi": Place(
        _B,
        (
            "A night-time pawn and quick-loan shop on the road at the foot of the old river bridge: a bright neon-framed "
            "shopfront with a blank light box, a thick glass counter with steel bars, rows of pawned motorbikes, wet "
            f"asphalt reflecting pink and green light, {BRIDGE} behind and the dark outline of {GROVE} across the river."
        ),
    ),
    "san_khau_tu_thien_lang_tren": Place(
        _B,
        (
            "An outdoor charity fair stage in a riverside field of the upper village: plain bright banners, a tall pile of "
            "wrapped gift boxes, rows of red plastic chairs, camera tripods and soft boxes, festive bunting, "
            f"{RIVER} behind the stage with {GROVE} on the far bank."
        ),
    ),
    "biet_phu_hong_lu": Place(
        _I,
        (
            "The stately reception hall of a riverside mansion mixing old ironwood and modern design: a long carved wooden "
            "tea table with a ceramic tea set, high-backed chairs, wooden lattice screens, a floor-to-ceiling window over "
            f"a koi pond and {RIVER}, with {GROVE} small on the opposite bank, solemn low light."
        ),
    ),
    "khu_hanh_chinh_do_thi": Place(
        _C,
        (
            "The long open colonnade of a government administration building: polished pale stone floor, heavy brown wooden "
            "office doors with blank name plates, tall stacks of paper files on benches, cold fluorescent tubes, arches "
            "opening onto a courtyard with young trees and one old bare sua tree with a very thick gnarled trunk."
        ),
    ),
    "cong_truong_chuyen": Place(
        _C,
        (
            "The grand modern gate of an elite high school on a new city street: a blank electronic banner board glowing in "
            "colour, shiny sedans parked beside old bicycles, a guard booth, young flame trees, "
            "old bare sua trees with very thick gnarled trunks left standing between the low new school buildings."
        ),
    ),
    "ca_phe_san_thuong": Place(
        _C,
        (
            "A rooftop cafe terrace at golden hour: rattan chairs, small round tables with iced coffee glasses, potted "
            f"palms, a glass parapet, a wide view over a quiet small town of two-storey red-tiled roofs, {RIVER} crossed by "
            f"{BRIDGE}, and the bare grey crowns of the old sua grove beside the water."
        ),
    ),
    "tiem_cam_do_vay_nhanh": Place(
        _C,
        (
            "The street front of a pawn and instant-loan shop at dusk: blinking neon tubes around a blank sign, walls "
            "plastered with plain coloured flyers, heavy steel bars in front of the cashier window, parked motorbikes on "
            "the pavement, and at the end of the street a lone old bare sua tree with a very thick gnarled trunk."
        ),
    ),
    "trung_tam_tai_chinh": Place(
        _I,
        (
            "The soaring futuristic lobby of a financial centre: polished white stone, tall glass walls looking out to the sea "
            "and the river mouth, long ticker panels showing only glowing green and red lines, sparse designer seating, "
            "extreme minimalism."
        ),
    ),
    "sanh_chung_cu_cao_cap": Place(
        _I,
        (
            "The marble lobby of an upscale apartment block next to the village: glossy floor, security turnstiles, "
            "trimmed indoor plants, a reception desk, and through a huge glass wall a direct view down onto green bamboo "
            f"hedges and {GROVE}."
        ),
    ),
    "phong_vip_huong_bien": Place(
        _I,
        (
            "A dim private dining room of a seafood restaurant: a large round table with a rotating glass tray loaded with "
            "seafood and bottles, padded chairs, drawn dark red velvet curtains, a wall painting of fishing boats at sea, "
            "warm amber pendant light."
        ),
    ),
    "hoi_truong_toa_dam": Place(
        _I,
        (
            "A large business seminar hall: a stage bathed in spotlights, a huge screen showing an abstract golden rising "
            "arrow, a glossy speaker podium with a microphone, rows of covered chairs, coloured stage haze."
        ),
    ),
    "phong_hop_tinh_gon": Place(
        _I,
        (
            "A tense meeting room: one long table with clearly fewer chairs than places around it, a whiteboard crowded "
            "with boxes and tangled arrows and no words, paper folders, water bottles, half-closed blinds throwing striped "
            "light."
        ),
    ),
    "phong_thanh_tra_kin": Place(
        _I,
        (
            "A bare cold inspection room: one hanging bulb lighting a steel table, two plain metal chairs facing each "
            "other, a thick stack of files tied with red string and sealed, grey walls, hard dramatic shadows."
        ),
    ),
    "dai_loa_phuong": Place(
        _I,
        (
            "A bright local television studio: a glossy news desk with two microphones, a large LED backdrop showing an "
            "abstract blue city map graphic, studio cameras on pedestals, light panels on a ceiling grid, and an old grey "
            "village horn loudspeaker displayed on a stand beside the desk."
        ),
    ),
    "trung_tam_du_lieu_ngam": Place(
        _I,
        (
            "An underground data centre: two long rows of server racks with blue status lights, a cold raised floor, cable "
            "trays, and in the middle a floating three-dimensional hologram map of the town showing a winding river, "
            "a bridge and a green grove of trees."
        ),
    ),
}

# Which places a character can walk between in one cut: (a, b) share a lane, a bank, a view or a doorway.
LINKS: tuple[tuple[str, str], ...] = (
    ("quan_tra_da_dau_ngo", "tap_hoa_ba_tam"),
    ("quan_tra_da_dau_ngo", "cong_lang_bang_tin"),
    ("quan_tra_da_dau_ngo", "san_bds_goc_da"),
    ("tap_hoa_ba_tam", "cho_sang_huong_tra"),
    ("tap_hoa_ba_tam", "kho_livestream_be_na"),
    ("cong_lang_bang_tin", "san_dinh_lang"),
    ("cong_lang_bang_tin", "quan_nhau_ven_song"),
    ("san_dinh_lang", "tram_hanh_chinh_so"),
    ("cho_sang_huong_tra", "quan_mi_quang_com_ga"),
    ("cho_sang_huong_tra", "quan_cafe_vong"),
    ("kho_livestream_be_na", "xuong_han_cu_ti"),
    ("xuong_han_cu_ti", "vuon_rau_thay_hung"),
    ("vuon_rau_thay_hung", "tram_carbon_vuon_cau"),
    ("quan_cafe_vong", "quan_karaoke_xom"),
    ("quan_nhau_ven_song", "ben_song_tam_ky"),
    ("ben_song_tam_ky", "bai_dat_quy_hoach_bo_de"),
    ("bai_dat_quy_hoach_bo_de", "bai_dat_phan_lo_tam_ky"),
    ("bai_dat_phan_lo_tam_ky", "biet_phu_cau_vu"),
    ("vuon_rau_thay_hung", "nha_tro_tam_bay"),
    ("nha_tro_tam_bay", "quan_com_chi_bay"),
    ("quan_com_chi_bay", "day_tro_cong_nhan"),
    ("ben_song_tam_ky", "cau_noi_huong_tra_hong_lu"),
    ("cau_noi_huong_tra_hong_lu", "ben_cat_ven_song"),
    ("cau_noi_huong_tra_hong_lu", "tiem_cam_do_quan_thi"),
    ("cau_noi_huong_tra_hong_lu", "san_khau_tu_thien_lang_tren"),
    ("cau_noi_huong_tra_hong_lu", "biet_phu_hong_lu"),
    ("cau_noi_huong_tra_hong_lu", "khu_hanh_chinh_do_thi"),
    ("day_tro_cong_nhan", "tiem_cam_do_vay_nhanh"),
    ("tiem_cam_do_vay_nhanh", "cong_truong_chuyen"),
    ("cong_truong_chuyen", "sanh_chung_cu_cao_cap"),
    ("sanh_chung_cu_cao_cap", "ca_phe_san_thuong"),
    ("ca_phe_san_thuong", "trung_tam_tai_chinh"),
    ("trung_tam_tai_chinh", "trung_tam_du_lieu_ngam"),
    ("khu_hanh_chinh_do_thi", "phong_hop_tinh_gon"),
    ("khu_hanh_chinh_do_thi", "phong_thanh_tra_kin"),
    ("khu_hanh_chinh_do_thi", "dai_loa_phuong"),
    ("khu_hanh_chinh_do_thi", "hoi_truong_toa_dam"),
    ("hoi_truong_toa_dam", "phong_vip_huong_bien"),
)


def zone_of(location_id: str) -> str:
    """Locations without an entry here are the original village places."""
    place = PLACES.get(location_id)
    return place.zone if place else _V


def map_markdown(names: dict[str, str]) -> str:
    """The human-readable map (`docs/story/tam-ky-map.md`), generated so it cannot drift from the code."""
    lines = [
        "# Bản đồ không gian Tam Kỳ trong phim",
        "",
        "> Sinh từ `engines/tam_ky_map.py`, không sửa tay. Đây là địa lý hư cấu của phim, lấy cảm hứng từ Tam Kỳ.",
        "",
        "Điểm mốc nối các vùng: lùm sưa cổ thụ gốc to của làng Hương Trà, sông Tam Kỳ và cầu bê tông phẳng; đô thị "
        "là thị xã tỉnh lẻ nhà thấp tầng. Khi chuyển cảnh, ưu tiên đi theo các cặp liền kề bên dưới hoặc mở cảnh mới "
        "bằng một góc rộng có điểm mốc.",
    ]
    for key, zone in ZONES.items():
        lines += ["", f"## {zone.title}", "", "| Bối cảnh | Mã | Đi liền với |", "|---|---|---|"]
        for loc_id in names:
            if zone_of(loc_id) != key:
                continue
            near = sorted({b for a, b in LINKS if a == loc_id} | {a for a, b in LINKS if b == loc_id})
            lines.append(f"| {names[loc_id]} | `{loc_id}` | {', '.join(names[n] for n in near)} |")
    return "\n".join(lines) + "\n"
