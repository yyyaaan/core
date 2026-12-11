"""Generate a 758x1024 8-bit grayscale test screensaver for the PW2.

uv run --no-project --with pillow python -I kindle/samples/make_test_png.py [out.png] [title]
"""

import sys
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 758, 1024
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")


def font(size, bold=False):
    return ImageFont.truetype(
        str(FONT_DIR / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")), size
    )


def main(out: Path, title: str | None = None):
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)

    # 1px frame + corner ticks: shows cropping or offset
    d.rectangle([0, 0, W - 1, H - 1], outline=0)
    for x, y in [(0, 0), (W - 1, 0), (0, H - 1), (W - 1, H - 1)]:
        sx, sy = (1 if x == 0 else -1), (1 if y == 0 else -1)
        d.line([(x, y), (x + 40 * sx, y)], fill=0, width=5)
        d.line([(x, y), (x, y + 40 * sy)], fill=0, width=5)

    # inverted header band when a title is given: easy to tell versions apart
    if title:
        d.rectangle([0, 0, W - 1, 150], fill=0)
    fg = 255 if title else 0
    d.text(
        (W // 2, 70),
        title or "Kindle test image",
        font=font(48, bold=True),
        fill=fg,
        anchor="mm",
    )
    d.text(
        (W // 2, 125),
        datetime.now().strftime("Generated %Y-%m-%d %H:%M"),
        font=font(26),
        fill=fg,
        anchor="mm",
    )

    # mock dashboard tiles
    tiles = [
        ("Outdoor", "-4.5°C"),
        ("Living room", "21.3°C"),
        ("Doors", "All closed"),
        ("Water", "123.456 m³"),
    ]
    tw, th, gap, top = 330, 150, 30, 180
    for i, (label, value) in enumerate(tiles):
        x0 = 34 + (i % 2) * (tw + gap)
        y0 = top + (i // 2) * (th + gap)
        d.rounded_rectangle([x0, y0, x0 + tw, y0 + th], radius=14, outline=0, width=3)
        d.text((x0 + 20, y0 + 18), label, font=font(28), fill=0)
        d.text((x0 + 20, y0 + 70), value, font=font(44, bold=True), fill=0)

    # 16-level gray ramp: PW2 panel has 16 levels, each step should be distinct
    y0, y1 = 560, 660
    d.text((34, y0 - 40), "16 gray levels", font=font(26), fill=0)
    step = (W - 68) / 16
    for i in range(16):
        v = round(i * 255 / 15)
        d.rectangle([34 + i * step, y0, 34 + (i + 1) * step, y1], fill=v)
    d.rectangle([34, y0, W - 34, y1], outline=0, width=2)

    # line pairs: 1px/2px/3px stripes for sharpness and scaling artefacts
    d.text((34, 700), "1 / 2 / 3 px lines", font=font(26), fill=0)
    for col, wpx in enumerate((1, 2, 3)):
        x0 = 34 + col * 236
        for x in range(x0, x0 + 210, wpx * 2):
            d.rectangle([x, 740, x + wpx - 1, 840], fill=0)

    d.text(
        (W // 2, 920),
        "If you can read this, Online Screensaver works.",
        font=font(26),
        fill=0,
        anchor="mm",
    )
    d.text(
        (W // 2, 960),
        "758 x 1024 · 8-bit grayscale",
        font=font(22),
        fill=0,
        anchor="mm",
    )

    img.save(out, format="PNG", optimize=True)
    print(f"{out} {img.size} mode={img.mode}")


if __name__ == "__main__":
    main(
        Path(sys.argv[1])
        if len(sys.argv) > 1
        else Path(__file__).with_name("kindle-test.png"),
        sys.argv[2] if len(sys.argv) > 2 else None,
    )
