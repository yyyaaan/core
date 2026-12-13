"""Kindle wake panel: on wake, pause the Kindle UI and show py-play's control panel.

Power press -> back to the screensaver; IDLE seconds without taps -> same; tap the
header -> the normal Kindle UI. Python 3.9 stdlib only (NiLuJe's python3).

  wakepanel.py              daemon (start.sh / upstart)
  wakepanel.py show         daemon, but open the panel right away (testing over SSH)
  wakepanel.py touch-test   print mapped taps for 30 s, to check the touch axes
"""

import fcntl
import json
import logging
import os
import shutil
import select
import signal
import struct
import subprocess
import sys
import time
import urllib.request
import zlib

BASE = "http://192.168.4.81:30799"
HERE = os.path.dirname(os.path.abspath(__file__))
KEY_FILE = os.path.join(HERE, "..", "key")  # KINDLE_PANEL_KEY, not in git
FBINK = "/mnt/us/usbnet/bin/fbink"
PNG = "/tmp/wakepanel.png"  # last panel, drawn instantly on the next wake
SHOWN = "/tmp/wakepanel.shown.png"  # our copy of what's on screen; update.sh swaps PNG
WAVEFORM = "GL16"  # partial redraws without a flash; GC16 if they ghost
OPEN_DRAW = ["-W", "GC16"]  # first draw on wake, no black flash; ["-f"] if it ghosts
LOCKSCREEN = "/mnt/us/linkss/screensavers/bg_ss00.png"  # same file as onlinescreensaver
LOCK = "/tmp/wakepanel.lock"
PAUSED = "/tmp/wakepanel.paused"  # exists while we hold cvm stopped
SKIP_FLAG = "/tmp/wakepanel.skip"  # set by onlinescreensaver during its timer wakes
IDLE = 45
HEADER_Y = 90  # taps above this leave to the Kindle UI
SETTLE = 1.0  # s between an action and the redraw, so HA shows the new state
W, H = 758, 1024
TOUCH = os.environ.get("WAKEPANEL_TOUCH", "")  # e.g. "swap,flipx" if taps land wrong

EV = struct.Struct("llHHi")  # struct input_event, native longs (32-bit on the Kindle)
EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
ABS_X, ABS_Y, MT_X, MT_Y, MT_ID = 0x00, 0x01, 0x35, 0x36, 0x39
BTN_TOUCH = 0x14A
KEY_POWER = 116
EVIOCGRAB = 0x40044590


def EVIOCGABS(axis):
    return 0x80184540 + axis


log = logging.getLogger("wakepanel")


