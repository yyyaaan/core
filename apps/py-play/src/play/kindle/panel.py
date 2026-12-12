"""Kindle wake panel: PNG + fixed tap targets from HA states.

Actions are an allowlist: a request only picks a target name, never an entity or service.
Preview: uv run python -m play.kindle.panel out.png
"""

import struct
import sys
import zlib
from dataclasses import dataclass, field

from PIL import Image, ImageDraw

from play.kindle.ha import MISSING
from play.kindle.render import (
    BLACK,
    DARK,
    LIGHT,
    MID,
    NA,
    WHITE,
    H,
    M,
    W,
    _sun,
    car,
    deg,
    fan,
    icon,
    plug,
    rule,
    text,
    tw,
    watts,
)


def bright(d, s):
    _sun(d, s / 2, s / 2, s * 0.22, 255)


def eat(d, s):
    w = int(s * 0.08)
    for x in (0.18, 0.3, 0.42):
        d.line([s * x, s * 0.08, s * x, s * 0.36], fill=255, width=w)
    d.rounded_rectangle(
        [s * 0.14, s * 0.3, s * 0.46, s * 0.46], radius=s * 0.08, fill=255
    )
    d.rectangle([s * 0.26, s * 0.4, s * 0.34, s * 0.94], fill=255)
    d.ellipse([s * 0.56, s * 0.06, s * 0.84, s * 0.56], fill=255)
    d.rectangle([s * 0.66, s * 0.4, s * 0.74, s * 0.94], fill=255)


def movie(d, s):
    d.rounded_rectangle(
        [s * 0.06, s * 0.18, s * 0.94, s * 0.82], radius=s * 0.1, fill=255
    )
    d.polygon([(s * 0.4, s * 0.34), (s * 0.4, s * 0.66), (s * 0.68, s * 0.5)], fill=0)


def sleep(d, s):
    d.ellipse([s * 0.12, s * 0.12, s * 0.88, s * 0.88], fill=255)
    d.ellipse([s * 0.34, s * 0.02, s * 1.06, s * 0.74], fill=0)


def bulb(d, s):
    d.ellipse([s * 0.2, s * 0.04, s * 0.8, s * 0.64], fill=255)
    d.rectangle([s * 0.34, s * 0.5, s * 0.66, s * 0.8], fill=255)
    d.rectangle([s * 0.38, s * 0.84, s * 0.62, s * 0.94], fill=255)


def tv(d, s):
    d.rounded_rectangle(
        [s * 0.04, s * 0.12, s * 0.96, s * 0.72], radius=s * 0.06, fill=255
    )
    d.rectangle([s * 0.12, s * 0.2, s * 0.88, s * 0.64], fill=0)
    d.rectangle([s * 0.44, s * 0.72, s * 0.56, s * 0.86], fill=255)
    d.rectangle([s * 0.26, s * 0.84, s * 0.74, s * 0.92], fill=255)


def _blinds(slats):
    def draw(d, s):
        d.rectangle(
            [s * 0.1, s * 0.08, s * 0.9, s * 0.92], outline=255, width=int(s * 0.07)
        )
        d.rectangle([s * 0.1, s * 0.08, s * 0.9, s * 0.18], fill=255)
        for i in range(slats):
            y = s * (0.26 + i * 0.13)
            d.rectangle([s * 0.18, y, s * 0.82, y + s * 0.08], fill=255)

    return draw


blinds_open, blinds_closed = _blinds(0), _blinds(5)

# action -> (label, icon, entity)
SCENES = {
    "scene_bright": ("Bright", bright, "scene.light_bright_2"),
    "scene_eat": ("Eat", eat, "scene.light_eat_2"),
    "scene_movie": ("Movie", movie, "scene.light_scene_movie_2"),
    "scene_sleep": ("Sleep", sleep, "scene.light_sleep_2"),
}
DIMMERS = {
    "living": ("Living room", "light.spotit_4"),
    "bath": ("Bathroom", "light.spotit_5"),
}
STEPS = ("off", "10", "25", "50", "75")
TOGGLES = {
    "wall": ("Wall", bulb, "light.seinavalot_2"),
    "wc": ("WC", bulb, "light.spotit_6"),
    "tv_frame": ("Frame", tv, "media_player.samsung_the_frame_65"),
    "tv_rollit": ("RollIt", tv, "media_player.rollit"),
    "tv_yyy": ("YYY", tv, "media_player.samsungyyy"),
}
BLINDS = {
    "blinds_open": ("Open", blinds_open, "scene.open_window_blinds"),
    "blinds_close": ("Close", blinds_closed, "scene.close_window_blinds"),
}
# action -> (label when off, icon, switch, power sensor)
SOCKETS = {
    "ulko": (
        "UlkoPower",
        plug,
        "switch.deltacooutdoor_socket_1",
        "sensor.deltacooutdoor_power",
    ),
    "charger": (
        "Charger",
        car,
        "switch.smart_socket_ip44_socket_1",
        "sensor.smart_socket_ip44_power",
    ),
}
VALLOX = "fan.vallox"
INSIDE = "sensor.view_plus_temperature"
TV_OFF = {"off", "standby"}

