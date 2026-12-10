# kindle/AGENTS.md

Turning an old Kindle Paperwhite 2 into a Home Assistant e-ink wall panel. Adds to the root `AGENTS.md`. Nothing here is deployed by CI; files reach the Kindle by USB copy (later SSH), and the server side lives in HA and k3s.

## Goal

1. **Display:** an HA dashboard is rendered to a PNG on a server. The Kindle wakes on a timer, downloads it, shows it as the screensaver, and sleeps again.
2. **Controls:** buttons in a KUAL menu on the Kindle, each running `curl` against an HA **webhook** automation.

Rejected: the full HA frontend in the Kindle browser (too heavy for old WebKit); kiosk mode with `~ds` (1–3 days of battery, may not work on current firmware); kindle-dash style with the Kindle UI stopped (no KUAL while running, only tested on a K4NT); KOReader's SSH server (old Dropbear, only while KOReader is open, deprecated).

## Architecture

```
HA (Lovelace view /lovelace/kindle, e-ink theme)
   │  headless Chrome screenshot (cron)
   ▼
Renderer: sibbl/hass-lovelace-kindle-screensaver  (k3s pod, :5000)   ← not built yet
   │  GET http://<renderer>:5000/   (8-bit grayscale PNG, 758x1024)
   ▼
Kindle PW2: Online Screensaver (KUAL ext) → writes /mnt/us/linkss/screensavers/bg_ss00.png
            wakes via powerd rtcWakeup every N min, fetches, displays, sleeps

Kindle PW2: KUAL "HA Controls" ext → curl -X POST http://<ha>:8123/api/webhook/<id>   ← not built yet
   ▼
HA automations with webhook triggers (local_only)
```

Until the renderer exists, Online Screensaver fetches a static test image from HA: `http://192.168.4.81:8123/local/kindle/kindle-test.png`, which is `/mnt/kingston/home/config/ha/www/kindle/kindle-test.png` on the Pi (HA's `/config` hostPath, see `infra/helm-chart/values.yaml`). `/local/` needs no login, so put nothing but screensaver images there.

## Layout

| Path | What |
|---|---|
| `to-device/` | Mirror of the Kindle's USB root (`/mnt/us`). Copy steps and the list of changes to vendor files are in `to-device/README.md` |
| `to-device/extensions/onlinescreensaver/` | Our edited copy of the poja1993 fork. `bin/config.sh` holds the URL and schedule |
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
| Online Screensaver | https://github.com/poja1993/onlinescreensaver (fork of https://www.mobileread.com/forums/showthread.php?t=236104) | Ships configured for a Kindle Touch |

Never put the uninstall `.bin` files in `mrpackages/`. Install all at once: copy `to-device/` to the Kindle, eject, type `;log mrpi` in the search bar.

## Status (2026-12-10)

Done:
- [x] Jailbreak, KOReader, KTerm
- [x] KUAL + MRPI, USBNetwork and ScreenSavers hack installed in one MRPI run
- [x] Online Screensaver: manual "Update now" downloads the test image from HA and shows it on the lock screen

Next:
- [ ] Online Screensaver: enable auto-download and confirm it wakes and refreshes on schedule
- [ ] USBNetwork: SSH over Wi-Fi from the Mac
- [ ] Renderer on k3s
- [ ] HA e-ink dashboard view
- [ ] HA webhook automations + KUAL controls extension
- [ ] Battery reporting to HA (optional)

## Online Screensaver notes

- This fork wakes the device with `lipc-set-prop com.lab126.powerd rtcWakeup`; `RTC` in `config.sh` and the bundled `rtcwake` are unused, so MobileRead's rtc0/rtc1 advice doesn't apply.
- `SCREENSAVERFILE` is `bg_ss00.png`, the name linkss uses on the PW2. Keep it the only file in `linkss/screensavers/`; after adding or removing files there, KUAL → Screen Savers → Restart framework now.
- The image must be exactly 758×1024 and 8-bit grayscale PNG (`eips` rejects anything else).
- `TEST_DOMAIN` is pinged before each download; it's the HA IP to avoid DNS.
- Log: `/tmp/onlinescreensaver.log` on the Kindle.
- The folder must be named `onlinescreensaver`: scripts hardcode `/mnt/us/extensions/onlinescreensaver`.
- Battery: `update.sh` POSTs `{"kindle_battery": "<n>"}` to `WEBHOOKADR` (an HA webhook URL) after each refresh while the screensaver is showing. An HA webhook automation can store it in an `input_number`. Alternative: the renderer's route (create `input_number` + `input_boolean` helpers, import the repo's blueprint, set `HA_BATTERY_WEBHOOK`, and patch `update.sh` to add `?batteryLevel=<n>&isCharging=<0|1>` to the image request; the renderer README has the patch). Battery level on the device: `gasgauge-info -c` or `lipc-get-prop com.lab126.powerd battLevel`.
- Testing without HA: `python3 -m http.server 8000` in a folder with a test PNG, and point `IMAGE_URI` at it.

## Next steps

### USBNetwork → SSH from the Mac

`usbnet/etc/` exists on the Kindle now that the package is installed. Over USB:
- `usbnet/etc/config`: `USE_WIFI="true"`, `USE_WIFI_SSHD_ONLY="true"` (USB stays mass storage). UNIX line endings only.
- `usbnet/etc/authorized_keys`: an **RSA** public key (ed25519 is a known gotcha): `ssh-keygen -t rsa -b 4096 -f ~/.ssh/kindle_rsa`
- On the Kindle: KUAL → USBNetwork → Toggle USBNetwork. Give it a DHCP reservation.
- `~/.ssh/config` on the Mac:
  ```
  Host kindle
    HostName <kindle-ip>
    User root
    IdentityFile ~/.ssh/kindle_rsa
    PubkeyAcceptedAlgorithms +ssh-rsa
    HostKeyAlgorithms +ssh-rsa
  ```
