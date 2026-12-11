"""Kindle lock screen: 758x1024 8-bit grayscale PNG (Paperwhite 2, 16 grays).

Pure drawing from a `Snapshot`; `ha.py` fills it. Any value may be None (HA entity
unknown/unavailable) and is drawn as "–".

Preview without HA: uv run python -m play.kindle.render out.png
"""

import math
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 758, 1024
BLACK, DARK, MID, LIGHT, WHITE = 0, 85, 153, 221, 255
FONTS = Path(__file__).with_name("fonts")
SS = 4  # icon supersampling
M = 40  # page margin
NA = "–"


@dataclass
class Day:
    label: str  # "Sat"
    condition: str | None  # met.no condition, e.g. "snowy"
    low: float | None
    high: float | None


@dataclass
class Snapshot:
    date: str  # "Friday, 11 December"
    as_of: str  # "19:45"
    sunrise: str | None = None
    sunset: str | None = None
    inside: float | None = None
    humidity: float | None = None
    voc: float | None = None
    pm25: float | None = None
    co2: float | None = None
    living: float | None = None
    garage: float | None = None
    out_vallox: float | None = None
    out_heatpump: float | None = None
    now_condition: str | None = None
    forecast: list[Day] = field(default_factory=list)
    kwh_today: float | None = None
    vallox_profile: str | None = None
    ulko_on: bool | None = None
    ulko_w: float | None = None
    charger_on: bool | None = None
    charger_w: float | None = None
    kindle_batt: int | None = None


# Airthings-style bands (approximate)
LEVELS = {
    "rh": lambda v: "good" if 30 <= v <= 60 else "fair" if 25 <= v <= 70 else "poor",
    "voc": lambda v: "good" if v < 250 else "fair" if v < 2000 else "poor",
    "pm": lambda v: "good" if v < 10 else "fair" if v < 25 else "poor",
    "co2": lambda v: "good" if v < 800 else "fair" if v < 1000 else "poor",
}


@lru_cache
def font(size, bold=False):
    name = "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf"
    return ImageFont.truetype(str(FONTS / name), size)


def text(d, xy, s, size, bold=False, fill=BLACK, anchor="la"):
    d.text(xy, s, font=font(size, bold), fill=fill, anchor=anchor)


def tw(d, s, size, bold=False):
    return d.textlength(s, font=font(size, bold))


def _r(v, nd):
    return round(v, nd) + 0.0  # -0.04 -> "0.0", not "-0.0"


def deg(t):
    return NA if t is None else f"{_r(t, 1):.1f}°"


def whole(v):
    return NA if v is None else f"{_r(v, 0):.0f}"


def watts(w):
    return f"{w / 1000:.1f} kW" if w >= 1000 else f"{w:.0f} W"


# --- icons: drawn as masks, pasted in any gray --------------------------------
@lru_cache(maxsize=64)
def _mask(size, draw):
    s = size * SS
    m = Image.new("L", (s, s), 0)
    draw(ImageDraw.Draw(m), s)
    return m.resize((size, size), Image.LANCZOS)


def icon(img, draw, x, y, size, fill=BLACK):
    img.paste(fill, (int(x), int(y)), _mask(size, draw))


def _cloud(d, x, y, w, fill):
    h = w * 0.55
    d.ellipse([x, y + h * 0.35, x + w * 0.45, y + h], fill=fill)
    d.ellipse([x + w * 0.2, y, x + w * 0.75, y + h * 0.85], fill=fill)
    d.ellipse([x + w * 0.5, y + h * 0.25, x + w, y + h], fill=fill)
    d.rectangle([x + w * 0.22, y + h * 0.6, x + w * 0.8, y + h], fill=fill)


def _sun(d, cx, cy, r, fill):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)
    for i in range(8):
        a = i * math.pi / 4
        p0 = (cx + math.cos(a) * r * 1.35, cy + math.sin(a) * r * 1.35)
        p1 = (cx + math.cos(a) * r * 1.8, cy + math.sin(a) * r * 1.8)
        d.line([p0, p1], fill=fill, width=max(2, int(r * 0.22)))