GAP = 14


def _row(y, n, h, gap=GAP):
    w = (W - 2 * M - gap * (n - 1)) / n
    return [
        (round(M + i * (w + gap)), y, round(M + i * (w + gap) + w), y + h)
        for i in range(n)
    ]


def _targets() -> dict[str, tuple[int, int, int, int]]:
    t = dict(zip(SCENES, _row(126, 4, 130)))
    for dim, y in zip(DIMMERS, (310, 428)):
        t |= zip((f"{dim}_{s}" for s in STEPS), _row(y, 5, 64, gap=8))
    toggles = list(TOGGLES)
    t |= zip(toggles[:2], _row(546, 3, 60))
    t |= zip(toggles[2:], _row(620, 3, 60))
    t |= zip(BLINDS, _row(734, 3, 60))  # first two of three slots
    t |= zip(["vallox", *SOCKETS], _row(856, 3, 60))
    return t


TARGETS = _targets()  # fixed, so the Kindle can fetch them once


@dataclass
class PanelState:
    inside: float | None = None
    levels: dict[str, int | None] = field(default_factory=dict)  # % per dimmer, 0 = off
    on: dict[str, bool | None] = field(default_factory=dict)  # toggles + sockets
    watts: dict[str, float | None] = field(default_factory=dict)
    vallox: str | None = None
    kindle_batt: int | None = None


def _state(states, eid):
    v = (states.get(eid) or {}).get("state")
    return None if v in MISSING else v


def _attr(states, eid, key):
    return ((states.get(eid) or {}).get("attributes") or {}).get(key)


def _float(v):
    try:
        return float(v)
    except TypeError, ValueError:
        return None


def build(states: dict[str, dict]) -> PanelState:
    s = PanelState(inside=_float(_state(states, INSIDE)))
    for dim, (_, eid) in DIMMERS.items():
        v = _state(states, eid)
        b = _float(_attr(states, eid, "brightness")) or 255
        s.levels[dim] = (
            None if v is None else min(100, round(b * 100 / 255)) if v == "on" else 0
        )
    for name, (_, _, eid) in TOGGLES.items():
        v = _state(states, eid)
        s.on[name] = (
            None
            if v is None
            else v not in TV_OFF
            if eid.startswith("media_player.")
            else v == "on"
        )
    for name, (_, _, switch, power) in SOCKETS.items():
        v = _state(states, switch)
        s.on[name] = None if v is None else v == "on"
        s.watts[name] = _float(_state(states, power))
    s.vallox = _attr(states, VALLOX, "preset_mode") if _state(states, VALLOX) else None
    return s


def resolve(name: str, states: dict[str, dict]) -> tuple[str, str, dict]:
    """Target name -> (domain, service, data). KeyError if not a target."""
    if name not in TARGETS:
        raise KeyError(name)
    if name in SCENES or name in BLINDS:
        return "scene", "turn_on", {"entity_id": (SCENES | BLINDS)[name][2]}
    if name in TOGGLES:
        eid = TOGGLES[name][2]
        if eid.startswith("media_player."):  # toggle needs turn_on support, TVs lack it
            on = _state(states, eid) not in TV_OFF | {None}
            return "media_player", "turn_off" if on else "turn_on", {"entity_id": eid}
        return "light", "toggle", {"entity_id": eid}
    if name in SOCKETS:
        return "switch", "toggle", {"entity_id": SOCKETS[name][2]}
    if name == "vallox":
        nxt = "boost" if _attr(states, VALLOX, "preset_mode") == "home" else "home"
        return "fan", "set_preset_mode", {"entity_id": VALLOX, "preset_mode": nxt}
    dim, step = name.rsplit("_", 1)
    eid = DIMMERS[dim][1]
    if step == "off":
        return "light", "turn_off", {"entity_id": eid}
    return "light", "turn_on", {"entity_id": eid, "brightness_pct": int(step)}


def _label(d, rect, s, right=None):
    text(d, (M, rect[1] - 32), s.upper(), 20, bold=True, fill=DARK)
    if right:
        text(d, (W - M, rect[1] - 32), right, 20, bold=True, anchor="ra")


def _tile(img, d, rect, draw, label, isz=56):
    x0, y0, x1, y1 = rect
    d.rounded_rectangle(rect, radius=18, outline=BLACK, width=3)
    cx, iy = (x0 + x1) / 2, (y0 + y1) / 2 - isz / 2 - 18
    icon(img, draw, cx - isz / 2, iy, isz)
    text(d, (cx, iy + isz + 12), label, 24, bold=True, anchor="ma")