def sh(*cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("%s: %r", cmd[0], exc)
        return False
    if r.returncode:
        log.warning("%s -> %s: %s", cmd, r.returncode, (r.stderr or r.stdout).strip())
    return r.returncode == 0


def fbink(*args):
    return sh(FBINK, "-q", *args)


def out(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("%s: %r", cmd[0], exc)
        return ""


def in_screensaver():
    return "Screen Saver" in out("lipc-get-prop", "com.lab126.powerd", "status")


def cvm_stopped():
    # e.g. KOReader paused the stock UI; then it's not ours to pause or resume
    for pid in out("pidof", "cvm").split():
        try:
            with open("/proc/%s/stat" % pid) as f:
                if f.read().rsplit(")", 1)[1].split()[0] == "T":
                    return True
        except (OSError, IndexError):
            pass
    return False


def resume_cvm():
    if os.path.exists(PAUSED):
        sh("killall", "-CONT", "cvm")
        os.remove(PAUSED)


def find_device(bitmap, bit):
    # first eventN whose "B: <bitmap>=" in /proc/bus/input/devices has the bit
    block = []
    with open("/proc/bus/input/devices") as f:
        for line in f.read().splitlines() + [""]:
            if line:
                block.append(line)
                continue
            ev = [
                w
                for b in block
                if b.startswith("H: Handlers=")
                for w in b[12:].split()
                if w.startswith("event")
            ]
            for b in block:
                if b.startswith("B: %s=" % bitmap) and ev:
                    words = b.split("=", 1)[1].split()
                    if int("".join(w.zfill(8) for w in words), 16) >> bit & 1:
                        return "/dev/input/" + ev[0]
            block = []
    return None


def snapshot():
    """Copy PNG to SHOWN (one read, so drawing and diffing see the same image)."""
    try:
        with open(PNG, "rb") as f:
            data = f.read()
        with open(SHOWN, "wb") as f:
            f.write(data)
    except OSError:
        return None
    return data


def png_rows(data):
    """Pixel rows of py-play's unfiltered 8-bit gray PNG; None for any other PNG."""
    if not data:
        return None
    pos, ihdr, idat = 8, None, []
    while pos + 8 <= len(data):
        n, kind = struct.unpack(">I4s", data[pos : pos + 8])
        body = data[pos + 8 : pos + 8 + n]
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat.append(body)
        pos += 12 + n
    if ihdr != (W, H, 8, 0, 0, 0, 0):
        return None
    try:
        raw = zlib.decompress(b"".join(idat))
    except zlib.error:
        return None
    rows = [raw[y * (W + 1) : (y + 1) * (W + 1)] for y in range(H)]
    if len(raw) != H * (W + 1) or any(r[0] for r in rows):  # filtered rows can't diff
        return None
    return rows


def bands(old, new, gap=16):
    """[top, bottom) row ranges that differ, merging ones closer than gap."""
    out = []
    for y in range(H):
        if old[y] != new[y]:
            if out and y - out[-1][1] <= gap:
                out[-1][1] = y + 1
            else:
                out.append([y, y + 1])
    return out


def power_keys(fd):
    """Times of queued power presses (fd not grabbed: powerd keeps its copy)."""
    out = []
    while True:
        try:
            data = os.read(fd, EV.size * 64)
        except BlockingIOError:
            return out
        for i in range(0, len(data) - EV.size + 1, EV.size):
            sec, usec, typ, code, val = EV.unpack_from(data, i)
            if typ == EV_KEY and code == KEY_POWER and val == 1:
                out.append(sec + usec / 1e6)


class Touch:
    """Taps scaled to screen pixels; grab() hides them from the UI."""

    def __init__(self, path):
        self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        self.mt = self._range(MT_X) is not None
        self.rx = self._range(MT_X if self.mt else ABS_X)
        self.ry = self._range(MT_Y if self.mt else ABS_Y)
        self.x = self.y = None
        self.down = self.up = False
        self.grabbed = False
        log.info("touch %s mt=%s x=%s y=%s", path, self.mt, self.rx, self.ry)

    def _range(self, axis):
        buf = bytearray(24)
        try:
            fcntl.ioctl(self.fd, EVIOCGABS(axis), buf)
        except OSError:
            return None
        _, lo, hi = struct.unpack("6i", buf)[:3]
        return (lo, hi) if hi > lo else None

    def grab(self, on):
        if on != self.grabbed:
            try:
                fcntl.ioctl(self.fd, EVIOCGRAB, 1 if on else 0)
                self.grabbed = on
            except OSError as exc:
                log.warning("grab %s: %r", on, exc)
        if on:
            self.drain()

    def drain(self):
        while self.taps():
            pass

    def taps(self):
        """Read what's queued; return the taps (finger lifted) as screen (x, y)."""
        out = []
        while True:
            try:
                data = os.read(self.fd, EV.size * 64)
            except BlockingIOError:
                return out
            for i in range(0, len(data) - EV.size + 1, EV.size):
                _, _, typ, code, val = EV.unpack_from(data, i)
                if typ == EV_ABS and code in (MT_X, ABS_X):
                    self.x = val
                elif typ == EV_ABS and code in (MT_Y, ABS_Y):
                    self.y = val
                elif (typ == EV_ABS and code == MT_ID) or (
                    typ == EV_KEY and code == BTN_TOUCH
                ):
                    lifted = val == (-1 if typ == EV_ABS else 0)
                    # the PW2 reports a lift twice (MT_ID -1 and BTN_TOUCH 0)
                    self.up = self.up or (lifted and self.down)
                    self.down = not lifted
                elif typ == EV_SYN and self.up:
                    self.up = False
                    if self.x is not None and self.y is not None:
                        out.append(self._scale(self.x, self.y))

    def _scale(self, x, y):
        (x0, x1), (y0, y1) = self.rx or (0, W - 1), self.ry or (0, H - 1)
        if "swap" in TOUCH:
            (x, x0, x1), (y, y0, y1) = (y, y0, y1), (x, x0, x1)
        sx = (x - x0) * W // (x1 - x0 + 1)
        sy = (y - y0) * H // (y1 - y0 + 1)
        if "flipx" in TOUCH:
            sx = W - 1 - sx
        if "flipy" in TOUCH:
            sy = H - 1 - sy
        return sx, sy


class Panel:
    def __init__(self, touch, power_fd=None):
        self.touch = touch
        self.power_fd = power_fd  # with cvm paused, powerd sends no goingToScreenSaver
        self.key = open(KEY_FILE).read().strip()
        self.targets = {}
        self.active = False
        self.last_tap = 0.0
        self.refresh_at = None  # when to fetch + redraw next; None = nothing pending
        self.busy_until = 0.0  # ignore taps until the redraw after an action
        self.shown = None  # png_rows of what's on screen; None = unknown
        self.opened_at = 0.0

    # --- HTTP

    def fetch_targets(self):
        with urllib.request.urlopen(BASE + "/kindle/panel.json", timeout=3) as r:
            self.targets = json.load(r)["targets"]

    def download(self, path, dest):
        batt = out("lipc-get-prop", "com.lab126.powerd", "battLevel").strip()
        url = BASE + path + ("?batt=" + batt if batt.isdigit() else "")
        with urllib.request.urlopen(url, timeout=4) as r:
            data = r.read()
        tmp = "/tmp/wakepanel.download"  # not in linkss' folder, which shows any file
        with open(tmp, "wb") as f:
            f.write(data)
        shutil.move(tmp, dest)

    def post(self, name):
        req = urllib.request.Request(
            BASE + "/kindle/action/" + name,
            data=b"",
            method="POST",
            headers={"X-Panel-Key": self.key},
        )
        with urllib.request.urlopen(req, timeout=6) as r:
            return r.status

    # --- states

    def show(self):
        flag_age = (
            time.time() - os.path.getmtime(SKIP_FLAG)
            if os.path.exists(SKIP_FLAG)
            else None
        )
        if flag_age is not None and flag_age < 180:
            log.info("timer wake, not opening")
            return
        if cvm_stopped():
            log.info("stock UI already paused (KOReader?), not opening")
            return
        self.active = True  # before STOP, so close() always resumes
        self.opened_at = time.time()
        self.busy_until = float("inf")  # no taps on the cached image until a refresh
        open(PAUSED, "w").close()
        sh("killall", "-STOP", "cvm")
        self.touch.grab(True)
        self.last_tap = time.time()
        data = snapshot()
        self.shown = png_rows(data)
        if data:
            fbink(*OPEN_DRAW, "-g", "file=" + SHOWN)
        else:
            fbink("-c", "-m", "-y", "20", "Loading...")
        self.refresh_at = time.time()
        log.info("opened")

    def close(self, then="power"):
        if not self.active:
            return
        self.touch.grab(False)
        resume_cvm()
        self.active = False
        self.refresh_at = None
        log.info("closed (%s)", then)
        if then == "sleep":
            # the resumed UI may act on a queued power press itself; don't toggle twice
            for _ in range(12):  # up to 3 s
                time.sleep(0.25)
                if in_screensaver():
                    break
            else:
                sh("lipc-set-prop", "-i", "com.lab126.powerd", "powerButton", "1")
        if then in ("sleep", "power"):
            self.update_lockscreen()
        elif then == "ui":
            sh(
                "lipc-set-prop",
                "com.lab126.appmgrd",
                "start",
                "app://com.lab126.booklet.home",
            )

    def update_lockscreen(self):
        # show what the panel changed now, not at the next timer refresh; best effort
        time.sleep(1)  # let the screensaver draw the old image first
        try:
            self.download("/kindle.png", LOCKSCREEN)
        except Exception as exc:  # e.g. Wi-Fi already off
            log.info("lock screen not updated: %r", exc)
            return
        if in_screensaver():
            fbink("-f", "-g", "file=" + LOCKSCREEN)
            log.info("lock screen updated")
        try:  # so the next wake's cached panel is already current
            self.download("/kindle/panel.png", PNG)
        except Exception as exc:
            log.info("panel cache not updated: %r", exc)

    def refresh(self):
        try:
            if not self.targets:
                self.fetch_targets()
            self.download("/kindle/panel.png", PNG)
        except Exception as exc:  # Wi-Fi coming up, py-play restarting, bad body
            log.info("refresh failed: %r", exc)
            self.refresh_at = time.time() + 1.5
            return
        self.draw()
        self.refresh_at = None
        self.busy_until = 0.0
        self.touch.drain()  # taps made while busy don't count

    def draw(self):
        # redraw only the rows that changed, without a flash; skip if none did
        new = png_rows(snapshot())
        old, self.shown = self.shown, new
        if old is None or new is None:
            fbink("-g", "file=" + SHOWN)
            log.info(
                "full redraw (%s)", "new panel format?" if new is None else "first"
            )
            return
        changed = bands(old, new)
        if not changed:
            log.info("panel unchanged")
            return
        fbink("-b", "-g", "file=" + SHOWN)  # framebuffer only
        for y0, y1 in changed:
            region = "top=%d,left=0,width=%d,height=%d" % (y0, W, y1 - y0)
            fbink("-W", WAVEFORM, "--refresh=" + region)
        log.info("redrew rows %s", changed)

    def tap(self, x, y):
        now = time.time()
        self.last_tap = now
        if now < self.busy_until:
            return
        if y < HEADER_Y:
            self.close("ui")
            return
        name = next(
            (
                n
                for n, (x0, y0, x1, y1) in self.targets.items()
                if x0 <= x < x1 and y0 <= y < y1
            ),
            None,
        )
        if name is None:
            return
        x0, y0, x1, y1 = self.targets[name]
        fbink(
            "-W",
            "DU",
            "-B",
            "BLACK",
            "--cls=top=%d,left=%d,width=%d,height=%d" % (y0, x0, x1 - x0, y1 - y0),
        )
        self.busy_until = now + 10
        if self.shown:  # the black fill must be redrawn even if the state didn't change
            self.shown[y0:y1] = [None] * (y1 - y0)
        try:  # never retried: toggles aren't idempotent
            log.info("action %s -> %s", name, self.post(name))
            self.refresh_at = time.time() + SETTLE
        except Exception as exc:
            log.warning("action %s failed: %r", name, exc)
            self.refresh_at = time.time()

    # --- loop

    def run(self, show=False):
        lipc, started, buf = None, 0.0, b""
        if show:
            self.show()
        while True:
            if lipc is None or lipc.poll() is not None:  # restart if it exits
                if time.time() - started < 2:
                    time.sleep(1)  # don't spin if it dies at once
                lipc = subprocess.Popen(
                    [
                        "lipc-wait-event",
                        "-m",
                        "com.lab126.powerd",
                        "outOfScreenSaver,goingToScreenSaver",
                    ],
                    stdout=subprocess.PIPE,
                )
                started, buf = time.time(), b""
            out = lipc.stdout.fileno()
            fds = [self.touch.fd, out] + ([self.power_fd] if self.power_fd else [])
            ready, _, _ = select.select(fds, [], [], 0.5)
            if self.power_fd in ready:
                presses = power_keys(self.power_fd)
                # the press that woke us may arrive after show(): only later ones count
                if self.active and any(t > self.opened_at + 0.3 for t in presses):
                    log.info("power key")
                    self.close("sleep")
                elif presses:
                    log.info(
                        "power key ignored (%s)", "wake" if self.active else "closed"
                    )
            if out in ready:
                chunk = os.read(out, 4096)  # unbuffered: two events may share a read
                if not chunk:
                    lipc.wait()
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    self.event(line.decode(errors="replace").split())
            if self.touch.fd in ready:
                for x, y in self.touch.taps():
                    if self.active:
                        self.tap(x, y)
            due = self.refresh_at
            if self.active and due is not None and time.time() >= due:
                self.refresh()
            if self.active and time.time() - self.last_tap > IDLE:
                self.close("sleep")

    def event(self, words):
        log.info("powerd %s", words)
        if words and words[0] == "outOfScreenSaver":
            self.show()
        elif words and words[0] == "goingToScreenSaver":
            self.close()


def touch_test(touch):
    touch.grab(True)
    print("tap the screen; 30 s")
    end = time.time() + 30
    try:
        while time.time() < end:
            select.select([touch.fd], [], [], 0.5)
            for x, y in touch.taps():
                print(x, y)
    finally:
        touch.grab(False)


def main():
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(message)s", stream=sys.stdout
    )
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    touch = Touch(
        os.environ.get("WAKEPANEL_DEV")
        or find_device("ABS", MT_X)
        or sys.exit("no multitouch input device found")
    )
    if cmd == "touch-test":
        return touch_test(touch)
    lock = open(LOCK, "a")  # "w" would wipe a running instance's pid
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit("already running") from None
    lock.truncate(0)
    lock.write(str(os.getpid()))  # stop.sh reads it
    lock.flush()
    resume_cvm()  # a respawn after SIGKILL may find the UI still paused by us
    power = find_device("KEY", KEY_POWER)
    log.info("power key %s", power)
    panel = Panel(touch, power and os.open(power, os.O_RDONLY | os.O_NONBLOCK))
    for sig in (signal.SIGTERM, signal.SIGHUP):  # so finally runs on stop
        signal.signal(sig, lambda *_: sys.exit(0))
    try:
        panel.run(show=cmd == "show")
    finally:  # never leave the Kindle UI frozen
        panel.close("exit")
        lock.truncate(0)  # so stop.sh can't kill a reused pid


if __name__ == "__main__":
    main()
