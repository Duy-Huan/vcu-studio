"""Cast and location descriptions used to turn a story line into a storyboard shot (English prompts for the image model).

The ten core characters and eight locations are written by hand (measured prompt lessons: spell out the location, say the
head is an animal's and "absolutely not a human", keep the clothes of the character picture). Anything else falls back to the
world bible."""

from __future__ import annotations

SAME = ", wearing exactly the same clothes as in its picture"
DESCRIPTIONS: dict[str, tuple[str, str]] = {
    "be_na": (
        "white cat",
        "the white cat of Picture {n} (a chubby white British Shorthair cat with a round furry cat head, small ears, whiskers and a tail, absolutely not a human)",
    ),
    "meo_muop": (
        "orange tabby cat",
        "the orange tabby cat of Picture {n} (a cat with a furry orange striped cat head, small pointed ears, whiskers and a tail, absolutely not a human)",
    ),
    "ba_tam": (
        "Corgi dog",
        "the Corgi dog of Picture {n} (a chubby orange-and-white furry dog head, big pointed dog ears, a tail, absolutely not a human)",
    ),
    "den_dat_dai": (
        "black dog",
        "the black dog of Picture {n} (a dog with a furry black dog head, slicked-back hair, long dog muzzle, black dog nose, dog ears, sunglasses and a tail, absolutely not a human)",
    ),
    "cau_vang": (
        "Chihuahua",
        "the Chihuahua of Picture {n} (a dog with a furry tan dog head, long dog muzzle, black dog nose, huge pointed dog ears and a tail, absolutely not a human and not a boy)",
    ),
    "cu_ti": (
        "yellow dog",
        "the yellow dog of Picture {n} (a lean dog with a furry yellow dog head, long dog muzzle, black dog nose, dog ears and a tail, absolutely not a human)",
    ),
    "thay_giao_hung": (
        "Siamese cat",
        "the Siamese cat of Picture {n} (a lean cat with a cream furry cat head, dark brown face mask, small pointed ears, whiskers, round wire-rimmed glasses and a tail, absolutely not a human)",
    ),
    "anh_ba_shiper": (
        "Husky dog",
        "the Husky dog of Picture {n} (a dog with a furry grey-and-white dog head, erect pointed ears, long dog muzzle and a tail, absolutely not a human)",
    ),
    "chi_dau": (
        "Calico cat",
        "the Calico cat of Picture {n} (a young cat with a furry cat head, small pointed ears, whiskers and a tail, absolutely not a human)",
    ),
    "bac_truong_thon": (
        "Pug dog",
        "the Pug dog of Picture {n} (a senior Pug with a wrinkled flat-faced furry dog head, floppy dog ears, reading glasses, a tail, absolutely not a human)",
    ),
}
NAMES: dict[str, list[str]] = {
    "be_na": ["Be Na"],
    "meo_muop": ["Meo Muop"],
    "ba_tam": ["Ba Tam"],
    "den_dat_dai": ["Den Dat Dai", "Den"],
    "cau_vang": ["Cau Vang"],
    "cu_ti": ["Cu Ti"],
    "thay_giao_hung": ["Thay Giao Hung", "Thay Hung"],
    "anh_ba_shiper": ["Anh Ba Shiper", "Ba Shiper", "Shiper"],
    "chi_dau": ["Chi Dau"],
    "bac_truong_thon": ["Bac Truong Thon"],
}
LOCATIONS: dict[str, str] = {
    "quan_tra_da_dau_ngo": "Outdoors at a village tea stall: a huge old tree trunk, a low wooden tea table with a steel kettle and glasses of iced tea, red and blue plastic stools on bare sandy ground, a dark wooden house with a tiled roof behind, colourful bunting on a wire. ",
    "cong_lang_bang_tin": "Outdoors at a village gate: a red arch over a paved lane between two white gate pillars, a wooden-framed notice board on the right pillar, a grey loudspeaker on the left pillar, bare old trees, a banana plant and a roadside drain. ",
    "kho_livestream_be_na": "Indoors in a small livestream warehouse: a dim room with a wooden beam ceiling, stacked cardboard boxes, a ring light on a tripod, yellow walls, a green wooden door open to a garden with a tiled house. ",
    "bai_dat_quy_hoach_bo_de": "Outdoors on a riverside embankment lot: a stone-lined bank of a calm canal, huge old bare trees with buttress roots, red-and-white striped survey stakes in the grass, coconut palms, small yellow houses and a wooden boat on the water. ",
    "cho_sang_huong_tra": "Outdoors at a village morning market lane: a dirt lane between low old shops with orange awnings, wooden tables of fresh vegetables and baskets, parked scooters, huge old bare trees arching overhead. ",
    "ben_song_tam_ky": "Outdoors at a village river landing: a calm green canal lined with wooden rowing boats, a stone-and-dirt bank, huge old trees, tiled-roof houses with yellow walls and an old arched bridge in the distance. ",
    "xuong_han_cu_ti": "Outdoors in front of a village welding workshop: a yellow single-storey house with teal doors and a corrugated roof, a wooden workbench with a red welding machine, stacked iron rods, a gas cylinder, a huge old bare tree and a banana plant by a dirt lane. ",
    "san_dinh_lang": "Outdoors in a village communal-house courtyard: a red-brick paved yard, a long covered veranda with red wooden pillars and white plastic chairs, a tiled curved roof, a red flag on a pole, huge old trees. ",
}
