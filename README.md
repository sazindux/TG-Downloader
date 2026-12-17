# TGDrop v1.1.0

Portable, cross-platform Telegram Media Downloader built with **Python 3.13**, **Telethon**, **cryptg**, and **PySide6-Essentials**.

> **Unofficial Client Notice:** TGDrop is an unofficial desktop tool that uses the official Telegram API. It is not affiliated with Telegram FZ-LLC and does not use official Telegram logos or branding. Your API credentials and login session stay strictly on your device.

## Key Features (v1.1.0)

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

## Automated Cross-Platform Builds (GitHub Actions)

Public builds work out of the box with zero repository secrets (users enter their own free `api_id`/`api_hash` via the Guided Setup screen). For private zero-API-prompt builds, optionally add `TG_API_ID` and `TG_API_HASH` under **Settings -> Secrets and variables -> Actions**.

Push a version tag to build Windows, Linux, and macOS artifacts and publish a GitHub Release:

```bash
git tag v1.1.0
git push origin v1.1.0
```

### Release Artifacts

- **Windows:** `TGDrop-windows-x64.zip` (portable `TGDrop.exe`, no installer required).
- **Linux:** `TGDrop-linux-x64.tar.gz` (portable `TGDrop` binary). On minimal Linux distros, ensure `libxcb-cursor0` is installed (`sudo apt install libxcb-cursor0`).
- **macOS:** `TGDrop-macos-arm64.dmg` and `TGDrop-macos-arm64.zip` (`TGDrop.app`, ad-hoc signed). On first launch, right-click `TGDrop.app` -> **Open**, or run `xattr -cr TGDrop.app` to clear Gatekeeper quarantine.

## Security & Licensing

- Never commit `app/build_config.py`, `.env`, or `*.session*` files. All are excluded in `.gitignore` and checked by CI.
- Logs in `TGDropData/logs/tgdrop.log` automatically redact phone numbers, hashes, codes, and passwords.
- See `THIRD_PARTY_NOTICES.md` for open-source library licenses (Telethon MIT, PySide6-Essentials LGPLv3, cryptg CC0, qasync BSD-2-Clause).