@lru_cache
def weather_icon(kind):
    """met.no condition -> mask drawer; unknown kinds draw a plain cloud."""

    def draw(d, s):
        if kind == "sunny":
            _sun(d, s / 2, s / 2, s * 0.22, 255)
        elif kind == "clear-night":
            d.ellipse([s * 0.2, s * 0.2, s * 0.8, s * 0.8], fill=255)
            d.ellipse([s * 0.36, s * 0.1, s * 0.96, s * 0.7], fill=0)
        elif kind == "partlycloudy":
            _sun(d, s * 0.62, s * 0.34, s * 0.15, 255)
            _cloud(d, s * 0.02, s * 0.3, s * 0.82, 0)
            _cloud(d, s * 0.06, s * 0.34, s * 0.74, 255)
        elif kind == "fog":
            for i in range(4):
                y = s * (0.3 + i * 0.13)
                d.rounded_rectangle(
                    [s * 0.12, y, s * 0.88, y + s * 0.06], radius=s * 0.03, fill=255
                )
        else:
            _cloud(d, s * 0.08, s * 0.12, s * 0.84, 255)
            if kind in ("rainy", "pouring", "snowy-rainy", "lightning-rainy"):
                for i in range(4 if kind != "snowy-rainy" else 2):
                    x = s * (0.25 + i * 0.16)
                    d.line(
                        [x, s * 0.72, x - s * 0.06, s * 0.92],
                        fill=255,
                        width=int(s * 0.05),
                    )
            if kind in ("snowy", "snowy-rainy"):
                shift = 0.3 if kind == "snowy-rainy" else 0
                for i in range(3 if kind == "snowy" else 2):
                    for j in range(2):
                        x = s * (0.28 + i * 0.22 + j * 0.11 + shift)
                        y = s * (0.74 + j * 0.13)
                        r = s * 0.035
                        d.ellipse([x - r, y - r, x + r, y + r], fill=255)

    return draw


def sofa(d, s):
    d.rounded_rectangle(
        [s * 0.2, s * 0.22, s * 0.8, s * 0.6], radius=s * 0.08, fill=255
    )
    d.rounded_rectangle(
        [s * 0.04, s * 0.42, s * 0.26, s * 0.8], radius=s * 0.07, fill=255
    )
    d.rounded_rectangle(
        [s * 0.74, s * 0.42, s * 0.96, s * 0.8], radius=s * 0.07, fill=255
    )
    d.rectangle([s * 0.2, s * 0.6, s * 0.8, s * 0.8], fill=255)
    g = s * 0.035  # gaps between cushion, arms and seat
    d.line([s * 0.26 + g, s * 0.6, s * 0.74 - g, s * 0.6], fill=0, width=int(g * 1.4))
    d.line(
        [s * 0.26 + g / 2, s * 0.48, s * 0.26 + g / 2, s * 0.8], fill=0, width=int(g)
    )
    d.line(
        [s * 0.74 - g / 2, s * 0.48, s * 0.74 - g / 2, s * 0.8], fill=0, width=int(g)
    )
    for x in (0.1, 0.84):
        d.rectangle([s * x, s * 0.8, s * (x + 0.06), s * 0.9], fill=255)


def garage(d, s):
    d.polygon(
        [(s * 0.02, s * 0.44), (s * 0.5, s * 0.08), (s * 0.98, s * 0.44)], fill=255
    )
    d.rectangle([s * 0.12, s * 0.4, s * 0.88, s * 0.94], fill=255)
    d.rectangle([s * 0.26, s * 0.52, s * 0.74, s * 0.94], fill=0)
    for y in (0.58, 0.69, 0.8):
        d.rectangle([s * 0.3, s * y, s * 0.7, s * (y + 0.06)], fill=255)


def bolt(d, s):
    pts = [
        (0.58, 0.04),
        (0.18, 0.56),
        (0.46, 0.56),
        (0.38, 0.96),
        (0.82, 0.40),
        (0.54, 0.40),
    ]
    d.polygon([(s * x, s * y) for x, y in pts], fill=255)


def fan(d, s):
    """Air flow: three strokes, top curls up, bottom curls down."""
    w = int(s * 0.09)
    d.line([s * 0.06, s * 0.36, s * 0.66, s * 0.36], fill=255, width=w)
    d.arc([s * 0.54, s * 0.12, s * 0.78, s * 0.36 + w / 2], 180, 450, fill=255, width=w)
    d.line([s * 0.06, s * 0.56, s * 0.9, s * 0.56], fill=255, width=w)
    d.line([s * 0.06, s * 0.76, s * 0.5, s * 0.76], fill=255, width=w)
    d.arc([s * 0.4, s * 0.76 - w / 2, s * 0.62, s * 0.96], 270, 540, fill=255, width=w)


def plug(d, s):
    d.rectangle([s * 0.32, s * 0.06, s * 0.42, s * 0.34], fill=255)
    d.rectangle([s * 0.58, s * 0.06, s * 0.68, s * 0.34], fill=255)
    d.rounded_rectangle(
        [s * 0.2, s * 0.32, s * 0.8, s * 0.7], radius=s * 0.12, fill=255
    )
    d.rectangle([s * 0.44, s * 0.68, s * 0.56, s * 0.96], fill=255)


