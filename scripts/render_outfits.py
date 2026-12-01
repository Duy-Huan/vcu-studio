"""Real outfits for every locked character: Qwen-Image-Edit dresses the locked master, keeping face, body and pose.

Pictures go to assets/wardrobe/outfits/<character>/<style>.png; existing ones are skipped.
`--ids a,b` limits the characters, `--count` only reports what is missing.
"""

import io
import sys
import zlib
from pathlib import Path

from PIL import Image

from vcu_studio.core.voice_profiles import DEFAULT_PROFILES, HOAI
from vcu_studio.engines import character_model as cm
from vcu_studio.engines import storyboard as sb
from vcu_studio.engines import talk_video as tv
from vcu_studio.engines.image_gen import CameraModels, HttpxClient

# {top}, {bottom} and {shoes} follow the character's gender: a shared "trousers or skirt" put a skirt on a man.
OUTFITS = {
    "home": "comfortable clothes for relaxing at home in a Vietnamese village: a soft thin {top}, loose {bottom} and "
    "simple house sandals",
    "casual": "a neat weekend going-out outfit for coffee or the market: a casual {top}, well-fitting {bottom} and "
    "casual {shoes}",
    "work": "practical work clothes that match the character's job: a sturdy work {top} with rolled sleeves, sturdy work "
    "{bottom} and closed work shoes",
    "formal": "a formal outfit for an important meeting: a well-fitted tailored jacket over a collared {top}, tailored "
    "{bottom} and polished {shoes}",
    "festival": "a Vietnamese traditional festival outfit: a silk ao dai tunic with a standing collar and subtle woven "
    "patterns, loose silk trousers and cloth shoes",
    "rain": "Vietnamese rainy season clothes: a knee-length glossy plastic raincoat with the hood down, worn closed, "
    "and rubber boots",
}
WARDROBE_WORDS = {
    "man": {"top": "men's shirt", "bottom": "men's long trousers", "shoes": "men's shoes"},
    "woman": {"top": "women's blouse", "bottom": "women's trousers or long skirt", "shoes": "women's shoes"},
}
# Personal taste, so the same occasion looks different on every character.
TASTE = {
    "cau_vang": "solid white, indigo and mustard colours, simple and cheap but a little showing off",
    "meo_muop": "olive green, khaki and rust colours, loose and young",
    "ba_tam": "warm floral cotton prints in cream, rose and brown, roomy and motherly",
    "bac_truong_thon": "sober beige, grey and army green, old-fashioned and tidy like a village official",
    "anh_ba_shiper": "sporty green and orange, many pockets, practical for riding a motorbike all day",
    "den_dat_dai": "flashy black, gold and wine red, tight showy fake-luxury taste of a new-money man",
    "cu_ti": "denim blue, grey and red check, rugged and simple like a welder",
    "thay_giao_hung": "pale blue, white and tan, modest scholarly style",
    "be_na": "pastel pink, mint and lilac, cute trendy Gen Z style with ruffles and bows",
    "chi_dau": "light blue, navy and white, crisp and disciplined youth-union style",
    "tam_coi": "solid cream, brown and grey, neat and frugal",
    "bay_lanh": "lively floral prints in red, green and yellow, thrifty and practical",
    "be_bi": "bright yellow, red and sky blue children's clothes with playful shapes",
    "cau_vu": "charcoal, deep forest green and black, quiet expensive taste without logos",
    "ong_cao_quy_hoach": "slate grey, silver and navy, stiff careful bureaucrat style",
    "ong_trau_mong": "dark brown, white and olive, roomy clothes for a big heavy body",
    "ong_tac_ke": "pale green, cream and light grey, bland clothes that blend into any crowd",
    "ong_bec_gie_nghiem": "black, dark navy and gunmetal, sharp strict uniform-like cuts without badges",
    "cu_ho_gia": "plain olive green, khaki and dark brown, austere old soldier style without jewelry",
    "ba_cong_do": "vivid red, teal and gold, glamorous television presenter style",
    "ong_cu_meo": "dark charcoal, deep purple and grey, buttoned-up secretive clerk style",
    "cau_am_poodle": "oversized cream, lemon yellow and black streetwear, rich kid trends",
    "khi_kinh_can": "white, navy and light grey, very neat young graduate style",
    "sao_may_40": "white, cyan and chrome shell-like garments with glowing cyan accents, futuristic",
    "mr_meo_anh": "navy, burgundy and silver grey, overly polished overseas-banker style with a silk pocket square",
    "ech_xanh_carbon": "leaf green, sand and high-visibility yellow, eco field inspector style",
    "lao_hac_den": "black and dark grey silk, old-time tycoon style",
    "thu_ky_meo_xiem": "navy, ivory and charcoal, minimal elegant office style",
    "ba_thanh_tra_cho_san": "charcoal, black and deep brown, severe minimal investigator style",
    "chuyen_vien_lua": "plain white, tan and brown, humble low-level clerk style",
    "chuot_tui_cong_nhan": "solid industrial blue, grey and orange, factory worker style",
    "bo_cap_tin_dung": "loud floral orange, purple and black with fake gold, loan shark style",
    "meo_munchkin": "white, navy and pink schoolgirl and anime fan style",
    "tien_si_bach_tuoc": "purple, black and electric blue, relaxed tech genius style",
    "ong_quan": "black, deep maroon and dark bronze silk, dignified old patriarch style",
    "cau_hai": "black, blood red and grey slim cuts with a flashy gold watch, hot-headed young boss style",
    "lao_luong": "ash grey, dark blue and ivory three-piece taste, careful old advisor style",
    "bao_ngao": "black, neon green and ripped denim with a chunky chain, goofy street style",
    "tuan_seo": "black, camouflage green and grey, big tough street style that fits a bulky body",
    "ba_lan": "cream, pale lavender and jade silk with pearls, graceful wealthy lady style",
}
KEEP = (
    "Keep it exactly the same animal character as Picture 1: same head, face, fur or feather colours and markings, "
    "same species and eyes. The whole head, face and hair stay pixel for pixel as in Picture 1, with no new accessories on the head or face. Same body shape, height and standing pose, same framing with "
    "the whole body visible, same plain light grey studio background and lighting. It stays an animal, absolutely not a "
    "human. Both paws are empty. No text and no logos on the clothes."
)


