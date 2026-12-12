# kindle/AGENTS.md

Turning an old Kindle Paperwhite 2 into a Home Assistant e-ink wall panel. Adds to the root `AGENTS.md`. Nothing here is deployed by CI: files reach the Kindle by USB copy or SSH. The server side will be a `kindle` module in `apps/py-play` (normal PR, image build, ArgoCD).

## Goal

1. **Display:** a server renders a PNG. The Kindle wakes on a timer, downloads it, shows it as the screensaver, and sleeps again.
2. **Controls ("wake panel"):** pressing power shows our own touch control screen in the same style as the display. Taps trigger HA actions; it goes back to sleep after about 30–60 s or a second press. Awake only while in use.

Rejected:
- **Full HA frontend in the Kindle browser:** too heavy for the old WebKit.
- **Always-on dashboard (kiosk `~ds`, kindle-dash style, touch zones):** 1–3 days of battery and must stay awake.
- **KOReader's SSH server:** old Dropbear, only while KOReader is open, deprecated.
- **sibbl/hass-lovelace-kindle-screensaver:** headless Chromium on the Pi next to Frigate, a HACS kiosk integration and an e-ink theme, fuzzy anti-aliased screenshots, cron-stale images, and unknown card positions for touch.
- **KUAL menu or browser page for controls:** works but looks poor; the wake panel replaced it.

## Architecture

```
apps/py-play  (kindle module, src/play/kindle/)
   GET  /kindle.png?batt=N  Pillow render on request from HA REST states (token = k8s Secret)
   GET  /kindle/panel.png   wake panel with live state; GET /kindle/panel.json = fixed tap rects per action
   POST /kindle/action/<n>  runs that action (allowlist in panel.py), header X-Panel-Key
   LAN: NodePort 30799 (play-lan); via the tunnel these routes need Cloudflare Access
        │
        ▼
Kindle PW2
   Online Screensaver: wakes via powerd rtcWakeup, GET /kindle.png → linkss/screensavers/bg_ss00.png, sleeps
   Wake panel (extensions/wakepanel, Python 3.9 + FBInk): on wake, pause the Kindle UI, draw panel,
                                    read taps from /dev/input, POST actions, redraw, resume, sleep
```

