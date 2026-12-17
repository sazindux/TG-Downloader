"""Generate app/build_config.py from TG_API_ID and TG_API_HASH environment variables.

Used during CI builds (GitHub Actions Secrets) or local release builds so end
users never see an API ID / API Hash setup prompt on first launch.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
TARGET_FILE = ROOT_DIR / "app" / "build_config.py"


def main() -> int:
    parser = argparse.ArgumentParser(description="Inject build-time Telegram API credentials.")
    parser.add_argument(
        "--allow-missing",
        action="store_true",
        help="Warn instead of failing if TG_API_ID / TG_API_HASH are absent (e.g. fork PRs).",
    )
    args = parser.parse_args()

    raw_id = os.environ.get("TG_API_ID", "").strip()
    raw_hash = os.environ.get("TG_API_HASH", "").strip()

    if not raw_id or not raw_hash:
        msg = (
            "TG_API_ID or TG_API_HASH is not set in the environment. "
            "Add them in GitHub Repository Secrets to enable zero-config builds."
        )
        if args.allow_missing:
            print(f"WARNING: {msg}")
            if TARGET_FILE.exists():
                TARGET_FILE.unlink()
            return 0
        print(f"ERROR: {msg}", file=sys.stderr)
        return 1

    try:
        api_id = int(raw_id)
    except ValueError:
        print("ERROR: TG_API_ID must be an integer.", file=sys.stderr)
        return 1

    if api_id <= 0 or len(raw_hash) < 16:
        print("ERROR: TG_API_ID must be > 0 and TG_API_HASH must be at least 16 chars.", file=sys.stderr)
        return 1

    content = (
        '"""Auto-generated build-time Telegram API configuration. Do NOT commit."""\n\n'
        f"TG_API_ID: int = {api_id}\n"
        f"TG_API_HASH: str = {raw_hash!r}\n"
    )
    TARGET_FILE.write_text(content, encoding="utf-8")
    print(f"Wrote {TARGET_FILE} (TG_API_ID length={len(raw_id)}, TG_API_HASH length={len(raw_hash)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
