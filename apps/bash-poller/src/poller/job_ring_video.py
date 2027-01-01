"""Ring timelapse videos from the images job_ring.py collected. Runs daily, makes what is due.

Per camera, for the last complete period, unless the file exists already (so a missed run catches up):
  videos/<camera>/weekly/2027-W01.mp4   every image; deleted after RING_WEEKLY_KEEP weeks
  videos/<camera>/monthly/2027-01.mp4   daylight images only, no day/night flicker
  videos/<camera>/yearly/2027.mp4       the image closest to noon of each day
"""

import math
import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from ring import IMAGES

VIDEOS = IMAGES.with_name("videos")
FPS = 24


def images_between(camera_dir: Path, start: date, end: date) -> list[Path]:
    """Images of the local days start <= day < end, oldest first."""
    found = []
    for n in range((end - start).days):
        day = camera_dir / f"{start + timedelta(days=n):%Y/%m/%d}"
        found += day.glob("*_*.jpg")
    return sorted(found, key=taken_at)


def taken_at(path: Path) -> int:
    return int(path.stem.split("_")[1])


def sun_elevation(ts: float, lat: float, lon: float) -> float:
    """Degrees above the horizon, good to about a degree."""
    t = datetime.fromtimestamp(ts, UTC)
    day = t.timetuple().tm_yday + (t.hour + t.minute / 60) / 24
    declination = math.radians(-23.44 * math.cos(2 * math.pi * (day + 9) / 365.25))
    b = 2 * math.pi * (day - 81) / 365
    equation_of_time = (
        9.87 * math.sin(2 * b) - 7.53 * math.cos(b) - 1.5 * math.sin(b)
    )  # minutes
    solar_hour = t.hour + t.minute / 60 + lon / 15 + equation_of_time / 60
    hour_angle = math.radians(15 * (solar_hour - 12))
    phi = math.radians(lat)
    return math.degrees(
        math.asin(
            math.sin(phi) * math.sin(declination)
            + math.cos(phi) * math.cos(declination) * math.cos(hour_angle)
        )
    )


def daylight(images: list[Path]) -> list[Path]:
    # city level is enough, and all that belongs in a public repo
    lat, lon = (
        float(os.environ.get("RING_LAT", "60.2")),
        float(os.environ.get("RING_LON", "24.9")),
    )
    return [p for p in images if sun_elevation(taken_at(p), lat, lon) > 0]


def noon(images: list[Path]) -> list[Path]:
    """The image closest to 12:00 of each day, skipping days with none within two hours."""
    best: dict[date, tuple[float, Path]] = {}
    for p in images:
        t = datetime.fromtimestamp(taken_at(p))
        off = abs((t - t.replace(hour=12, minute=0, second=0)).total_seconds())
        if off <= 7200 and (t.date() not in best or off < best[t.date()][0]):
            best[t.date()] = (off, p)
    return [p for _, (_, p) in sorted(best.items())]


def periods(today: date) -> list[tuple[str, str, date, date]]:
    """(kind, name, first day, day after the last) of the last complete week, month and year."""
    monday = today - timedelta(days=today.weekday())
    week = monday - timedelta(days=7)
    month_end = today.replace(day=1)
    month = (month_end - timedelta(days=1)).replace(day=1)
    year_end = today.replace(month=1, day=1)
    return [
        ("weekly", f"{week:%G-W%V}", week, monday),
        ("monthly", f"{month:%Y-%m}", month, month_end),
        (
            "yearly",
            f"{year_end.year - 1}",
            year_end.replace(year=year_end.year - 1),
            year_end,
        ),
    ]


SELECT = {"weekly": list, "monthly": daylight, "yearly": noon}


def encode(images: list[Path], out: Path) -> None:
    """Pipes the JPEGs into ffmpeg; the first one sets the frame size."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.part")
    probe = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "stream=width,height",
        "-of",
        "csv=p=0:s=x",
    ]
    size = subprocess.run(
        [*probe, images[0]], check=True, capture_output=True, text=True
    ).stdout
    w, h = (int(n) // 2 * 2 for n in size.strip().split("x"))
    fit = (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:-1:-1,setsar=1"
    )
    # fmt: off
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-",
        "-vf", fit, "-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p",
        "-threads", "1", "-movflags", "+faststart", "-f", "mp4", tmp,
    ]
    # fmt: on
    try:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as ff:
            for image in images:
                ff.stdin.write(image.read_bytes())
            ff.stdin.close()
        if ff.returncode:
            raise RuntimeError(f"ffmpeg exited with {ff.returncode}")
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)


def expire_weekly(folder: Path, keep: int) -> None:
    for old in sorted(folder.glob("*-W*.mp4"))[:-keep]:
        old.unlink()
        print(f"deleted {old.name}")


def run(images_root: Path, videos_root: Path, today: date, keep_weeks: int = 12) -> int:
    """Number of videos that failed."""
    failed = 0
    for camera in sorted(p for p in images_root.iterdir() if p.is_dir()):
        for kind, name, start, end in periods(today):
            out = videos_root / camera.name / kind / f"{name}.mp4"
            if out.exists():
                continue
            images = SELECT[kind](images_between(camera, start, end))
            if len(images) < 2:
                continue
            try:
                encode(images, out)
                print(
                    f"{camera.name} {kind} {name}: {len(images)} images, {len(images) / FPS:.0f} s"
                )
            except Exception as e:
                failed += 1
                print(f"{camera.name} {kind} {name}: failed, {type(e).__name__}: {e}")
        expire_weekly(videos_root / camera.name / "weekly", keep_weeks)
    return failed


def main() -> None:
    if not IMAGES.is_dir():
        sys.exit(f"No images yet in {IMAGES}")
    if run(IMAGES, VIDEOS, date.today(), int(os.environ.get("RING_WEEKLY_KEEP", "12"))):
        sys.exit("Some videos failed")


if __name__ == "__main__":
    main()
