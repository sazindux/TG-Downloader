# TGDrop v1.2.1

Portable, cross-platform Telegram Media Downloader built with **Python 3.13**, **Telethon**, **cryptg**, and **PySide6-Essentials**, now wearing a **minimalist Apple / Google / Linear-grade UI** with buttery-smooth transitions.

> **Unofficial Client Notice:** TGDrop is an unofficial desktop tool that uses the official Telegram API. It is not affiliated with Telegram FZ-LLC and does not use official Telegram logos or branding. Your API credentials and login session stay strictly on your device.

## What's New in v1.2.1

A refinement pass over the v1.2.0 minimalist redesign, focused on motion quality, render efficiency, and layout correctness:

- **Refined design system:** electric-azure accent (`#3B82F6`) with dedicated hover states, WCAG-AA-tuned semantic colors (softer danger red on dark, brighter chip tints), azure focus rings, and slimmer 40px inputs / 36px buttons.
- **New gradient brand mark:** sculpted azure-gradient squircle with a twin-chevron drop + catch-tray glyph (dark and light variants), theme-aware everywhere including the sidebar and floating cards.
- **Smoother motion everywhere:** 165 ms fades / 175 ms OutQuart geometry, animated height expand/collapse for settings sections and error banners, hover states on AnimatedToggle, indicator snap-on-show for segmented pills and the nav rail, and zero graphics-effect allocation under **Reduce motion**.
- **Zero-repolish progress ticks:** download rows cache thumbnails, status pills, and elided text, so 200 ms progress ticks no longer trigger disk I/O or QSS re-polishing — the list stays perfectly smooth with dozens of active rows.
- **Composer focus ring:** the Fetch composer gains a true focus glow driven by an event filter (zero per-keystroke repolish), live selected-size accounting on the action bar, and an engine chip that reflects the real connections-per-file setting.
- **Login & API Setup layout fixes:** stable card metrics across Phone -> OTP -> 2FA, top-aligned numbered steps with inline copy chips, cross-platform monospace OTP font (system fixed font), theme-aware brand logos, and guarded clipboard / focus callbacks.
- **Fixes:** the Downloads empty state could flash alongside populated rows on first paint; icon caching is now DPR-capped (1.5x-3.0x) for lower RAM on mixed-DPI setups, and avatars render with guaranteed contrast.

## Download

