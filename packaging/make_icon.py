"""Draws the app icon (a headset on a blue tile) and writes packaging\\app.ico plus a copy in the app's resources.
Run once with the .venv Python: python packaging\\make_icon.py. Uses PySide6 only."""
import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def draw(n: int) -> bytes:
    img = QImage(n, n, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = n / 256
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1f6feb"))
    p.drawRoundedRect(QRectF(8 * s, 8 * s, 240 * s, 240 * s), 48 * s, 48 * s)
    # headset: a rounded visor with a nose notch, two lenses
    visor = QPainterPath()
    visor.addRoundedRect(QRectF(36 * s, 84 * s, 184 * s, 96 * s), 36 * s, 36 * s)
    notch = QPainterPath()
    notch.addEllipse(QRectF(104 * s, 150 * s, 48 * s, 60 * s))
    p.setBrush(QColor("white"))
    p.drawPath(visor.subtracted(notch))
    p.setBrush(QColor("#1f6feb"))
    p.drawEllipse(QRectF(62 * s, 106 * s, 48 * s, 44 * s))
    p.drawEllipse(QRectF(146 * s, 106 * s, 48 * s, 44 * s))
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def ico(sizes=(16, 24, 32, 48, 64, 128, 256)) -> bytes:
    pngs = [draw(n) for n in sizes]
    out = struct.pack("<HHH", 0, 1, len(sizes))
    off = 6 + 16 * len(sizes)
    for n, png in zip(sizes, pngs):
        out += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(png), off)
        off += len(png)
    return out + b"".join(pngs)


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    data = ico()
    for dest in (ROOT / "packaging" / "app.ico", ROOT / "app" / "vrautoconfig" / "resources" / "app.ico"):
        dest.write_bytes(data)
        print("wrote", dest)
