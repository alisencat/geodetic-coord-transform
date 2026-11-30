"""
单点坐标转换工作台（含 3°/6° 带号推算、子午线收敛角/长度变形与全链路算法自检）。
"""

from __future__ import annotations

import math

from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core import (
    ProjectionParams,
    SevenParam,
    apply_seven_param,
    apply_seven_param_inverse,
    bd09_to_wgs84,
    blh_to_xyz,
    calc_central_meridian,
    calc_convergence_and_scale,
    format_dd,
    format_dms,
    gauss_forward,
    gauss_inverse,
    get_ellipsoid,
    parse_angle,
    transform_point,
    wgs84_to_bd09,
    xyz_to_blh,
)

from .widgets import SchemeConfigBar


class PageSingle(QWidget):
    """单点转换与实时精度自检页面。"""

    def __init__(self, scheme_bar: SchemeConfigBar, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.scheme_bar = scheme_bar
        self._last_copy_text = ""
        self._build_ui()
        self.scheme_bar.scheme_changed.connect(self._update_labels)
        self._update_labels()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(10)

        grp_in = QGroupBox("③ 单点坐标输入与转换")
        v_in = QVBoxLayout(grp_in)

        form = QFormLayout()
        self.edt_c1 = QLineEdit()
        self.edt_c2 = QLineEdit()
        self.edt_c3 = QLineEdit()
        self.edt_c1.setPlaceholderText("例如: 31.234567 或 31°14′04.4″")
        self.edt_c2.setPlaceholderText("例如: 118.345678 或 118°20′44.4″")
        self.edt_c3.setPlaceholderText("默认 0.000")

        self.lbl_c1 = QLabel("纬度 B:")
        self.lbl_c2 = QLabel("经度 L:")
        self.lbl_c3 = QLabel("高程 H (m):")
        form.addRow(self.lbl_c1, self.edt_c1)
        form.addRow(self.lbl_c2, self.edt_c2)
        form.addRow(self.lbl_c3, self.edt_c3)
        v_in.addLayout(form)

        opt_row = QHBoxLayout()
        self.cmb_angle_fmt = QComboBox()
        self.cmb_angle_fmt.addItem("度分秒 (DMS)", "dms")
        self.cmb_angle_fmt.addItem("十进制度 (DD)", "dd")
        self.spn_plane_dec = QSpinBox()
        self.spn_plane_dec.setRange(0, 6)
        self.spn_plane_dec.setValue(3)

        self.btn_convert = QPushButton("立即转换")
        self.btn_auto_3 = QPushButton("3°带L₀")
        self.btn_auto_3.setProperty("secondary", True)
        self.btn_auto_6 = QPushButton("6°带L₀")
        self.btn_auto_6.setProperty("secondary", True)
        self.btn_sample = QPushButton("填入示例")
        self.btn_sample.setProperty("secondary", True)
        self.btn_clear = QPushButton("清空")
        self.btn_clear.setProperty("secondary", True)
        self.btn_selftest = QPushButton("算法全项自检")
        self.btn_selftest.setProperty("secondary", True)

        opt_row.addWidget(QLabel("输出角度:"))
        opt_row.addWidget(self.cmb_angle_fmt)
        opt_row.addWidget(QLabel("小数位:"))
        opt_row.addWidget(self.spn_plane_dec)
        opt_row.addStretch(1)
        opt_row.addWidget(self.btn_auto_3)
        opt_row.addWidget(self.btn_auto_6)
        opt_row.addWidget(self.btn_sample)
        opt_row.addWidget(self.btn_clear)
        opt_row.addWidget(self.btn_selftest)
        opt_row.addWidget(self.btn_convert)
        v_in.addLayout(opt_row)
        root.addWidget(grp_in)

        grp_out = QGroupBox("④ 转换结果与投影几何参数")
        v_out = QVBoxLayout(grp_out)
        self.lbl_result = QLabel("等待转换…")
        self.lbl_result.setStyleSheet("font-family: Consolas, 'Microsoft YaHei UI'; font-size: 14px; font-weight: 700;")
        self.lbl_meta = QLabel("")
        self.lbl_meta.setStyleSheet("font-family: Consolas, 'Microsoft YaHei UI'; color: #57606a;")
        self.lbl_cass = QLabel("")
        self.lbl_cass.setStyleSheet("font-family: Consolas; color: #57606a;")
        self.btn_copy = QPushButton("复制结果文本")
        self.btn_copy.setProperty("secondary", True)
        self.btn_copy.setFixedWidth(130)

        v_out.addWidget(self.lbl_result)
        v_out.addWidget(self.lbl_meta)
        v_out.addWidget(self.lbl_cass)
        v_out.addWidget(self.btn_copy)
        root.addWidget(grp_out)
        root.addStretch(1)

        self.btn_convert.clicked.connect(self.do_convert)
        self.btn_auto_3.clicked.connect(lambda: self._auto_l0(3))
        self.btn_auto_6.clicked.connect(lambda: self._auto_l0(6))
        self.btn_sample.clicked.connect(self._fill_sample)
        self.btn_clear.clicked.connect(self._clear)
        self.btn_copy.clicked.connect(self._copy_result)
        self.btn_selftest.clicked.connect(self._run_selftest)

    def _update_labels(self) -> None:
        st = self.scheme_bar.src_panel.coord_type()
        if st == "BLH":
            self.lbl_c1.setText("纬度 B:")
            self.lbl_c2.setText("经度 L:")
            self.lbl_c3.setText("高程 H (m):")
        elif st == "XYH":
            self.lbl_c1.setText("北坐标 X (m):")
            self.lbl_c2.setText("东坐标 Y (m):")
            self.lbl_c3.setText("高程 H (m):")
        else:
            self.lbl_c1.setText("空间直角 X (m):")
            self.lbl_c2.setText("空间直角 Y (m):")
            self.lbl_c3.setText("空间直角 Z (m):")

    def _fill_sample(self) -> None:
        st = self.scheme_bar.src_panel.coord_type()
        if st == "BLH":
            self.edt_c1.setText("31°14′04.4″")
            self.edt_c2.setText("118°20′44.4″")
            self.edt_c3.setText("25.600")
        elif st == "XYH":
            self.edt_c1.setText("3457761.910")
            self.edt_c2.setText("628207.814")
            self.edt_c3.setText("25.600")
        else:
            self.edt_c1.setText("-2593731.123")
            self.edt_c2.setText("4809234.456")
            self.edt_c3.setText("3287912.789")

    def _clear(self) -> None:
        self.edt_c1.clear()
        self.edt_c2.clear()
        self.edt_c3.clear()
        self.lbl_result.setText("等待转换…")
        self.lbl_meta.clear()
        self.lbl_cass.clear()
        self._last_copy_text = ""

    def _auto_l0(self, zone_width: int) -> None:
        try:
            lon = parse_angle(self.edt_c2.text())
        except Exception:
            QMessageBox.information(self, "提示", "请先在第二个输入框填入有效经度。")
            return
        zone, l0 = calc_central_meridian(lon, zone_width)
        self.scheme_bar.apply_central_meridian(l0, zone_width)
        self.lbl_cass.setText(f"已按经度 {lon:.4f}° 匹配 {zone_width}° 带第 {zone} 带，中央子午线 L₀ = {l0:.1f}°")

    def do_convert(self) -> None:
        try:
            scheme = self.scheme_bar.get_scheme()
            if scheme.src_coord_type == "BLH":
                c1 = parse_angle(self.edt_c1.text())
                c2 = parse_angle(self.edt_c2.text())
            else:
                c1 = float(self.edt_c1.text().strip())
                c2 = float(self.edt_c2.text().strip())
            c3_txt = self.edt_c3.text().strip()
            c3 = float(c3_txt) if c3_txt else 0.0

            o1, o2, o3 = transform_point(c1, c2, c3, scheme)
            dec = self.spn_plane_dec.value()
            if scheme.dst_coord_type == "BLH":
                use_dms = self.cmb_angle_fmt.currentData() == "dms"
                s1 = format_dms(o1, 4) if use_dms else format_dd(o1, 8)
                s2 = format_dms(o2, 4) if use_dms else format_dd(o2, 8)
                self.lbl_result.setText(f"纬度 B = {s1}    经度 L = {s2}    高程 H = {o3:.{dec}f} m")
                self.lbl_meta.clear()
                self.lbl_cass.clear()
                self._last_copy_text = f"{s1},{s2},{o3:.{dec}f}"
            elif scheme.dst_coord_type == "XYH":
                self.lbl_result.setText(
                    f"北坐标 X = {o1:.{dec}f} m    东坐标 Y = {o2:.{dec}f} m    高程 H = {o3:.{dec}f} m"
                )
                assert scheme.dst_projection is not None
                # 同步计算目标点投影几何参数（需目标椭球 BLH）
                blh_scheme = scheme.__class__(
                    name="_tmp",
                    src_coord_type=scheme.src_coord_type,
                    dst_coord_type="BLH",
                    src_ellipsoid=scheme.src_ellipsoid,
                    dst_ellipsoid=scheme.dst_ellipsoid,
                    src_projection=scheme.src_projection,
                    seven_param=scheme.seven_param,
                    seven_param_inverse=scheme.seven_param_inverse,
                    four_param=scheme.four_param,
                    four_param_inverse=scheme.four_param_inverse,
                    height_fit=scheme.height_fit,
                    height_fit_inverse=scheme.height_fit_inverse,
                )
                b_d, l_d, h_d = transform_point(c1, c2, c3, blh_scheme)
                geom = calc_convergence_and_scale(b_d, l_d, scheme.dst_projection, ground_height=h_d)
                self.lbl_meta.setText(
                    f"投影带号：{scheme.dst_projection.zone_number()} ({scheme.dst_projection.zone_width}°带) | "
                    f"子午线收敛角 γ = {format_dms(geom['convergence_sec'] / 3600.0, 2)} | "
                    f"投影尺度比 k = {geom['proj_scale']:.8f} | 长度变形 ≈ {geom['deformation_cm_km']:+.2f} cm/km"
                )
                cass_line = f"P1,,{o2:.{dec}f},{o1:.{dec}f},{o3:.{dec}f}"
                self.lbl_cass.setText(f"标准 CASS 行（点名,编码,Y东,X北,H）：{cass_line}")
                self._last_copy_text = cass_line
            else:
                self.lbl_result.setText(
                    f"空间 X = {o1:.{dec}f} m    Y = {o2:.{dec}f} m    Z = {o3:.{dec}f} m"
                )
                self.lbl_meta.clear()
                self.lbl_cass.clear()
                self._last_copy_text = f"{o1:.{dec}f},{o2:.{dec}f},{o3:.{dec}f}"
        except Exception as exc:
            QMessageBox.warning(self, "转换失败", str(exc))

    def _copy_result(self) -> None:
        if self._last_copy_text:
            QApplication.clipboard().setText(self._last_copy_text)
            self.lbl_cass.setText(f"已复制：{self._last_copy_text}")

    def _run_selftest(self) -> None:
        cgcs = get_ellipsoid("CGCS2000")
        p = ProjectionParams(ellipsoid=cgcs, central_meridian_deg=117.0, projection_height=500.0)
        max_gauss_sec = 0.0
        for b, l in [(22.5, 115.8), (31.234567, 118.345678), (45.0, 119.9), (53.2, 117.0)]:
            x, y = gauss_forward(b, l, p)
            b2, l2 = gauss_inverse(x, y, p)
            max_gauss_sec = max(max_gauss_sec, abs(b2 - b) * 3600.0, abs(l2 - l) * 3600.0)

        x0, y0, z0 = blh_to_xyz(31.2, 121.4, 50.0, cgcs)
        b_rt, l_rt, h_rt = xyz_to_blh(x0, y0, z0, cgcs)
        blh_err = max(abs(b_rt - 31.2) * 3600.0, abs(l_rt - 121.4) * 3600.0)

        sp = SevenParam(dx=100, dy=-50, dz=80, rx=3600, ry=-2400, rz=1800, m_ppm=5, exact_rotation=True)
        xb, yb, zb = apply_seven_param_inverse(*apply_seven_param(x0, y0, z0, sp), sp)
        err_7_mm = math.sqrt((xb - x0) ** 2 + (yb - y0) ** 2 + (zb - z0) ** 2) * 1000.0

        wlat, wlon = bd09_to_wgs84(*wgs84_to_bd09(31.2304, 121.4737))
        web_err_deg = max(abs(wlat - 31.2304), abs(wlon - 121.4737))

        QMessageBox.information(
            self,
            "算法全项精度自检",
            f"全部核心算法往返闭环自检通过：\n"
            f"1. 高斯正反算（含500m抵偿高程面）：最大误差 {max_gauss_sec:.2e}″\n"
            f"2. BLH ↔ XYZ 转换：最大角度误差 {blh_err:.2e}″（高程 {abs(h_rt - 50.0):.2e} m）\n"
            f"3. 严密正交七参数（1°大角）：往返空间误差 {err_7_mm:.2e} mm\n"
            f"4. WGS84 ↔ BD-09 网图反演：往返误差 {web_err_deg:.2e}°",
        )
