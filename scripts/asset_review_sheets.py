"""Contact sheets for the director's weekend review: one row per location (master picture, then its camera angles)."""

from pathlib import Path

from PIL import Image, ImageDraw

W, H, ROWS = 240, 446, 7


def sheets(rows: list[list[Path]], out: Path, prefix: str) -> None:
    cols = max(len(r) for r in rows)
    out.mkdir(parents=True, exist_ok=True)
    for number in range(0, len(rows), ROWS):
        page = rows[number : number + ROWS]
        sheet = Image.new("RGB", (W * cols, H * len(page)), "black")
        draw = ImageDraw.Draw(sheet)
        for y, row in enumerate(page):
            for x, path in enumerate(row):
                with Image.open(path) as picture:
                    thumb = picture.convert("RGB")
                    thumb.thumbnail((W, H - 18))
                sheet.paste(thumb, (x * W, y * H))
                label = f"{path.parent.name}/{path.stem}"
                draw.text((x * W + 3, y * H + H - 14), label, fill="yellow")
        sheet.save(out / f"{prefix}_{number // ROWS + 1:02d}.jpg", quality=85)
    print(f"{prefix}: {len(rows)} rows -> {out}")


def main(root: Path = Path(".")) -> None:
    out = root / "assets" / "review"
    places = sorted((root / "assets" / "scenes").glob("*.png"))
    sheets([[m, *sorted(m.with_suffix("").glob("*.png"))] for m in places], out, "goc_may")
    outfits = sorted(p for p in (root / "assets" / "wardrobe" / "outfits").glob("*") if p.is_dir())
    rows = [[root / "assets/characters" / d.name / "model/master.png", *sorted(d.glob("*.png"))] for d in outfits]
    if rows:
        sheets(rows, out, "trang_phuc")


if __name__ == "__main__":
    main()
