"""Ring collector and videos. Modules are flat scripts in the image (/app), hence the path."""

import json
import shutil
import subprocess
import sys
import time
from datetime import date, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "poller"))

import job_ring  # noqa: E402
import job_ring_video as video  # noqa: E402
import ring  # noqa: E402

JPEG = b"\xff\xd8 picture \xff\xd9"


class Answer:
    def __init__(self, status=200, body=None, content=b"", headers=None):
        self.status_code, self.body, self.content, self.headers = (
            status,
            body,
            content,
            headers or {},
        )

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeRing:
    """Answers by URL; `images` maps camera id -> Answer."""

    def __init__(self, images=None, oauth=None):
        self.images, self.oauth, self.calls = images or {}, oauth, []
        self.tokens = 0

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, headers))
        if url != ring.OAUTH:
            return Answer()
        if self.oauth:
            return self.oauth.pop(0)
        self.tokens += 1
        return Answer(
            body={
                "refresh_token": f"r{self.tokens}",
                "access_token": f"a{self.tokens}",
                "expires_in": 3600,
            }
        )

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, None, headers))
        if url.endswith("ring_devices"):
            return Answer(
                body={
                    "doorbots": [{"id": 11111, "description": "Front Door"}],
                    "stickup_cams": [{"id": 22222, "description": "front door"}],
                }
            )
        return self.images[url.rsplit("/", 1)[1]]


def client(tmp_path, http, **state):
    return ring.Ring(state, http, tmp_path / "state.json")


def test_collect_saves_each_image_once_and_survives_an_offline_camera(tmp_path):
    ts = time.time() - 600
    ok = Answer(content=JPEG, headers={"x-time-millis": str(int(ts * 1000))})
    http = FakeRing({"11111": ok, "22222": Answer(404)})
    r = client(tmp_path, http, refresh_token="r0")

    taken, failed = job_ring.collect(r, tmp_path / "images")
    assert taken == {"front_door": pytest.approx(ts, abs=0.01)} and failed == 1
    job_ring.collect(r, tmp_path / "images")
    files = [p for p in (tmp_path / "images").rglob("*") if p.is_file()]
    assert [p.read_bytes() for p in files] == [JPEG]
    assert http.tokens == 1  # access token reused until it expires
    assert not any("force" in url for url, *_ in http.calls)


def test_new_refresh_token_is_saved_privately_and_names_stick(tmp_path):
    r = client(tmp_path, FakeRing(), refresh_token="r0", cameras={"11111": "old_name"})
    r.refresh()
    assert r.update_cameras() == {"11111": "old_name", "22222": "front_door"}
    path = tmp_path / "state.json"
    assert json.loads(path.read_text())["refresh_token"] == "r1"
    assert path.stat().st_mode & 0o777 == 0o600


def test_two_cameras_with_one_name_get_two_folders(tmp_path):
    r = client(tmp_path, FakeRing(), refresh_token="r0")
    r.refresh()
    assert r.update_cameras() == {"11111": "front_door", "22222": "front_door_2222"}


def test_login_errors(tmp_path):
    with pytest.raises(ring.RingAuthError):
        ring.load_state(tmp_path / "missing.json")
    with pytest.raises(ring.TwoFactorRequired):
        client(tmp_path, FakeRing(oauth=[Answer(412)])).sign_in("e", "p")
    with pytest.raises(ring.RingAuthError):
        client(tmp_path, FakeRing(oauth=[Answer(401)]), refresh_token="r0").refresh()
    assert not (tmp_path / "state.json").exists()


@pytest.mark.parametrize(
    "content, headers", [(b"encrypted", {"x-time-millis": "1"}), (JPEG, {})]
)
def test_rejects_anything_but_a_dated_jpeg(tmp_path, content, headers):
    http = FakeRing({"1": Answer(content=content, headers=headers)})
    with pytest.raises(ValueError):
        client(tmp_path, http, access_token="a").latest_image("1")


def test_mqtt_messages():
    config, state = job_ring.mqtt_messages({"front_door": 1798830153.4})
    assert json.loads(config["payload"])["state_topic"] == state["topic"]
    assert state["payload"] == "2027-01-01T19:02:33+00:00" and state["retain"]


def test_periods_across_new_year():
    assert video.periods(date(2027, 1, 4)) == [
        ("weekly", "2026-W53", date(2026, 12, 28), date(2027, 1, 4)),
        ("monthly", "2026-12", date(2026, 12, 1), date(2027, 1, 1)),
        ("yearly", "2026", date(2026, 1, 1), date(2027, 1, 1)),
    ]


def test_sun_elevation_helsinki():
    def at(*t):
        return video.sun_elevation(datetime.fromisoformat(t[0]).timestamp(), 60.2, 24.9)

    assert at("2027-06-21T13:20:00+03:00") == pytest.approx(53.2, abs=1)
    assert at("2027-12-21T12:20:00+02:00") == pytest.approx(6.4, abs=1)
    assert at("2027-12-21T17:00:00+02:00") < 0 < at("2027-06-21T22:00:00+03:00")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_videos(tmp_path):
    """Two sizes of picture in one week, then a second run that has nothing to do."""
    shots = []
    for name, size in (("a", "480x480"), ("b", "640x360")):
        shots.append(tmp_path / f"{name}.jpg")
        cmd = [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=s={size}",
            "-frames:v",
            "1",
        ]
        subprocess.run([*cmd, shots[-1]], check=True)
    images, videos = tmp_path / "images", tmp_path / "videos"
    for day in range(28, 32):
        for hour in (0, 11, 12, 20):
            ts = datetime(2026, 12, day, hour, 5).timestamp()
            job_ring.save_image(
                job_ring.image_path(images, "cam", ts), shots[hour % 2].read_bytes()
            )

    assert video.run(images, videos, date(2027, 1, 4)) == 0
    frames = {}
    for out in videos.rglob("*"):
        if out.is_file():
            probe = ["ffprobe", "-v", "error", "-count_frames", "-show_entries"]
            probe += ["stream=width,height,nb_read_frames", "-of", "csv=p=0", out]
            frames[out.name] = subprocess.run(
                probe, capture_output=True, text=True
            ).stdout.strip()
    assert frames["2026-W53.mp4"] == "480,480,16"
    assert frames["2026.mp4"] == "480,480,4"
    assert frames["2026-12.mp4"] == "640,360,8"  # first daylight picture sets the size
    before = (videos / "cam/weekly/2026-W53.mp4").stat().st_mtime_ns
    video.run(images, videos, date(2027, 1, 4))
    assert (videos / "cam/weekly/2026-W53.mp4").stat().st_mtime_ns == before


def test_weekly_videos_expire_oldest_first(tmp_path):
    for name in ("2026-W52", "2026-W53", "2027-W01"):
        (tmp_path / f"{name}.mp4").touch()
    video.expire_weekly(tmp_path, 2)
    assert sorted(p.stem for p in tmp_path.iterdir()) == ["2026-W53", "2027-W01"]
