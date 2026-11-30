"""
批量文件坐标转换工作台：支持 CASS .dat / CSV / TXT / Excel (.xlsx) 导入导出、
文件拖拽导入、X/Y 反置自动体检与 8 位带号缺失自动提醒。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core import transform_point
from io_handlers import (
    INPUT_PRESETS,
    PointRow,
    export_cass_dat,
    export_csv,
    export_excel,
    format_point_fields,
    parse_text_points,
    read_excel_points,
    read_text_auto,
)

from .widgets import SchemeConfigBar


class PageBatch(QWidget):
    """批量文件与文本坐标转换页面（支持拖拽导入）。"""

    def __init__(self, scheme_bar: SchemeConfigBar, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.scheme_bar = scheme_bar
        self._excel_rows: list[PointRow] | None = None
        self._out_rows: list[PointRow] = []
        self._out_type: str = "XYH"
        self.setAcceptDrops(True)
        self._build_ui()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if any(Path(u.toLocalFile()).suffix.lower() in (".dat", ".csv", ".txt", ".xlsx") for u in urls):
                event.acceptProposedAction()
                return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        if not urls:
            return
        local_path = Path(urls[0].toLocalFile())
        if local_path.exists():
            self.load_file_path(local_path)
            event.acceptProposedAction()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(8)

        grp = QGroupBox("③ 批量输入与格式映射（支持直接拖入 .dat / .csv / .txt / .xlsx 文件）")
        v = QVBoxLayout(grp)

        top = QHBoxLayout()
        self.cmb_preset = QComboBox()
        for key, (label, _, _) in INPUT_PRESETS.items():
            self.cmb_preset.addItem(label, key)

        self.cmb_angle_fmt = QComboBox()
        self.cmb_angle_fmt.addItem("度分秒 (DMS)", "dms")
        self.cmb_angle_fmt.addItem("十进制度 (DD)", "dd")

        self.spn_dec = QSpinBox()
        self.spn_dec.setRange(0, 6)
        self.spn_dec.setValue(3)

        top.addWidget(QLabel("输入列格式:"))
        top.addWidget(self.cmb_preset, 1)
        top.addWidget(QLabel("输出角度:"))
        top.addWidget(self.cmb_angle_fmt)
        top.addWidget(QLabel("小数位:"))
        top.addWidget(self.spn_dec)
        v.addLayout(top)

        self.txt_input = QPlainTextEdit()
        self.txt_input.setMaximumHeight(130)
        self.txt_input.setPlaceholderText(
            "直接粘贴数据（逗号/Tab/空格分隔），拖入文件到窗口，或点击下方“导入文件”…"
        )
        v.addWidget(self.txt_input)

        btns = QHBoxLayout()
        self.btn_import = QPushButton("导入文件...")
        self.btn_import.setProperty("secondary", True)
        self.btn_example = QPushButton("填入示例")
        self.btn_example.setProperty("secondary", True)
        self.btn_clear = QPushButton("清空")
        self.btn_clear.setProperty("secondary", True)
        self.btn_run = QPushButton("开始批量转换")
        btns.addWidget(self.btn_import)
        btns.addWidget(self.btn_example)
        btns.addWidget(self.btn_clear)
        btns.addStretch(1)
        btns.addWidget(self.btn_run)
        v.addLayout(btns)
        root.addWidget(grp)

        stat_row = QHBoxLayout()
        self.lbl_stat = QLabel("就绪")
        self.btn_exp_dat = QPushButton("导出 CASS .dat")
        self.btn_exp_csv = QPushButton("导出 CSV")
        self.btn_exp_xlsx = QPushButton("导出 Excel")
        self.btn_copy = QPushButton("复制结果")
        for b in (self.btn_exp_dat, self.btn_exp_csv, self.btn_exp_xlsx, self.btn_copy):
            b.setProperty("secondary", True)
            b.setEnabled(False)
        stat_row.addWidget(self.lbl_stat, 1)
        stat_row.addWidget(self.btn_exp_dat)
        stat_row.addWidget(self.btn_exp_csv)
        stat_row.addWidget(self.btn_exp_xlsx)
        stat_row.addWidget(self.btn_copy)
        root.addLayout(stat_row)

        self.tbl = QTableWidget(0, 6)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        root.addWidget(self.tbl, 1)

        self.btn_import.clicked.connect(self._import_file)
        self.btn_example.clicked.connect(self._fill_example)
        self.btn_clear.clicked.connect(self._clear)
        self.btn_run.clicked.connect(self.run_batch)
        self.btn_exp_dat.clicked.connect(self._export_dat)
        self.btn_exp_csv.clicked.connect(self._export_csv)
        self.btn_exp_xlsx.clicked.connect(self._export_xlsx)
        self.btn_copy.clicked.connect(self._copy_all)
        self.txt_input.textChanged.connect(self._on_text_edited)

    def _on_text_edited(self) -> None:
        self._excel_rows = None

    def _fill_example(self) -> None:
        st = self.scheme_bar.src_panel.coord_type()
        if st == "BLH":
            idx = self.cmb_preset.findData("blh_name_b_l_h")
            if idx >= 0:
                self.cmb_preset.setCurrentIndex(idx)
            self.txt_input.setPlainText(
                "KZD1,31.234567,118.345678,25.600\n"
                "KZD2,31°14′04.4″,118°20′44.4″,30.200\n"
                "KZD3,22.5,115.8,12.000"
            )
        elif st == "XYH":
            idx = self.cmb_preset.findData("cass_dat")
            if idx >= 0:
                self.cmb_preset.setCurrentIndex(idx)
            self.txt_input.setPlainText(
                "1,KZD,595506.556,3431403.610,25.670\n"
                "2,,594000.123,3429000.456,18.200\n"
                "3,ABC,500000.000,3320113.398,0.000"
            )
        else:
            idx = self.cmb_preset.findData("xyz_name_x_y_z")
            if idx >= 0:
                self.cmb_preset.setCurrentIndex(idx)
            self.txt_input.setPlainText("P1,-2593731.123,4809234.456,3287912.789")

    def _clear(self) -> None:
        self.txt_input.clear()
        self._excel_rows = None
        self._out_rows = []
        self.tbl.setRowCount(0)
        self.lbl_stat.setStyleSheet("")
        self.lbl_stat.setText("已清空")
        for b in (self.btn_exp_dat, self.btn_exp_csv, self.btn_exp_xlsx, self.btn_copy):
            b.setEnabled(False)

    def load_file_path(self, p: Path) -> None:
        preset = str(self.cmb_preset.currentData())
        try:
            if p.suffix.lower() == ".xlsx":
                res = read_excel_points(p, preset)
                self._excel_rows = res.rows
                self.txt_input.blockSignals(True)
                self.txt_input.setPlainText(f"[已从 Excel 加载 {len(res.rows)} 条记录: {p.name}]")
                self.txt_input.blockSignals(False)
            else:
                self._excel_rows = None
                self.txt_input.setPlainText(read_text_auto(p))
            self.lbl_stat.setText(f"已加载文件：{p.name}，请确认格式预设后点击“开始批量转换”。")
        except Exception as exc:
            QMessageBox.warning(self, "读取失败", str(exc))

    def _import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择批量坐标文件",
            "",
            "测绘数据 (*.dat *.csv *.txt *.xlsx);;所有文件 (*.*)",
        )
        if path:
            self.load_file_path(Path(path))

    def run_batch(self) -> None:
        preset = str(self.cmb_preset.currentData())
        _, preset_type, _ = INPUT_PRESETS[preset]
        scheme = self.scheme_bar.get_scheme()
        if preset_type != scheme.src_coord_type:
            QMessageBox.warning(
                self,
                "类型不匹配",
                f"当前输入列格式为 {preset_type}，但上方源坐标系设置为 {scheme.src_coord_type}，请先对齐！",
            )
            return

        if self._excel_rows is not None:
            parsed_rows = self._excel_rows
            errors: list[str] = []
            warnings: list[str] = []
        else:
            parsed = parse_text_points(self.txt_input.toPlainText(), preset)
            parsed_rows = parsed.rows
            errors = list(parsed.errors)
            warnings = list(parsed.warnings)

        # 检查是否输入了 8 位带带号 Y 坐标而未勾选“Y含带号”
        if scheme.src_coord_type == "XYH" and scheme.src_projection is not None:
            has_zone_y = any(r.c2 >= 10_000_000.0 for r in parsed_rows)
            if has_zone_y and not scheme.src_projection.include_zone_number:
                warnings.append("检测到东坐标 Y 含 8 位带号前缀，但源坐标系未勾选“Y含带号”，可能导致转换经度异常！")

        out_rows: list[PointRow] = []
        for r in parsed_rows:
            try:
                o1, o2, o3 = transform_point(r.c1, r.c2, r.c3, scheme)
                out_rows.append(PointRow(name=r.name, code=r.code, c1=o1, c2=o2, c3=o3, line_no=r.line_no))
            except Exception as exc:
                errors.append(f"点 {r.name} 转换失败: {exc}")

        self._out_rows = out_rows
        self._out_type = scheme.dst_coord_type
        self._render_table(out_rows, scheme.dst_coord_type)

        msg = f"成功 {len(out_rows)} 条"
        if errors:
            msg += f" | 失败 {len(errors)} 条（{errors[0]}）"
        if warnings:
            msg += f" | ⚠️ {warnings[0]}"
            self.lbl_stat.setStyleSheet("color: #cf222e; font-weight: 700;")
        else:
            self.lbl_stat.setStyleSheet("")
        self.lbl_stat.setText(msg)

        has_out = len(out_rows) > 0
        self.btn_exp_dat.setEnabled(has_out and scheme.dst_coord_type == "XYH")
        self.btn_exp_csv.setEnabled(has_out)
        self.btn_exp_xlsx.setEnabled(has_out)
        self.btn_copy.setEnabled(has_out)

    def _render_table(self, rows: list[PointRow], coord_type: str) -> None:
        if coord_type == "XYH":
            headers = ["序号", "点名", "编码", "北坐标 X (m)", "东坐标 Y (m)", "高程 H (m)"]
        elif coord_type == "BLH":
            headers = ["序号", "点名", "编码", "纬度 B", "经度 L", "大地高 H (m)"]
        else:
            headers = ["序号", "点名", "编码", "空间 X (m)", "空间 Y (m)", "空间 Z (m)"]
        self.tbl.setColumnCount(6)
        self.tbl.setHorizontalHeaderLabels(headers)
        self.tbl.setRowCount(len(rows))

        dms_mode = self.cmb_angle_fmt.currentData() == "dms"
        dec = self.spn_dec.value()
        for idx, r in enumerate(rows):
            s1, s2, s3 = format_point_fields(r, coord_type, dms_mode, dec, 4)
            vals = [str(idx + 1), r.name, r.code, s1, s2, s3]
            for c, val in enumerate(vals):
                self.tbl.setItem(idx, c, QTableWidgetItem(val))

    def _export_dat(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出南方 CASS .dat", "转换结果.dat", "CASS DAT (*.dat)")
        if path:
            export_cass_dat(path, self._out_rows, self.spn_dec.value())
            QMessageBox.information(self, "导出成功", f"已导出至：{path}")

    def _export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出 CSV", "转换结果.csv", "CSV (*.csv)")
        if path:
            export_csv(path, self._out_rows, self._out_type, self.cmb_angle_fmt.currentData() == "dms", self.spn_dec.value())
            QMessageBox.information(self, "导出成功", f"已导出至：{path}")

    def _export_xlsx(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出 Excel", "转换结果.xlsx", "Excel (*.xlsx)")
        if path:
            export_excel(path, self._out_rows, self._out_type, self.cmb_angle_fmt.currentData() == "dms", self.spn_dec.value())
            QMessageBox.information(self, "导出成功", f"已导出至：{path}")

    def _copy_all(self) -> None:
        if not self._out_rows:
            return
        dms_mode = self.cmb_angle_fmt.currentData() == "dms"
        dec = self.spn_dec.value()
        lines = []
        for r in self._out_rows:
            s1, s2, s3 = format_point_fields(r, self._out_type, dms_mode, dec, 4)
            if self._out_type == "XYH":
                lines.append(f"{r.name},{r.code},{s2},{s1},{s3}")
            else:
                lines.append(f"{r.name},{r.code},{s1},{s2},{s3}")
        QApplication.clipboard().setText("\n".join(lines))
        self.lbl_stat.setText(f"已复制 {len(lines)} 条结果到剪贴板")
