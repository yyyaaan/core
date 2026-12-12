# to-device

Mirror of the Kindle's USB root (`/mnt/us`), keeping the folder structure. Don't copy this README. Background and status: `../AGENTS.md`.

## Contents

| Path | In git |
|---|---|
| `extensions/onlinescreensaver/` | Yes: our edited copy of the poja1993 fork |
| `extensions/wakepanel/` | Yes: our wake panel daemon (KUAL menu "Wake panel"); `key` inside it is not |
| `extensions/MRInstaller/` | No: MRPI 1.7.N r19303 |
| `mrpackages/Update_KUALBooklet_c6ac782_install.bin` | No: KUAL, coplate booklet build |
| `mrpackages/Update_usbnet_0.22.N_install_pw2_and_up.bin` | No: USBNetwork |
| `mrpackages/Update_linkss_0.25.N_install_pw2_and_up.bin` | No: ScreenSavers hack |

The gitignored packages come from NiLuJe's snapshots thread, https://www.mobileread.com/forums/showthread.php?t=225030; `../AGENTS.md` lists which archive each comes from.

## Changes to Online Screensaver (from the poja1993 fork)

- `config.sh`: `IMAGE_URI` points at py-play's `/kindle.png` (NodePort 30799), `TEST_DOMAIN` is the HA IP, `SCREENSAVERFILE` is `bg_ss00.png` (the name linkss uses on the PW2; the fork used the Touch's `bg_xsmall`), schedule every 15 min from 06:00 to 23:00 and every 120 min at night.
- `checkschedule.sh`: `source ./config.sh` and `./utils.sh` (busybox searches PATH without the `./`).
- `update.sh`: quoted the `WEBHOOKADR` test so an empty value no longer errors.
- `update.sh`: appends `?batt=<battLevel>` to `IMAGE_URI` so py-play can draw the Kindle's battery.
- `update.sh`: on a timer wake (powerd in `Screen Saver`, Wi-Fi stays off) wakes the UI with `powerd wakeUp` straight away, downloads, then returns to the screensaver with `powerd powerButton`; logs `diag:` lines on failure. Downloads retry 3 times with `curl -f`. Fixed the unset `DONOTRETRY` test. `config.sh`: `NETWORK_TIMEOUT=60`.
- `update.sh`: touches `/tmp/wakepanel.skip` for the length of a timer wake so the wake panel stays closed; dropped the `eips "Batt:…"` overlay (py-play draws the battery).
- `update.sh` + `config.sh` (`PANEL_URI`): after each download also saves py-play's wake panel to `/tmp/wakepanel.png`, so the panel shown on the next wake is current.

## Copying

Full install, from the repo root with the Kindle mounted:

```sh
rsync -rv --exclude README.md --exclude '.DS_Store' --exclude '._*' kindle/to-device/ /Volumes/Kindle/
dot_clean -m /Volumes/Kindle
```

Then eject, and on the Kindle type `;log mrpi` in the search bar.

Wake panel: copy the extension and create its key (the `KINDLE_PANEL_KEY` value from `infra/credentials/play.env`, one line):

```sh
scp -r kindle/to-device/extensions/wakepanel kindle:/mnt/us/extensions/   # or rsync to /Volumes/Kindle/extensions/ over USB
grep '^KINDLE_PANEL_KEY=' infra/credentials/play.env | cut -d= -f2- | ssh kindle 'cat > /mnt/us/extensions/wakepanel/key'
```

After a config change, copy just the extension:

```sh
rsync -rv --exclude '.DS_Store' kindle/to-device/extensions/onlinescreensaver/ /Volumes/Kindle/extensions/onlinescreensaver/
```
