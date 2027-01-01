"""Save each Ring camera's latest image if it is a new one. Runs every few minutes.

Ring takes the pictures on its own schedule (Snapshot Capture, e.g. every 14 minutes); this only
collects them. Files: $RING_MEDIA/images/<camera>/YYYY/MM/DD/HHMMSS_<epoch>.jpg, local time.
After each new image, its time goes to MQTT for Home Assistant, which alerts when one gets old.
"""

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from ring import IMAGES, Ring, RingAuthError, load_state


def image_path(root: Path, camera: str, taken: float) -> Path:
    local = datetime.fromtimestamp(taken)
    return root / camera / f"{local:%Y/%m/%d}" / f"{local:%H%M%S}_{int(taken)}.jpg"


def save_image(path: Path, image: bytes) -> bool:
    """False if we already have it."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(image)
    tmp.replace(path)
    return True


def mqtt_messages(taken: dict[str, float]) -> list[dict]:
    """Discovery config and last image time per camera, retained so they survive a Home Assistant restart."""
    messages = []
    for camera, ts in taken.items():
        topic = f"ring/{camera}/last_image"
        config = {
            "name": f"Ring last image {camera.replace('_', ' ')}",
            "unique_id": f"ring_last_image_{camera}",
            "default_entity_id": f"sensor.ring_last_image_{camera}",
            "state_topic": topic,
            "device_class": "timestamp",
        }
        messages += [
            {
                "topic": f"homeassistant/sensor/ring_last_image_{camera}/config",
                "payload": json.dumps(config),
                "retain": True,
            },
            {
                "topic": topic,
                "payload": datetime.fromtimestamp(ts, UTC).isoformat(
                    timespec="seconds"
                ),
                "retain": True,
            },
        ]
    return messages


def publish(taken: dict[str, float]) -> None:
    host = os.environ.get("MQTT_HOST")
    if not host or not taken:
        return
    from paho.mqtt import publish as mqtt

    auth = {
        "username": os.environ["MQTT_USER"],
        "password": os.environ["MQTT_PASSWORD"],
    }
    mqtt.multiple(
        mqtt_messages(taken), hostname=host, auth=auth, client_id="ring-timelapse"
    )


def collect(ring: Ring, root: Path = IMAGES) -> tuple[dict[str, float], int]:
    """({camera: time of its latest image}, how many cameras failed)."""
    refreshed = ring.ensure_login()
    cameras = ring.state.get("cameras")
    if refreshed or not cameras:  # about hourly, picks up new cameras
        cameras = ring.update_cameras()

    taken, failed = {}, 0
    for camera_id, camera in cameras.items():
        try:
            image, ts = ring.latest_image(camera_id)
            new = save_image(image_path(root, camera, ts), image)
            taken[camera] = ts
            age = (datetime.now().timestamp() - ts) / 60
            print(f"{camera}: {'saved' if new else 'no new image'}, {age:.0f} min old")
        except RingAuthError:
            raise
        except Exception as e:  # one offline camera must not stop the others
            failed += 1
            print(f"{camera}: failed, {type(e).__name__}: {e}")
    return taken, failed


def main() -> None:
    try:
        taken, failed = collect(Ring(load_state()))
    except RingAuthError as e:
        sys.exit(f"{e}. Sign in with: task poller:ring-login")
    try:
        publish(taken)
    except Exception as e:
        print(f"MQTT failed (non-fatal): {type(e).__name__}: {e}")
    if failed and not taken:
        sys.exit("No camera answered")


if __name__ == "__main__":
    main()
