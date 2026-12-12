# to-device

Mirror of the Kindle's USB root (`/mnt/us`), keeping the folder structure. Don't copy this README. Background: `../AGENTS.md`.

## Contents

| Path | In git |
|---|---|
| `extensions/onlinescreensaver/` | Yes: our edited copy of the poja1993 fork |
| `extensions/wakepanel/` | Yes: the wake panel daemon (KUAL menu "Wake panel"); its `key` file is not |
| `extensions/MRInstaller/` | No: MRPI 1.7.N r19303 |
| `mrpackages/*.bin` | No: KUAL (coplate booklet), USBNetwork, linkss, Python 3.9 (see `../AGENTS.md` → Packages) |

## Our changes to Online Screensaver

- `config.sh`: `IMAGE_URI` = py-play `/kindle.png`, `PANEL_URI` = py-play `/kindle/panel.png`, `TEST_DOMAIN` = HA IP, `SCREENSAVERFILE` = `bg_ss00.png` (linkss' PW2 name; the fork used the Touch's `bg_xsmall`), schedule 15 min 06–23 and 120 min at night, `NETWORK_TIMEOUT=60`.
- `update.sh`:
  - Timer wakes: wakes the UI (`powerd wakeUp`), downloads, returns with `powerd powerButton`; touches `/tmp/wakepanel.skip` meanwhile; logs `diag:` lines on failure.
  - Downloads: `curl -f`, 3 tries; appends `?batt=<battLevel>`; also saves the panel to `/tmp/wakepanel.png`.
  - Fixes: quoted `WEBHOOKADR` and `DONOTRETRY` tests; dropped the `eips "Batt:…"` overlay.
- `checkschedule.sh`: `source ./config.sh` and `./utils.sh` (busybox searches PATH without the `./`).

## Copying

Full install over USB, from the repo root:

```sh
rsync -rv --exclude README.md --exclude '.DS_Store' --exclude '._*' kindle/to-device/ /Volumes/Kindle/
dot_clean -m /Volumes/Kindle
```

Then eject and type `;log mrpi` in the search bar.

Over SSH (USBNetwork on). Name each target file, so a lost destination can't copy one file over another:

```sh
# wake panel + its key (KINDLE_PANEL_KEY from infra/credentials/play.env)
scp -r kindle/to-device/extensions/wakepanel kindle:/mnt/us/extensions/
grep '^KINDLE_PANEL_KEY=' infra/credentials/play.env | cut -d= -f2- | ssh kindle 'cat > /mnt/us/extensions/wakepanel/key'

# one changed file, then restart the daemon if it was wakepanel.py
scp kindle/to-device/extensions/onlinescreensaver/bin/update.sh kindle:/mnt/us/extensions/onlinescreensaver/bin/update.sh
ssh kindle 'PATH=$PATH:/sbin:/usr/sbin; stop wakepanel; start wakepanel'
```
