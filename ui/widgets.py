"""
UI 共享基础组件：椭球与投影参数面板（含抵偿高程面）、手动参数编辑对话框、转换方案头部面板。
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core import (
    ELLIPSOIDS,
    Ellipsoid,
    FourParam,
    HeightFitParam,
    ProjectionParams,
    SevenParam,
    TransformScheme,
    get_ellipsoid,
    scheme_needs_datum_warning,
)


class EndpointConfigWidget(QGroupBox):
    """单个端点（源或目标）的坐标类型、椭球基准与高斯投影参数（含抵偿高程面）配置面板。"""

    changed = Signal()

    def __init__(self, title: str, default_type: str = "BLH", parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        self._build_ui(default_type)

    def _build_ui(self, default_type: str) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(6)

        self.cmb_type = QComboBox()
        self.cmb_type.addItem("大地经纬度 (BLH)", "BLH")
        self.cmb_type.addItem("高斯平面坐标 (XYH)", "XYH")
        self.cmb_type.addItem("空间直角坐标 (XYZ)", "XYZ")
        idx_type = self.cmb_type.findData(default_type)
        if idx_type >= 0:
            self.cmb_type.setCurrentIndex(idx_type)

        self.cmb_ell = QComboBox()
        self.cmb_ell.addItem("CGCS2000 (2000国家大地坐标系)", "CGCS2000")
        self.cmb_ell.addItem("WGS84", "WGS84")
        self.cmb_ell.addItem("西安80 (IAG 1975)", "XIAN80")
        self.cmb_ell.addItem("北京54 (克拉索夫斯基)", "BEIJING54")
        self.cmb_ell.addItem("自定义椭球", "CUSTOM")

        self.custom_widget = QWidget()
        c_lay = QHBoxLayout(self.custom_widget)
        c_lay.setContentsMargins(0, 0, 0, 0)
        self.spn_a = QDoubleSpinBox()
        self.spn_a.setRange(6000000.0, 7000000.0)
        self.spn_a.setDecimals(4)
        self.spn_a.setValue(6378137.0)
        self.spn_rf = QDoubleSpinBox()
        self.spn_rf.setRange(200.0, 400.0)
        self.spn_rf.setDecimals(9)
        self.spn_rf.setValue(298.257222101)
        c_lay.addWidget(QLabel("a:"))
        c_lay.addWidget(self.spn_a)
        c_lay.addWidget(QLabel("1/f:"))
        c_lay.addWidget(self.spn_rf)
        self.custom_widget.setVisible(False)

        form.addRow("坐标类型:", self.cmb_type)
        form.addRow("参考椭球:", self.cmb_ell)
        form.addRow("自定义参数:", self.custom_widget)
        layout.addLayout(form)

        # 高斯投影设置子面板
        self.proj_widget = QWidget()
        p_form = QFormLayout(self.proj_widget)
        p_form.setContentsMargins(0, 4, 0, 0)
        p_form.setSpacing(6)

        zone_row = QHBoxLayout()
        self.cmb_zone_w = QComboBox()
        self.cmb_zone_w.addItem("3度带", 3)
        self.cmb_zone_w.addItem("6度带", 6)
        self.spn_l0 = QDoubleSpinBox()
        self.spn_l0.setRange(-180.0, 180.0)
        self.spn_l0.setDecimals(6)
        self.spn_l0.setValue(117.0)
        self.chk_zone_no = QCheckBox("Y含带号")
        zone_row.addWidget(self.cmb_zone_w)
        zone_row.addWidget(QLabel("L₀(°):"))
        zone_row.addWidget(self.spn_l0, 1)
        zone_row.addWidget(self.chk_zone_no)

        const_row = QHBoxLayout()
        self.spn_fe = QDoubleSpinBox()
        self.spn_fe.setRange(-1e8, 1e8)
        self.spn_fe.setDecimals(3)
        self.spn_fe.setValue(500000.0)
        self.spn_fn = QDoubleSpinBox()
        self.spn_fn.setRange(-1e8, 1e8)
        self.spn_fn.setDecimals(3)
        self.spn_fn.setValue(0.0)
        self.spn_k0 = QDoubleSpinBox()
        self.spn_k0.setRange(0.9, 1.1)
        self.spn_k0.setDecimals(6)
        self.spn_k0.setValue(1.0)
        self.spn_h0 = QDoubleSpinBox()
        self.spn_h0.setRange(-2000.0, 10000.0)
        self.spn_h0.setDecimals(3)
        self.spn_h0.setValue(0.0)
        self.spn_h0.setToolTip("抵偿高程面/投影面大地高 H₀ (m)，常规国家坐标为 0")
        const_row.addWidget(QLabel("假东:"))
        const_row.addWidget(self.spn_fe)
        const_row.addWidget(QLabel("假北:"))
        const_row.addWidget(self.spn_fn)
        const_row.addWidget(QLabel("k₀:"))
        const_row.addWidget(self.spn_k0)
        const_row.addWidget(QLabel("H₀:"))
        const_row.addWidget(self.spn_h0)

        p_form.addRow("分带与子午线:", zone_row)
        p_form.addRow("投影常数:", const_row)
        layout.addWidget(self.proj_widget)

        self._update_visibility()
        self.cmb_type.currentIndexChanged.connect(self._on_changed)
        self.cmb_ell.currentIndexChanged.connect(self._on_changed)
        for sig in (
            self.cmb_zone_w.currentIndexChanged,
            self.spn_l0.valueChanged,
            self.chk_zone_no.toggled,
            self.spn_fe.valueChanged,
            self.spn_fn.valueChanged,
            self.spn_k0.valueChanged,
            self.spn_h0.valueChanged,
            self.spn_a.valueChanged,
            self.spn_rf.valueChanged,
        ):
            sig.connect(self.changed)

    def _update_visibility(self) -> None:
        self.custom_widget.setVisible(self.cmb_ell.currentData() == "CUSTOM")
        self.proj_widget.setVisible(self.cmb_type.currentData() == "XYH")

    def _on_changed(self) -> None:
        self._update_visibility()
        self.changed.emit()

    def coord_type(self) -> str:
        return str(self.cmb_type.currentData())

    def get_ellipsoid(self) -> Ellipsoid:
        key = str(self.cmb_ell.currentData())
        if key == "CUSTOM":
            return Ellipsoid.custom("自定义椭球", self.spn_a.value(), self.spn_rf.value())
        return get_ellipsoid(key)

    def get_projection(self) -> ProjectionParams | None:
        if self.coord_type() != "XYH":
            return None
        return ProjectionParams(
            ellipsoid=self.get_ellipsoid(),
            central_meridian_deg=self.spn_l0.value(),
            false_easting=self.spn_fe.value(),
            false_northing=self.spn_fn.value(),
            scale_factor=self.spn_k0.value(),
            zone_width=int(self.cmb_zone_w.currentData()),
            include_zone_number=self.chk_zone_no.isChecked(),
            projection_height=self.spn_h0.value(),
        )

    def set_config(self, coord_type: str, ell: Ellipsoid, proj: ProjectionParams | None) -> None:
        widgets = (
            self.cmb_type,
            self.cmb_ell,
            self.cmb_zone_w,
            self.spn_l0,
            self.chk_zone_no,
            self.spn_fe,
            self.spn_fn,
            self.spn_k0,
            self.spn_h0,
            self.spn_a,
            self.spn_rf,
        )
        for w in widgets:
            w.blockSignals(True)
        try:
            idx_t = self.cmb_type.findData(coord_type)
            if idx_t >= 0:
                self.cmb_type.setCurrentIndex(idx_t)

            if ell.name in ELLIPSOIDS:
                idx_e = self.cmb_ell.findData(ell.name)
                if idx_e >= 0:
                    self.cmb_ell.setCurrentIndex(idx_e)
            else:
                self.cmb_ell.setCurrentIndex(self.cmb_ell.findData("CUSTOM"))
                self.spn_a.setValue(ell.a)
                self.spn_rf.setValue(ell.rf)

            if proj is not None:
                idx_zw = self.cmb_zone_w.findData(proj.zone_width)
                if idx_zw >= 0:
                    self.cmb_zone_w.setCurrentIndex(idx_zw)
                self.spn_l0.setValue(proj.central_meridian_deg)
                self.chk_zone_no.setChecked(proj.include_zone_number)
                self.spn_fe.setValue(proj.false_easting)
                self.spn_fn.setValue(proj.false_northing)
                self.spn_k0.setValue(proj.scale_factor)
                self.spn_h0.setValue(proj.projection_height)

            self._update_visibility()
        finally:
            for w in widgets:
                w.blockSignals(False)
        self.changed.emit()

    def set_central_meridian(self, l0: float, zone_width: int = 3) -> None:
        idx_zw = self.cmb_zone_w.findData(zone_width)
        if idx_zw >= 0:
            self.cmb_zone_w.setCurrentIndex(idx_zw)
        self.spn_l0.setValue(l0)


class ExtraParamsDialog(QDialog):
    """手动查看与编辑七/三参数、平面四参数及高程异常参数对话框。"""

    def __init__(
        self,
        seven: SevenParam | None,
        four: FourParam | None,
        height: HeightFitParam | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("编辑 / 查看转换附加参数")
        self.resize(520, 420)
        self._orig_height = height
        self._build_ui(seven, four, height)

    def _make_spin(self, val: float, decimals: int = 6, low: float = -1e8, high: float = 1e8) -> QDoubleSpinBox:
        sp = QDoubleSpinBox()
        sp.setRange(low, high)
        sp.setDecimals(decimals)
        sp.setValue(val)
        return sp

    def _build_ui(self, seven: SevenParam | None, four: FourParam | None, height: HeightFitParam | None) -> None:
        v = QVBoxLayout(self)
        tabs = QTabWidget()

        # Tab 1: 七/三参数
        t1 = QWidget()
        f1 = QFormLayout(t1)
        self.chk_7_en = QCheckBox("启用空间七参数 / 三参数转换")
        self.chk_7_en.setChecked(seven is not None)
        s = seven or SevenParam()
        self.spn_7_dx = self._make_spin(s.dx, 5)
        self.spn_7_dy = self._make_spin(s.dy, 5)
        self.spn_7_dz = self._make_spin(s.dz, 5)
        self.spn_7_rx = self._make_spin(s.rx, 6, -1e6, 1e6)
        self.spn_7_ry = self._make_spin(s.ry, 6, -1e6, 1e6)
        self.spn_7_rz = self._make_spin(s.rz, 6, -1e6, 1e6)
        self.spn_7_m = self._make_spin(s.m_ppm, 6, -1e5, 1e5)

        self.cmb_7_conv = QComboBox()
        self.cmb_7_conv.addItem("位置矢量法 (Position Vector, EPSG:9606)", "position_vector")
        self.cmb_7_conv.addItem("坐标框架法 (Coordinate Frame, EPSG:9607)", "coordinate_frame")
        idx_c = self.cmb_7_conv.findData(s.convention)
        if idx_c >= 0:
            self.cmb_7_conv.setCurrentIndex(idx_c)

        self.cmb_7_rot = QComboBox()
        self.cmb_7_rot.addItem("标准线性小角模型（常规测绘）", False)
        self.cmb_7_rot.addItem("严密正交矩阵 Exact（大角度无失真）", True)
        self.cmb_7_rot.setCurrentIndex(1 if s.exact_rotation else 0)

        f1.addRow(self.chk_7_en)
        f1.addRow("旋转符号约定:", self.cmb_7_conv)
        f1.addRow("旋转矩阵模型:", self.cmb_7_rot)
        f1.addRow("ΔX (m):", self.spn_7_dx)
        f1.addRow("ΔY (m):", self.spn_7_dy)
        f1.addRow("ΔZ (m):", self.spn_7_dz)
        f1.addRow("Rx (角秒 ″):", self.spn_7_rx)
        f1.addRow("Ry (角秒 ″):", self.spn_7_ry)
        f1.addRow("Rz (角秒 ″):", self.spn_7_rz)
        f1.addRow("尺度变化 m (ppm):", self.spn_7_m)
        tabs.addTab(t1, "空间七/三参数")

        # Tab 2: 平面四参数
        t2 = QWidget()
        f2 = QFormLayout(t2)
        self.chk_4_en = QCheckBox("启用平面四参数相似变换")
        self.chk_4_en.setChecked(four is not None)
        fp = four or FourParam()
        self.spn_4_dx = self._make_spin(fp.dx, 5)
        self.spn_4_dy = self._make_spin(fp.dy, 5)
        self.spn_4_alpha = self._make_spin(fp.alpha_sec, 6, -1.3e6, 1.3e6)
        self.spn_4_k = self._make_spin(fp.scale, 9, 0.5, 2.0)
        f2.addRow(self.chk_4_en)
        f2.addRow("北向平移 ΔX (m):", self.spn_4_dx)
        f2.addRow("东向平移 ΔY (m):", self.spn_4_dy)
        f2.addRow("旋转角 α (角秒 ″):", self.spn_4_alpha)
        f2.addRow("尺度因子 k:", self.spn_4_k)
        tabs.addTab(t2, "平面四参数")

        # Tab 3: 高程改正
        t3 = QWidget()
        f3 = QFormLayout(t3)
        self.chk_h_en = QCheckBox("启用高程异常改正")
        self.chk_h_en.setChecked(height is not None)
        dh_const = height.coeffs[0] if (height is not None and height.mode == "constant") else 0.0
        self.spn_h_const = self._make_spin(dh_const, 4, -5000.0, 5000.0)
        mode_desc = f"当前模型：{height.mode}（多点曲面参数请在求解页更新；此处仅可手动设定固定高程差）" if height else "尚未求解高程拟合参数，可直接设定固定高程差 Δh"
        lbl_h = QLabel(mode_desc)
        lbl_h.setWordWrap(True)
        f3.addRow(self.chk_h_en)
        f3.addRow(lbl_h)
        f3.addRow("固定高程差 Δh (m):", self.spn_h_const)
        if height is not None and height.mode != "constant":
            self.spn_h_const.setEnabled(False)
        tabs.addTab(t3, "高程拟合")

        v.addWidget(tabs)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        v.addWidget(btns)

    def get_params(self) -> tuple[SevenParam | None, FourParam | None, HeightFitParam | None]:
        seven = None
        if self.chk_7_en.isChecked():
            seven = SevenParam(
                dx=self.spn_7_dx.value(),
                dy=self.spn_7_dy.value(),
                dz=self.spn_7_dz.value(),
                rx=self.spn_7_rx.value(),
                ry=self.spn_7_ry.value(),
                rz=self.spn_7_rz.value(),
                m_ppm=self.spn_7_m.value(),
                convention=str(self.cmb_7_conv.currentData()),
                exact_rotation=bool(self.cmb_7_rot.currentData()),
            )
        four = None
        if self.chk_4_en.isChecked():
            four = FourParam(
                dx=self.spn_4_dx.value(),
                dy=self.spn_4_dy.value(),
                alpha_sec=self.spn_4_alpha.value(),
                scale=self.spn_4_k.value(),
            )
        height = None
        if self.chk_h_en.isChecked():
            if self._orig_height is not None and self._orig_height.mode != "constant":
                height = self._orig_height
            else:
                height = HeightFitParam(mode="constant", x0=0.0, y0=0.0, scale_xy=1.0, coeffs=(self.spn_h_const.value(),))
        return seven, four, height


class SchemeConfigBar(QWidget):
    """管理当前转换方案（源/目标 + 附加七参数/四参数/高程拟合）的共享状态面板。"""

    scheme_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._seven_param: SevenParam | None = None
        self._seven_inverse: bool = False
        self._four_param: FourParam | None = None
        self._four_inverse: bool = False
        self._height_fit: HeightFitParam | None = None
        self._height_inverse: bool = False
        self._scheme_name: str = "自定义方案"
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        row = QHBoxLayout()
        self.src_panel = EndpointConfigWidget("① 源坐标系", "BLH")
        self.dst_panel = EndpointConfigWidget("② 目标坐标系", "XYH")
        row.addWidget(self.src_panel, 1)
        row.addWidget(self.dst_panel, 1)
        root.addLayout(row)

        bar = QHBoxLayout()
        self.lbl_params = QLabel("附加参数：无")
        self.chk_seven_inv = QCheckBox("七参反算")
        self.chk_four_inv = QCheckBox("四参反算")
        self.chk_height_inv = QCheckBox("高程反算")
        self.btn_edit_params = QPushButton("⚙ 编辑/查看参数")
        self.btn_edit_params.setProperty("secondary", True)
        self.btn_swap = QPushButton("⇄ 源/目标互换")
        self.btn_swap.setProperty("secondary", True)
        self.btn_clear_params = QPushButton("清除附加参数")
        self.btn_clear_params.setProperty("secondary", True)

        bar.addWidget(self.lbl_params, 1)
        bar.addWidget(self.chk_seven_inv)
        bar.addWidget(self.chk_four_inv)
        bar.addWidget(self.chk_height_inv)
        bar.addWidget(self.btn_edit_params)
        bar.addWidget(self.btn_swap)
        bar.addWidget(self.btn_clear_params)
        root.addLayout(bar)

        self.lbl_warning = QLabel("")
        self.lbl_warning.setWordWrap(True)
        self.lbl_warning.setStyleSheet("color: #9a6700; background-color: #fff8c5; border: 1px solid #d4a72c; border-radius: 5px; padding: 4px 8px;")
        self.lbl_warning.setVisible(False)
        root.addWidget(self.lbl_warning)

        self.src_panel.changed.connect(self._emit_changed)
        self.dst_panel.changed.connect(self._emit_changed)
        self.chk_seven_inv.toggled.connect(self._on_inv_toggled)
        self.chk_four_inv.toggled.connect(self._on_inv_toggled)
        self.chk_height_inv.toggled.connect(self._on_inv_toggled)
        self.btn_edit_params.clicked.connect(self.open_edit_dialog)
        self.btn_swap.clicked.connect(self.swap_endpoints)
        self.btn_clear_params.clicked.connect(self.clear_extra_params)
        self._refresh_badge()

    def _on_inv_toggled(self) -> None:
        self._seven_inverse = self.chk_seven_inv.isChecked()
        self._four_inverse = self.chk_four_inv.isChecked()
        self._height_inverse = self.chk_height_inv.isChecked()
        self._emit_changed()

    def _emit_changed(self) -> None:
        self._refresh_badge()
        self.scheme_changed.emit()

    def _refresh_badge(self) -> None:
        tags: list[str] = []
        if self._seven_param is not None:
            conv = "位置矢量" if self._seven_param.convention == "position_vector" else "坐标框架"
            rot_m = "Exact" if self._seven_param.exact_rotation else "线性"
            inv_s = ",反" if self._seven_inverse else ""
            tags.append(f"七/三参数({conv},{rot_m}{inv_s})")
        if self._four_param is not None:
            inv_s = ",反" if self._four_inverse else ""
            tags.append(f"四参数({inv_s.lstrip(',')})" if inv_s else "四参数")
        if self._height_fit is not None:
            inv_s = ",反" if self._height_inverse else ""
            tags.append(f"高程拟合({self._height_fit.mode}{inv_s})")
        self.lbl_params.setText("附加参数：" + (" + ".join(tags) if tags else "无（同椭球投影 / 直接空间换算）"))
        self.chk_seven_inv.setEnabled(self._seven_param is not None)
        self.chk_four_inv.setEnabled(self._four_param is not None)
        self.chk_height_inv.setEnabled(self._height_fit is not None)

        try:
            warn = scheme_needs_datum_warning(self.get_scheme())
        except Exception:
            warn = None
        self.lbl_warning.setVisible(bool(warn))
        if warn:
            self.lbl_warning.setText(f"⚠️ {warn}")

    def open_edit_dialog(self) -> None:
        dlg = ExtraParamsDialog(self._seven_param, self._four_param, self._height_fit, self)
        if dlg.exec() == QDialog.Accepted:
            self._seven_param, self._four_param, self._height_fit = dlg.get_params()
            if self._seven_param is None:
                self._seven_inverse = False
                self.chk_seven_inv.setChecked(False)
            if self._four_param is None:
                self._four_inverse = False
                self.chk_four_inv.setChecked(False)
            if self._height_fit is None:
                self._height_inverse = False
                self.chk_height_inv.setChecked(False)
            self._emit_changed()

    def swap_endpoints(self) -> None:
        src_t, src_e, src_p = self.src_panel.coord_type(), self.src_panel.get_ellipsoid(), self.src_panel.get_projection()
        dst_t, dst_e, dst_p = self.dst_panel.coord_type(), self.dst_panel.get_ellipsoid(), self.dst_panel.get_projection()
        self.src_panel.set_config(dst_t, dst_e, dst_p)
        self.dst_panel.set_config(src_t, src_e, src_p)
        if self._seven_param is not None:
            self.chk_seven_inv.setChecked(not self.chk_seven_inv.isChecked())
        if self._four_param is not None:
            self.chk_four_inv.setChecked(not self.chk_four_inv.isChecked())
        if self._height_fit is not None:
            self.chk_height_inv.setChecked(not self.chk_height_inv.isChecked())
        self._emit_changed()

    def clear_extra_params(self) -> None:
        self._seven_param = None
        self._four_param = None
        self._height_fit = None
        self.chk_seven_inv.setChecked(False)
        self.chk_four_inv.setChecked(False)
        self.chk_height_inv.setChecked(False)
        self._emit_changed()

    def set_seven_param(self, param: SevenParam, inverse: bool = False) -> None:
        self._seven_param = param
        self._seven_inverse = inverse
        self.chk_seven_inv.setChecked(inverse)
        self._emit_changed()

    def set_four_param(self, param: FourParam, inverse: bool = False) -> None:
        self._four_param = param
        self._four_inverse = inverse
        self.chk_four_inv.setChecked(inverse)
        self._emit_changed()

    def set_height_fit(self, param: HeightFitParam, inverse: bool = False) -> None:
        self._height_fit = param
        self._height_inverse = inverse
        self.chk_height_inv.setChecked(inverse)
        self._emit_changed()

    def apply_central_meridian(self, l0: float, zone_width: int = 3) -> None:
        if self.dst_panel.coord_type() == "XYH":
            self.dst_panel.set_central_meridian(l0, zone_width)
        elif self.src_panel.coord_type() == "XYH":
            self.src_panel.set_central_meridian(l0, zone_width)
        else:
            self.dst_panel.set_config("XYH", self.dst_panel.get_ellipsoid(), ProjectionParams(self.dst_panel.get_ellipsoid(), l0, zone_width=zone_width))

    def get_scheme(self, name: str | None = None) -> TransformScheme:
        return TransformScheme(
            name=name or self._scheme_name,
            src_coord_type=self.src_panel.coord_type(),
            dst_coord_type=self.dst_panel.coord_type(),
            src_ellipsoid=self.src_panel.get_ellipsoid(),
            dst_ellipsoid=self.dst_panel.get_ellipsoid(),
            src_projection=self.src_panel.get_projection(),
            dst_projection=self.dst_panel.get_projection(),
            seven_param=self._seven_param,
            seven_param_inverse=self._seven_inverse,
            four_param=self._four_param,
            four_param_inverse=self._four_inverse,
            height_fit=self._height_fit,
            height_fit_inverse=self._height_inverse,
        )

    def load_scheme(self, scheme: TransformScheme) -> None:
        self._scheme_name = scheme.name
        self._seven_param = scheme.seven_param
        self._seven_inverse = scheme.seven_param_inverse
        self._four_param = scheme.four_param
        self._four_inverse = scheme.four_param_inverse
        self._height_fit = scheme.height_fit
        self._height_inverse = scheme.height_fit_inverse

        for chk, val in (
            (self.chk_seven_inv, scheme.seven_param_inverse),
            (self.chk_four_inv, scheme.four_param_inverse),
            (self.chk_height_inv, scheme.height_fit_inverse),
        ):
            chk.blockSignals(True)
            chk.setChecked(val)
            chk.blockSignals(False)

        self.src_panel.set_config(scheme.src_coord_type, scheme.src_ellipsoid, scheme.src_projection)
        self.dst_panel.set_config(scheme.dst_coord_type, scheme.dst_ellipsoid, scheme.dst_projection)
        self._emit_changed()
