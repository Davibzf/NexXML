"""Gera ícone, PNGs e fontes TTF do NexXML.

Uso: python scripts/make_brand.py <pasta com sora.woff2 e onest.woff2>
As fontes Sora e Onest são OFL 1.1; os TTF gerados são instâncias estáticas.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "nexxml" / "assets"
CHARCOAL = (24, 23, 21, 255)
CREAM = (250, 249, 245, 255)
STONE = (142, 139, 130, 255)
CORAL = (204, 120, 92, 255)
WHITE = (255, 255, 255, 255)

SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="16" fill="#181715"/><path d="M18 12h24v39l-4-3-4 3-4-3-4 3-4-3-4 3z" fill="#FAF9F5"/><path d="M23 21h14M23 27h14M23 33h9" stroke="#8E8B82" stroke-width="2.6" stroke-linecap="round"/><circle cx="44" cy="46" r="10" fill="#CC785C"/><path d="M44 40.5v10M39.8 46.6 44 50.8l4.2-4.2" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
"""


def draw(size: int) -> Image.Image:
    scale = 16
    s = size * scale / 64
    image = Image.new("RGBA", (size * scale, size * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)

    def p(x: float, y: float) -> tuple[float, float]:
        return (x * s, y * s)

    d.rounded_rectangle([p(0, 0), p(64, 64)], radius=16 * s, fill=CHARCOAL)
    receipt = [p(18, 12), p(42, 12), p(42, 51), p(38, 48), p(34, 51), p(30, 48), p(26, 51), p(22, 48), p(18, 51)]
    d.polygon(receipt, fill=CREAM)
    width = 2.6 * s
    for y, x2 in ((21, 37), (27, 37), (33, 32)):
        d.line([p(23, y), p(x2, y)], fill=STONE, width=round(width))
        for x in (23, x2):
            d.ellipse([p(x - 1.3, y - 1.3), p(x + 1.3, y + 1.3)], fill=STONE)
    d.ellipse([p(34, 36), p(54, 56)], fill=CORAL)
    for a, b in (((44, 40.5), (44, 50.5)), ((39.8, 46.6), (44, 50.8)), ((44, 50.8), (48.2, 46.6))):
        d.line([p(*a), p(*b)], fill=WHITE, width=round(width))
    for point in ((44, 40.5), (39.8, 46.6), (44, 50.8), (48.2, 46.6)):
        d.ellipse([p(point[0] - 1.3, point[1] - 1.3), p(point[0] + 1.3, point[1] + 1.3)], fill=WHITE)
    return image.resize((size, size), Image.LANCZOS)


def make_fonts(source: Path) -> None:
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    fonts = ASSETS / "fonts"
    fonts.mkdir(parents=True, exist_ok=True)
    for src, weight, family, style, out in (
        ("sora.woff2", 600, "Sora SemiBold", "Regular", "Sora-SemiBold.ttf"),
        ("onest.woff2", 400, "Onest", "Regular", "Onest-Regular.ttf"),
        ("onest.woff2", 600, "Onest SemiBold", "Regular", "Onest-SemiBold.ttf"),
    ):
        font = TTFont(source / src)
        font = instantiateVariableFont(font, {"wght": weight})
        font.flavor = None
        names = font["name"]
        for record in list(names.names):
            if record.nameID in (16, 17, 25):
                names.removeNames(nameID=record.nameID)
        names.setName(family, 1, 3, 1, 0x409)
        names.setName(style, 2, 3, 1, 0x409)
        names.setName(f"{family}", 4, 3, 1, 0x409)
        names.setName(family.replace(" ", "") + "-" + style, 6, 3, 1, 0x409)
        font["OS/2"].usWeightClass = 400
        font["OS/2"].fsSelection = (font["OS/2"].fsSelection & ~0b1100001) | 0b1000000
        font.save(fonts / out)


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "nexxml.svg").write_text(SVG, encoding="utf-8")
    big = draw(256)
    big.save(ASSETS / "nexxml.ico", sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
    for size in (40, 64):
        draw(size).save(ASSETS / f"nexxml-{size}.png")
    draw(512).save(ROOT / "docs" / "icon.png")
    if len(sys.argv) > 1:
        make_fonts(Path(sys.argv[1]))


if __name__ == "__main__":
    main()
