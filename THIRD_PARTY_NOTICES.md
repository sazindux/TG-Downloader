# Third-Party Notices

TGDrop is an unofficial desktop client that uses the official Telegram API. It is not affiliated with, endorsed by, or sponsored by Telegram FZ-LLC, and does not use official Telegram logos or trademarks.

TGDrop includes or depends on the following open-source libraries:

| Library | License | Purpose |
| --- | --- | --- |
| **Telethon** (`1.46.0`) | MIT License | Python MTProto client library for Telegram |
| **PySide6-Essentials** (`6.12.1`) | GNU LGPL v3 | Qt 6 Python desktop GUI bindings (dynamically linked) |
| **cryptg** (`0.6.1`) | CC0 1.0 Universal (Public Domain) | Native AES-IGE cryptographic acceleration for MTProto |
| **qasync** (`0.28.0`) | BSD 2-Clause License | `asyncio` event-loop integration for Qt 6 |
| **PyInstaller** (`6.22.3`) | GPLv2 with Bootloader Exception | Build-time cross-platform application bundler |

## LGPL v3 Compliance Note (PySide6-Essentials)

PySide6-Essentials is licensed under the GNU Lesser General Public License version 3 (LGPLv3). Users may replace the bundled Qt/PySide6 shared libraries or run TGDrop directly from source with their own Python 3.13 environment (`pip install -r requirements.txt && python -m app.main`).
