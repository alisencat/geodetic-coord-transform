"""
参数求解与残差质检工作台（空间七/三参数、平面四参数、高程异常拟合）。
支持源/目标独立投影带参数、XYZ 控制点、批量粘贴导入、粗差点剔除重算与参数残差报告导出。
"""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core import (
    FourParam,
    HeightFitParam,
    ProjectionParams,
    SevenParam,
    blh_to_xyz,
    gauss_forward,
    gauss_inverse,
    get_ellipsoid,
    parse_angle,
    solve_four_param,
    solve_height_fit,
    solve_seven_param,
    solve_three_param,
)

from .widgets import SchemeConfigBar


class _PasteControlPointsDialog(QDialog):
    """通用公共控制点文本粘贴导入弹窗。"""

    def __init__(self, hint: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("批量粘贴公共控制点")
        self.resize(580, 340)
        v = QVBoxLayout(self)
        lbl = QLabel(hint)
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        self.txt = QPlainTextEdit()
        v.addWidget(self.txt, 1)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        v.addWidget(btns)

    def parse_lines(self, expected_cols: int) -> list[list[str]]:
        rows: list[list[str]] = []
        for idx, raw in enumerate(self.txt.toPlainText().splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith(("#", ";")):
                continue
            parts = [x.strip() for x in re.split(r"[,;\t]+", line.replace("，", ","))] if re.search(r"[,;\t，]", line) else line.split()
            if len(parts) == expected_cols - 1:
                parts = [f"CP{idx}"] + parts
            if len(parts) < expected_cols:
                raise ValueError(f"第 {idx} 行列数不足（需 {expected_cols} 列或省略点名 {expected_cols - 1} 列）: {line}")
            rows.append(parts[:expected_cols])
        return rows


class PageSolver(QWidget):
    """三/七参数、四参数与高程拟合参数求解工作台。"""

    def __init__(self, scheme_bar: SchemeConfigBar, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.scheme_bar = scheme_bar
        self._last_seven: SevenParam | None = None
        self._last_four: FourParam | None = None
        self._last_height: HeightFitParam | None = None
        self._report_3d_text: str = ""
        self._report_2d_text: str = ""
        self._report_h_text: str = ""
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_tab_3d(), "空间七参数 / 三参数")
        self.tabs.addTab(self._build_tab_2d(), "平面四参数")
        self.tabs.addTab(self._build_tab_height(), "高程异常拟合")
        root.addWidget(self.tabs)

    # ---------------- Tab 1: 七参数 / 三参数 ----------------
    def _build_tab_3d(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        bar1 = QHBoxLayout()
        self.cmb_3d_mode = QComboBox()
        self.cmb_3d_mode.addItem("布尔莎七参数（位置矢量线性 EPSG:9606）", "7_pv")
        self.cmb_3d_mode.addItem("布尔莎七参数（坐标框架线性 EPSG:9607）", "7_cf")
        self.cmb_3d_mode.addItem("布尔莎七参数（位置矢量严密正交 Exact）", "7_pv_exact")
        self.cmb_3d_mode.addItem("布尔莎七参数（坐标框架严密正交 Exact）", "7_cf_exact")
        self.cmb_3d_mode.addItem("莫洛金斯基三参数（仅平移）", "3_tr")

        self.cmb_3d_src_ell = QComboBox()
        self.cmb_3d_dst_ell = QComboBox()
        for name in ("WGS84", "CGCS2000", "XIAN80", "BEIJING54"):
            self.cmb_3d_src_ell.addItem(name, name)
            self.cmb_3d_dst_ell.addItem(name, name)
        self.cmb_3d_dst_ell.setCurrentText("BEIJING54")

        bar1.addWidget(QLabel("求解模型:"))
        bar1.addWidget(self.cmb_3d_mode, 1)
        bar1.addWidget(QLabel("源椭球:"))
        bar1.addWidget(self.cmb_3d_src_ell)
        bar1.addWidget(QLabel("目标椭球:"))
        bar1.addWidget(self.cmb_3d_dst_ell)
        v.addLayout(bar1)

        bar2 = QHBoxLayout()
        self.cmb_3d_src_type = QComboBox()
        self.cmb_3d_src_type.addItem("BLH (B, L, H)", "BLH")
        self.cmb_3d_src_type.addItem("XYH (X北, Y东, H)", "XYH")
        self.cmb_3d_src_type.addItem("XYZ (空间直角)", "XYZ")

        self.spn_3d_src_l0 = QDoubleSpinBox()
        self.spn_3d_src_l0.setRange(-180.0, 180.0)
        self.spn_3d_src_l0.setDecimals(4)
        self.spn_3d_src_l0.setValue(114.0)
        self.chk_3d_src_zone = QCheckBox("源含带号")

        self.cmb_3d_dst_type = QComboBox()
        self.cmb_3d_dst_type.addItem("XYH (X北, Y东, H)", "XYH")
        self.cmb_3d_dst_type.addItem("BLH (B, L, H)", "BLH")
        self.cmb_3d_dst_type.addItem("XYZ (空间直角)", "XYZ")

        self.spn_3d_dst_l0 = QDoubleSpinBox()
        self.spn_3d_dst_l0.setRange(-180.0, 180.0)
        self.spn_3d_dst_l0.setDecimals(4)
        self.spn_3d_dst_l0.setValue(114.0)
        self.chk_3d_dst_zone = QCheckBox("目标含带号")

        bar2.addWidget(QLabel("源类型:"))
        bar2.addWidget(self.cmb_3d_src_type)
        bar2.addWidget(QLabel("源L₀:"))
        bar2.addWidget(self.spn_3d_src_l0)
        bar2.addWidget(self.chk_3d_src_zone)
        bar2.addSpacing(12)
        bar2.addWidget(QLabel("目标类型:"))
        bar2.addWidget(self.cmb_3d_dst_type)
        bar2.addWidget(QLabel("目标L₀:"))
        bar2.addWidget(self.spn_3d_dst_l0)
        bar2.addWidget(self.chk_3d_dst_zone)
        bar2.addStretch(1)
        v.addLayout(bar2)

        self.tbl_3d = QTableWidget(4, 11)
        self.tbl_3d.setHorizontalHeaderLabels([
            "启用", "点名", "源 B/X", "源 L/Y", "源 H/Z",
            "目标 B/X", "目标 L/Y", "目标 H/Z",
            "vX(mm)", "vY(mm)", "v3D(mm)",
        ])
        self.tbl_3d.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self._init_checkboxes(self.tbl_3d)
        v.addWidget(self.tbl_3d, 1)

        btns = QHBoxLayout()
        btn_add = QPushButton("+ 增行")
        btn_add.setProperty("secondary", True)
        btn_paste = QPushButton("粘贴控制点")
        btn_paste.setProperty("secondary", True)
        btn_demo = QPushButton("加载佛山实测示例")
        btn_demo.setProperty("secondary", True)
        self.btn_export_3d = QPushButton("导出残差报告")
        self.btn_export_3d.setProperty("secondary", True)
        self.btn_export_3d.setEnabled(False)
        btn_solve = QPushButton("解算参数")
        self.btn_apply_3d = QPushButton("一键应用到当前方案")
        self.btn_apply_3d.setEnabled(False)
        btns.addWidget(btn_add)
        btns.addWidget(btn_paste)
        btns.addWidget(btn_demo)
        btns.addStretch(1)
        btns.addWidget(self.btn_export_3d)
        btns.addWidget(btn_solve)
        btns.addWidget(self.btn_apply_3d)
        v.addLayout(btns)

        self.lbl_3d_res = QLabel("请录入至少 3 个公共点（三参数至少 1 个）并点击解算。")
        self.lbl_3d_res.setWordWrap(True)
        self.lbl_3d_res.setStyleSheet("font-family: Consolas, 'Microsoft YaHei UI'; padding: 4px;")
        v.addWidget(self.lbl_3d_res)

        btn_add.clicked.connect(lambda: self._append_row(self.tbl_3d))
        btn_paste.clicked.connect(self._paste_3d)
        btn_demo.clicked.connect(self.load_foshan_demo)
        self.btn_export_3d.clicked.connect(lambda: self._save_report(self._report_3d_text, "七参数求解与残差报告.md"))
        btn_solve.clicked.connect(self.solve_3d)
        self.btn_apply_3d.clicked.connect(self._apply_3d)
        return w

    def _init_checkboxes(self, tbl: QTableWidget) -> None:
        for r in range(tbl.rowCount()):
            self._set_row_checkbox(tbl, r, True)

    def _set_row_checkbox(self, tbl: QTableWidget, row: int, checked: bool) -> None:
        item = QTableWidgetItem()
        item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
        item.setCheckState(Qt.Checked if checked else Qt.Unchecked)
        tbl.setItem(row, 0, item)

    def _append_row(self, tbl: QTableWidget) -> None:
        r = tbl.rowCount()
        tbl.insertRow(r)
        self._set_row_checkbox(tbl, r, True)

    def _paste_3d(self) -> None:
        dlg = _PasteControlPointsDialog(
            "每行输入 7 列（点名,源1,源2,源3,目标1,目标2,目标3），或省略点名输入 6 列；支持逗号/Tab/空格分隔：",
            self,
        )
        if dlg.exec() == QDialog.Accepted:
            try:
                rows = dlg.parse_lines(7)
                self.tbl_3d.setRowCount(len(rows))
                for r, vals in enumerate(rows):
                    self._set_row_checkbox(self.tbl_3d, r, True)
                    for c, val in enumerate(vals, start=1):
                        self.tbl_3d.setItem(r, c, QTableWidgetItem(val))
            except Exception as exc:
                QMessageBox.warning(self, "粘贴失败", str(exc))

    def load_foshan_demo(self) -> None:
        self.cmb_3d_mode.setCurrentIndex(0)
        self.cmb_3d_src_ell.setCurrentText("WGS84")
        self.cmb_3d_src_type.setCurrentIndex(0)
        self.cmb_3d_dst_ell.setCurrentText("BEIJING54")
        self.cmb_3d_dst_type.setCurrentIndex(0)
        self.spn_3d_src_l0.setValue(114.0)
        self.spn_3d_dst_l0.setValue(114.0)
        self.chk_3d_src_zone.setChecked(False)
        self.chk_3d_dst_zone.setChecked(False)

        pts = [
            ("FS1", "23:09:33.6274", "112:55:41.2119", "62.536", "2562648.399", "390174.958", "70.359"),
            ("FS2", "23:10:24.0367", "113:05:17.8387", "-3.190", "2564087.502", "406588.270", "3.919"),
            ("FS3", "23:01:47.3305", "112:50:16.8823", "33.123", "2548372.373", "380834.111", "41.023"),
            ("FS4", "23:02:21.6048", "112:56:30.1789", "8.226", "2549346.443", "391471.634", "15.675"),
        ]
        self.tbl_3d.setRowCount(len(pts))
        for r, vals in enumerate(pts):
            self._set_row_checkbox(self.tbl_3d, r, True)
            for c, val in enumerate(vals, start=1):
                self.tbl_3d.setItem(r, c, QTableWidgetItem(val))

    def _convert_row_to_xyz(self, c1: str, c2: str, c3: str, ctype: str, ell, proj: ProjectionParams) -> tuple[float, float, float]:
        if ctype == "XYZ":
            return float(c1), float(c2), float(c3 or 0.0)
        if ctype == "BLH":
            return blh_to_xyz(parse_angle(c1), parse_angle(c2), float(c3 or 0.0), ell)
        b, l = gauss_inverse(float(c1), float(c2), proj)
        return blh_to_xyz(b, l, float(c3 or 0.0), ell)

    def solve_3d(self) -> None:
        try:
            src_ell = get_ellipsoid(str(self.cmb_3d_src_ell.currentData()))
            dst_ell = get_ellipsoid(str(self.cmb_3d_dst_ell.currentData()))
            src_type = str(self.cmb_3d_src_type.currentData())
            dst_type = str(self.cmb_3d_dst_type.currentData())
            p_src = ProjectionParams(src_ell, self.spn_3d_src_l0.value(), include_zone_number=self.chk_3d_src_zone.isChecked())
            p_dst = ProjectionParams(dst_ell, self.spn_3d_dst_l0.value(), include_zone_number=self.chk_3d_dst_zone.isChecked())

            src_xyz, dst_xyz, mask, row_idx_map, names = [], [], [], [], []
            for r in range(self.tbl_3d.rowCount()):
                texts = [self.tbl_3d.item(r, c).text().strip() if self.tbl_3d.item(r, c) else "" for c in range(2, 8)]
                if not any(texts):
                    continue
                chk = self.tbl_3d.item(r, 0)
                used = chk.checkState() == Qt.Checked if chk else True
                nm = self.tbl_3d.item(r, 1).text().strip() if self.tbl_3d.item(r, 1) else f"P{r + 1}"
                src_xyz.append(self._convert_row_to_xyz(texts[0], texts[1], texts[2], src_type, src_ell, p_src))
                dst_xyz.append(self._convert_row_to_xyz(texts[3], texts[4], texts[5], dst_type, dst_ell, p_dst))
                mask.append(used)
                row_idx_map.append(r)
                names.append(nm or f"P{r + 1}")

            mode = str(self.cmb_3d_mode.currentData())
            if mode == "3_tr":
                sp, rep = solve_three_param(src_xyz, dst_xyz, enabled_mask=mask)
            elif mode == "7_cf":
                sp, rep = solve_seven_param(src_xyz, dst_xyz, convention="coordinate_frame", enabled_mask=mask, exact_rotation=False)
            elif mode == "7_pv_exact":
                sp, rep = solve_seven_param(src_xyz, dst_xyz, convention="position_vector", enabled_mask=mask, exact_rotation=True)
            elif mode == "7_cf_exact":
                sp, rep = solve_seven_param(src_xyz, dst_xyz, convention="coordinate_frame", enabled_mask=mask, exact_rotation=True)
            else:
                sp, rep = solve_seven_param(src_xyz, dst_xyz, convention="position_vector", enabled_mask=mask, exact_rotation=False)

            self._last_seven = sp
            self.btn_apply_3d.setEnabled(True)
            self.btn_export_3d.setEnabled(True)

            rep_lines = [
                "# 空间七参数 / 三参数平差报告",
                "",
                f"- 源椭球/类型：{src_ell.name} ({src_type}) → 目标椭球/类型：{dst_ell.name} ({dst_type})",
                f"- 模型：{sp.convention} | {'严密正交 Exact' if sp.exact_rotation else '标准线性小角'}",
                f"- 启用点数：{rep.used_count}/{rep.total_count} | RMS_3D = {rep.rms_3d * 1000:.2f} mm",
                f"- ΔX={sp.dx:.6f} m, ΔY={sp.dy:.6f} m, ΔZ={sp.dz:.6f} m",
                f"- Rx={sp.rx:.6f}″, Ry={sp.ry:.6f}″, Rz={sp.rz:.6f}″, m={sp.m_ppm:.6f} ppm",
                "",
                "| 点名 | 启用 | vX (mm) | vY (mm) | vZ (mm) | v3D (mm) |",
                "| :--- | :---: | ---: | ---: | ---: | ---: |",
            ]
            for res, r, nm in zip(rep.residuals, row_idx_map, names):
                self.tbl_3d.setItem(r, 8, QTableWidgetItem(f"{res.vx * 1000:+.2f}"))
                self.tbl_3d.setItem(r, 9, QTableWidgetItem(f"{res.vy * 1000:+.2f}"))
                self.tbl_3d.setItem(r, 10, QTableWidgetItem(f"{res.v3d * 1000:.2f}"))
                rep_lines.append(
                    f"| {nm} | {'是' if res.used else '否'} | {res.vx * 1000:+.2f} | {res.vy * 1000:+.2f} | {res.vz * 1000:+.2f} | {res.v3d * 1000:.2f} |"
                )
            self._report_3d_text = "\n".join(rep_lines) + "\n"

            rot_tag = "严密正交" if sp.exact_rotation else "线性小角"
            self.lbl_3d_res.setText(
                f"求解完成（启用 {rep.used_count}/{rep.total_count} 点，RMS_3D = {rep.rms_3d * 1000:.2f} mm）：\n"
                f"ΔX={sp.dx:.4f} m, ΔY={sp.dy:.4f} m, ΔZ={sp.dz:.4f} m | "
                f"Rx={sp.rx:.4f}″, Ry={sp.ry:.4f}″, Rz={sp.rz:.4f}″, m={sp.m_ppm:.4f} ppm ({sp.convention}, {rot_tag})"
            )
        except Exception as exc:
            QMessageBox.warning(self, "求解失败", str(exc))

    def _apply_3d(self) -> None:
        if self._last_seven is not None:
            self.scheme_bar.set_seven_param(self._last_seven, inverse=False)

    # ---------------- Tab 2: 平面四参数 ----------------
    def _build_tab_2d(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        self.tbl_2d = QTableWidget(4, 9)
        self.tbl_2d.setHorizontalHeaderLabels([
            "启用", "点名", "源北X(m)", "源东Y(m)", "目标北X(m)", "目标东Y(m)", "vX(mm)", "vY(mm)", "vP(mm)"
        ])
        self.tbl_2d.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self._init_checkboxes(self.tbl_2d)
        v.addWidget(self.tbl_2d, 1)

        btns = QHBoxLayout()
        btn_add = QPushButton("+ 增行")
        btn_add.setProperty("secondary", True)
        btn_paste = QPushButton("粘贴控制点")
        btn_paste.setProperty("secondary", True)
        btn_demo = QPushButton("加载上海城建示例")
        btn_demo.setProperty("secondary", True)
        self.btn_export_2d = QPushButton("导出残差报告")
        self.btn_export_2d.setProperty("secondary", True)
        self.btn_export_2d.setEnabled(False)
        btn_solve = QPushButton("解算四参数")
        self.btn_apply_2d = QPushButton("一键应用到当前方案")
        self.btn_apply_2d.setEnabled(False)
        btns.addWidget(btn_add)
        btns.addWidget(btn_paste)
        btns.addWidget(btn_demo)
        btns.addStretch(1)
        btns.addWidget(self.btn_export_2d)
        btns.addWidget(btn_solve)
        btns.addWidget(self.btn_apply_2d)
        v.addLayout(btns)

        self.lbl_2d_res = QLabel("请录入至少 2 个平面公共点（X=北坐标，Y=东坐标）并点击解算。")
        self.lbl_2d_res.setWordWrap(True)
        self.lbl_2d_res.setStyleSheet("font-family: Consolas, 'Microsoft YaHei UI'; padding: 4px;")
        v.addWidget(self.lbl_2d_res)

        btn_add.clicked.connect(lambda: self._append_row(self.tbl_2d))
        btn_paste.clicked.connect(self._paste_2d)
        btn_demo.clicked.connect(self.load_shanghai_demo)
        self.btn_export_2d.clicked.connect(lambda: self._save_report(self._report_2d_text, "平面四参数求解与残差报告.md"))
        btn_solve.clicked.connect(self.solve_2d)
        self.btn_apply_2d.clicked.connect(self._apply_2d)
        return w

    def _paste_2d(self) -> None:
        dlg = _PasteControlPointsDialog(
            "每行输入 5 列（点名,源北X,源东Y,目标北X,目标东Y）或省略点名输入 4 列：",
            self,
        )
        if dlg.exec() == QDialog.Accepted:
            try:
                rows = dlg.parse_lines(5)
                self.tbl_2d.setRowCount(len(rows))
                for r, vals in enumerate(rows):
                    self._set_row_checkbox(self.tbl_2d, r, True)
                    for c, val in enumerate(vals, start=1):
                        self.tbl_2d.setItem(r, c, QTableWidgetItem(val))
            except Exception as exc:
                QMessageBox.warning(self, "粘贴失败", str(exc))

    def load_shanghai_demo(self) -> None:
        wgs = get_ellipsoid("WGS84")
        p_sh = ProjectionParams(wgs, 121.4666666667, false_easting=0.0, false_northing=0.0)
        raw = [
            ("SH1", "31:46:30.3480532", "121:14:03.8934938", 60000.001, -22000.000),
            ("SH2", "31:43:16.3030006", "121:29:34.9571075", 54000.002, 2499.998),
            ("SH3", "31:30:47.2022422", "121:52:38.0342712", 31000.002, 38999.999),
            ("SH4", "31:19:26.3540990", "121:09:05.3277814", 10000.000, -30000.000),
        ]
        self.tbl_2d.setRowCount(len(raw))
        for r, (nm, bs, ls, xc, yc) in enumerate(raw):
            self._set_row_checkbox(self.tbl_2d, r, True)
            xs, ys = gauss_forward(parse_angle(bs), parse_angle(ls), p_sh)
            vals = [nm, f"{xs:.4f}", f"{ys:.4f}", f"{xc:.3f}", f"{yc:.3f}"]
            for c, val in enumerate(vals, start=1):
                self.tbl_2d.setItem(r, c, QTableWidgetItem(val))

    def solve_2d(self) -> None:
        try:
            src_xy, dst_xy, mask, row_idx_map, names = [], [], [], [], []
            for r in range(self.tbl_2d.rowCount()):
                texts = [self.tbl_2d.item(r, c).text().strip() if self.tbl_2d.item(r, c) else "" for c in range(2, 6)]
                if not any(texts):
                    continue
                chk = self.tbl_2d.item(r, 0)
                used = chk.checkState() == Qt.Checked if chk else True
                nm = self.tbl_2d.item(r, 1).text().strip() if self.tbl_2d.item(r, 1) else f"P{r + 1}"
                src_xy.append((float(texts[0]), float(texts[1])))
                dst_xy.append((float(texts[2]), float(texts[3])))
                mask.append(used)
                row_idx_map.append(r)
                names.append(nm or f"P{r + 1}")

            fp, rep = solve_four_param(src_xy, dst_xy, enabled_mask=mask)
            self._last_four = fp
            self.btn_apply_2d.setEnabled(True)
            self.btn_export_2d.setEnabled(True)

            rep_lines = [
                "# 平面四参数相似变换求解报告",
                "",
                f"- 启用点数：{rep.used_count}/{rep.total_count} | PRMS = {rep.prms * 1000:.2f} mm",
                f"- ΔX(北)={fp.dx:.6f} m, ΔY(东)={fp.dy:.6f} m, 旋转角 α={fp.alpha_sec:.6f}″, 尺度 k={fp.scale:.9f}",
                "",
                "| 点名 | 启用 | vX_north (mm) | vY_east (mm) | vP (mm) |",
                "| :--- | :---: | ---: | ---: | ---: |",
            ]
            for res, r, nm in zip(rep.residuals, row_idx_map, names):
                self.tbl_2d.setItem(r, 6, QTableWidgetItem(f"{res.vx * 1000:+.2f}"))
                self.tbl_2d.setItem(r, 7, QTableWidgetItem(f"{res.vy * 1000:+.2f}"))
                self.tbl_2d.setItem(r, 8, QTableWidgetItem(f"{res.vp * 1000:.2f}"))
                rep_lines.append(
                    f"| {nm} | {'是' if res.used else '否'} | {res.vx * 1000:+.2f} | {res.vy * 1000:+.2f} | {res.vp * 1000:.2f} |"
                )
            self._report_2d_text = "\n".join(rep_lines) + "\n"

            self.lbl_2d_res.setText(
                f"求解完成（启用 {rep.used_count}/{rep.total_count} 点，平面点位中误差 PRMS = {rep.prms * 1000:.2f} mm）：\n"
                f"ΔX(北)={fp.dx:.4f} m, ΔY(东)={fp.dy:.4f} m, 旋转角 α={fp.alpha_sec:.4f}″, 尺度 k={fp.scale:.8f}"
            )
        except Exception as exc:
            QMessageBox.warning(self, "求解失败", str(exc))

    def _apply_2d(self) -> None:
        if self._last_four is not None:
            self.scheme_bar.set_four_param(self._last_four, inverse=False)

    # ---------------- Tab 3: 高程异常拟合 ----------------
    def _build_tab_height(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        bar = QHBoxLayout()
        self.cmb_h_mode = QComboBox()
        self.cmb_h_mode.addItem("固定高程差 (至少1点)", "constant")
        self.cmb_h_mode.addItem("平面拟合 (至少3点)", "plane")
        self.cmb_h_mode.addItem("二次曲面拟合 (至少6点)", "quadratic")
        self.cmb_h_mode.setCurrentIndex(1)
        bar.addWidget(QLabel("拟合模型:"))
        bar.addWidget(self.cmb_h_mode)
        bar.addStretch(1)
        v.addLayout(bar)

        self.tbl_h = QTableWidget(4, 7)
        self.tbl_h.setHorizontalHeaderLabels(["启用", "点名", "北坐标X(m)", "东坐标Y(m)", "源大地高H(m)", "目标水准高h(m)", "vH(mm)"])
        self.tbl_h.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self._init_checkboxes(self.tbl_h)
        v.addWidget(self.tbl_h, 1)

        btns = QHBoxLayout()
        btn_add = QPushButton("+ 增行")
        btn_add.setProperty("secondary", True)
        btn_paste = QPushButton("粘贴控制点")
        btn_paste.setProperty("secondary", True)
        self.btn_export_h = QPushButton("导出残差报告")
        self.btn_export_h.setProperty("secondary", True)
        self.btn_export_h.setEnabled(False)
        btn_solve = QPushButton("解算高程拟合")
        self.btn_apply_h = QPushButton("一键应用到当前方案")
        self.btn_apply_h.setEnabled(False)
        btns.addWidget(btn_add)
        btns.addWidget(btn_paste)
        btns.addStretch(1)
        btns.addWidget(self.btn_export_h)
        btns.addWidget(btn_solve)
        btns.addWidget(self.btn_apply_h)
        v.addLayout(btns)

        self.lbl_h_res = QLabel("请录入已知高程公共点（Δh = 目标高 - 源高）后点击解算。")
        self.lbl_h_res.setStyleSheet("font-family: Consolas, 'Microsoft YaHei UI'; padding: 4px;")
        v.addWidget(self.lbl_h_res)

        btn_add.clicked.connect(lambda: self._append_row(self.tbl_h))
        btn_paste.clicked.connect(self._paste_height)
        self.btn_export_h.clicked.connect(lambda: self._save_report(self._report_h_text, "高程拟合求解与残差报告.md"))
        btn_solve.clicked.connect(self.solve_height)
        self.btn_apply_h.clicked.connect(self._apply_height)
        return w

    def _paste_height(self) -> None:
        dlg = _PasteControlPointsDialog(
            "每行输入 5 列（点名,北坐标X,东坐标Y,源高程H,目标高程h）或省略点名输入 4 列：",
            self,
        )
        if dlg.exec() == QDialog.Accepted:
            try:
                rows = dlg.parse_lines(5)
                self.tbl_h.setRowCount(len(rows))
                for r, vals in enumerate(rows):
                    self._set_row_checkbox(self.tbl_h, r, True)
                    for c, val in enumerate(vals, start=1):
                        self.tbl_h.setItem(r, c, QTableWidgetItem(val))
            except Exception as exc:
                QMessageBox.warning(self, "粘贴失败", str(exc))

    def solve_height(self) -> None:
        try:
            xys, dhs, mask, row_idx_map, names = [], [], [], [], []
            for r in range(self.tbl_h.rowCount()):
                texts = [self.tbl_h.item(r, c).text().strip() if self.tbl_h.item(r, c) else "" for c in range(2, 6)]
                if not any(texts):
                    continue
                chk = self.tbl_h.item(r, 0)
                used = chk.checkState() == Qt.Checked if chk else True
                nm = self.tbl_h.item(r, 1).text().strip() if self.tbl_h.item(r, 1) else f"P{r + 1}"
                xys.append((float(texts[0]), float(texts[1])))
                dhs.append(float(texts[3]) - float(texts[2]))
                mask.append(used)
                row_idx_map.append(r)
                names.append(nm or f"P{r + 1}")

            mode = str(self.cmb_h_mode.currentData())
            hp, rep = solve_height_fit(xys, dhs, mode=mode, enabled_mask=mask)
            self._last_height = hp
            self.btn_apply_h.setEnabled(True)
            self.btn_export_h.setEnabled(True)

            rep_lines = [
                "# 高程异常拟合求解报告",
                "",
                f"- 拟合模型：{mode} | 启用点数：{rep.used_count}/{rep.total_count} | HRMS = {rep.hrms * 1000:.2f} mm",
                "",
                "| 点名 | 启用 | vH (mm) |",
                "| :--- | :---: | ---: |",
            ]
            for res, r, nm in zip(rep.residuals, row_idx_map, names):
                self.tbl_h.setItem(r, 6, QTableWidgetItem(f"{res.vh * 1000:+.2f}"))
                rep_lines.append(f"| {nm} | {'是' if res.used else '否'} | {res.vh * 1000:+.2f} |")
            self._report_h_text = "\n".join(rep_lines) + "\n"
            self.lbl_h_res.setText(f"高程拟合完成（{mode}，启用 {rep.used_count} 点，HRMS = {rep.hrms * 1000:.2f} mm）")
        except Exception as exc:
            QMessageBox.warning(self, "求解失败", str(exc))

    def _apply_height(self) -> None:
        if self._last_height is not None:
            self.scheme_bar.set_height_fit(self._last_height, inverse=False)

    def _save_report(self, content: str, default_name: str) -> None:
        if not content:
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出参数与残差报告", default_name, "Markdown/Text (*.md *.txt)")
        if path:
            Path(path).write_text(content, encoding="utf-8")
            QMessageBox.information(self, "导出成功", f"已保存报告至：{path}")
