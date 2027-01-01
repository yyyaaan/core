"""Ring: sign-in state, and the latest image a camera has already taken.

Unofficial API, as used by ring-client-api (homebridge-ring). Nothing here asks a camera to
take a new picture ("extras=force" would), so battery cameras are not woken.

State file (RING_STATE_FILE, mode 600): login tokens plus the camera id -> folder name map.
Ring replaces the refresh token on every use, so each new one is saved before anything else.
"""

import json
import os
import re
import time
import uuid
from pathlib import Path

STATE_FILE = Path(os.environ.get("RING_STATE_FILE", "/mnt/ring_state.json"))
IMAGES = Path(os.environ.get("RING_MEDIA", "/media/ring")) / "images"
OAUTH = "https://oauth.ring.com/oauth/token"
API = "https://api.ring.com/clients_api/"
SNAPSHOT = "https://app-snaps.ring.com/snapshots/next/"
TIMEOUT = 30


class RingAuthError(Exception):
    """Not signed in, or Ring rejected the login: run ring_login.py."""


class TwoFactorRequired(Exception):
    """Ring wants the code it just sent."""


def load_state(path: Path = STATE_FILE) -> dict:
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        raise RingAuthError("Not signed in to Ring yet") from None


def save_state(state: dict, path: Path = STATE_FILE) -> None:
    """Atomic: a crash must not leave a half-written file, the old refresh token is already used up."""
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(state, f, indent=1)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "camera"


class Ring:
    def __init__(self, state: dict, session=None, state_file: Path = STATE_FILE):
        if session is None:
            import requests

            session = requests.Session()
        self.state = state
        self.http = session
        self.state_file = state_file
        state.setdefault("hardware_id", str(uuid.uuid4()))

    def _headers(self) -> dict:
        return {
            "User-Agent": "android:com.ringapp",
            "hardware_id": self.state["hardware_id"],
        }

    def _token(self, grant: dict, code: str = "") -> None:
        r = self.http.post(
            OAUTH,
            json={"client_id": "ring_official_android", "scope": "client", **grant},
            headers={**self._headers(), "2fa-support": "true", "2fa-code": code},
            timeout=TIMEOUT,
        )
        if r.status_code == 412:
            raise TwoFactorRequired
        if r.status_code in (400, 401):
            raise RingAuthError(f"Ring rejected the login (HTTP {r.status_code})")
        r.raise_for_status()
        body = r.json()
        self.state |= {
            "refresh_token": body["refresh_token"],
            "access_token": body["access_token"],
            "expires_at": time.time() + body.get("expires_in", 3600),
        }
        save_state(self.state, self.state_file)

    def sign_in(self, email: str, password: str, code: str = "") -> None:
        self._token(
            {"grant_type": "password", "username": email, "password": password}, code
        )

    def refresh(self) -> None:
        if not self.state.get("refresh_token"):
            raise RingAuthError("Not signed in to Ring yet")
        self._token(
            {
                "grant_type": "refresh_token",
                "refresh_token": self.state["refresh_token"],
            }
        )
        self._start_session()

    def _start_session(self) -> None:
        """Ring ties a login to a device session; without one, calls can answer 404."""
        r = self.http.post(
            API + "session",
            json={
                "device": {
                    "hardware_id": self.state["hardware_id"],
                    "metadata": {"api_version": 11, "device_model": "ring-timelapse"},
                    "os": "android",
                }
            },
            headers=self._auth(),
            timeout=TIMEOUT,
        )
        r.raise_for_status()

    def _auth(self) -> dict:
        return {
            **self._headers(),
            "Authorization": f"Bearer {self.state['access_token']}",
        }

    def ensure_login(self) -> bool:
        """Refresh the hourly access token when it is about to expire. True if it was refreshed."""
        if self.state.get("expires_at", 0) - time.time() > 120:
            return False
        self.refresh()
        return True

    def _get(self, url: str, **headers):
        r = self.http.get(url, headers={**self._auth(), **headers}, timeout=TIMEOUT)
        if r.status_code == 401:  # revoked before its expiry
            self.refresh()
            r = self.http.get(url, headers={**self._auth(), **headers}, timeout=TIMEOUT)
        r.raise_for_status()
        return r

    def update_cameras(self) -> dict[str, str]:
        """Camera id -> folder name. A name sticks once given, so renaming in the Ring app keeps one folder."""
        devices = self._get(API + "ring_devices").json()
        cameras = self.state.setdefault("cameras", {})
        for kind in ("doorbots", "stickup_cams", "authorized_doorbots"):
            for device in devices.get(kind) or []:
                key = str(device["id"])
                if key in cameras:
                    continue
                name = slugify(device.get("description") or "")
                cameras[key] = (
                    f"{name}_{key[-4:]}" if name in cameras.values() else name
                )
        save_state(self.state, self.state_file)
        return cameras

    def latest_image(self, camera_id: str) -> tuple[bytes, float]:
        """(JPEG, when it was taken as epoch seconds)."""
        r = self._get(SNAPSHOT + camera_id, accept="image/jpeg")
        taken = r.headers.get("x-time-millis")
        if not taken:
            raise ValueError("no image time in Ring's answer")
        image = r.content
        if not (
            image.startswith(b"\xff\xd8") and image.rstrip(b"\0").endswith(b"\xff\xd9")
        ):
            raise ValueError(f"not a complete JPEG ({len(image)} bytes)")
        return image, int(taken) / 1000
