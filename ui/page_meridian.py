"""
全国省市中央子午线速查 & 互联网地图坐标（WGS84/CGCS2000 <-> GCJ-02 <-> BD-09）单点/批量辅助工具页。
"""

from __future__ import annotations

import json
import re

from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core import (
    bd09_to_gcj02,
    bd09_to_wgs84,
    gcj02_to_bd09,
    gcj02_to_wgs84,
    get_resource_path,
    parse_angle,
    wgs84_to_bd09,
    wgs84_to_gcj02,
)

from .widgets import SchemeConfigBar


class PageMeridian(QWidget):
    """全国中央子午线速查与互联网偏移坐标辅助转换页。"""

    def __init__(self, scheme_bar: SchemeConfigBar, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.scheme_bar = scheme_bar
        self._records: list[dict[str, object]] = []
        self._filtered: list[dict[str, object]] = []
        self._loaded = False
        self._build_ui()

    def _ensure_loaded(self) -> None:
        """首次展示或检索时按需加载全国中央子午线 JSON，降低主程序冷启动耗时与内存。"""
        if self._loaded:
            return
        json_path = get_resource_path("data/central_meridian_cn.json")
        if json_path.exists():
            self._records = json.loads(json_path.read_text(encoding="utf-8"))
        self._loaded = True
        self._grp_meridian.setTitle(f"全国省市中央子午线速查（共 {len(self._records)} 条记录）")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._loaded:
            self._ensure_loaded()
            self.filter_records(self.edt_search.text())

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)

        grp1 = QGroupBox("全国省市中央子午线速查（按需加载）")
        self._grp_meridian = grp1
        v1 = QVBoxLayout(grp1)

        search_row = QHBoxLayout()
        self.edt_search = QLineEdit()
        self.edt_search.setPlaceholderText("输入省、市或区县关键字（如：杭州、成都、佛山、浙江）…")
        self.btn_apply_3 = QPushButton("应用选中城市 3° 带 L₀")
        self.btn_apply_6 = QPushButton("应用选中城市 6° 带 L₀")
        self.btn_apply_6.setProperty("secondary", True)
        search_row.addWidget(QLabel("地区检索:"))
        search_row.addWidget(self.edt_search, 1)
        search_row.addWidget(self.btn_apply_3)
        search_row.addWidget(self.btn_apply_6)
        v1.addLayout(search_row)

        self.tbl = QTableWidget(0, 8)
        self.tbl.setHorizontalHeaderLabels(["省/直辖市", "城市/区县", "经度(°)", "纬度(°)", "3°带号", "3°带 L₀(°)", "6°带号", "6°带 L₀(°)"])
        self.tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        v1.addWidget(self.tbl, 1)
        root.addWidget(grp1, 2)

        grp2 = QGroupBox("互联网地图加密坐标辅助互转（支持单点或多行批量；仅用于高德/百度底图核对）")
        v2 = QVBoxLayout(grp2)
        row = QHBoxLayout()
        self.cmb_web_mode = QComboBox()
        self.cmb_web_mode.addItem("WGS84 / CGCS2000 → GCJ-02 (高德/腾讯)", "w2g")
        self.cmb_web_mode.addItem("GCJ-02 → WGS84 / CGCS2000", "g2w")
        self.cmb_web_mode.addItem("WGS84 / CGCS2000 → BD-09 (百度)", "w2b")
        self.cmb_web_mode.addItem("BD-09 → WGS84 / CGCS2000", "b2w")
        self.cmb_web_mode.addItem("GCJ-02 → BD-09", "g2b")
        self.cmb_web_mode.addItem("BD-09 → GCJ-02", "b2g")

        self.edt_wlat = QLineEdit()
        self.edt_wlat.setPlaceholderText("单点纬度 B (如 31.2304)")
        self.edt_wlon = QLineEdit()
        self.edt_wlon.setPlaceholderText("单点经度 L (如 121.4737)")
        btn_wconv = QPushButton("单点转换")
        btn_wbatch = QPushButton("多行批量转换")
        btn_wcopy = QPushButton("复制批量结果")
        btn_wcopy.setProperty("secondary", True)
        row.addWidget(self.cmb_web_mode)
        row.addWidget(QLabel("B:"))
        row.addWidget(self.edt_wlat)
        row.addWidget(QLabel("L:"))
        row.addWidget(self.edt_wlon)
        row.addWidget(btn_wconv)
        row.addWidget(btn_wbatch)
        row.addWidget(btn_wcopy)
        v2.addLayout(row)

        batch_row = QHBoxLayout()
        self.txt_web_in = QPlainTextEdit()
        self.txt_web_in.setMaximumHeight(88)
        self.txt_web_in.setPlaceholderText("多行批量输入（每行：纬度,经度 或 点名,纬度,经度）：\nP1,31.2304,121.4737")
        self.txt_web_out = QPlainTextEdit()
        self.txt_web_out.setMaximumHeight(88)
        self.txt_web_out.setReadOnly(True)
        self.txt_web_out.setPlaceholderText("批量转换结果将显示在此处…")
        batch_row.addWidget(self.txt_web_in, 1)
        batch_row.addWidget(self.txt_web_out, 1)
        v2.addLayout(batch_row)

        self.lbl_web_out = QLabel("结果：等待输入…")
        self.lbl_web_out.setStyleSheet("font-family: Consolas, 'Microsoft YaHei UI'; font-weight: 700;")
        v2.addWidget(self.lbl_web_out)
        root.addWidget(grp2, 1)

        self.edt_search.textChanged.connect(self.filter_records)
        self.btn_apply_3.clicked.connect(lambda: self._apply_selected(3))
        self.btn_apply_6.clicked.connect(lambda: self._apply_selected(6))
        btn_wconv.clicked.connect(self.convert_web)
        btn_wbatch.clicked.connect(self.convert_web_batch)
        btn_wcopy.clicked.connect(self._copy_web_batch)

    def filter_records(self, keyword: str) -> None:
        self._ensure_loaded()
        kw = keyword.strip().lower()
        if not kw:
            self._filtered = self._records[:80]
        else:
            self._filtered = [
                r for r in self._records
                if kw in str(r["province"]).lower() or kw in str(r["city"]).lower()
            ][:150]

        self.tbl.setRowCount(len(self._filtered))
        for idx, r in enumerate(self._filtered):
            vals = [
                str(r["province"]),
                str(r["city"]),
                f"{r['lon']:.2f}",
                f"{r['lat']:.2f}",
                str(r["zone_3"]),
                f"{r['l0_3']:.1f}",
                str(r["zone_6"]),
                f"{r['l0_6']:.1f}",
            ]
            for c, val in enumerate(vals):
                self.tbl.setItem(idx, c, QTableWidgetItem(val))

    def _apply_selected(self, zone_width: int) -> None:
        row = self.tbl.currentRow()
        if row < 0 or row >= len(self._filtered):
            QMessageBox.information(self, "提示", "请先在表格中点击选中一个城市。")
            return
        rec = self._filtered[row]
        l0 = float(rec["l0_3"] if zone_width == 3 else rec["l0_6"])
        self.scheme_bar.apply_central_meridian(l0, zone_width)
        QMessageBox.information(self, "已应用", f"已将 {rec['city']} 的 {zone_width}° 带中央子午线 L₀ = {l0:.1f}° 应用到工作台。")

    def _web_fn(self):
        mode = str(self.cmb_web_mode.currentData())
        return {
            "w2g": wgs84_to_gcj02,
            "g2w": gcj02_to_wgs84,
            "w2b": wgs84_to_bd09,
            "b2w": bd09_to_wgs84,
            "g2b": gcj02_to_bd09,
            "b2g": bd09_to_gcj02,
        }[mode]

    def convert_web(self) -> None:
        try:
            lat = parse_angle(self.edt_wlat.text())
            lon = parse_angle(self.edt_wlon.text())
            olat, olon = self._web_fn()(lat, lon)
            self.lbl_web_out.setText(f"结果：纬度 B = {olat:.8f}°，经度 L = {olon:.8f}°")
        except Exception as exc:
            QMessageBox.warning(self, "转换失败", str(exc))

    def convert_web_batch(self) -> None:
        fn = self._web_fn()
        out_lines: list[str] = []
        ok_cnt, err_cnt = 0, 0
        for idx, raw in enumerate(self.txt_web_in.toPlainText().splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith(("#", ";")):
                continue
            parts = [x.strip() for x in re.split(r"[,;\t]+", line.replace("，", ","))] if re.search(r"[,;\t，]", line) else line.split()
            try:
                if len(parts) == 2:
                    olat, olon = fn(parse_angle(parts[0]), parse_angle(parts[1]))
                    out_lines.append(f"{olat:.8f},{olon:.8f}")
                elif len(parts) >= 3:
                    olat, olon = fn(parse_angle(parts[1]), parse_angle(parts[2]))
                    out_lines.append(f"{parts[0]},{olat:.8f},{olon:.8f}")
                else:
                    raise ValueError("列数不足")
                ok_cnt += 1
            except Exception as exc:
                err_cnt += 1
                out_lines.append(f"# 第{idx}行失败: {exc}")
        self.txt_web_out.setPlainText("\n".join(out_lines))
        self.lbl_web_out.setText(f"批量转换完成：成功 {ok_cnt} 条，失败 {err_cnt} 条")

    def _copy_web_batch(self) -> None:
        txt = self.txt_web_out.toPlainText().strip()
        if txt:
            QApplication.clipboard().setText(txt)
            self.lbl_web_out.setText("已复制批量转换结果到剪贴板")
