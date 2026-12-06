# Native macOS Daedalus.app — CI-first packaging

This is a **development preview** of the native Fluent desktop GUI. It does not embed the server, an IkaBot game session, saved credentials, browser profiles, or existing scraper settings. The built-in login and task controls depend on the separate backend and still require owner-supervised live acceptance.

The build is adapted from the owner's earlier `packaging/build_macos_app.py` for the private PySide6 GUI. The previous tool installed IkaBot.app into `/Applications`, seeded a legacy configuration file, and bundled Selenium/undetected-chromedriver. **All three behaviors are intentionally absent here.**

## Local macOS build

Requires a Mac, Python 3.11+, and project dependencies:

```bash
python -m pip install -e ".[desktop,macos-build]"
python packaging/build_macos_app.py --output-dir dist --adhoc-sign
open dist/Daedalus.app
```

You can inspect the command on any platform without building:

```bash
python packaging/build_macos_app.py --dry-run
```

The bundle uses the committed `assets/brand/app-icons/macos/Daedalus.icns` as its Dock/Finder icon and ships the same brand as a Qt window icon via the package resources. Assets may be regenerated with `python packaging/generate_brand_assets.py` after installing `.[desktop]`.

The script creates the native PyInstaller `Daedalus.app` bundle from the **checked-out Daedalus source**. It never modifies `/Applications`. It does not seed `~/.ikabot` or `~/.config/daedalus`.

The `--adhoc-sign` option creates an **ad-hoc signature** suitable for local testing; it is not notarized and is not a Developer ID signature. Gatekeeper may prevent installation by other users, so do not represent this as a production-signed public release.

## Isolated executable smoke test

Run `dist/Daedalus.app/Contents/MacOS/Daedalus --synthetic-smoke` on a Mac with an active desktop session. This explicit test mode uses temporary settings, disables saved connection recovery and starts only the existing loopback synthetic backend. It checks two fictional accounts, combined warehouse results, the 33 native automation editors with dispatch disabled, navigation, theme switching and clean shutdown. It must not be used as evidence of live task execution. The build embeds a source-derived public capability snapshot exclusively for synthetic mode; no game engine or private runtime data is needed for this inventory.

## macOS drag-and-drop DMG — preferred installation

Daedalus follows BlindBase's **GitHub Releases** distribution model: a verified
`Daedalus-macos-preview.dmg` is attached directly to a public prerelease,
**not wrapped in an Actions ZIP**.

1. Open [Daedalus Releases](https://github.com/itshak/Daedalus/releases)
   and select the latest **Desktop Preview** prerelease.
2. Click `Daedalus-macos-preview.dmg` under **Assets**. Your browser downloads
   the **DMG itself**, without another ZIP extraction step.
3. Open the DMG. The folder now matches BlindBase's HFS+ DMG:
   **Daedalus.app**, **Applications** shortcut and **readme_first.txt**.
   Daedalus additionally offers **Install Daedalus.command** because its
   verified app-specific quarantine-clearing behavior is already covered by
   synthetic macOS CI.
4. **For an install without opening Privacy & Security**, explicitly run
   **Install Daedalus.command**. It checks the bundle signature, installs into
   `~/Applications`, removes only the installed app's quarantine attribute,
   and never changes global Gatekeeper settings. Finder may open the command in
   Terminal; if Finder restricts the command itself, open Terminal and run
   `bash "/Volumes/Daedalus/Install Daedalus.command"` instead.
   Then launch Daedalus from Applications.
5. **Alternatively, to reproduce BlindBase's exact manual drag-and-drop
   instructions**, drag **Daedalus.app** onto **Applications**, then run
   `xattr -cr /Applications/Daedalus.app` in Terminal before first launch.
   This is the same explicit command BlindBase ships in its
   `readme_first.txt`. Do this only for an installer you trust.

Each successful `main` build publishes a separate preview tagged
`desktop-preview-<12-character commit SHA>`, alongside
`Daedalus-macos-preview.dmg.sha256` for file integrity checks. Pull-request
builds never publish public releases. GitHub Actions may still retain
ZIP-wrapped artifacts for CI debugging; those are **not** the primary download.


**Gatekeeper limitation:** BlindBase's actual DMG builder packages a `readme_first.txt` advising `xattr -cr` for first installations. Its in-app quarantine-clearing command works **after** an app update and cannot resolve an app's first launch. Daedalus reproduces that documentation and HFS+ image format, while additionally embedding the already-reviewed explicit installer. The command must be run by the user; macOS does not permit DMGs to silently auto-execute commands. Installing by drag-and-drop without following either quarantine-clearing option can still produce the macOS Privacy & Security warning. These preview binaries are **not Apple notarized**. A normal first-launch experience on other people's Macs requires Apple Developer ID signing and notarization. Never globally disable Gatekeeper.

The legacy **Daedalus-macos-app-preview** ZIP artifact continues as a secondary CI/testing download and includes the same installer, but is no longer needed to get it.

## Local macOS DMG build

After building the signed local preview app as above, run:

```bash
python packaging/build_macos_dmg.py --app dist/Daedalus.app --output dist/Daedalus-macos-preview.dmg
```

This verifies the ad-hoc code signature and bundle identifier, creates an
**HFS+** read/write image as in BlindBase, stages the app using `ditto`, adds
an `/Applications` symlink, includes `readme_first.txt` and the opt-in
installer, converts to compressed **UDZO**, and verifies the disk image.
No Finder Automation permission or desktop session is required.

## GitHub CI

The `macos-app.yml` workflow builds a DMG, mounts it on the macOS runner,
checks the app and Applications symlink, verifies the code signature, and
tests the quarantine-clearing installer **both from the legacy ZIP and from
the new mounted DMG**, without modifying global Gatekeeper settings.
**Only after these pass**, a separate
`main`-only job with scoped `contents: write` permission publishes the
exact DMG as a **GitHub prerelease asset** with a SHA-256 checksum.
Pull-request jobs have read-only repository permissions; they cannot
publish releases. The workflow does not notarize the app, install it in
the runner's system Applications directory, or publish an automatic update feed.

## Native browser requirements

The ad-hoc signed preview now bundles `PySide6.QtWebEngineCore`, `PySide6.QtWebEngineWidgets`, `QtWebEngineProcess`, resource files, and the `cryptography` implementation used for one-use encrypted session handoff. The macOS CI build verifies the modules and helper process are present. Native Qt tests use synthetic Gameforge accounts and no live login; macOS real CAPTCHA and binary execution still require owner acceptance. Browser profile data is off-the-record and not packed into the application artifact.


## Automatic Gameforge Selenium support (headless default)

The macOS preview now includes `selenium`, `undetected-chromedriver`
and `webdriver-manager` in `daedalus[desktop]` and the PyInstaller bundle.
Google Chrome or a compatible ChromeDriver is still needed on the Mac,
and first-use driver provisioning may require access to its official
distribution endpoints. The app uses headless Chrome for normal login and
opens visible Chrome when a CAPTCHA is detected or headless login fails.
The original warehouse bot's legacy config/session files are read only
for explicitly selected accounts and never bundled into the installer.
The app passes only an encrypted world-cookie handoff to the backend;
no automated CAPTCHA solving is implemented. macOS packaging CI is
synthetic and does not log into Gameforge.
