"""Example build-time Telegram API configuration.

In CI or local builds, run `python scripts/inject_build_config.py` with
TG_API_ID and TG_API_HASH environment variables to generate `app/build_config.py`.
Never commit `app/build_config.py` with real credentials to version control.
"""

TG_API_ID: int = 0
TG_API_HASH: str = ""
