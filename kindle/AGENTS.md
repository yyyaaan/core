# kindle/AGENTS.md

A Kindle Paperwhite 2 as a Home Assistant e-ink wall panel. Adds to the root `AGENTS.md`. Nothing here is deployed by CI: files reach the Kindle by SSH or USB copy. The server side is the `kindle` module in `apps/py-play` (normal PR, image build, ArgoCD).

## What it does

1. **Lock screen:** py-play renders a PNG from HA; the Kindle wakes on a timer, downloads it as its screensaver and sleeps again.
2. **Wake panel:** pressing power shows a touch control screen in the same style. Taps run HA actions; power or 45 s idle puts it back to sleep. Awake only while in use.

Rejected (don't re-propose): HA frontend in the Kindle browser (too heavy for its WebKit); always-on kiosk dashboards like kindle-dash (1–3 days of battery); sibbl/hass-lovelace-kindle-screensaver (headless Chromium on the Pi, fuzzy screenshots, no touch); KOReader's SSH server (old, only while KOReader runs); KUAL menus for controls (look poor).

## Architecture

```
apps/py-play  (src/play/kindle/, LAN NodePort 30799 = play-lan; via the tunnel: 401)
   GET  /kindle.png?batt=N       lock screen; batt also → HA sensor.kindle_battery
   GET  /kindle/panel.png?batt=N wake panel with live state (unfiltered PNG, see Daemon)
   GET  /kindle/panel.json       fixed tap rects per action name
   POST /kindle/action/<name>    allowlisted action, header X-Panel-Key
        │
        ▼
Kindle PW2 (192.168.4.32)
   extensions/onlinescreensaver  timer wake → /kindle.png → linkss bg_ss00.png (+ panel cache) → sleep
   extensions/wakepanel          on wake: pause the UI, draw the panel, taps → actions, sleep
```

Routes, auth and failure codes: `apps/py-play/AGENTS.md`. Ship server changes through a PR and ArgoCD, never `helm upgrade`.

## Layout

| Path | What |
|---|---|
| `to-device/` | Mirror of the Kindle's USB root (`/mnt/us`). Copy steps and our changes to vendor files: `to-device/README.md` |
| `to-device/extensions/onlinescreensaver/` | Our edited copy of the poja1993 fork. `bin/config.sh` holds URLs and schedule |
| `to-device/extensions/wakepanel/` | Wake panel daemon `bin/wakepanel.py` (settings at the top), KUAL start/stop, upstart job. `key` (= `KINDLE_PANEL_KEY`) is gitignored |
| `to-device/mrpackages/`, `to-device/extensions/MRInstaller/` | Vendor packages, gitignored (see Packages) |
| `samples/make_test_png.py` | 758×1024 8-bit gray test images; output PNGs are gitignored |

Gitignored on purpose: HA dumps (`ha-*`) and `lipc-probe` output (`kindle-lipc*.txt`, has Wi-Fi networks and usernames). Never commit them.

## Device facts

| Item | Value |
|---|---|
| Model | Kindle Paperwhite 6th gen (PW2), 2013, "K5" family; last firmware 5.12.2.2 |
| Screen | 758×1024, 212 ppi, 16 grays. Images must be exactly that size, 8-bit gray PNG |
| Float ABI | **Soft-float** forever: `pw2_and_up` packages only, never `khf`/`kindlehf`/`usbnetlite` |
| Network | Wi-Fi, 192.168.4.32 (DHCP reservation); SSH as `root` via USBNetwork |
| USB | Mass storage: `/Volumes/Kindle` on the Mac, `/mnt/us` on the device |
| Touch | `/dev/input/event1`, multitouch, 0–757 × 0–1023 (screen pixels, no swap/flip); reports each lift twice |
| Power key | Found by `KEY_POWER` in `/proc/bus/input/devices` (`/dev/input/event0`) |
| Python / FBInk | NiLuJe Python 3.9.8 (`python3`); FBInk at `/mnt/us/usbnet/bin/fbink` |
| Battery | About 13 years old: keep it plugged in, check for swelling |

## Packages

All from NiLuJe's snapshots thread, first post: https://www.mobileread.com/forums/showthread.php?t=225030. Install: put the `.bin` files in `to-device/mrpackages/`, copy `to-device/` over, eject, type `;log mrpi` in the search bar. Never put uninstall `.bin` files there.

| Package | File | Pitfall |
|---|---|---|
| MRPI | `kual-mrinstaller-1.7.N-r19303.tar.xz` → `extensions/MRInstaller/` | Not kindlemodding.org's `-khf` zip (hard-float) |
| KUAL | "KUAL (coplate)" `KUAL-c6ac782-20250419.tar.xz` → `Update_KUALBooklet_c6ac782_install.bin` | The booklet works on PW2 5.12 despite the README |
| USBNetwork | `kindle-usbnet-0.22.N` → `Update_usbnet_0.22.N_install_pw2_and_up.bin` | `usbnetwork 0.57.N` is for K2–K4 |
| ScreenSavers (linkss) | `Update_linkss_0.25.N_install_pw2_and_up.bin` | Not the `touch_pw` build |
| Python 3.9 | `kindle-python-0.15.N-r18981.tar.xz` → `Update_python3_0.15.N_install_pw2_and_up.bin` | Not `Update_python_…` (2.7) nor `kindle-python-0.14.N` |
| Online Screensaver | https://github.com/poja1993/onlinescreensaver | Ships configured for a Kindle Touch |

## Lock screen

- Rendered by `apps/py-play/src/play/kindle/render.py` (layout) and `ha.py` (entity IDs, HA REST with `HA_TOKEN`). Preview: `uv run python -m play.kindle.render out.png`. Settled design: refine, don't redesign.
- Top to bottom:
  - Header: date; next sunrise/sunset (`sensor.sun_next_rising`, `sensor.sun_next_setting`).
  - Hero: inside temp (Airthings `sensor.view_plus_temperature`); small, with icons, living room and garage (Verisure `sensor.smoke_detector_olohuone_temperature`, `sensor.smoke_detector_varasto_temperature`; "Varasto" is the garage).
  - Air row with good/fair/poor chips: humidity, VOC, PM2.5 (`sensor.view_plus_humidity`, `_vocs`, `_pm2_5`), CO₂ (`sensor.vallox_carbon_dioxide`).
  - Weather: "Now" (`weather.forecast_home` icon, Vallox / heat pump outdoor `sensor.vallox_outdoor_air` / `sensor.cu401b_s_outside_temperature`), then 3 days with min/max.
  - Bottom pills (grey outline = off, black with watts = on): Vallox profile (`sensor.vallox_current_profile`), Ulko socket (`switch.deltacooutdoor_socket_1`, `sensor.deltacooutdoor_power`), car charger (`switch.smart_socket_ip44_socket_1`, `sensor.smart_socket_ip44_power`); right: kWh today (`sensor.electricy_15min_consumption`, Wh, resets at midnight).
  - Footer: "as of" time and the Kindle's battery (`?batt=`).
- Left out by choice: spot price, trend graphs, temperature charts, device battery warnings.
- Online Screensaver (`update.sh`), every 15 min 06–23 and 2 h at night:
  - Wakes via `lipc-set-prop com.lab126.powerd rtcWakeup`; `RTC` and the bundled `rtcwake` are unused, so MobileRead's rtc0/rtc1 advice doesn't apply.
  - After a timer wake Wi-Fi stays off (`cmState=NA`; restarting Wi-Fi or `deferSuspend` don't help). So: one ping; if it fails and powerd says `Screen Saver`, wake the UI (`lipc-set-prop -i com.lab126.powerd wakeUp 1`), download, go back with `powerButton 1`. The book page shows for a few seconds each time. Failures log `diag:` lines.
  - Downloads: `curl -f`, 3 tries 3 s apart, into `bg_ss00.png` (linkss' PW2 name; keep it the only file in `linkss/screensavers/`, and after adding/removing files there use KUAL → Screen Savers → Restart framework now). Then the wake panel cache (`PANEL_URI`). `TEST_DOMAIN` is the HA IP (no DNS).
  - Touches `/tmp/wakepanel.skip` during its wake so the panel stays closed.
  - Log `/tmp/onlinescreensaver.log`. The folder must be named `onlinescreensaver` (hardcoded paths). Debug image without py-play: `http://192.168.4.81:8123/local/kindle/kindle-test.png` (HA `www/kindle/`, no login, so nothing else there).

## Wake panel

### Layout (`apps/py-play/src/play/kindle/panel.py`; settled: refine, don't redesign)

- Header: "Home" + inside temp, no clock (a clock would change every minute and defeat the no-redraw cache).
- Scenes: Bright / Eat / Movie / Sleep (`scene.light_bright_2`, `light_eat_2`, `light_scene_movie_2`, `light_sleep_2`; the un-suffixed ones are dead).
- Living room and Bathroom step bars off/10/25/50/75 with the live % (`light.spotit_4`, `light.spotit_5`). Steps, not drag sliders: e-ink can't redraw while dragging.
- Lights & TV toggles: Wall, WC (`light.seinavalot_2`, `light.spotit_6`); TVs Frame, RollIt, YYY (`media_player.samsung_the_frame_65`, `rollit`, `samsungyyy`). The Samsungs only support turn_off in HA, so the server sends turn_off when on and turn_on (which fails, no Wake-on-LAN by choice) when off.
- Blinds: Open / Close (scenes).
- Bottom: the lock screen's pills, tappable. Vallox toggles Home ↔ Boost (anything else → Home); UlkoPower and Charger toggle the sockets.
- Left out by choice: All lights off, outdoor lights, alarm (needs a PIN), siren, camera switches.
- Actions are an allowlist in `panel.py`; the request picks a name, never an entity or service. Toggles and Vallox are not idempotent: never retry an action.

### Daemon (`to-device/extensions/wakepanel/bin/wakepanel.py`)

- Listens to `lipc-wait-event -m com.lab126.powerd outOfScreenSaver,goingToScreenSaver`.
- Open (on `outOfScreenSaver`, unless the skip flag is under 3 min old or `cvm` is already stopped, e.g. by KOReader): `killall -STOP cvm`, grab the touchscreen (`EVIOCGRAB`), draw the cached panel at once (`OPEN_DRAW`: GC16, no black flash; `["-f"]` flashes if the old page ghosts), then fetch a fresh one, retrying every 1.5 s while Wi-Fi comes up. Taps are ignored until that first refresh, so nothing acts on a stale image. Taps made before the grab stay queued in the paused UI and run on resume.
- Partial redraws: py-play writes `panel.png` without row filters, so the daemon inflates it (stdlib `zlib`), compares rows with what's on screen and refreshes only the changed strips (`fbink -b -g` from a private copy `/tmp/wakepanel.shown.png`, then `--refresh=` per strip, `WAVEFORM` GL16, no flash). Unchanged → no redraw; any other PNG → full redraw (`full redraw` in the log).
- The one blink left on wake is accepted: dropping our flash (`OPEN_DRAW` GC16 instead of `-f`) looked the same, so it's the Kindle's own exit-from-screensaver refresh and/or GC16 itself. Avoiding it would mean pausing `cvm` on the power press, before the wake completes, which risks a stuck wake. Don't chase it.
- The cache `/tmp/wakepanel.png` is refreshed after every panel close and on every timer wake, so wakes usually show the current state with no second redraw.
- Tap: black fill on the tile (`--cls`, DU), one POST, strip redraw 1 s later; taps ignored until then. Tap the header (y < 90) → resume and open the Kindle home screen (the way to KUAL and books).
- Close:
  - Power: with `cvm` paused powerd sends no `goingToScreenSaver`, so the daemon reads `KEY_POWER` itself (not grabbed). Presses timestamped before the panel opened are the wake press and are ignored (`power key ignored (wake)`). Then resume `cvm` and send `powerButton 1` unless the screensaver comes up on its own within 3 s.
  - 45 s idle: the same, without the key.
  - Afterwards it fetches `/kindle.png` into `bg_ss00.png` and redraws it, so the lock screen shows what changed (best effort: Wi-Fi may already be off).
- Safety: `/tmp/wakepanel.paused` marks a pause that is ours; only then do close, restart and `stop.sh` resume `cvm`. A `finally` plus SIGTERM/SIGHUP handlers always resume. Any py-play error only skips that refresh or action.
- Touch: the device with `ABS_MT_POSITION_X` (override `WAKEPANEL_DEV`), scaled by its `EVIOCGABS` range; a lift counts only after a press. `wakepanel.py touch-test` prints mapped taps; fix axes with `WAKEPANEL_TOUCH=swap,flipx,flipy`.
- Run: KUAL → Wake panel → Start (until reboot) or Start at boot (upstart job `wakepanel`, respawns). Log `/tmp/wakepanel.log`. Over SSH: `sh bin/run.sh show` opens the panel now; restart the boot job with `ssh kindle 'PATH=$PATH:/sbin:/usr/sbin; stop wakepanel; start wakepanel'` (upstart's commands aren't on the SSH PATH).

## Kindle setup

### SSH over Wi-Fi (USBNetwork)

With the Kindle mounted over USB:
- `usbnet/etc/config`: `USE_WIFI="true"`, `USE_WIFI_SSHD_ONLY="true"` (USB stays mass storage). UNIX line endings only.
- `usbnet/etc/authorized_keys`: an **RSA** key (ed25519 is a reported gotcha): `ssh-keygen -t rsa -b 4096 -f ~/.ssh/kindle_rsa`.
- KUAL → USBNetwork → Toggle USBNetwork, and enable it at boot from the same menu.
- `~/.ssh/config` on the Mac:
  ```
  Host kindle
    HostName 192.168.4.32
    User root
    IdentityFile ~/.ssh/kindle_rsa
    PubkeyAcceptedAlgorithms +ssh-rsa
    HostKeyAlgorithms +ssh-rsa
  ```
- If `ssh kindle` times out, check USBNetwork runs (`ps aux | grep -i sshd` in KTerm). The firewall drops pings, so a failed `ping` proves nothing.
- Every session prints `Welcome to Kindle!`; strip it when capturing output. Keep it awake while testing: `lipc-set-prop com.lab126.powerd preventScreenSaver 1` (then `0`). If `scp` fails: `cat file | ssh kindle 'cat > /mnt/us/path'`.

## Gotchas

- Plain **HTTP + IP addresses** on the Kindle; its curl, OpenSSL and DNS are old.
- The screensaver takes no touch input; controls work only after a wake.
- The jailbreak blocks updates. Don't factory reset; after any reset, reinstall the hotfix, then KUAL.
- macOS litters the drive: copy with `rsync --exclude '._*' --exclude .DS_Store`, then `dot_clean -m /Volumes/Kindle`.
- The HA token stays on the server; the Kindle only knows py-play URLs and the panel key.
- UI frozen by the wake panel: `ssh kindle 'killall -CONT cvm'`, or hold power ~40 s. If it breaks at boot, delete `extensions/wakepanel/bin/wakepanel.py` over USB.
- `lipc-probe -v com.lab126.powerd` / `com.lab126.wifid` lists properties; its output has saved Wi-Fi networks and usernames.

## References

- FBInk: https://github.com/NiLuJe/FBInk
- kindle-dash (framework pause pattern): https://github.com/pascalw/kindle-dash
- Online Screensaver original: https://www.mobileread.com/forums/showthread.php?t=236104
- KUAL/MRPI guide: https://kindlemodding.org/jailbreaking/Legacy/post-jailbreak/installing-kual-mrpi/
- USBNetwork wiki: https://wiki.mobileread.com/wiki/USBNetwork
- Soft-float vs hard-float FAQ: https://kindlemodding.org/jailbreaking/jailbreak-faq