Grab the latest build directly below (or browse all versions on the [Releases page](https://github.com/sazindux/TG-Downloader/releases)):

| System | File | Size (v1.2.1) | Notes |
| --- | --- | --- | --- |
| Windows (64-bit) | [TGDrop-windows-x64.zip](https://github.com/sazindux/TG-Downloader/releases/latest/download/TGDrop-windows-x64.zip) | 46.6 MB | Extract the folder and run `TGDrop.exe` |
| macOS (Apple Silicon) | [TGDrop-macos-arm64.dmg](https://github.com/sazindux/TG-Downloader/releases/latest/download/TGDrop-macos-arm64.dmg) | 39.4 MB | Recommended disk image for M-series Macs |
| macOS (Apple Silicon) | [TGDrop-macos-arm64.zip](https://github.com/sazindux/TG-Downloader/releases/latest/download/TGDrop-macos-arm64.zip) | 34.3 MB | Portable zip archive for M-series Macs |
| Linux (64-bit / x86_64) | [TGDrop-linux-x64.tar.gz](https://github.com/sazindux/TG-Downloader/releases/latest/download/TGDrop-linux-x64.tar.gz) | 83.3 MB | Extract with `tar -xzf TGDrop-linux-x64.tar.gz` and run `TGDrop` |

*Skip `Source code (zip)` and `Source code (tar.gz)` unless you want to build from source.*

### How to Check Your PC

- **Windows:** Open **Settings > System > About** and check **System type**. If it says `64-bit operating system` (`x64-based processor`), download [TGDrop-windows-x64.zip](https://github.com/sazindux/TG-Downloader/releases/latest/download/TGDrop-windows-x64.zip).
- **macOS:** Click the **Apple menu > About This Mac** and check **Chip**. If it shows `Apple` (M-series / Apple Silicon), download the [`.dmg`](https://github.com/sazindux/TG-Downloader/releases/latest/download/TGDrop-macos-arm64.dmg) or [`.zip`](https://github.com/sazindux/TG-Downloader/releases/latest/download/TGDrop-macos-arm64.zip) above. Intel-based Macs are not included in this build.
- **Linux:** Run `uname -m` in a terminal. If it prints `x86_64`, download [TGDrop-linux-x64.tar.gz](https://github.com/sazindux/TG-Downloader/releases/latest/download/TGDrop-linux-x64.tar.gz).

### First Launch & Troubleshooting

- **API Setup:** On first launch, follow the built-in guided setup to enter your own free `api_id` and `api_hash` from `my.telegram.org` (auto-fills from clipboard), then sign in with your phone number, OTP, and 2FA password if enabled. Your credentials and session stay only on your device.
- **Unsigned app warnings:** On Windows SmartScreen, click **More info > Run anyway**. On macOS Gatekeeper, right-click `TGDrop.app` -> **Open** (or go to **System Settings > Privacy & Security > Open Anyway** / run `xattr -cr TGDrop.app` in Terminal).
- **Linux minimal distros:** If the window fails to launch, ensure `libxcb-cursor0` is installed (e.g., `sudo apt install libxcb-cursor0`).
- **Play while downloading:** Installing **VLC** or **mpv** gives smooth streaming for `.mkv` and other formats while a download is still in progress.

## Key Features

- **Public-Safe Guided BYOK Setup (EN / සිංහල):** If a build has no bundled API credentials, TGDrop launches straight into a 4-step Guided API Setup screen with an English / Sinhala toggle, one-click `my.telegram.org` launcher, copyable app-name chips (`TGDrop Client`, `tgdropapp`), and privacy-scoped clipboard auto-detection (rejects BotFather tokens automatically).
- **Direct Telegram-Only Traffic (Carrier Package Compatible):** Connects directly to official Telegram MTProto servers (`proxy=None` by default) with zero external telemetry, zero remote fonts, and zero background update pings. Ideal for Sri Lankan and carrier Telegram data packages.
- **IDM-Style Multi-Connection Engine:** Downloads 512 KB aligned chunks across 1–8 parallel per-DC `MTProtoSender` connections accelerated by `cryptg`, using proper `InvokeWithLayerRequest(InitConnectionRequest(...))` handshakes on every connection, automatic `FileReferenceExpiredError` refresh, per-worker `FloodWaitError` backoff, and single-stream resilience fallback.
- **Play Video While Downloading:** Click the Play / Stream button on any downloading, paused, or queued video/audio row to stream immediately over a loopback-only (`127.0.0.1`) HTTP Range server with priority head/tail MP4 `moov` scheduling — auto-launching VLC, mpv, a custom player, or your browser.
- **Crash-Safe SQLite WAL Resume:** Completed chunk indices persist in `TGDropData/tgdrop.db`. Interrupted downloads recover automatically to `PAUSED` on restart and resume only missing chunks.
- **Portable Storage:** Keeps `TGDropData/` and `Downloads/` beside the executable (or beside `TGDrop.app` on macOS), falling back cleanly to OS user directories if launched from a read-only path.

## Local Development (Python 3.13)

```bash
python3.13 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest -v
python -m app.main
```

Optional environment variables or local build-time injection (never commit `app/build_config.py`):

```bash
export TG_API_ID=12345678
export TG_API_HASH=0123456789abcdef0123456789abcdef
python scripts/inject_build_config.py
```

Offscreen UI smoke test (screenshots land in `/tmp/render/ui`, outside the repo):

```bash
QT_QPA_PLATFORM=offscreen python scripts/smoke_test_ui.py
```

## Automated Cross-Platform Builds (GitHub Actions)

Public builds work out of the box with zero repository secrets (users enter their own free `api_id`/`api_hash` via the Guided Setup screen). CI carries a public-safe guard that fails any build attempting to bundle credentials.

Push a version tag to build Windows, Linux, and macOS artifacts and publish a GitHub Release:

```bash
git tag v1.2.1
git push origin v1.2.1
```

## Security & Licensing

- Never commit `app/build_config.py`, `.env`, or `*.session*` files. All are excluded in `.gitignore` and checked by CI.
- Logs in `TGDropData/logs/tgdrop.log` automatically redact phone numbers, hashes, codes, and passwords.
- See `THIRD_PARTY_NOTICES.md` for open-source library licenses (Telethon MIT, PySide6-Essentials LGPLv3, cryptg CC0, qasync BSD-2-Clause).