Online Screensaver fetches `http://192.168.4.81:30799/kindle.png` (py-play). For debugging without py-play, point `IMAGE_URI` at the static test image on HA instead: `http://192.168.4.81:8123/local/kindle/kindle-test.png`, which is `/mnt/kingston/home/config/ha/www/kindle/kindle-test.png` on the Pi (HA's `/config` hostPath, see `infra/helm-chart/values.yaml`). `/local/` needs no login, so put nothing but screensaver images there.

## Layout

| Path | What |
|---|---|
| `to-device/` | Mirror of the Kindle's USB root (`/mnt/us`). Copy steps and the list of changes to vendor files are in `to-device/README.md` |
| `to-device/extensions/onlinescreensaver/` | Our edited copy of the poja1993 fork. `bin/config.sh` holds the URL and schedule |
| `to-device/extensions/wakepanel/` | Our wake panel daemon: `bin/wakepanel.py` (settings at the top), KUAL start/stop, upstart job for boot |
| `to-device/mrpackages/`, `to-device/extensions/MRInstaller/` | Vendor packages, gitignored. Re-download them (see Packages) |
| `samples/make_test_png.py` | Generates 758×1024 8-bit grayscale test screensavers. Output PNGs are gitignored |

Vendor downloads are unpacked in `kindle/` while working, then deleted once the needed files are in `to-device/`.

## Device facts

| Item | Value |
|---|---|
| Model | Kindle Paperwhite 6th gen (PW2), 2013. "K5" family (FW 5.x touch devices) |
| Screen | 758×1024, 212 ppi, 16 gray levels |
| Firmware | PW2's last release is 5.12.2.2 |
| Float ABI | **Soft-float**, permanently. Use `pw2_and_up` packages, never hard-float `khf`/`kindlehf` or `usbnetlite` (hard-float is for newer firmware the PW2 never gets) |
| Network | Wi-Fi, 192.168.4.32 (reserve it on the router); SSH as `root` via USBNetwork |
| USB | Mass storage, mounts as `/Volumes/Kindle` on the Mac; `/mnt/us` on the device |
| Battery | About 13 years old. Keep it plugged in; check for swelling |

## Packages

All from NiLuJe's snapshots thread, first post: https://www.mobileread.com/forums/showthread.php?t=225030.

| Package | File used | Pitfall |
|---|---|---|
| MRPI | `kual-mrinstaller-1.7.N-r19303.tar.xz` → `extensions/MRInstaller/` | Not kindlemodding.org's `kual-mrinstaller-khf.zip` (hard-float). An identical copy was already on the Kindle before our install |
| KUAL | "KUAL (coplate)" `KUAL-c6ac782-20250419.tar.xz` → `Update_KUALBooklet_c6ac782_install.bin` | KUAL's README lists the PW2 under the kindlet build, but the booklet works on PW2 5.12 |
| USBNetwork | `kindle-usbnet-0.22.N` → `Update_usbnet_0.22.N_install_pw2_and_up.bin` | `usbnetwork 0.57.N` is the legacy K2/DX/K3/K4 package |
| ScreenSavers (linkss) | `Update_linkss_0.25.N_install_pw2_and_up.bin` | Not the `touch_pw` build |
| Python (for the wake panel) | "Python 2.7 & Python 3.9" K5 entry `kindle-python-0.15.N-r18981.tar.xz` (104.5M) → `Update_python3_0.15.N_install_pw2_and_up.bin` (Python 3.9) | Unpacks as `Python/`. Not `Update_python_…` (that is 2.7) nor `kindle-python-0.14.N` (legacy K2–K4) |
| Online Screensaver | https://github.com/poja1993/onlinescreensaver (fork of https://www.mobileread.com/forums/showthread.php?t=236104) | Ships configured for a Kindle Touch |

Never put the uninstall `.bin` files in `mrpackages/`. Install all at once: copy `to-device/` to the Kindle, eject, type `;log mrpi` in the search bar.

## Status (2026-12-11)

Done:
- [x] Jailbreak, KOReader, KTerm
- [x] KUAL + MRPI, USBNetwork and ScreenSavers hack installed in one MRPI run
- [x] Online Screensaver: manual "Update now" downloads the test image from HA and shows it on the lock screen
- [x] Decided: own renderer in py-play; wake panel for controls
- [x] SSH over Wi-Fi from the Mac (`ssh kindle`)
- [x] Python 3.9.8 on the PATH; FBInk at `/mnt/us/usbnet/bin/fbink`
- [x] Online Screensaver auto-download enabled (2026-12-10 22:58)

- [x] Timer wakes work and follow the schedule (night of 2026-12-10)
- [x] Auto-refresh confirmed 2026-12-11: each timer wake reaches the network in 3–4 s, downloads on the first try and returns to the screensaver
- [x] py-play lock screen `/kindle.png` deployed (#118) and shown on the Kindle; LAN NodePort 30799, public path 401
- [x] Wake panel: py-play routes deployed (#120); daemon verified on the device 2026-12-11 (wake, actions, header → Kindle UI, power, idle sleep) and started at boot
- [ ] After merging this branch: Kindle battery appears as `sensor.kindle_battery` in HA; the lock screen updates right after the panel closes

## Online Screensaver notes

- This fork wakes the device with `lipc-set-prop com.lab126.powerd rtcWakeup`; `RTC` in `config.sh` and the bundled `rtcwake` are unused, so MobileRead's rtc0/rtc1 advice doesn't apply.
- `SCREENSAVERFILE` is `bg_ss00.png`, the name linkss uses on the PW2. Keep it the only file in `linkss/screensavers/`; after adding or removing files there, KUAL → Screen Savers → Restart framework now.
- The image must be exactly 758×1024 and 8-bit grayscale PNG (`eips` rejects anything else).
- `TEST_DOMAIN` is pinged before each download; it's the HA IP to avoid DNS.
- After a **timer** wake the Kindle keeps Wi-Fi off (`cmState=NA`); manual wakes reconnect. Restarting Wi-Fi (`wirelessEnable` 0 → 1) doesn't help, and `deferSuspend` is refused in that state (`lipcPropErrInvalidState`). So `update.sh` tries one ping; if that fails and powerd says `Screen Saver`, it wakes the UI with `lipc-set-prop -i com.lab126.powerd wakeUp 1`, downloads, and goes back to the screensaver with `powerButton 1` (both verified by hand on 2026-12-11). The screen shows the book page for a few seconds on each timer update. Failures log `diag:` lines (powerd state, `wlan0`).
- Downloads use `curl -f` (an HTTP error is a failure, not a PNG) with 3 attempts, 3 s apart; each miss logs `Download attempt N failed`.
- `lipc-probe -v com.lab126.powerd` / `com.lab126.wifid` lists the available properties. Its output includes saved Wi-Fi networks and credentials' usernames: never commit it.
- Log: `/tmp/onlinescreensaver.log` on the Kindle.
- The folder must be named `onlinescreensaver`: scripts hardcode `/mnt/us/extensions/onlinescreensaver`.
- Battery: reaches HA through py-play (see Server side). The fork's `WEBHOOKADR` POST stays unused.
- Testing without HA: `python3 -m http.server 8000` in a folder with a test PNG, and point `IMAGE_URI` at it.

## Kindle setup

### SSH over Wi-Fi (USBNetwork)

With the Kindle mounted over USB:
- `usbnet/etc/config`: `USE_WIFI="true"`, `USE_WIFI_SSHD_ONLY="true"` (USB stays mass storage). UNIX line endings only.
- `usbnet/etc/authorized_keys`: an **RSA** public key (ed25519 is a reported gotcha): `ssh-keygen -t rsa -b 4096 -f ~/.ssh/kindle_rsa`
- On the Kindle: KUAL → USBNetwork → Toggle USBNetwork. Give it a DHCP reservation on the router.
- `~/.ssh/config` on the Mac:
  ```
  Host kindle
    HostName 192.168.4.32
    User root
    IdentityFile ~/.ssh/kindle_rsa
    PubkeyAcceptedAlgorithms +ssh-rsa
    HostKeyAlgorithms +ssh-rsa
  ```
- Once it works, enable it at boot from the USBNetwork KUAL menu. If `ssh kindle` times out, first check that USBNetwork is actually running (`ps aux | grep -i sshd` in KTerm; plain `ps` only shows KTerm's own session). The Kindle's firewall drops pings, so a failed `ping` proves nothing.
- The Kindle prints `Welcome to Kindle!` on every SSH session; strip it when capturing command output in scripts.
- To keep it awake while testing: `lipc-set-prop com.lab126.powerd preventScreenSaver 1` (set back to `0` afterwards).
- If `scp` fails: `cat file | ssh kindle 'cat > /mnt/us/path'`.

### Python

Put `Update_python3_0.15.N_install_pw2_and_up.bin` in `mrpackages/` and run MRPI again (`;log mrpi`, or KUAL → Helper → Install MR Packages). Verified: `python3` is on the PATH (3.9.8) and FBInk comes with USBNetwork at `/mnt/us/usbnet/bin/fbink`.

## Server side (py-play)

- `/kindle.png`: 758×1024 8-bit grayscale, drawn with Pillow in `apps/py-play/src/play/kindle/` (`render.py` layout, `ha.py` entity IDs; route, auth and failure behaviour in `apps/py-play/AGENTS.md`). Preview with sample data: `uv run python -m play.kindle.render out.png`. Data from HA's REST API with a long-lived token, `HA_TOKEN` in `infra/credentials/play.env` (reaches the cluster as the `play-credentials` Secret; never in values). The Kindle passes `?batt=<n>` (`update.sh`, the wake panel); py-play draws it in the footer and writes it to HA as `sensor.kindle_battery` (`POST /api/states`, no HA config; HA forgets it on restart until the next fetch, at most 15 min by day).
- Lock screen, top to bottom (settled 2026-12-11 after three design rounds; refine, don't redesign):
  - Header: date; next sunrise/sunset (`sensor.sun_next_rising`, `sensor.sun_next_setting`, UTC timestamps).
  - Hero: inside temp (Airthings `sensor.view_plus_temperature`); beside it, small with icons, living room and garage (Verisure smoke detectors `sensor.smoke_detector_olohuone_temperature`, `sensor.smoke_detector_varasto_temperature`; "Varasto" is the garage).
  - Air row with good/fair/poor chips: humidity, VOC, PM2.5 (`sensor.view_plus_humidity`, `_vocs`, `_pm2_5`), CO₂ (`sensor.vallox_carbon_dioxide`).
  - Weather row: "Now" = today's icon (`weather.forecast_home`) and Vallox / heat pump outdoor (`sensor.vallox_outdoor_air` / `sensor.cu401b_s_outside_temperature`, the Viessmann), then 3 days with icon and min/max.
  - Bottom: unlabelled icon pills on the left (grey outline when off, filled black with watts when on): air-flow icon + Vallox profile (`sensor.vallox_current_profile`), plug = Ulko (`switch.deltacooutdoor_socket_1`, watts from `sensor.deltacooutdoor_power` when on), car = car charger (`switch.smart_socket_ip44_socket_1`, `sensor.smart_socket_ip44_power`); on the right ⚡ kWh today (`sensor.electricy_15min_consumption`, a Wh running total that resets at midnight).
  - Not on screen by choice: spot price, weather trend graphs, temperature charts (flat most days), device battery warnings (the Kindle's own battery stays in the footer).
- Exposure: NodePort 30799 (`play-lan` Service) for LAN access (the Kindle can't do Cloudflare Access). Anything on the LAN can read the images; actions also need the `X-Panel-Key` header (`KINDLE_PANEL_KEY`, a random key on the Kindle, not the HA token), and a custom header also stops cross-site browser POSTs. Through the tunnel the routes return 401 (`lan_or_user`); to view in a browser, add the path to `play_private` in `infra/terraform/access.tf`.
- Follow the root rules: ship through a PR and ArgoCD, never `helm upgrade` from here.

## Wake panel (design notes)

- Layout (settled 2026-12-11, refine don't redesign), top to bottom: header (inside temp, no clock); Scenes tiles Bright / Eat / Movie / Sleep (`scene.light_bright_2`, `light_eat_2`, `light_scene_movie_2`, `light_sleep_2`; the un-suffixed ones are dead); Living room and Bathroom step bars off/10/25/50/75 with the live % (`light.spotit_4`, `light.spotit_5`); Lights & TV toggles Wall, WC (`light.seinavalot_2`, `light.spotit_6`) and TVs Frame, RollIt, YYY (`media_player.samsung_the_frame_65`, `rollit`, `samsungyyy`); Blinds Open / Close (scenes, small buttons); then the lock screen's bottom pills, tappable: Vallox toggles Home ↔ Boost (`fan.set_preset_mode`; any other profile goes to Home), UlkoPower and Charger toggle the sockets.
- Left out by choice: All lights off, outdoor lights, alarm (needs a PIN), siren, camera switches. Step bars instead of drag sliders (e-ink can't redraw while dragging). Scenes and blinds are stateless, so the daemon gives the tap feedback.
- TVs: the Samsungs expose only turn_off in HA (no Wake-on-LAN set up), so the server sends turn_off when on and turn_on when off; turn_on returns 502 (Wake-on-LAN skipped by choice).
- Daemon rule: toggles and the Vallox pill are not idempotent, so never retry an action POST and ignore taps until the redraw lands.
- Daemon (`wakepanel.py`): listens to `lipc-wait-event -m com.lab126.powerd outOfScreenSaver,goingToScreenSaver` (restarted if it exits). On wake: `killall -STOP cvm`, grab the touchscreen (`EVIOCGRAB`; taps made before the grab stay queued in the paused UI and run on resume, so wait for the panel before tapping), draw the last panel from `/tmp/wakepanel.png` at once, then fetch a fresh one, retrying every 1.5 s while Wi-Fi comes up. Taps are ignored until that first refresh, so nothing acts on the stale image. Redraws are partial: py-play writes the panel PNG with no row filters, so the daemon inflates it (stdlib `zlib`), compares rows with what's on screen (drawn from a private copy, `/tmp/wakepanel.shown.png`, since `update.sh` may swap the cache meanwhile) and refreshes only the changed strips (`fbink -b -g`, then `--refresh=` per strip, GL16, no flash); nothing changed → no redraw, any other PNG → full redraw. The cache stays current: it's refreshed after each panel close and on every Online Screensaver timer wake (`PANEL_URI` in its `config.sh`), and the header has no clock (dropped 2026-12-12 so unchanged panels stay byte-identical). If `cvm` is already stopped (KOReader), the panel doesn't open; `/tmp/wakepanel.paused` marks a pause that is ours, and only then do the daemon, its restart and `stop.sh` resume `cvm`. Tap: black fill on the tile (FBInk `--cls`, DU waveform), one POST, redraw 1 s later, taps ignored until then.
- Exits: power press → with `cvm` paused powerd sends no `goingToScreenSaver` (seen 2026-12-12), so the daemon reads `KEY_POWER` itself from the input device that has it (not grabbed), resumes `cvm` and sends `powerButton 1` unless the screensaver comes up within 3 s on its own (no double toggle); presses timestamped before the panel opened are the wake press and are ignored (evdev times are assumed to be wall-clock; if `power key ignored (wake)` shows for real presses, they aren't); a `goingToScreenSaver` while open still just resumes; 45 s without taps → the same, then `powerd powerButton 1`; tap the header (y < 90, the "Home" title) → resume and open the Kindle home screen (the way to KUAL and books). A `finally` and the SIGTERM/SIGHUP handlers always resume `cvm`; any error from py-play only skips that refresh or action.
- After closing to the screensaver (power or idle), the daemon fetches `/kindle.png` into `bg_ss00.png` and redraws it, so the lock screen shows what the panel changed. Best effort: if Wi-Fi is already off, the old image stays until the next timer refresh.
- Timer wakes: Online Screensaver's `update.sh` touches `/tmp/wakepanel.skip` around its `wakeUp` … `powerButton`, and the daemon skips wakes while the flag is under 3 min old.
- Touch: the device with `ABS_MT_POSITION_X` in `/proc/bus/input/devices` (override `WAKEPANEL_DEV`), scaled by its `EVIOCGABS` range. On the PW2 it is `/dev/input/event1`, multitouch, ranges 0–757 × 0–1023 (already screen pixels, no swap/flip), and it reports each lift twice (`ABS_MT_TRACKING_ID -1`, `BTN_TOUCH 0`), so a lift only counts after a press. If taps land in the wrong place, `wakepanel.py touch-test` prints mapped coordinates; fix with `WAKEPANEL_TOUCH=swap,flipx,flipy`.
- Run: KUAL → Wake panel → Start (background, until reboot) or Start at boot (upstart job `wakepanel`, respawns). Log `/tmp/wakepanel.log`. Testing over SSH: `bin/run.sh show` opens the panel immediately. Upstart's `start`/`stop` aren't on the SSH PATH; restart the boot job with new code via `ssh kindle 'PATH=$PATH:/sbin:/usr/sbin; stop wakepanel; start wakepanel'` (verified 2026-12-11), or `kill $(cat /tmp/wakepanel.lock)` and upstart respawns it.

## Gotchas

- Plain **HTTP + IP addresses** on the Kindle; its curl, OpenSSL and DNS are old.
- The screensaver takes no touch input; controls work only after waking the Kindle.
- The jailbreak blocks updates. Don't factory reset; after any reset, reinstall the hotfix, then KUAL.
- macOS leaves `._*` and `.DS_Store` on the drive: copy with `rsync --exclude '._*' --exclude .DS_Store`, then `dot_clean -m /Volumes/Kindle`.
- The HA long-lived token stays on the server. The Kindle only knows py-play URLs and the panel key.
- Wake panel stuck with the UI frozen: `killall -CONT cvm` over SSH, or hold power ~40 s. If it breaks at boot, delete `extensions/wakepanel/bin/wakepanel.py` over USB.
- With KOReader in front, KOReader may hold the touchscreen grab; the wake panel is meant for the stock UI.

## References

- NiLuJe snapshots (usbnet, linkss, MRPI, KUAL): https://www.mobileread.com/forums/showthread.php?t=225030
- Online Screensaver (original): https://www.mobileread.com/forums/showthread.php?t=236104
- Online Screensaver fork in use: https://github.com/poja1993/onlinescreensaver
- sibbl renderer (rejected, but has useful e-ink notes): https://github.com/sibbl/hass-lovelace-kindle-screensaver
- FBInk: https://github.com/NiLuJe/FBInk
- kindle-dash (framework pause pattern): https://github.com/pascalw/kindle-dash
- KUAL/MRPI guide: https://kindlemodding.org/jailbreaking/Legacy/post-jailbreak/installing-kual-mrpi/
- USBNetwork wiki: https://wiki.mobileread.com/wiki/USBNetwork
- Kindle modding FAQ (soft-float vs hard-float): https://kindlemodding.org/jailbreaking/jailbreak-faq