def outfit_of(character_id: str, style: str) -> str:
    voice = DEFAULT_PROFILES[character_id].edge_voice
    return OUTFITS[style].format(**WARDROBE_WORDS["woman" if voice == HOAI else "man"])


def main(argv: list[str]) -> None:
    root = Path(".")
    ids = sorted(cm.load_locks(root))
    if "--ids" in argv:
        wanted = argv[argv.index("--ids") + 1].split(",")
        ids = [i for i in ids if i in wanted]
    todo = [
        (cid, style, root / "assets" / "wardrobe" / "outfits" / cid / f"{style}.png")
        for cid in ids
        for style in OUTFITS
    ]
    missing = [t for t in todo if not t[2].exists()]
    print(f"outfits: {len(todo)} pictures of {len(ids)} locked characters, {len(missing)} missing", flush=True)
    if "--count" in argv or not missing:
        return
    client = tv.ComfyVideoClient("http://127.0.0.1:8188", HttpxClient())
    failed = 0
    for number, (cid, style, out) in enumerate(missing, 1):
        master = root / cm.master_path(cid)
        try:
            cm.verify_lock(root, cid)
            name = client.upload(master, f"outfit_{cid}.png")
            prompt = (
                f"Edit Picture 1: change only the clothes. Dress the character in {outfit_of(cid, style)}. "
                f"The clothes follow this personal taste: {TASTE[cid]}. The fabric is clean with even solid colours or tidy "
                f"woven patterns. {KEEP}"
            )
            seed = zlib.crc32(f"{cid}/{style}".encode())
            data = client.run(sb.keyframe_workflow([name], prompt, seed, CameraModels()))
            out.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(master) as original:
                size = original.size
            Image.open(io.BytesIO(data)).convert("RGB").resize(size, Image.Resampling.LANCZOS).save(out)
            print(f"{number}/{len(missing)} {out}", flush=True)
        except Exception as exc:  # one failed picture must not stop an unattended batch
            failed += 1
            print(f"{number}/{len(missing)} FAILED {cid}/{style}: {exc}", flush=True)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
