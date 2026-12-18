"""Generate multi-resolution Windows .ico icon for Convertigo using QPainter + Pillow."""

from __future__ import annotations

import io
import os
from pathlib import Path
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication


def render_icon_image(size: int = 256) -> Image.Image:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    margin = size * 0.06
    rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#2563EB"))
    grad.setColorAt(1.0, QColor("#7C3AED"))

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(rect, size * 0.24, size * 0.24)

    ring_rect = QRectF(size * 0.25, size * 0.25, size * 0.50, size * 0.50)
    p.setPen(QPen(QColor("#FFFFFF"), max(2.0, size * 0.08), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(ring_rect, 35 * 16, 290 * 16)

    p.setBrush(QColor("#FFFFFF"))
    p.setPen(Qt.PenStyle.NoPen)
    dot_r = max(2.0, size * 0.08)
    p.drawEllipse(QPoint(size // 2, size // 2), int(dot_r), int(dot_r))
    p.end()

    qbuf = QBuffer()
    qbuf.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(qbuf, "PNG")
    raw = bytes(qbuf.data())
    qbuf.close()
    return Image.open(io.BytesIO(raw)).convert("RGBA")


def main() -> int:
    _app = QApplication.instance() or QApplication(sys.argv)
    out_path = Path(__file__).resolve().parent / "convertigo.ico"
    base_img = render_icon_image(256)
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    base_img.save(out_path, format="ICO", sizes=sizes)
    print(f"Generated {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
