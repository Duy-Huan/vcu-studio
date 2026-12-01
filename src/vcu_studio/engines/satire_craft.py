"""The director's craft as tools: satire analysis, story planning, dialogue guide, script review, shot actions.

The channel tells sharp social satire built on OFFICIAL Vietnamese news, through the village of Vườn Cừa. The
knowledge that used to live only in the vcu-director skill (prose) is data here, with machine checks, so any agent
(Claude, Antigravity, Codex) calling the MCP tools gets the same quality bar:

- satirise social phenomena (sĩ diện, sốt đất, lừa đảo online, thủ tục...), never a real individual;
- every episode keeps its official news source and the fact it rests on; no invented numbers;
- forbidden topics (top-level politics, religion, ethnicity, military/sovereignty, deadly disasters...) are blocked,
  in line with Vietnamese law (Luật An ninh mạng 2018, Nghị định 147/2024) and TikTok community guidelines.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel

from vcu_studio.core.models import Character
from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines.news_scraper import NewsItem, is_official

FORBIDDEN: dict[str, tuple[str, ...]] = {
    "chính trị cấp cao": (
        "tổng bí thư",
        "chủ tịch nước",
        "thủ tướng",
        "bộ chính trị",
        "trung ương đảng",
        "đảng viên",
        "chủ tịch quốc hội",
    ),
    "quân sự / chủ quyền": ("quân đội", "biển đông", "hoàng sa", "trường sa", "chiến tranh", "biên giới"),
    "tôn giáo": ("tôn giáo", "chùa", "nhà thờ", "phật giáo", "công giáo", "thánh đường"),
    "dân tộc / vùng miền": ("dân tộc thiểu số", "kỳ thị vùng miền", "phân biệt chủng tộc"),
    "thảm họa / có người chết": ("thiệt mạng", "tử vong", "tự tử", "thi thể", "khủng bố", "thảm sát"),
    "tội phạm nghiêm trọng": ("giết", "hiếp dâm", "ma túy", "bắt cóc", "xâm hại trẻ em"),
}


class Phenomenon(BaseModel):
    id: str
    name: str
    keywords: tuple[str, ...]
    paradox: str
    cast: tuple[str, ...]
    location: str


PHENOMENA: tuple[Phenomenon, ...] = (
    Phenomenon(
        id="sot_dat",
        name="Sốt đất ảo",
        keywords=("sốt đất", "bất động sản", "giá đất", "quy hoạch", "đền bù", "phân lô"),
        paradox="Cả xóm thành tỷ phú trên giấy nhưng vẫn mua chịu gói mì ở tiệm",
        cast=("den_dat_dai", "bac_truong_thon", "cau_vang"),
        location="bai_dat_quy_hoach_bo_de",
    ),
    Phenomenon(
        id="lua_dao_online",
        name="Lừa đảo online",
        keywords=("lừa đảo", "chiếm đoạt", "app đầu tư", "chuyển khoản", "giả danh", "link lạ"),
        paradox="Người cẩn thận từng đồng lẻ lại chuyển cả trăm triệu cho người lạ hứa lãi gấp đôi",
        cast=("ba_tam", "be_na", "anh_ba_shiper"),
        location="tap_hoa_ba_tam",
    ),
    Phenomenon(
        id="gia_vang",
        name="Cơn sốt vàng",
        keywords=("giá vàng", "vàng miếng", "vàng nhẫn", "tích trữ"),
        paradox="Xếp hàng từ 4 giờ sáng để mua vàng 'giữ giá' rồi bán lỗ ngay buổi chiều",
        cast=("cau_vang", "meo_muop", "ba_tam"),
        location="quan_tra_da_dau_ngo",
    ),
    Phenomenon(
        id="song_ao",
        name="Sống ảo, livestream",
        keywords=("livestream", "tiktok", "mạng xã hội", "trend", "kol", "influencer", "câu view"),
        paradox="Khoe cuộc sống giàu sang trên mạng bằng đồ đi mượn của cả xóm",
        cast=("be_na", "cu_ti", "meo_muop"),
        location="kho_livestream_be_na",
    ),
    Phenomenon(
        id="thu_tuc",
        name="Thủ tục rườm rà",
        keywords=("thủ tục", "hành chính", "giấy tờ", "con dấu", "công chứng", "chứng thực"),
        paradox="Muốn chứng minh mình còn sống phải xin đủ năm con dấu",
        cast=("bac_truong_thon", "chi_dau", "cu_ti"),
        location="cong_lang_bang_tin",
    ),
    Phenomenon(
        id="giao_duc",
        name="Bệnh thành tích học đường",
        keywords=("học thêm", "thi cử", "điểm số", "giáo dục", "học sinh", "thành tích"),
        paradox="Học sinh giỏi toàn trường nhưng không biết tự nấu gói mì",
        cast=("thay_giao_hung", "cu_ti", "chi_dau"),
        location="vuon_rau_thay_hung",
    ),
    Phenomenon(
        id="cong_nghe",
        name="Ảo tưởng công nghệ",
        keywords=("trí tuệ nhân tạo", "chuyển đổi số", "công nghệ", "ứng dụng", "robot"),
        paradox="Cả làng 'chuyển đổi số' nhưng mật khẩu wifi vẫn là 12345678",
        cast=("thay_giao_hung", "anh_ba_shiper", "bac_truong_thon"),
        location="quan_cafe_vong",
    ),
    Phenomenon(
        id="gia_ca",
        name="Vật giá leo thang",
        keywords=("giá xăng", "giá điện", "lạm phát", "tăng giá", "giá cả", "lương"),
        paradox="Lương tăng 5% thì giá tô mì Quảng tăng 30%",
        cast=("chi_dau", "cau_vang", "meo_muop"),
        location="quan_mi_quang_com_ga",
    ),
    Phenomenon(
        id="nong_san",
        name="Giải cứu nông sản",
        keywords=("nông sản", "giải cứu", "được mùa mất giá", "thương lái", "xuất khẩu"),
        paradox="Được mùa thì mất giá, mất mùa thì được giá mà không có hàng",
        cast=("cu_ti", "chi_dau", "thay_giao_hung"),
        location="cho_sang_huong_tra",
    ),
    Phenomenon(
        id="nhau_nhet",
        name="Văn hóa nhậu",
        keywords=("rượu bia", "nồng độ cồn", "nhậu", "say xỉn"),
        paradox="Nhậu để 'bàn chuyện lớn' mà sáng ra không ai nhớ đã bàn gì",
        cast=("cau_vang", "den_dat_dai", "anh_ba_shiper"),
        location="quan_nhau_ven_song",
    ),
    Phenomenon(
        id="si_dien",
        name="Sĩ diện xóm làng",
        keywords=(),
        paradox="Thà nợ cả xóm chứ không chịu thua kém hàng xóm",
        cast=("cau_vang", "meo_muop", "ba_tam"),
        location="quan_tra_da_dau_ngo",
    ),
)
FALLBACK = PHENOMENA[-1]

DEVICES: tuple[str, ...] = (
    "Phóng đại đến phi lý: đẩy hiện tượng thật lên một nấc cho lộ bản chất",
    "Đảo ngược logic: nhân vật nói nghiêm túc điều ngược đời như lẽ đương nhiên",
    "Ngôn ngữ hành chính cho chuyện vặt (và ngược lại)",
    "Nói một đằng làm một nẻo: lời khuyên của nhân vật bị chính hành động của họ vạch trần",
    "So sánh khập khiễng giữa chuyện quốc gia và chuyện trong xóm",
    "Bình thường hóa cái bất thường: cả xóm coi chuyện vô lý là chuyện thường ngày",
    "Cú phanh twist: sự thật phũ phàng lật ngược vị thế người đang lên mặt",
)
QUANG_WORDS: tuple[str, ...] = (
    "răng",
    "rứa",
    "mô",
    "tê",
    "ni",
    "chừ",
    "hỉ",
    "nghen",
    "mần",
    "chi",
    "ngó",
    "trốc",
    "mệ",
    "ri",
)
VOICES: dict[str, tuple[str, ...]] = {
    "cau_vang": ("Tui nói rồi mà, kinh tế vĩ mô hết á!", "Để tui phân tích cho nghe nè"),
    "meo_muop": ("Chốt đơn!", "Nói chung là... mua đi rồi tính"),
    "ba_tam": ("Ghi sổ nghen!", "Ting ting chưa mà đòi lấy hàng?"),
    "bac_truong_thon": ("Theo tinh thần văn bản...", "Đoàn kiểm tra sắp xuống, dọn lẹ!"),
    "anh_ba_shiper": ("Trên phố người ta đồn là...", "Giao hàng tận trốc nghen!"),
    "den_dat_dai": ("Tiền đền bù tui để mua nguyên dàn loa!", "Đất là vàng, mà vàng là... đất!"),
    "cu_ti": ("Dạ... tui hổng biết chi hết á", "Bé Na nói răng thì tui nghe rứa"),
    "thay_giao_hung": ("Cái ni gọi là mindset á bà con", "Theo lý thuyết thì phải lời chớ"),
    "be_na": ("Cả nhà ơi thả tim đi!", "Lên live liền nè!"),
    "chi_dau": ("Làm ăn phải đàng hoàng nghen", "Để chị lo, đừng nói ai"),
}
GESTURES: dict[str, str] = {
    "normal": "nói chuyện tự nhiên, tay khoa nhẹ theo lời, đầu gật gù",
    "happy": "cười tươi, vỗ tay hoặc vỗ vai người bên cạnh",
    "angry": "chống nạnh, chỉ tay, dậm chân",
    "shocked": "giật mình lùi lại, hai tay ôm đầu, mắt trợn tròn",
    "smug": "khoanh tay, hất cằm, cười nửa miệng",
    "sad": "cúi đầu, thở dài, vai xuôi xuống",
    "scared": "co rúm người, nấp sau đồ vật gần nhất",
    "laughing": "ôm bụng cười ngặt nghẽo, gập người",
    "thinking": "gãi đầu, đi qua đi lại, tay chống cằm",
    "whisper": "ghé sát tai người bên cạnh, nhìn quanh dè chừng",
}
PASS_SCORE = 70


def _text_has(text: str, keyword: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", text.lower()) is not None


def forbidden_topics(text: str) -> list[str]:
    return [cat for cat, words in FORBIDDEN.items() if any(_text_has(text, w) for w in words)]


# ------------------------------------------------------------------ analysis
class SatireAngle(BaseModel):
    phenomenon_id: str
    name: str
    paradox: str
    cast: list[str]
    location: str


class SatireAnalysis(BaseModel):
    news: NewsItem
    official: bool
    blocked: list[str]
    issues: list[str]
    angles: list[SatireAngle]
    devices: tuple[str, ...]
    ok: bool


def _angle(p: Phenomenon) -> SatireAngle:
    return SatireAngle(phenomenon_id=p.id, name=p.name, paradox=p.paradox, cast=list(p.cast), location=p.location)


def analyze_news(item: NewsItem) -> SatireAnalysis:
    """Turn an official news item into satire angles (social phenomenon + paradox + suggested cast/location)."""
    text = f"{item.title} {item.summary}"
    official, blocked = is_official(item.url), forbidden_topics(text)
    issues = (["NO_OFFICIAL_SOURCE"] if not official else []) + (["FORBIDDEN_TOPIC"] if blocked else [])
    hits = [p for p in PHENOMENA if any(_text_has(text, k) for k in p.keywords)]
    return SatireAnalysis(
        news=item,
        official=official,
        blocked=blocked,
        issues=issues,
        angles=[_angle(p) for p in hits or [FALLBACK]],
        devices=DEVICES,
        ok=not issues,
    )


# --------------------------------------------------------------------- story
class ActSpec(BaseModel):
    name: str
    start_sec: float
    end_sec: float
    word_budget: int


class ActPlan(ActSpec):
    beats: list[str]


class StoryPlan(BaseModel):
    logline: str
    phenomenon: str
    cast: list[str]
    location: str
    acts: list[ActPlan]
    sources: list[str]
    fact_basis_hint: str


def plan_story(
    analysis: SatireAnalysis, angle: SatireAngle, acts: list[ActSpec], pay_off: str | None, easter_eggs: list[str]
) -> StoryPlan:
    headline = analysis.news.title
    twist = [f"Lật mặt: {angle.paradox.lower()} — người lên mặt nhất hóa ra dính chưởng nặng nhất"]
    if pay_off:
        twist.append(f"Trả setup cũ ngay trong twist: {pay_off}")
    beats = {
        "hook": [f"Vào thẳng tin '{headline}' qua miệng một nhân vật, phản ứng bằng một câu gây sốc"],
        "banter": [
            f"Mỗi nhân vật một phe, đẩy hiện tượng '{angle.name}' lên phi lý dần (thủ pháp châm biếm)",
            "Chèn ≥ 1 Easter Egg: " + (", ".join(easter_eggs) if easter_eggs else "sổ nợ Bà Tám / sự kiện tập cũ"),
            "Dẫn đúng một con số/sự kiện từ bài báo gốc, không bịa số liệu",
        ],
        "twist": twist,
        "post_credit": ["Cài một setup mới (một món nợ, một bí mật, một lời hứa) cho tập sau"],
    }
    return StoryPlan(
        logline=f"Từ tin '{headline}', xóm Vườn Cừa vướng vào '{angle.name}': {angle.paradox}.",
        phenomenon=angle.name,
        cast=angle.cast,
        location=angle.location,
        acts=[ActPlan(**a.model_dump(), beats=beats.get(a.name, [])) for a in acts],
        sources=[analysis.news.url],
        fact_basis_hint="Ghi 1–2 câu sự thật lấy từ bài báo (con số, mốc thời gian) vào `fact_basis`.",
    )


# ------------------------------------------------------------------ dialogue
class VoiceGuide(BaseModel):
    id: str
    name: str
    role: str
    personality: str
    running_gag: str
    catchphrases: list[str]


class DialogueGuide(BaseModel):
    voices: list[VoiceGuide]
    quang_words: tuple[str, ...]
    rules: list[str]


def dialogue_guide(cast: list[Character]) -> DialogueGuide:
    return DialogueGuide(
        voices=[
            VoiceGuide(
                id=c.id,
                name=c.name,
                role=c.role,
                personality=c.personality,
                running_gag=c.running_gag,
                catchphrases=list(VOICES.get(c.id, ())),
            )
            for c in cast
        ],
        quang_words=QUANG_WORDS,
        rules=[
            "Ưu tiên tính hài hước kết hợp châm biếm trào phúng trực diện kiểu Số Đỏ / Chí Phèo (ẩn dụ dễ hiểu, ăn ngay); "
            "bám sát trend thời sự chính thống và neo chặt vào bối cảnh câu chuyện trong làng",
            "Hình ảnh điện ảnh (phim cốt truyện 3D): mỗi câu thoại và `beat` có `shot` riêng, hành động khớp hoàn cảnh; "
            "chuyển cảnh theo nội dung tập (cùng hoặc khác địa điểm), không ép số lần; không xếp hàng ngang",
            "Giọng Quảng Nam qua từ ngữ: dùng tự nhiên ≥ 3 từ địa phương (răng, rứa, mô, tê, chừ...) trong cả tập",
            "Câu ngắn, ≤ 25 từ, đối đáp nhanh; mỗi nhân vật giữ đúng tính cách và câu cửa miệng",
            "Châm biếm hiện tượng, không nêu tên người thật, không xúc phạm cá nhân hay vùng miền",
            "Số liệu chỉ lấy từ bài báo gốc; mọi chi tiết hư cấu phải rõ là chuyện trong xóm",
        ],
    )


# -------------------------------------------------------------------- review
class Check(BaseModel):
    code: str
    ok: bool
    points: int
    hint: str


class CraftReview(BaseModel):
    score: int
    passed: bool
    forbidden: list[str]
    checks: list[Check]


def review_script(script: EpisodeScript) -> CraftReview:
    """Score the satire craft of a script (0-100); a forbidden topic fails it whatever the score."""
    lines = script.ordered_lines()
    text = " ".join([script.title, script.topic, script.summary, *(line.text for _, line in lines)])
    spoken = {line.character_id for _, line in lines}
    quang = {w for w in QUANG_WORDS if _text_has(text, w)}
    rules: list[tuple[str, int, bool, str]] = [
        (
            "SOURCES_OFFICIAL",
            20,
            bool(script.sources) and all(is_official(u) for u in script.sources),
            "Thêm `sources` là link bài báo chính thống (VnExpress, Tuổi Trẻ, Thanh Niên, TTXVN, Nhân Dân, VTV...)",
        ),
        ("FACT_BASIS", 10, bool(script.fact_basis.strip()), "Ghi sự thật lấy từ bài báo vào `fact_basis`"),
        (
            "PHENOMENON",
            15,
            any(_text_has(text, k) for p in PHENOMENA for k in p.keywords),
            "Gọi rõ hiện tượng xã hội đang châm biếm (xem `analyze_news_for_satire`)",
        ),
        ("QUANG_DIALECT", 15, len(quang) >= 3, "Dùng ≥ 3 từ Quảng Nam khác nhau (răng, rứa, mô, chừ...)"),
        ("CAST_SPEAKS", 10, set(script.characters) <= spoken, "Mọi nhân vật trong `characters` phải có thoại"),
        ("EASTER_EGG", 10, bool(script.easter_eggs), "Nhắc ≥ 1 Easter Egg (sổ nợ / sự kiện tập cũ)"),
        (
            "TWIST",
            10,
            sum(len(line.text.split()) for line in script.twist) >= 15,
            "Twist cần ≥ 15 từ để lật ngược vị thế",
        ),
        ("SETUP", 10, bool(script.new_setup_characters), "Post-credit phải cài setup mới có nhân vật cụ thể"),
    ]
    checks = [Check(code=c, ok=ok, points=pts if ok else 0, hint="" if ok else hint) for c, pts, ok, hint in rules]
    score = sum(c.points for c in checks)
    blocked = forbidden_topics(text)
    return CraftReview(score=score, passed=score >= PASS_SCORE and not blocked, forbidden=blocked, checks=checks)


# ------------------------------------------------------------------- actions
Camera = Literal["wide", "closeup", "cutaway+closeup"]


class LineAction(BaseModel):
    index: int
    layer: str
    character_id: str
    emotion: str
    action: str
    camera: Camera


def plan_actions(script: EpisodeScript) -> list[LineAction]:
    """Body action (for image-to-video) and camera for every line, matching the shot director's cutting rules."""
    out: list[LineAction] = []
    previous = ""
    for i, (layer, line) in enumerate(script.ordered_lines()):
        camera: Camera = "wide" if i == 0 else "closeup"
        if i > 1 and layer != previous:
            camera = "cutaway+closeup"
        out.append(
            LineAction(
                index=i,
                layer=layer,
                character_id=line.character_id,
                emotion=line.emotion,
                action=line.action or GESTURES.get(line.emotion, GESTURES["normal"]),
                camera=camera,
            )
        )
        previous = layer
    return out
