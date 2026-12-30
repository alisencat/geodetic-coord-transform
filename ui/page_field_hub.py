"""
⑥ 外业数据快转工作台（RTK 多源智能识别 → 奥维 / CASS 11 / 91卫图 / AutoCAD 一键多端导出）。
专为一线测量外业（放孔/采点）至内业核图打造：支持整窗拖拽、自动识带与 7 项测绘体检、
同表双坐标无损分流、正常高 Z 优先与多格式一次勾选齐出。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core import calc_zone_from_meridian
from io_handlers import (
    ResolvedPoint,
    SniffResult,
    export_autocad_dxf,
    export_cass11_dat,
    export_geojson,
    export_kml,
    export_ovital_text,
    export_rtk_stakeout_csv,
    get_ovital_projection_tip,
    reparse_with_mapping,
    resolve_export_points,
    sniff_coordinate_file,
    sniff_coordinate_text,
)

from .widgets import SchemeConfigBar


_DEMO_HITARGET_CSV = (
    "序号,点名,N,E,Z,B,L,H,天线高,σN,σE,σZ,平滑次数,解类型,描述\n"
    "1,ZK32,,,,,,,,,,,,,,\n"
    "2,ZK26,3245069.885,432478.3177,3817.7919, 29:19:16.27070, 89:18:17.57525,3786.7157,1.5662,0.0093,0.0091,0.0168,1,RTK固定解,钻孔\n"
    "3,ZK27,3245066.553,432502.0167,3818.1907, 29:19:16.16709, 89:18:18.45421,3787.1145,1.5662,0.0088,0.0087,0.0165,1,RTK固定解,钻孔\n"
    "4,钢水管1,3245984.234,432598.3253,3807.6858, 29:19:45.98776, 89:18:21.82076,3776.6096,1.5662,0.0100,0.0098,0.0179,1,RTK固定解,约350mm\n"
)


class PageFieldHub(QWidget):
    """外业 RTK 多源智能识别与奥维/CASS 11/91卫图/CAD 一键多端快转工作台。"""

    def __init__(self, scheme_bar: SchemeConfigBar, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.scheme_bar = scheme_bar
        self._source_stem: str = "RTK实测成果"
        self._sniff: SniffResult | None = None
        self._resolved: list[ResolvedPoint] = []
        self.setAcceptDrops(True)
        self._build_ui()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if any(Path(u.toLocalFile()).suffix.lower() in (".csv", ".txt", ".dat", ".xlsx") for u in urls):
                event.acceptProposedAction()
                return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        if not urls:
            return
        local_path = Path(urls[0].toLocalFile())
        if local_path.exists():
            self.load_file(local_path)
            event.acceptProposedAction()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(8)

        # ① 导入与智能识别体检区
        grp_in = QGroupBox("① 拖入或选择 RTK / 测量坐标文件（自动识别中海达 / 南方 / 华测 / SurPad / CASS / 奥维文本）")
        v_in = QVBoxLayout(grp_in)
        v_in.setSpacing(6)

        bar1 = QHBoxLayout()
        self.btn_open = QPushButton("选择外业文件...")
        self.btn_demo = QPushButton("加载中海达双坐标示例")
        self.btn_demo.setProperty("secondary", True)
        self.btn_swap_ne = QPushButton("⇄ 一键互换 N/E 列")
        self.btn_swap_ne.setProperty("secondary", True)
        self.btn_swap_ne.setEnabled(False)
        self.btn_clear = QPushButton("清空")
        self.btn_clear.setProperty("secondary", True)
        self.chk_only_fixed = QCheckBox("仅保留 RTK 固定解")
        self.chk_only_fixed.setChecked(False)

        bar1.addWidget(self.btn_open)
        bar1.addWidget(self.btn_demo)
        bar1.addWidget(self.btn_swap_ne)
        bar1.addWidget(self.chk_only_fixed)
        bar1.addStretch(1)
        bar1.addWidget(self.btn_clear)
        v_in.addLayout(bar1)

        # 测区投影基准栏（用于单轨平面 <-> 经纬度自动补齐）
        bar2 = QHBoxLayout()
        self.cmb_ell = QComboBox()
        for code, label in (
            ("CGCS2000", "CGCS2000"),
            ("WGS84", "WGS84"),
            ("XIAN80", "西安80"),
            ("BEIJING54", "北京54"),
        ):
            self.cmb_ell.addItem(label, code)

        self.cmb_zw = QComboBox()
        self.cmb_zw.addItem("3°带", 3)
        self.cmb_zw.addItem("6°带", 6)

        self.spn_l0 = QDoubleSpinBox()
        self.spn_l0.setRange(72.0, 138.0)
        self.spn_l0.setDecimals(3)
        self.spn_l0.setSingleStep(3.0)
        self.spn_l0.setValue(117.0)

        self.chk_prefer_raw_bl = QCheckBox("双坐标表导地图直取原表 B/L（零重投影偏移）")
        self.chk_prefer_raw_bl.setChecked(True)

        self.spn_dec = QSpinBox()
        self.spn_dec.setRange(0, 6)
        self.spn_dec.setValue(3)

        bar2.addWidget(QLabel("参考椭球:"))
        bar2.addWidget(self.cmb_ell)
        bar2.addWidget(QLabel("分带:"))
        bar2.addWidget(self.cmb_zw)
        bar2.addWidget(QLabel("中央子午线 L₀(°):"))
        bar2.addWidget(self.spn_l0)
        bar2.addWidget(QLabel("小数位:"))
        bar2.addWidget(self.spn_dec)
        bar2.addSpacing(8)
        bar2.addWidget(self.chk_prefer_raw_bl)
        bar2.addStretch(1)
        v_in.addLayout(bar2)

        self.lbl_detect = QLabel("就绪：可直接将 .csv / .txt / .dat / .xlsx 文件拖入本窗口，系统将自动识别列结构、带号与中央子午线。")
        self.lbl_detect.setWordWrap(True)
        self.lbl_detect.setStyleSheet("font-weight: 600;")
        v_in.addWidget(self.lbl_detect)

        self.lbl_warn = QLabel("")
        self.lbl_warn.setWordWrap(True)
        self.lbl_warn.setVisible(False)
        self.lbl_warn.setStyleSheet(
            "background: #fff8c5; color: #9a6700; border: 1px solid #d4a72c; "
            "border-radius: 5px; padding: 5px 8px; font-weight: 600;"
        )
        v_in.addWidget(self.lbl_warn)
        root.addWidget(grp_in)

        # ② 双轨坐标预览表
        self.tbl = QTableWidget(0, 9)
        self.tbl.setHorizontalHeaderLabels([
            "序号", "点名", "编码/描述", "北坐标 N(m)", "东坐标 E(m)",
            "正常高 Z(m)", "纬度 B(°)", "经度 L(°)", "解状态",
        ])
        self.tbl.setAlternatingRowColors(True)
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        root.addWidget(self.tbl, 1)

        # ③ 下游多软件一键导出中心
        grp_out = QGroupBox("③ 下游软件一键多格式导出中心（可多选同时批量输出）")
        grid = QGridLayout(grp_out)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)

        # 行 0：CASS 11
        self.chk_cass = QCheckBox("南方 CASS 11 (.dat · GBK无BOM)")
        self.chk_cass.setChecked(True)
        self.cmb_cass_mode = QComboBox()
        self.cmb_cass_mode.addItem("序号+原点名转编码（颇章乡实测推荐）", "seq_name_as_code")
        self.cmb_cass_mode.addItem("保留原点名+原编码（钻孔/控制点）", "keep_name_and_code")
        self.cmb_cass_mode.addItem("纯序号无码（高程点）", "seq_empty_code")
        self.cmb_zone_mode = QComboBox()
        self.cmb_zone_mode.addItem("带号：保持原样", "keep")
        self.cmb_zone_mode.addItem("带号：去带号（6位东坐标）", "strip_6")
        self.cmb_zone_mode.addItem("带号：补带号（8位东坐标）", "add_8")
        grid.addWidget(self.chk_cass, 0, 0)
        grid.addWidget(self.cmb_cass_mode, 0, 1)
        grid.addWidget(self.cmb_zone_mode, 0, 2)

        # 行 1：奥维 / 91卫图 / 图新地球 KML
        self.chk_kml = QCheckBox("奥维 / 91卫图 / 图新地球 (.kml)")
        self.chk_kml.setChecked(True)
        self.cmb_kml_datum = QComboBox()
        self.cmb_kml_datum.addItem("WGS84 / CGCS2000 无偏移（推荐·免配投影）", "WGS84")
        self.cmb_kml_datum.addItem("GCJ-02 火星坐标（高德/腾讯底图对齐）", "GCJ02")
        self.chk_kmz = QCheckBox("压缩为 .kmz")
        grid.addWidget(self.chk_kml, 1, 0)
        grid.addWidget(self.cmb_kml_datum, 1, 1)
        grid.addWidget(self.chk_kmz, 1, 2)

        # 行 2：奥维原生文本
        self.chk_ov_txt = QCheckBox("奥维文本 (.txt / .csv)")
        self.chk_ov_txt.setChecked(False)
        self.cmb_ov_fmt = QComboBox()
        self.cmb_ov_fmt.addItem("3列平面：点名,E东,N北（奥维样本标准）", "plane_3col")
        self.cmb_ov_fmt.addItem("4列平面：点名,E东,N北,Z高程", "plane_4col")
        self.cmb_ov_fmt.addItem("经纬度 CSV：名称,经度,纬度,海拔,备注", "lonlat_csv")
        self.cmb_ov_sep = QComboBox()
        self.cmb_ov_sep.addItem("英文逗号分隔 (,)", ",")
        self.cmb_ov_sep.addItem("空格分隔 ( )", "space")
        grid.addWidget(self.chk_ov_txt, 2, 0)
        grid.addWidget(self.cmb_ov_fmt, 2, 1)
        grid.addWidget(self.cmb_ov_sep, 2, 2)

        # 行 3：AutoCAD DXF + GeoJSON + RTK 放样回导
        self.chk_dxf = QCheckBox("AutoCAD / CASS 分图层套图 (.dxf)")
        self.chk_dxf.setChecked(False)
        dxf_box = QHBoxLayout()
        dxf_box.setContentsMargins(0, 0, 0, 0)
        dxf_box.addWidget(QLabel("注记字高(m):"))
        self.spn_dxf_th = QDoubleSpinBox()
        self.spn_dxf_th.setRange(0.2, 50.0)
        self.spn_dxf_th.setValue(1.5)
        self.spn_dxf_th.setSingleStep(0.5)
        dxf_box.addWidget(self.spn_dxf_th)
        dxf_box.addStretch(1)
        dxf_w = QWidget()
        dxf_w.setLayout(dxf_box)

        extra_box = QHBoxLayout()
        extra_box.setContentsMargins(0, 0, 0, 0)
        self.chk_geojson = QCheckBox("GeoJSON")
        self.chk_rtk_csv = QCheckBox("RTK 放样回导 CSV")
        extra_box.addWidget(self.chk_geojson)
        extra_box.addWidget(self.chk_rtk_csv)
        extra_box.addStretch(1)
        extra_w = QWidget()
        extra_w.setLayout(extra_box)

        grid.addWidget(self.chk_dxf, 3, 0)
        grid.addWidget(dxf_w, 3, 1)
        grid.addWidget(extra_w, 3, 2)

        # 底部主按钮行
        act_row = QHBoxLayout()
        self.lbl_export_hint = QLabel("提示：同时勾选多个格式后，点击右侧主按钮一次打包输出到同一文件夹。")
        self.btn_export_all = QPushButton("一键导出勾选格式到文件夹...")
        self.btn_export_all.setEnabled(False)
        act_row.addWidget(self.lbl_export_hint, 1)
        act_row.addWidget(self.btn_export_all)
        grid.addLayout(act_row, 4, 0, 1, 3)

        root.addWidget(grp_out)

        # 信号绑定
        self.btn_open.clicked.connect(self._open_file_dialog)
        self.btn_demo.clicked.connect(self.load_demo_sample)
        self.btn_swap_ne.clicked.connect(self.swap_ne_columns)
        self.btn_clear.clicked.connect(self._clear)
        self.chk_only_fixed.toggled.connect(self._rebuild_resolved)
        self.cmb_ell.currentIndexChanged.connect(self._rebuild_resolved)
        self.cmb_zw.currentIndexChanged.connect(self._rebuild_resolved)
        self.spn_l0.valueChanged.connect(self._rebuild_resolved)
        self.chk_prefer_raw_bl.toggled.connect(self._rebuild_resolved)
        self.spn_dec.valueChanged.connect(self._refresh_table)
        self.btn_export_all.clicked.connect(self._export_selected_dialog)

    def _open_file_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 RTK / 测绘坐标文件",
            "",
            "测绘数据 (*.csv *.txt *.dat *.xlsx);;所有文件 (*.*)",
        )
        if path:
            self.load_file(Path(path))

    def load_demo_sample(self) -> None:
        """加载内置中海达 36 列精简双坐标示例以便快速体验。"""
        self._source_stem = "中海达RTK双坐标示例"
        self._apply_sniff(sniff_coordinate_text(_DEMO_HITARGET_CSV, encoding_hint="utf-8", source_name="demo.csv"))

    def load_file(self, path: Path) -> None:
        """加载外部文件并自动嗅探。"""
        try:
            res = sniff_coordinate_file(path, only_fixed=False)
            self._source_stem = path.stem or "RTK实测成果"
            self._apply_sniff(res)
        except Exception as exc:
            QMessageBox.warning(self, "文件识别失败", str(exc))

    def _apply_sniff(self, res: SniffResult) -> None:
        self._sniff = res
        # 自动同步识别出的分带宽度与中央子午线 L0
        if res.detected_zone_width in (3, 6):
            self.cmb_zw.blockSignals(True)
            idx_zw = self.cmb_zw.findData(res.detected_zone_width)
            if idx_zw >= 0:
                self.cmb_zw.setCurrentIndex(idx_zw)
            self.cmb_zw.blockSignals(False)
        if res.detected_l0 is not None:
            self.spn_l0.blockSignals(True)
            self.spn_l0.setValue(res.detected_l0)
            self.spn_l0.blockSignals(False)

        self.btn_swap_ne.setEnabled("n" in res.mapping and "e" in res.mapping)
        self._rebuild_resolved()

    def swap_ne_columns(self) -> None:
        """一键互换北坐标 N 与东坐标 E 的列映射并重新体检。"""
        if self._sniff is None:
            return
        m = dict(self._sniff.mapping)
        if "n" not in m or "e" not in m:
            return
        m["n"], m["e"] = m["e"], m["n"]
        new_res = reparse_with_mapping(
            self._sniff.raw_rows,
            has_header=self._sniff.has_header,
            mapping=m,
            encoding=self._sniff.encoding,
            delimiter=self._sniff.delimiter,
            format_label=self._sniff.format_label + " [已互换N/E]",
            only_fixed=False,
        )
        self._apply_sniff(new_res)

    def _rebuild_resolved(self) -> None:
        if self._sniff is None:
            return
        res = self._sniff
        ell = str(self.cmb_ell.currentData())
        zw = int(self.cmb_zw.currentData())
        l0 = float(self.spn_l0.value())
        prefer_bl = self.chk_prefer_raw_bl.isChecked()
        only_fixed = self.chk_only_fixed.isChecked()

        self._resolved = resolve_export_points(
            res.points,
            ellipsoid_name=ell,
            zone_width=zw,
            central_meridian=l0,
            prefer_raw_bl_for_wgs=prefer_bl,
            only_fixed=only_fixed,
        )

        # 更新智能识别摘要
        parts = [
            f"已识别：{res.format_label}",
            f"编码 {res.encoding}",
            f"有效点 {len(self._resolved)}/{len(res.points)} 个",
        ]
        if res.detected_l0 is not None and res.detected_zone_number is not None:
            parts.append(f"自动定带：{res.detected_zone_width}°带 第{res.detected_zone_number}带 (L₀={res.detected_l0:.1f}°)")
        if res.calibration_offset_m is not None and res.calibration_offset_m > 0.05:
            parts.append(f"检测到手簿点校正偏移约 {res.calibration_offset_m:.2f} m（导图纸保原N/E，导地图优先用原B/L）")
        if res.geoid_sep_m is not None and abs(res.geoid_sep_m) > 0.5:
            parts.append(f"正常高Z与大地高H差值 {res.geoid_sep_m:+.2f} m（已锁定优先输出Z）")
        self.lbl_detect.setText(" | ".join(parts))

        warns = list(res.warnings)
        if res.errors:
            warns.append(f"解析失败 {len(res.errors)} 行（首条：{res.errors[0]}）")
        if warns:
            self.lbl_warn.setText("⚠️ 测绘体检提示：" + "； ".join(warns))
            self.lbl_warn.setVisible(True)
        else:
            self.lbl_warn.setVisible(False)

        self.btn_export_all.setEnabled(len(self._resolved) > 0)
        self._refresh_table()

    def _refresh_table(self) -> None:
        dec = self.spn_dec.value()
        pts = self._resolved
        # 表格预览上限 500 行避免超大文件卡顿 UI（导出时仍为全量）
        show_pts = pts[:500]
        self.tbl.setRowCount(len(show_pts))
        for idx, pt in enumerate(show_pts):
            vals = [
                str(idx + 1),
                pt.name,
                pt.code,
                f"{pt.n_north:.{dec}f}" if pt.n_north is not None else "",
                f"{pt.e_raw:.{dec}f}" if pt.e_raw is not None else "",
                f"{pt.z_elev:.{dec}f}",
                f"{pt.lat_wgs:.7f}" if pt.lat_wgs is not None else "",
                f"{pt.lon_wgs:.7f}" if pt.lon_wgs is not None else "",
                pt.solution_status,
            ]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(v)
                if c in (0, 3, 4, 5, 6, 7):
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.tbl.setItem(idx, c, item)

    def _clear(self) -> None:
        self._sniff = None
        self._resolved = []
        self.tbl.setRowCount(0)
        self.lbl_detect.setText("已清空：请拖入或选择外业坐标文件。")
        self.lbl_warn.setVisible(False)
        self.btn_swap_ne.setEnabled(False)
        self.btn_export_all.setEnabled(False)

    def export_checked_to_dir(self, out_dir: Path) -> tuple[list[Path], str]:
        """将所有勾选的下游格式批量输出至目标文件夹，返回 (输出文件列表, 奥维提示文案)。"""
        if not self._resolved:
            raise ValueError("当前没有可导出的有效测点")
        out_dir.mkdir(parents=True, exist_ok=True)
        dec = self.spn_dec.value()
        stem = self._source_stem
        zone_mode = str(self.cmb_zone_mode.currentData())
        created: list[Path] = []
        ov_tip = ""

        if self.chk_cass.isChecked():
            p_dat = out_dir / f"{stem}_CASS11.dat"
            export_cass11_dat(
                p_dat,
                self._resolved,
                code_mode=str(self.cmb_cass_mode.currentData()),
                zone_mode=zone_mode,
                decimals=dec,
            )
            created.append(p_dat)

        if self.chk_kml.isChecked():
            as_kmz = self.chk_kmz.isChecked()
            datum = str(self.cmb_kml_datum.currentData())
            suffix = ".kmz" if as_kmz else ".kml"
            p_kml = out_dir / f"{stem}_奥维卫图_{datum}{suffix}"
            export_kml(p_kml, self._resolved, datum_mode=datum, doc_title=stem, as_kmz=as_kmz)
            created.append(p_kml)

        if self.chk_ov_txt.isChecked():
            fmt = str(self.cmb_ov_fmt.currentData())
            sep = str(self.cmb_ov_sep.currentData())
            ext = ".csv" if fmt == "lonlat_csv" else ".txt"
            p_ov = out_dir / f"{stem}_奥维导入_{fmt}{ext}"
            export_ovital_text(
                p_ov,
                self._resolved,
                fmt=fmt,
                delimiter=sep,
                zone_mode=zone_mode,
                datum_mode=str(self.cmb_kml_datum.currentData()),
                decimals=dec,
            )
            created.append(p_ov)
            if fmt.startswith("plane_"):
                zw = int(self.cmb_zw.currentData())
                l0 = float(self.spn_l0.value())
                zn = calc_zone_from_meridian(l0, zw)
                has_z8 = (zone_mode == "add_8") or (
                    zone_mode == "keep" and self._sniff is not None and self._sniff.e_has_zone_prefix
                )
                ov_tip = get_ovital_projection_tip(str(self.cmb_ell.currentData()), zw, zn, l0, has_z8)

        if self.chk_dxf.isChecked():
            p_dxf = out_dir / f"{stem}_CAD套图.dxf"
            export_autocad_dxf(
                p_dxf,
                self._resolved,
                zone_mode=zone_mode,
                text_height=float(self.spn_dxf_th.value()),
                decimals=dec,
            )
            created.append(p_dxf)

        if self.chk_geojson.isChecked():
            p_gj = out_dir / f"{stem}.geojson"
            export_geojson(p_gj, self._resolved, datum_mode=str(self.cmb_kml_datum.currentData()))
            created.append(p_gj)

        if self.chk_rtk_csv.isChecked():
            p_rtk = out_dir / f"{stem}_RTK放样回导.csv"
            export_rtk_stakeout_csv(p_rtk, self._resolved, zone_mode=zone_mode, decimals=dec)
            created.append(p_rtk)

        if not created:
            raise ValueError("请至少勾选一种目标软件导出格式")
        return created, ov_tip

    def _export_selected_dialog(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择批量导出保存文件夹")
        if not folder:
            return
        try:
            files, ov_tip = self.export_checked_to_dir(Path(folder))
            msg = f"已成功导出 {len(files)} 个文件（共 {len(self._resolved)} 个点）：\n" + "\n".join(
                f"• {f.name}" for f in files
            )
            if ov_tip:
                msg += f"\n\n📌 {ov_tip}"
            QMessageBox.information(self, "导出完成", msg)
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", str(exc))