def car(d, s):
    d.polygon(
        [
            (s * 0.2, s * 0.48),
            (s * 0.31, s * 0.2),
            (s * 0.69, s * 0.2),
            (s * 0.8, s * 0.48),
        ],
        fill=255,
    )
    d.rounded_rectangle(
        [s * 0.02, s * 0.44, s * 0.98, s * 0.76], radius=s * 0.1, fill=255
    )
    d.polygon(
        [
            (s * 0.29, s * 0.44),
            (s * 0.36, s * 0.27),
            (s * 0.48, s * 0.27),
            (s * 0.48, s * 0.44),
        ],
        fill=0,
    )
    d.polygon(
        [
            (s * 0.53, s * 0.44),
            (s * 0.53, s * 0.27),
            (s * 0.64, s * 0.27),
            (s * 0.71, s * 0.44),
        ],
        fill=0,
    )
    for cx in (0.26, 0.74):
        d.ellipse([s * (cx - 0.16), s * 0.6, s * (cx + 0.16), s * 0.92], fill=0)
        d.ellipse([s * (cx - 0.11), s * 0.65, s * (cx + 0.11), s * 0.87], fill=255)


# --- blocks -------------------------------------------------------------------
def rule(d, y, strong=False):
    d.line([M, y, W - M, y], fill=BLACK if strong else LIGHT, width=3 if strong else 2)


def chip(d, x, y, level, size=18):
    fill = {"good": WHITE, "fair": LIGHT, "poor": BLACK}[level]
    w = tw(d, level, size, True)
    d.rounded_rectangle(
        [x, y, x + w + 20, y + size + 12],
        radius=(size + 12) // 2,
        fill=fill,
        outline=BLACK,
        width=2,
    )
    fg = WHITE if level == "poor" else BLACK
    text(d, (x + 10, y + 5), level, size, bold=True, fill=fg)


def hero(img, d, s, y):
    text(d, (M - 10, y), deg(s.inside), 190, bold=True)
    # secondary temps: value then icon, right-aligned, grey
    for i, (draw, val) in enumerate([(sofa, s.living), (garage, s.garage)]):
        yy = y + 18 + i * 92
        icon(img, draw, W - M - 54, yy - 2, 54, fill=DARK)
        text(d, (W - M - 66, yy), deg(val), 44, bold=True, fill=DARK, anchor="ra")


def air_row(d, s, y):
    items = [
        ("Humidity", s.humidity, "%", "rh"),
        ("VOC", s.voc, "ppb", "voc"),
        ("PM2.5", s.pm25, "µg/m³", "pm"),
        ("CO₂", s.co2, "ppm", "co2"),
    ]
    col = (W - 2 * M) / len(items)
    for i, (label, v, unit, band) in enumerate(items):
        x = M + col * i
        text(d, (x, y), label, 22, fill=DARK)
        val = whole(v)
        text(d, (x, y + 30), val, 44, bold=True)
        if v is not None:
            text(d, (x + tw(d, val, 44, True) + 5, y + 52), unit, 18, fill=DARK)
            chip(d, x, y + 92, LEVELS[band](v))


def outlook(img, d, s, y, isz=80):
    """Now (Vallox / heat pump outdoor) first, then the next 3 days."""
    first = 228
    rest = (W - 2 * M - first) / 3
    cx = M + first / 2
    ty = y + 46 + isz
    text(d, (cx, y), "Now", 26, bold=True, anchor="ma")
    icon(img, weather_icon(s.now_condition), cx - isz / 2, y + 34, isz, fill=DARK)
    a = NA if s.out_vallox is None else f"{_r(s.out_vallox, 1):.1f}"
    b = f" / {deg(s.out_heatpump)}"
    w = tw(d, a, 34, True) + tw(d, b, 28)
    text(d, (cx - w / 2, ty + 34), a, 34, bold=True, anchor="ls")
    text(d, (cx - w / 2 + tw(d, a, 34, True), ty + 34), b, 28, fill=DARK, anchor="ls")
    d.line([M + first, y + 4, M + first, ty + 40], fill=LIGHT, width=2)
    for i, day in enumerate(s.forecast[:3]):
        cx = M + first + rest * i + rest / 2
        text(d, (cx, y), day.label, 26, bold=True, anchor="ma")
        icon(img, weather_icon(day.condition), cx - isz / 2, y + 34, isz, fill=DARK)
        lo_s, hi_s = f"{whole(day.low)}°", f"{whole(day.high)}°"
        w = tw(d, lo_s, 28) + tw(d, "  ", 28) + tw(d, hi_s, 28, True)
        text(d, (cx - w / 2, ty + 34), lo_s, 28, fill=DARK, anchor="ls")
        text(d, (cx + w / 2, ty + 34), hi_s, 28, bold=True, anchor="rs")


