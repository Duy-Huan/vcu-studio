from pathlib import Path

from PIL import Image, ImageDraw

from vcu_studio.engines.sign_painter import find_board, paint_sign

FONT = ["/nonexistent.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
BOARD = (300, 1000, 780, 1150)
BOARD_RED = (180, 25, 30)


def _scene(path: Path, board: bool = True) -> Path:
    img = Image.new("RGB", (1080, 1920), (150, 150, 145))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 1700, 1080, 1920), fill=(158, 156, 140))  # pale concrete lane: not yellow lettering
    d.rectangle((0, 1880, 1080, 1920), fill=(170, 40, 30))  # red-brown strip on the bottom edge: not a board
    d.rectangle((0, 200, 1080, 260), fill=(190, 30, 30))  # wide red banner without letters: not the name board
    for x in range(40, 1040, 120):  # red bunting flags: small, must not be mistaken for the name board
        d.polygon([(x, 600), (x + 40, 600), (x + 20, 640)], fill=(200, 30, 30))
    if board:
        d.rectangle(BOARD, fill=BOARD_RED)
        d.text((380, 1050), "HONG TRA", fill=(250, 215, 20))  # garbled AI lettering
        for x in range(330, 760, 9):
            d.rectangle((x, 1040, x + 4, 1110), fill=(245, 205, 30))
    img.save(path)
    return path


def test_find_board_ignores_small_red_flags(tmp_path: Path) -> None:
    box = find_board(Image.open(_scene(tmp_path / "s.png")))
    assert box is not None
    x0, y0, x1, y1 = box
    assert abs(x0 - BOARD[0]) <= 4 and abs(x1 - BOARD[2]) <= 4 and abs(y0 - BOARD[1]) <= 4 and abs(y1 - BOARD[3]) <= 4
    assert find_board(Image.open(_scene(tmp_path / "n.png", board=False))) is None


def test_paint_sign_replaces_the_lettering(tmp_path: Path) -> None:
    path = _scene(tmp_path / "s.png")
    box = paint_sign(path, "HƯƠNG TRÀ", FONT)
    assert box is not None
    img = Image.open(path).convert("RGB")
    assert img.size == (1080, 1920)
    assert img.getpixel((334, 1060)) == BOARD_RED  # an old yellow stripe near the left edge is painted over
    text_box = Image.eval(img.crop(box), lambda v: v).point(lambda v: 255 if v > 200 else 0).split()[1].getbbox()
    assert text_box is not None  # new yellow lettering exists inside the board
    centre = (text_box[0] + text_box[2]) / 2
    assert abs(centre - (box[2] - box[0]) / 2) < 30  # centred on the board


def test_paint_sign_without_board_leaves_image_untouched(tmp_path: Path) -> None:
    path = _scene(tmp_path / "n.png", board=False)
    before = path.read_bytes()
    assert paint_sign(path, "HƯƠNG TRÀ", FONT) is None
    assert path.read_bytes() == before


def test_paint_sign_falls_back_to_default_font(tmp_path: Path) -> None:
    path = _scene(tmp_path / "s.png")
    assert paint_sign(path, "HƯƠNG TRÀ", ["/nonexistent.ttf"]) is not None
