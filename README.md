# TGDrop

Portable, cross-platform Telegram Media Downloader built with **Python 3.13**, **Telethon**, **cryptg**, and **PySide6-Essentials**.

TGDrop lets you paste any Telegram post or album link (public, private, topic, or `NOFORWARDS` protected posts accessible to your signed-in account), inspect full captions and media items, copy or save captions as `.txt`, and download files at high parallel speed with crash-safe SQLite resume.

## Key Features

- **Zero-API-Prompt Startup:** Production builds embed your Telegram API credentials at build time via GitHub Secrets (`TG_API_ID` and `TG_API_HASH`), so end users launch straight to **Phone Number -> OTP -> 2FA Password**.
- **Direct Telegram-Only Traffic (Carrier Package Compatible):** Connects directly to official Telegram MTProto servers (`proxy=None` by default) with zero external telemetry, zero remote fonts, and zero background update pings. Ideal for Sri Lankan and carrier Telegram data packages.
- **IDM-Style Multi-Connection Engine:** Downloads 512 KB aligned chunks across 1–8 parallel per-DC `MTProtoSender` connections accelerated by `cryptg`, with transparent `FileReferenceExpiredError` refresh, per-worker `FloodWaitError` backoff, and atomic `.part` finalization.
- **Crash-Safe SQLite WAL Resume:** Completed chunk indices are persisted in `TGDropData/tgdrop.db`. Interrupted downloads recover automatically to `PAUSED` on restart and resume only missing chunks.
- **Portable Storage:** Keeps `TGDropData/` and `Downloads/` beside the executable (or beside `TGDrop.app` on macOS), falling back cleanly to OS user directories if launched from a read-only path.

## Local Development (Python 3.13)

```bash
python3.13 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

Set your personal Telegram API credentials from [my.telegram.org](https://my.telegram.org):

```bash
export TG_API_ID=12345678
export TG_API_HASH=0123456789abcdef0123456789abcdef
```

Or generate `app/build_config.py` locally (git-ignored):

```bash
python scripts/inject_build_config.py
```

Run tests and launch the app:

```bash
pytest -v
python -m app.main
```

## Automated Cross-Platform Builds (GitHub Actions)

1. Go to your GitHub repository: **Settings -> Secrets and variables -> Actions -> New repository secret**.
2. Add two secrets:
   - `TG_API_ID` — numeric API ID from [my.telegram.org](https://my.telegram.org)
   - `TG_API_HASH` — 32-character API Hash from [my.telegram.org](https://my.telegram.org)
3. Push a version tag to trigger Windows, Linux, and macOS builds and publish a GitHub Release automatically:

```bash
git tag v1.0.0
git push origin v1.0.0
```

### Release Artifacts

- **Windows:** `TGDrop-windows-x64.zip` (portable `TGDrop.exe`, no installer required).
- **Linux:** `TGDrop-linux-x64.tar.gz` (portable `TGDrop` binary). On minimal Linux distros, ensure `libxcb-cursor0` is installed (`sudo apt install libxcb-cursor0`).
- **macOS:** `TGDrop-macos-arm64.dmg` and `TGDrop-macos-arm64.zip` (`TGDrop.app`, ad-hoc signed). On first launch, right-click `TGDrop.app` -> **Open**, or run `xattr -cr TGDrop.app` to clear Gatekeeper quarantine.

## Security & Privacy Notes

- Never commit `app/build_config.py`, `.env`, or `*.session*` files. All are listed in `.gitignore` and verified by CI.
- Logs stored in `TGDropData/logs/tgdrop.log` automatically redact phone numbers, hashes, codes, and passwords.
- TGDrop uses the official Telegram API (`Telethon`). Use it only with accounts you own and content you have access to.
