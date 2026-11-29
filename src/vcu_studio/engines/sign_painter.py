"""Repaint the lettering of a red name board with exact Vietnamese text.

FLUX draws the board well but cannot spell Vietnamese diacritics ("HƯƠNG TRÀ" came out as "HỘNG TRẦ"), so the
scene keeps FLUX's board and Pillow replaces the letters: find the largest red band, paint the old yellow letters
with the board's own red, then draw the real name centred in a font with full Vietnamese coverage. Pillow only
(no numpy), so it also runs on the CPU-only CI.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageStat

TEXT_FILL = (255, 214, 10)
TEXT_STROKE = (90, 10, 10)


def _mask(img: Image.Image, lo: tuple[int, int, int], hi: tuple[int, int, int]) -> Image.Image:
    bands = [
        band.point(lambda v, a=a, b=b: 255 if a <= v <= b else 0)
        for band, a, b in zip(img.split(), lo, hi, strict=True)
    ]
    return ImageChops.multiply(ImageChops.multiply(bands[0], bands[1]), bands[2])


def _red(img: Image.Image) -> Image.Image:
    return _mask(img, (130, 0, 0), (255, 90, 90))


def _yellowish(img: Image.Image) -> Image.Image:
    return _mask(img, (170, 130, 0), (255, 255, 90))  # saturated yellow; pale grey concrete is excluded


def _count(mask: Image.Image, box: tuple[int, int, int, int]) -> int:
    return mask.crop(box).histogram()[255]


def find_board(img: Image.Image) -> tuple[int, int, int, int] | None:
    """Bounding box of the widest horizontal red band (the name board), ignoring small red flags.

    Its yellow letters count as board too, otherwise dense lettering splits the band in two.
    """
    rgb = img.convert("RGB")
    letters = _yellowish(rgb)
    red = ImageChops.lighter(_red(rgb), letters)
    width, height = rgb.size
    rows = [_count(red, (0, y, width, y + 1)) >= width * 0.25 for y in range(height)]
    bands: list[tuple[int, int]] = []
    start = None
    for y, on in enumerate([*rows, False]):
        if on and start is None:
            start = y
        elif not on and start is not None:
            bands.append((start, y))
            start = None
    # a name board floats inside the frame, is tall enough to read, and carries lettering
    boards = [
        (a, b)
        for a, b in bands
        if a > 0
        and b < height
        and b - a >= height * 0.02
        and _count(letters, (0, a, width, b)) >= width * (b - a) * 0.01
    ]
    if not boards:
        return None
    best = max(boards, key=lambda band: band[1] - band[0])
    y0, y1 = best
    cols = [x for x in range(width) if _count(red, (x, y0, x + 1, y1)) >= (y1 - y0) * 0.3]
    return (cols[0], y0, cols[-1] + 1, y1)


def _font(fonts: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in fonts:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def paint_sign(path: Path, text: str, fonts: list[str]) -> tuple[int, int, int, int] | None:
    img = Image.open(path).convert("RGB")
    box = find_board(img)
    if box is None:
        return None
    board = img.crop(box)
    colour = tuple(int(v) for v in ImageStat.Stat(board, mask=_red(board)).median)
    letters = _yellowish(board).filter(ImageFilter.MaxFilter(5))
    board.paste(Image.new("RGB", board.size, colour), (0, 0), letters)
    width, height = board.size
    size = int(height * 0.6)
    font = _font(fonts, size)
    draw = ImageDraw.Draw(board)
    while size > 8 and draw.textlength(text, font=font) > width * 0.8:
        size -= 2
        font = _font(fonts, size)
    draw.text(
        (width / 2, height / 2),
        text,
        font=font,
        fill=TEXT_FILL,
        anchor="mm",
        stroke_width=max(1, size // 18),
        stroke_fill=TEXT_STROKE,
    )
    img.paste(board, box[:2])
    img.save(path)
    return box
