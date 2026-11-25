"""Turn ESCALE's logo PNG into a Windows ``.ico`` (run by build.ps1).

    python make_icon.py logo.png escale.ico

Uses only Qt (already in the bundle), so the build needs no image library.
The logo is centred on a transparent square, then stored at the sizes
Windows asks for (16 to 256 px), each one as a PNG inside the ``.ico`` —
the format every Windows since Vista reads.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

SIZES = (16, 24, 32, 48, 64, 128, 256)


def _png_bytes(image, size: int) -> bytes:
    from qtpy.QtCore import QBuffer, QByteArray, QIODevice, Qt

    scaled = image.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    scaled.save(buf, "PNG")
    buf.close()
    return bytes(data)


def _square(image):
    from qtpy.QtCore import Qt
    from qtpy.QtGui import QImage, QPainter

    side = max(image.width(), image.height())
    out = QImage(side, side, QImage.Format.Format_ARGB32)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.drawImage((side - image.width()) // 2, (side - image.height()) // 2, image)
    painter.end()
    return out


def make_icon(src: Path, dest: Path) -> None:
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # no screen needed (works over SSH)
    from qtpy.QtGui import QGuiApplication, QImage

    app =QGuiApplication.instance() or QGuiApplication([])   # QPainter wants one  # noqa: F841
    image = QImage(str(src))
    if image.isNull():
        raise SystemExit(f"cannot read {src}")
    image = _square(image)
    pngs = [_png_bytes(image, s) for s in SIZES]
    # ICONDIR, then one ICONDIRENTRY per size, then the PNG payloads
    out = struct.pack("<HHH", 0, 1, len(SIZES))
    offset = 6 + 16 * len(SIZES)
    for size, png in zip(SIZES, pngs):
        dim = 0 if size >= 256 else size          # 0 means 256 in the format
        out += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
    dest.write_bytes(out + b"".join(pngs))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    make_icon(Path(sys.argv[1]), Path(sys.argv[2]))