def _button(img, d, rect, draw, label, isz=34):
    x0, y0, x1, y1 = rect
    d.rounded_rectangle(rect, radius=14, outline=BLACK, width=3)
    x, cy = (x0 + x1 - isz - 12 - tw(d, label, 24, True)) / 2, (y0 + y1) / 2
    icon(img, draw, x, cy - isz / 2, isz)
    text(d, (x + isz + 12, cy), label, 24, bold=True, anchor="lm")


def _step(d, rect, step, pct):
    on = step != "off" and pct is not None and int(step) <= pct
    outline = BLACK if on or step == "off" else MID
    d.rounded_rectangle(
        rect, radius=12, fill=BLACK if on else WHITE, outline=outline, width=2
    )
    cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    bold = on or (step == "off" and pct == 0)
    text(
        d,
        (cx, cy),
        step,
        22,
        bold=bold,
        fill=WHITE if on else BLACK if bold else DARK,
        anchor="mm",
    )


def _pill(img, d, rect, draw, label, on, strong=False, isz=32):
    x0, y0, x1, y1 = rect
    r = (y1 - y0) // 2
    if on:
        d.rounded_rectangle(rect, radius=r, fill=BLACK)
    else:
        d.rounded_rectangle(rect, radius=r, outline=BLACK if strong else MID, width=2)
    fg = WHITE if on else BLACK if strong else DARK
    bold = on or strong
    x, cy = (x0 + x1 - isz - 10 - tw(d, label, 24, bold)) / 2, (y0 + y1) / 2
    icon(img, draw, x, cy - isz / 2, isz, fill=fg)
    text(d, (x + isz + 10, cy), label, 24, bold=bold, fill=fg, anchor="lm")


def render(s: PanelState) -> Image.Image:
    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    text(d, (M, 32), "Home", 30, bold=True)
    text(
        d, (W - M, 34), deg(s.inside), 28, anchor="ra"
    )  # no clock: unchanged panels skip the redraw

    _label(d, TARGETS["scene_bright"], "Scenes")
    for name, (label, draw, _) in SCENES.items():
        _tile(img, d, TARGETS[name], draw, label)

    for dim, (label, _) in DIMMERS.items():
        pct = s.levels.get(dim)
        _label(
            d,
            TARGETS[f"{dim}_off"],
            label,
            NA if pct is None else f"{pct}%" if pct else "off",
        )
        for step in STEPS:
            _step(d, TARGETS[f"{dim}_{step}"], step, pct)

    _label(d, TARGETS["wall"], "Lights & TV")
    for name, (label, draw, _) in TOGGLES.items():
        on = s.on.get(name)
        _pill(img, d, TARGETS[name], draw, NA if on is None else label, bool(on))

    _label(d, TARGETS["blinds_open"], "Blinds")
    for name, (label, draw, _) in BLINDS.items():
        _button(img, d, TARGETS[name], draw, label)

    rule(d, TARGETS["vallox"][1] - 22, strong=True)
    _pill(
        img,
        d,
        TARGETS["vallox"],
        fan,
        (s.vallox or NA).capitalize(),
        False,
        strong=True,
    )
    for name, (label, draw, _, _) in SOCKETS.items():
        on, w = s.on.get(name), s.watts.get(name)
        shown = (
            NA if on is None else label if not on else "on" if w is None else watts(w)
        )
        _pill(img, d, TARGETS[name], draw, shown, bool(on))

    d.line([M, H - 58, W - M, H - 58], fill=LIGHT, width=2)
    text(d, (M, H - 40), "tap Home for the Kindle · power to sleep", 22, fill=DARK)
    if s.kindle_batt is not None:
        text(d, (W - M, H - 40), f"Kindle {s.kindle_batt}%", 22, fill=DARK, anchor="ra")
    return img


def _chunk(kind: bytes, body: bytes) -> bytes:
    return (
        struct.pack(">I", len(body))
        + kind
        + body
        + struct.pack(">I", zlib.crc32(kind + body))
    )


def png(s: PanelState) -> bytes:
    """8-bit gray PNG with no row filters, so the Kindle can diff rows after inflate."""
    raw = render(s).tobytes()
    rows = b"".join(b"\0" + raw[y * W : (y + 1) * W] for y in range(H))
    ihdr = struct.pack(">IIBBBBB", W, H, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(rows, 9))
        + _chunk(b"IEND", b"")
    )


def sample() -> PanelState:
    return PanelState(
        inside=19.5,
        levels={"living": 29, "bath": 100},
        on={
            "wall": False,
            "wc": False,
            "tv_frame": True,
            "tv_rollit": False,
            "tv_yyy": None,
        }
        | {"ulko": False, "charger": True},
        watts={"ulko": 0.0, "charger": 3600.0},
        vallox="home",
        kindle_batt=88,
    )


if __name__ == "__main__":
    render(sample()).save(sys.argv[1] if len(sys.argv) > 1 else "panel.png")
