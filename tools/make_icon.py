"""
使用 PySide6 绘制测绘坐标转换大师专业多尺寸矢量风格应用图标 (.ico)。
"""

from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QPointF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPen


def render_icon_image(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)

    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)

    margin = size * 0.06
    rect_size = size - 2 * margin
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#0969da"))
    grad.setColorAt(1.0, QColor("#1f4e8c"))
    p.setBrush(grad)
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(margin, margin, rect_size, rect_size, size * 0.22, size * 0.22)

    cx, cy = size / 2.0, size / 2.0
    r = size * 0.30

    # 地球经纬网格与十字测量准星
    pen_white = QPen(QColor("#ffffff"), max(1.5, size * 0.055))
    p.setPen(pen_white)
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(cx, cy), r, r)

    pen_thin = QPen(QColor(255, 255, 255, 210), max(1.0, size * 0.036))
    p.setPen(pen_thin)
    p.drawEllipse(QPointF(cx, cy), r * 0.48, r)
    p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
    p.drawLine(QPointF(cx, cy - r * 1.15), QPointF(cx, cy + r * 1.15))

    # 中心亮黄测点徽标
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#ffd33d"))
    p.drawEllipse(QPointF(cx, cy), size * 0.075, size * 0.075)
    p.end()
    return img


def build_ico(out_path: Path) -> None:
    app = QGuiApplication.instance() or QGuiApplication([])
    _ = app
    sizes = [256, 128, 64, 48, 32, 16]
    png_blobs: list[tuple[int, bytes]] = []
    for sz in sizes:
        img = render_icon_image(sz)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        png_blobs.append((sz, bytes(buf.data())))
        buf.close()

    # 组装标准 Windows ICO 容器（PNG 压缩帧）
    header = struct.pack("<HHH", 0, 1, len(png_blobs))
    offset = 6 + 16 * len(png_blobs)
    entries = bytearray()
    payload = bytearray()
    for sz, blob in png_blobs:
        w = 0 if sz >= 256 else sz
        entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(blob), offset)
        payload += blob
        offset += len(blob)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + bytes(entries) + bytes(payload))
    print(f"已生成应用图标: {out_path} ({out_path.stat().st_size} bytes)")


if __name__ == "__main__":
    icon_file = Path(__file__).resolve().parents[1] / "assets" / "app_icon.ico"
    build_ico(icon_file)