def pill_w(d, label, bold, size=21):
    return 12 + 24 + 6 + tw(d, label, size, bold) + 14


def pill(img, d, x, y, draw, label, on, strong=False, size=21, h=40):
    """Icon + label. Filled black when on; grey outline when off."""
    isz = 24
    w = pill_w(d, label, on or strong, size)
    box = [x, y, x + w, y + h]
    if on:
        d.rounded_rectangle(box, radius=h // 2, fill=BLACK)
    else:
        outline = BLACK if strong else MID
        d.rounded_rectangle(box, radius=h // 2, outline=outline, width=2)
    fg = WHITE if on else BLACK if strong else DARK
    icon(img, draw, x + 12, y + (h - isz) / 2, isz, fill=fg)
    text(
        d,
        (x + 12 + isz + 6, y + h / 2),
        label,
        size,
        bold=on or strong,
        fill=fg,
        anchor="lm",
    )
    return w


def socket_label(on, w):
    if on is None:
        return NA
    if not on:
        return "off"
    return "on" if w is None else watts(w)


def status(img, d, s, y):
    """Icon pills on the left (Vallox profile, Ulko, car charger), today's kWh on the right."""
    k = NA if s.kwh_today is None else f"{s.kwh_today:.1f} kWh"
    text(d, (W - M, y + 37), k, 40, bold=True, fill=DARK, anchor="ra")
    kx = W - M - tw(d, k, 40, True) - 42
    icon(img, bolt, kx, y + 39, 34, fill=DARK)
    profile = (s.vallox_profile or NA).capitalize()
    pills = [
        (fan, profile, False, True),
        (plug, socket_label(s.ulko_on, s.ulko_w), bool(s.ulko_on), False),
        (car, socket_label(s.charger_on, s.charger_w), bool(s.charger_on), False),
    ]
    x, py = M, y + 34
    for draw, label, on, strong in pills:
        if (
            x > M and x + pill_w(d, label, on or strong) > kx - 16
        ):  # wrap, don't overlap
            x, py = M, py + 48
        x += pill(img, d, x, py, draw, label, on, strong) + 10


def render(s: Snapshot) -> Image.Image:
    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    text(d, (M, 32), s.date, 30, bold=True)
    sun = f"↑ {s.sunrise or NA}   ↓ {s.sunset or NA}"
    text(d, (W - M, 34), sun, 28, anchor="ra")
    hero(img, d, s, 136)
    air_row(d, s, 380)
    rule(d, 528, strong=True)
    outlook(img, d, s, 558)
    rule(d, 772)
    status(img, d, s, 798)
    d.line([M, H - 58, W - M, H - 58], fill=LIGHT, width=2)
    text(d, (M, H - 40), f"as of {s.as_of}", 22, fill=DARK)
    if s.kindle_batt is not None:
        text(d, (W - M, H - 40), f"Kindle {s.kindle_batt}%", 22, fill=DARK, anchor="ra")
    return img


def png(s: Snapshot) -> bytes:
    out = BytesIO()
    render(s).save(out, format="PNG", optimize=True)
    return out.getvalue()


def sample(**overrides) -> Snapshot:
    """Real values from 2026-12-11 19:45, for previews and tests."""
    s = Snapshot(
        date="Friday, 11 December",
        as_of="19:45",
        sunrise="09:17",
        sunset="15:01",
        inside=19.4,
        humidity=41,
        voc=1258,
        pm25=5,
        co2=610,
        living=20.7,
        garage=9.0,
        out_vallox=-3.5,
        out_heatpump=-2.5,
        now_condition="cloudy",
        forecast=[
            Day("Sat", "snowy", -4, -3),
            Day("Sun", "snowy", -5, -3),
            Day("Mon", "cloudy", -5, -4),
        ],
        kwh_today=48.6,
        vallox_profile="home",
        ulko_on=False,
        charger_on=False,
        kindle_batt=84,
    )
    for k, v in overrides.items():
        setattr(s, k, v)
    return s


if __name__ == "__main__":
    Path(sys.argv[1] if len(sys.argv) > 1 else "kindle.png").write_bytes(png(sample()))