- No `scp` on the Kindle: `cat file | ssh kindle 'cat > /mnt/us/path'`.

### Renderer (k3s)

HA runs as a container in k3s, not HA OS, so there is no add-on store: the renderer is a k3s workload. Check that the image is published for `linux/arm64` before writing the chart. Repo: https://github.com/sibbl/hass-lovelace-kindle-screensaver.

```
HA_BASE_URL=http://192.168.4.81:8123
HA_SCREENSHOT_URL=/lovelace/kindle?kiosk
HA_ACCESS_TOKEN=<long-lived token>      # k8s Secret via infra/credentials, never in values
RENDERING_SCREEN_WIDTH=758
RENDERING_SCREEN_HEIGHT=1024
ROTATION=0                               # 90/270 if mounted landscape
GRAYSCALE_DEPTH=8
COLOR_MODE=GrayScale
CRON_JOB=*/5 * * * *                     # ≤ Kindle fetch interval
# tuning if needed: CONTRAST, BLACK_LEVEL, WHITE_LEVEL, REMOVE_GAMMA, DITHER
# optional: HA_THEME=<e-ink theme>, HA_BATTERY_WEBHOOK=<id>
```

- `?kiosk` needs the kiosk-mode frontend integration. The repo ships `lovelace-eink-theme.yml`.
- Numbered variables (`_2`, `_3`) add pages at `/2`, `/3`.
- LAN-only: no ingress or Cloudflare route. Then point `IMAGE_URI` at `http://<renderer-ip>:5000/`.
- Follow the root rules: own Helm chart, ships through a PR and ArgoCD, never `helm upgrade` from here.

### HA dashboard view

`/lovelace/kindle`: portrait 758×1024, black and white, large type, no animations, one screen without scrolling. Content suited to a 15-min refresh: outdoor temp and weather, indoor temps, open doors and windows, today's calendar, water-meter reading, Kindle battery.

### Controls: HA webhooks + KUAL extension

One HA automation per action (2024.10+ syntax):

```yaml
alias: Kindle – lights off
triggers:
  - trigger: webhook
    webhook_id: kindle_lights_off_<random>
    allowed_methods: [POST]
    local_only: true
actions:
  - action: light.turn_off
    target:
      area_id: living_room
mode: single
```

KUAL extension at `to-device/extensions/hacontrols/`:

`config.xml`
```xml
<?xml version="1.0" encoding="UTF-8"?>
<extension>
  <information>
    <name>HA Controls</name>
    <version>0.1</version>
    <author>Yan</author>
    <id>hacontrols</id>
  </information>
  <menus>
    <menu type="json" dynamic="false">menu.json</menu>
  </menus>
</extension>
```

`menu.json`
```json
{
  "items": [
    {
      "name": "Home Assistant",
      "priority": 0,
      "items": [
        { "name": "Lights off",  "priority": 1, "action": "bin/call.sh", "params": "kindle_lights_off", "exitmenu": false },
        { "name": "Movie scene", "priority": 2, "action": "bin/call.sh", "params": "kindle_movie",      "exitmenu": false }
      ]
    }
  ]
}
```

`bin/call.sh` (busybox `sh`; `chmod +x`)

```sh
#!/bin/sh
HA="http://192.168.4.81:8123"
if curl -s -m 10 -o /dev/null -X POST "$HA/api/webhook/$1"; then
  eips 1 38 "OK: $1            "
else
  eips 1 38 "FAILED: $1        "
fi
```

Webhook IDs act as passwords and this repo is public: keep the real IDs in a gitignored file (e.g. `menu.json` generated from a local list), never in committed JSON or HA YAML.

Possible later upgrade: a touch-zone dashboard (`lipc-set-prop com.lab126.powerd preventScreenSaver 1`, draw with `eips`/`fbink`, read taps from `/dev/input/eventX`). Needs permanent power.

## Gotchas

- Plain **HTTP + IP addresses** on the Kindle; its curl, OpenSSL and DNS are old.
- The screensaver takes no touch input; controls work only after waking the Kindle.
- The jailbreak blocks updates. Don't factory reset; after any reset, reinstall the hotfix, then KUAL.
- macOS leaves `._*` and `.DS_Store` on the drive: copy with `rsync --exclude '._*' --exclude .DS_Store`, then `dot_clean -m /Volumes/Kindle`.
- The HA long-lived token stays on the server. The Kindle only knows webhook IDs.

## Open decisions

- Which entities and scenes get KUAL buttons.
- Mounting orientation (`ROTATION`) and the day/night refresh schedule.

## References

- NiLuJe snapshots (usbnet, linkss, MRPI, KUAL): https://www.mobileread.com/forums/showthread.php?t=225030
- Online Screensaver (original): https://www.mobileread.com/forums/showthread.php?t=236104
- Online Screensaver fork in use: https://github.com/poja1993/onlinescreensaver
- Renderer: https://github.com/sibbl/hass-lovelace-kindle-screensaver
- KUAL/MRPI guide: https://kindlemodding.org/jailbreaking/Legacy/post-jailbreak/installing-kual-mrpi/
- USBNetwork wiki: https://wiki.mobileread.com/wiki/USBNetwork
- Kindle modding FAQ (soft-float vs hard-float): https://kindlemodding.org/jailbreaking/jailbreak-faq
