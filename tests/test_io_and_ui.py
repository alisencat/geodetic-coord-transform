"""
IO 数据读写与 PySide6 桌面端离屏集成测试套件。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QDialog

SRC_ROOT = Path(__file__).resolve().parents[1]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from io_handlers import (
    PointRow,
    SchemeStore,
    SettingsStore,
    export_cass_dat,
    export_csv,
    export_excel,
    parse_text_points,
    read_excel_points,
    read_text_auto,
)
from ui import MainWindow
from ui.widgets import ExtraParamsDialog


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_cass_dat_gbk_and_xy_swap_warning(tmp_path: Path) -> None:
    # 模拟 GBK 编码含空编码列的 CASS .dat
    dat_file = tmp_path / "test_gbk.dat"
    content = "KZD1,控制点,595506.556,3431403.610,25.670\nP2,,594000.123,3429000.456,18.200\n"
    dat_file.write_bytes(content.encode("gbk"))

    text = read_text_auto(dat_file)
    res = parse_text_points(text, "cass_dat")
    assert len(res.errors) == 0
    assert len(res.warnings) == 0
    assert len(res.rows) == 2
    assert res.rows[0].c1 == pytest.approx(3431403.610)  # 北坐标 X
    assert res.rows[0].c2 == pytest.approx(595506.556)   # 东坐标 Y
    assert res.rows[1].code == ""

    # 故意颠倒 X/Y 触发反置告警
    bad_text = "P1,KZD,3431403.610,595506.556,25.670\n"
    bad_res = parse_text_points(bad_text, "cass_dat")
    assert len(bad_res.warnings) == 1
    assert "反置" in bad_res.warnings[0]


def test_csv_excel_and_dat_roundtrip(tmp_path: Path) -> None:
    rows = [
        PointRow(name="P1", code="KZD", c1=3431403.610, c2=595506.556, c3=25.670),
        PointRow(name="P2", code="", c1=3429000.456, c2=594000.123, c3=18.200),
    ]
    dat_out = tmp_path / "out.dat"
    csv_out = tmp_path / "out.csv"
    xlsx_out = tmp_path / "out.xlsx"

    export_cass_dat(dat_out, rows)
    export_csv(csv_out, rows, "XYH")
    export_excel(xlsx_out, rows, "XYH")

    r_dat = parse_text_points(read_text_auto(dat_out), "cass_dat")
    assert len(r_dat.rows) == 2
    assert r_dat.rows[0].c1 == pytest.approx(3431403.610)

    r_csv = parse_text_points(read_text_auto(csv_out), "xyh_name_code_x_y_h")
    assert len(r_csv.rows) == 2
    assert r_csv.rows[0].c1 == pytest.approx(3431403.610)
    assert r_csv.rows[1].code == ""

    r_xlsx = read_excel_points(xlsx_out, "xyh_name_code_x_y_h")
    assert len(r_xlsx.rows) == 2
    assert r_xlsx.rows[0].c2 == pytest.approx(595506.556)


def test_scheme_store_lifecycle(tmp_path: Path) -> None:
    store = SchemeStore(tmp_path / "schemes")
    schemes = store.list_schemes()
    assert len(schemes) >= 4
    names = [s.name for s in schemes]
    assert "CGCS2000_经纬度转3度带平面(L0=117)" in names
    assert "WGS84转北京54_佛山示例(七参数)" in names

    loaded = store.load_scheme("CGCS2000_经纬度转3度带平面(L0=117)")
    assert loaded.dst_projection is not None
    assert loaded.dst_projection.central_meridian_deg == 117.0

    exp_file = tmp_path / "exported.json"
    store.export_scheme(loaded, exp_file)
    loaded.name = "自定义导入方案"
    store.save_scheme(loaded)
    assert any(s.name == "自定义导入方案" for s in store.list_schemes())
    assert store.delete_scheme("自定义导入方案") is True


def test_main_window_offscreen_workflow(qt_app, tmp_path: Path) -> None:
    settings_file = tmp_path / "settings.json"
    win = MainWindow(scheme_dir=tmp_path / "ui_schemes", settings_path=settings_file)
    win.show()

    # 1) 单点转换页面：填入示例并转换（含收敛角/长度变形）
    win.page_single._fill_sample()
    win.page_single.do_convert()
    assert "北坐标 X =" in win.page_single.lbl_result.text()
    assert "子午线收敛角" in win.page_single.lbl_meta.text()
    assert "P1,," in win.page_single.lbl_cass.text()

    # 测试跨椭球未配参告警 + 手动参数对话框
    win.scheme_bar.dst_panel.cmb_ell.setCurrentIndex(win.scheme_bar.dst_panel.cmb_ell.findData("BEIJING54"))
    assert win.scheme_bar.lbl_warning.isVisible() is True

    dlg = ExtraParamsDialog(None, None, None, win)
    dlg.chk_7_en.setChecked(True)
    dlg.spn_7_dx.setValue(12.345)
    s7, f4, hf = dlg.get_params()
    assert s7 is not None and s7.dx == pytest.approx(12.345)
    win.scheme_bar.set_seven_param(s7)
    assert win.scheme_bar.lbl_warning.isVisible() is False
    win.scheme_bar.clear_extra_params()
    win.scheme_bar.dst_panel.cmb_ell.setCurrentIndex(win.scheme_bar.dst_panel.cmb_ell.findData("CGCS2000"))

    # 2) 批量页面：切换导航并执行批量转换 + 带号缺失告警
    win.nav_buttons[1].click()
    assert win.stack.currentIndex() == 1
    win.page_batch._fill_example()
    win.page_batch.run_batch()
    assert win.page_batch.tbl.rowCount() == 3
    assert "成功 3 条" in win.page_batch.lbl_stat.text()
    assert win.page_batch.btn_exp_dat.isEnabled() is True

    # 3) 参数求解页面：佛山七参数(含严密正交Exact) & 上海四参数求解并一键应用
    win.nav_buttons[2].click()
    assert win.stack.currentIndex() == 2
    win.page_solver.load_foshan_demo()
    win.page_solver.cmb_3d_mode.setCurrentIndex(2)  # 7_pv_exact
    win.page_solver.solve_3d()
    assert "RMS_3D" in win.page_solver.lbl_3d_res.text()
    assert win.page_solver.btn_export_3d.isEnabled() is True
    win.page_solver._apply_3d()
    assert win.scheme_bar.get_scheme().seven_param is not None
    assert win.scheme_bar.get_scheme().seven_param.exact_rotation is True

    win.page_solver.load_shanghai_demo()
    win.page_solver.solve_2d()
    assert "PRMS" in win.page_solver.lbl_2d_res.text()
    win.page_solver._apply_2d()
    assert win.scheme_bar.get_scheme().four_param is not None

    # 4) 中央子午线速查 & 网图坐标单点/批量辅助
    win.nav_buttons[3].click()
    assert win.stack.currentIndex() == 3
    win.page_meridian.edt_search.setText("杭州")
    assert win.page_meridian.tbl.rowCount() >= 1
    win.page_meridian.edt_wlat.setText("31.2304")
    win.page_meridian.edt_wlon.setText("121.4737")
    win.page_meridian.convert_web()
    assert "31." in win.page_meridian.lbl_web_out.text()
    win.page_meridian.txt_web_in.setPlainText("P1,31.2304,121.4737\n30.26,120.19")
    win.page_meridian.convert_web_batch()
    assert "成功 2 条" in win.page_meridian.lbl_web_out.text()

    # 5) 工程方案库 & 3档主题切换与持久化
    win.nav_buttons[4].click()
    assert win.stack.currentIndex() == 4
    assert win.page_scheme.tbl.rowCount() >= 4
    win.page_scheme.tbl.selectRow(0)
    win.page_scheme.load_selected()

    win.set_theme_mode("dark", persist=True)
    assert win._is_dark is True
    win.set_theme_mode("light", persist=True)
    assert win._is_dark is False
    win.set_theme_mode("auto", persist=True)
    assert SettingsStore(settings_file).get_theme_mode() == "auto"

    win.close()
