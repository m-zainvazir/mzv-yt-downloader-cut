"""Build the "MZV" monogram icon (assets/mzv.ico, web/favicon.png) in the app's violet."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
VIOLET = (87, 70, 214, 255)  # --accent #5746d6
WHITE = (255, 255, 255, 255)
FONT_CANDIDATES = [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"]


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for f in FONT_CANDIDATES:
        if Path(f).is_file():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def draw(size: int = 256) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * 0.24), fill=VIOLET)
    font = load_font(int(size * 0.36))
    box = d.textbbox((0, 0), "MZV", font=font)
    w, h = box[2] - box[0], box[3] - box[1]
    d.text(((size - w) / 2 - box[0], (size - h) / 2 - box[1]), "MZV", font=font, fill=WHITE)
    return img


def main() -> None:
    (ROOT / "assets").mkdir(exist_ok=True)
    big = draw(256)
    big.save(ROOT / "assets" / "mzv.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    draw(64).save(ROOT / "web" / "favicon.png")
    print("Wrote assets/mzv.ico and web/favicon.png")


if __name__ == "__main__":
    main()
