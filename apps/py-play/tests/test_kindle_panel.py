import zlib
from io import BytesIO
from itertools import combinations

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr

from play import main
from play.config import Settings
from play.kindle import ha, panel

KEY = "test-key"


def _s(state, **attributes):
    return {"state": state, "attributes": attributes}


STATES = {
    "sensor.view_plus_temperature": _s("19.46"),
    "light.spotit_4": _s("on", brightness=74.29),
    "light.spotit_5": _s("on", brightness=255.996),
    "light.seinavalot_2": _s("off", brightness=None),
    "light.spotit_6": _s("unavailable"),
    "media_player.samsung_the_frame_65": _s("on"),
    "media_player.rollit": _s("standby"),
    "switch.deltacooutdoor_socket_1": _s("off"),
    "sensor.deltacooutdoor_power": _s("0.0"),
    "switch.smart_socket_ip44_socket_1": _s("on"),
    "sensor.smart_socket_ip44_power": _s("3612.5"),
    "fan.vallox": _s("on", preset_mode="home"),
}


def test_build_maps_states():
    s = panel.build(STATES)
    assert s.inside == 19.46
    assert s.levels == {"living": 29, "bath": 100}
    assert s.on == {
        "wall": False,
        "wc": None,  # unavailable
        "tv_frame": True,
        "tv_rollit": False,  # standby
        "tv_yyy": None,  # missing
        "ulko": False,
        "charger": True,
    }
    assert s.watts == {"ulko": 0.0, "charger": 3612.5}
    assert s.vallox == "home"


@pytest.mark.parametrize(
    "state",
    [panel.sample(), panel.build(STATES), panel.build({})],
)
def test_render_size_and_mode(state):
    img = Image.open(BytesIO(panel.png(state)))
    assert img.size == (758, 1024)
    assert img.mode == "L"


def test_targets_fit_and_do_not_overlap():
    rects = panel.TARGETS.values()
    for x0, y0, x1, y1 in rects:
        assert 0 <= x0 < x1 <= panel.W and 0 <= y0 < y1 <= panel.H
        assert x1 - x0 >= 100 and y1 - y0 >= 60  # fingertip-sized
    for a, b in combinations(rects, 2):
        assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def test_every_target_resolves():
    for name in panel.TARGETS:
        domain, service, data = panel.resolve(name, STATES)
        assert data["entity_id"].startswith(f"{domain}.") or domain == "scene"


@pytest.mark.parametrize(
    "name, expected",
    [
        (
            "scene_movie",
            ("scene", "turn_on", {"entity_id": "scene.light_scene_movie_2"}),
        ),
        (
            "blinds_close",
            ("scene", "turn_on", {"entity_id": "scene.close_window_blinds"}),
        ),
        ("bath_off", ("light", "turn_off", {"entity_id": "light.spotit_5"})),
        (
            "living_25",
            ("light", "turn_on", {"entity_id": "light.spotit_4", "brightness_pct": 25}),
        ),
        ("wc", ("light", "toggle", {"entity_id": "light.spotit_6"})),
        (
            "charger",
            ("switch", "toggle", {"entity_id": "switch.smart_socket_ip44_socket_1"}),
        ),
    ],
)
def test_resolve(name, expected):
    assert panel.resolve(name, {}) == expected


@pytest.mark.parametrize(
    "current, nxt",
    [
        ("home", "boost"),
        ("boost", "home"),
        ("away", "home"),
        (None, "home"),
    ],
)
def test_vallox_toggles_home_boost(current, nxt):
    states = {"fan.vallox": _s("on", preset_mode=current)}
    assert panel.resolve("vallox", states)[2]["preset_mode"] == nxt


@pytest.mark.parametrize("name", ["living_100", "scene.light_bright_2", "nope"])
def test_resolve_rejects_unknown(name):
    with pytest.raises(KeyError):
        panel.resolve(name, {})


@pytest.fixture
def calls(monkeypatch):
    made = []

    async def fake_states():
        return STATES

    async def fake_call(domain, service, data):
        made.append((domain, service, data))

    monkeypatch.setattr(main, "fetch_states", fake_states)
    monkeypatch.setattr(main, "call_service", fake_call)
    monkeypatch.setattr(
        main, "get_settings", lambda: Settings(kindle_panel_key=SecretStr(KEY))
    )
    return made


def test_panel_png(calls):
    r = TestClient(main.app).get("/kindle/panel.png?batt=88")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.headers["cache-control"] == "no-store"


def test_panel_json(calls):
    r = TestClient(main.app).get("/kindle/panel.json")
    assert r.json()["size"] == [758, 1024]
    assert r.json()["targets"]["scene_eat"] == list(panel.TARGETS["scene_eat"])


def test_action_calls_service(calls):
    r = TestClient(main.app).post("/kindle/action/vallox", headers={"X-Panel-Key": KEY})
    assert r.status_code == 204
    assert calls == [
        ("fan", "set_preset_mode", {"entity_id": "fan.vallox", "preset_mode": "boost"})
    ]


@pytest.mark.parametrize(
    "path, headers, status",
    [
        ("/kindle/action/wc", {}, 403),
        ("/kindle/action/wc", {"X-Panel-Key": "wrong"}, 403),
        ("/kindle/action/nope", {"X-Panel-Key": KEY}, 404),
        ("/kindle/action/wc", {"X-Panel-Key": KEY, "Cf-Ray": "x"}, 401),  # via tunnel
    ],
)
def test_action_rejects(calls, path, headers, status):
    assert TestClient(main.app).post(path, headers=headers).status_code == status
    assert calls == []


def test_action_without_key_configured(calls, monkeypatch):
    monkeypatch.setattr(main, "get_settings", lambda: Settings())
    r = TestClient(main.app).post("/kindle/action/wc", headers={"X-Panel-Key": ""})
    assert r.status_code == 503


def test_panel_without_token(monkeypatch):
    monkeypatch.setattr(ha, "get_settings", lambda: Settings(ha_token=SecretStr("")))
    assert TestClient(main.app).get("/kindle/panel.png").status_code == 503


@pytest.mark.parametrize(
    "state, service",
    [
        ("on", "turn_off"),
        ("playing", "turn_off"),
        ("standby", "turn_on"),
        ("off", "turn_on"),
        ("unavailable", "turn_on"),
    ],
)
def test_tv_turns_off_or_on_by_state(state, service):
    eid = "media_player.samsung_the_frame_65"
    assert panel.resolve("tv_frame", {eid: _s(state)}) == (
        "media_player",
        service,
        {"entity_id": eid},
    )


def test_png_is_unfiltered_and_matches_render():
    data = panel.png(panel.sample())
    img = Image.open(BytesIO(data))
    assert (img.size, img.mode) == ((758, 1024), "L")
    assert img.tobytes() == panel.render(panel.sample()).tobytes()
    # the Kindle diffs inflated rows directly: every row's filter byte must be 0
    pos, idat = 8, b""
    while pos < len(data):
        n = int.from_bytes(data[pos : pos + 4], "big")
        if data[pos + 4 : pos + 8] == b"IDAT":
            idat += data[pos + 8 : pos + 8 + n]
        pos += 12 + n
    raw = zlib.decompress(idat)
    assert len(raw) == 1024 * 759
    assert all(raw[y * 759] == 0 for y in range(1024))
