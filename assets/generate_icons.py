"""Pure-Python icon generator for TGDrop (SVG -> PNG, ICO, and macOS ICNS).

Uses PySide6's QtSvg + QtGui when available (standard in CI and local dev) so
no Pillow dependency is required. Builds a valid Windows multi-resolution `.ico`
directly from PNG frames and runs `iconutil` on macOS to emit `app.icns`.
"""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.icons import APP_LOGO_SVG  # noqa: E402

ICONS_DIR = ROOT_DIR / "assets" / "icons"


def _write_ico_from_pngs(png_frames: list[tuple[int, bytes]], out_path: Path) -> None:
    """Pack PNG frames into a standard Windows `.ico` container (Vista+ PNG format)."""
    count = len(png_frames)
    header = struct.pack("<HHH", 0, 1, count)  # reserved=0, type=1 (icon), count
    entries: list[bytes] = []
    offset = 6 + 16 * count

    for size, data in png_frames:
        dim = 0 if size >= 256 else size
        entry = struct.pack(
            "<BBBBHHII",
            dim,        # width (0 means 256)
            dim,        # height (0 means 256)
            0,          # color count
            0,          # reserved
            1,          # color planes
            32,         # bits per pixel
            len(data),  # image byte size
            offset,     # byte offset
        )
        entries.append(entry)
        offset += len(data)

    payload = header + b"".join(entries) + b"".join(data for _, data in png_frames)
    out_path.write_bytes(payload)


def _render_png_qt(svg_xml: str, size: int) -> bytes:
    """Render SVG to PNG bytes using PySide6 (offscreen-safe)."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    renderer = QSvgRenderer(QByteArray(svg_xml.encode("utf-8")))
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()

    qbytes = QByteArray()
    buf = QBuffer(qbytes)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buf, "PNG")
    buf.close()
    return bytes(qbytes.data())


def generate_icons() -> None:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    svg_path = ICONS_DIR / "app.svg"
    svg_path.write_text(APP_LOGO_SVG, encoding="utf-8")

    # Headless Qt rendering works reliably in CI when QT_QPA_PLATFORM=offscreen
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    try:
        from PySide6.QtGui import QGuiApplication
    except ImportError as exc:
        print(f"PySide6 not installed ({exc}); wrote app.svg only.")
        return

    app = QGuiApplication.instance() or QGuiApplication([])
    _ = app  # keep alive during rendering

    sizes = (16, 24, 32, 48, 64, 128, 256, 512)
    png_map: dict[int, bytes] = {}
    for sz in sizes:
        png_map[sz] = _render_png_qt(APP_LOGO_SVG, sz)

    # Save primary 256px PNG for Linux desktop / PyInstaller
    (ICONS_DIR / "app.png").write_bytes(png_map[256])

    # Build multi-resolution Windows ICO
    ico_frames = [(sz, png_map[sz]) for sz in (16, 24, 32, 48, 64, 128, 256)]
    _write_ico_from_pngs(ico_frames, ICONS_DIR / "app.ico")
    print(f"Generated {ICONS_DIR / 'app.png'} and {ICONS_DIR / 'app.ico'}")

    # Build macOS .icns when iconutil is available
    if sys.platform == "darwin" and shutil.which("iconutil"):
        iconset = ICONS_DIR / "TGDrop.iconset"
        if iconset.exists():
            shutil.rmtree(iconset)
        iconset.mkdir(parents=True, exist_ok=True)
        mapping = {
            "icon_16x16.png": 16,
            "icon_16x16@2x.png": 32,
            "icon_32x32.png": 32,
            "icon_32x32@2x.png": 64,
            "icon_128x128.png": 128,
            "icon_128x128@2x.png": 256,
            "icon_256x256.png": 256,
            "icon_256x256@2x.png": 512,
            "icon_512x512.png": 512,
            "icon_512x512@2x.png": 512,
        }
        for filename, sz in mapping.items():
            (iconset / filename).write_bytes(png_map[sz])
        icns_path = ICONS_DIR / "app.icns"
        subprocess.run(
            ["iconutil", "-c", "icns", str(iconset), "-o", str(icns_path)],
            check=True,
        )
        shutil.rmtree(iconset, ignore_errors=True)
        print(f"Generated {icns_path}")


if __name__ == "__main__":
    generate_icons()
