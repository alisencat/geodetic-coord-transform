"""
v2.0 外业 RTK 多源智能嗅探、7 项测绘体检、5 大下游导出器及 ⑥ 外业快转页离屏测试套件。
全面覆盖用户提供的 4 份真实工程样本及跨品牌/异常纠错场景。
"""

from __future__ import annotations

import json
import os
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

SRC_ROOT = Path(__file__).resolve().parents[1]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

SAMPLES_DIR = Path(__file__).resolve().parent / "fixtures" / "rtk_samples"

from io_handlers import (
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
from ui import MainWindow


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_real_sample_hitarget_36cols_csv() -> None:
    """验证真实中海达 36 列 GBK 原始 CSV：空点跳过、双坐标自动定带、Z/H 物理隔离、点校正偏移感知。"""
    sample = SAMPLES_DIR / "sample_hitarget_raw_36cols.csv"
    assert sample.exists()

    res = sniff_coordinate_file(sample)
    assert res.encoding == "gbk"
    assert res.coord_mode == "BOTH"
    assert len(res.points) == 126
    assert res.skipped_empty == ["ZK32"]
    assert res.detected_zone_width == 3
    assert res.detected_zone_number == 30
    assert res.detected_l0 == pytest.approx(90.0)
    assert res.calibration_offset_m is not None
    assert 0.15 < res.calibration_offset_m < 0.60
    assert res.geoid_sep_m is not None
    assert abs(res.geoid_sep_m - 31.076) < 0.05

    # 验证首点（点名 29）坐标与正常高/大地高隔离
    p0 = res.points[0]
    assert p0.name == "29"
    assert p0.n_north == pytest.approx(3245054.601)
    assert p0.e_east == pytest.approx(432353.2143)
    assert p0.z_elev == pytest.approx(3817.9412)
    assert p0.h_ellip == pytest.approx(3786.865)
    assert p0.solution_status == "RTK固定解"
    assert p0.sigma_h is not None and p0.sigma_h < 0.02

    # 验证带描述的点（钢水管1 -> 描述“约350mm”）
    pipe = next(p for p in res.points if p.name == "钢水管1")
    assert pipe.code == "约350mm"


def test_real_sample_cass11_pozhang_dat() -> None:
    """验证真实颇章乡 CASS 11 GBK 无 BOM .dat：41 点、无反置告警、编码与坐标准确。"""
    sample = SAMPLES_DIR / "sample_cass11_pozhang_41pts.dat"
    assert sample.exists()

    res = sniff_coordinate_file(sample)
    assert res.encoding == "gbk"
    assert res.has_header is False
    assert len(res.points) == 41
    assert not any("反置" in w for w in res.warnings)
    assert res.points[0].name == "1"
    assert res.points[0].code == "围墙底"
    assert res.points[0].e_east == pytest.approx(386472.512)
    assert res.points[0].n_north == pytest.approx(3222319.75)
    assert res.points[0].z_elev == pytest.approx(3640.966)


def test_real_samples_ovital_3col_plane() -> None:
    """验证两份真实奥维 3 列无高程平面样本（UTF-8-BOM 51 点与 GBK 20 点）。"""
    s1 = SAMPLES_DIR / "sample_ovital_plane_bom_51pts.txt"
    r1 = sniff_coordinate_file(s1)
    assert r1.encoding == "utf-8-sig"
    assert len(r1.points) == 51
    assert r1.points[0].name == "ZK1"
    assert r1.points[0].e_east == pytest.approx(639707.688)
    assert r1.points[0].n_north == pytest.approx(3148063.251)
    assert r1.points[0].z_elev == pytest.approx(0.0)

    s2 = SAMPLES_DIR / "sample_ovital_plane_gbk_20pts.txt"
    r2 = sniff_coordinate_file(s2)
    assert r2.encoding == "gbk"
    assert len(r2.points) == 20
    assert r2.points[0].name == "ZK1控制"
    assert r2.points[0].e_east == pytest.approx(551470.2894)
    assert r2.points[0].n_north == pytest.approx(3371756.032)


def test_sniffer_zone31_ne_swap_nonfixed_and_outlier() -> None:
    """验证 8 位 31 带号自动识别、N/E 反置一键互换、非固定解过滤与飞点离群告警。"""
    # 1) 8 位 31 带号（L0 = 93°）自动识别
    txt_z31 = (
        "K1,3245100.123,31512345.678,3800.5\n"
        "K2,3245200.456,31512456.789,3801.2\n"
    )
    r31 = sniff_coordinate_text(txt_z31)
    assert r31.e_has_zone_prefix is True
    assert r31.detected_zone_width == 3
    assert r31.detected_zone_number == 31
    assert r31.detected_l0 == pytest.approx(93.0)

    # 2) N/E 反置表头触发告警，互换后告警消失
    bad_csv = "点名,N,E,Z\nP1,432353.214,3245054.601,3817.9\nP2,432479.802,3245107.555,3818.1\n"
    r_bad = sniff_coordinate_text(bad_csv)
    assert any("反置" in w for w in r_bad.warnings)
    m_fix = dict(r_bad.mapping)
    m_fix["n"], m_fix["e"] = m_fix["e"], m_fix["n"]
    r_fixed = reparse_with_mapping(r_bad.raw_rows, has_header=True, mapping=m_fix)
    assert not any("反置" in w for w in r_fixed.warnings)
    assert r_fixed.points[0].n_north == pytest.approx(3245054.601)

    # 3) 非固定解过滤与飞点告警
    mixed_csv = (
        "点名,N,E,Z,解类型\n"
        "A1,3245000.0,432500.0,3810.0,RTK固定解\n"
        "A2,3245050.0,432520.0,3810.5,RTK固定解\n"
        "A3,3245080.0,432540.0,3811.0,RTK固定解\n"
        "A4,3245100.0,432560.0,3811.2,浮点解\n"
        "FLY,3545000.0,432500.0,3810.0,单点解\n"
    )
    r_mix = sniff_coordinate_text(mixed_csv)
    assert r_mix.non_fixed_count == 2
    assert any("飞点" in w for w in r_mix.warnings)
    r_only_fix = sniff_coordinate_text(mixed_csv, only_fixed=True)
    assert len(r_only_fix.points) == 3


def test_all_exporters_from_real_hitarget_sample(tmp_path: Path) -> None:
    """使用真实中海达样本端到端测试 5 大导出器（CASS11 GBK、KML/KMZ、奥维3列、DXF、GeoJSON、放样CSV）。"""
    sr = sniff_coordinate_file(SAMPLES_DIR / "sample_hitarget_raw_36cols.csv")
    resolved = resolve_export_points(
        sr.points,
        ellipsoid_name="CGCS2000",
        zone_width=sr.detected_zone_width or 3,
        central_meridian=sr.detected_l0 or 90.0,
        prefer_raw_bl_for_wgs=True,
    )
    assert len(resolved) == 126

    # 1) CASS 11 .dat（颇章乡模式：序号+原点名转编码，GB18030 无 BOM）
    p_dat = tmp_path / "out_cass11.dat"
    cnt_dat = export_cass11_dat(p_dat, resolved, code_mode="seq_name_as_code", zone_mode="strip_6")
    assert cnt_dat == 126
    raw_dat = p_dat.read_bytes()
    assert not raw_dat.startswith(b"\xef\xbb\xbf")
    lines_dat = raw_dat.decode("gb18030").splitlines()
    assert lines_dat[0] == "1,29,432353.214,3245054.601,3817.941"
    # 验证中文字段钢水管1正确落入第 2 列编码位，且 8 位补带号准确
    assert any(",钢水管1,432598.325,3245984.234,3807.686" in ln for ln in lines_dat)

    p_dat8 = tmp_path / "out_cass11_8digit.dat"
    export_cass11_dat(p_dat8, resolved[:3], code_mode="keep_name_and_code", zone_mode="add_8")
    first_8 = p_dat8.read_bytes().decode("gb18030").splitlines()[0]
    assert ",30432353.214," in first_8

    # 2) KML 与 KMZ（验证正常高 Z=3817.941 而非大地高 3786.865，以及描述 约350mm）
    p_kml = tmp_path / "out_wgs84.kml"
    assert export_kml(p_kml, resolved, datum_mode="WGS84") == 126
    kml_text = p_kml.read_text(encoding="utf-8")
    root = ET.fromstring(kml_text)
    assert root.tag.endswith("kml")
    assert "3817.941" in kml_text
    assert "约350mm" in kml_text

    p_kmz = tmp_path / "out_gcj02.kmz"
    assert export_kml(p_kmz, resolved[:10], datum_mode="GCJ02", as_kmz=True) == 10
    with zipfile.ZipFile(p_kmz, "r") as zf:
        assert "doc.kml" in zf.namelist()

    # 3) 奥维 3 列平面文本 & 投影指引
    p_ov = tmp_path / "out_ovital_3col.txt"
    assert export_ovital_text(p_ov, resolved[:5], fmt="plane_3col", delimiter=",") == 5
    ov_lines = p_ov.read_text(encoding="utf-8").splitlines()
    assert ov_lines[0] == "29,432353.214,3245054.601"
    tip = get_ovital_projection_tip("CGCS2000", 3, 30, 90.0, False)
    assert "CGCS2000_3_Degree_GK_CM_90E" in tip

    # 4) AutoCAD R12 分图层 DXF（GB18030 + CAD_X=E东, CAD_Y=N北）
    p_dxf = tmp_path / "out_cad.dxf"
    assert export_autocad_dxf(p_dxf, resolved[:10]) == 10
    dxf_txt = p_dxf.read_bytes().decode("gb18030")
    assert "AC1009" in dxf_txt and "RTK_POINT" in dxf_txt and "432353.214" in dxf_txt and "3245054.601" in dxf_txt

    # 5) GeoJSON & RTK 放样回导 CSV
    p_gj = tmp_path / "out.geojson"
    assert export_geojson(p_gj, resolved[:5]) == 5
    gj_obj = json.loads(p_gj.read_text(encoding="utf-8"))
    assert len(gj_obj["features"]) == 5

    p_stake = tmp_path / "out_stakeout.csv"
    assert export_rtk_stakeout_csv(p_stake, resolved[:5]) == 5
    assert p_stake.read_bytes().decode("gb18030").splitlines()[0].startswith("29,3245054.601,432353.214,3817.941")


def test_page_field_hub_offscreen_workflow(qt_app, tmp_path: Path) -> None:
    """离屏验证 ⑥ 外业快转工作台：加载真实中海达样本 -> 126 点预览 -> 多格式一次打包导出。"""
    win = MainWindow(scheme_dir=tmp_path / "schemes", settings_path=tmp_path / "settings.json")
    win.show()

    # 切换到第 6 页（索引 5）
    win.nav_buttons[5].click()
    assert win.stack.currentIndex() == 5
    assert win.scheme_bar.isVisible() is False

    hub = win.page_field_hub
    hub.load_file(SAMPLES_DIR / "sample_hitarget_raw_36cols.csv")
    assert hub.tbl.rowCount() == 126
    assert hub.spn_l0.value() == pytest.approx(90.0)
    assert hub.btn_export_all.isEnabled() is True

    # 勾选全部导出格式并一次输出
    hub.chk_cass.setChecked(True)
    hub.chk_kml.setChecked(True)
    hub.chk_ov_txt.setChecked(True)
    hub.chk_dxf.setChecked(True)
    hub.chk_geojson.setChecked(True)
    hub.chk_rtk_csv.setChecked(True)

    out_dir = tmp_path / "batch_export"
    files, tip = hub.export_checked_to_dir(out_dir)
    assert len(files) == 6
    assert all(f.exists() and f.stat().st_size > 100 for f in files)
    assert "CGCS2000_3_Degree_GK_CM_90E" in tip

    win.close()
