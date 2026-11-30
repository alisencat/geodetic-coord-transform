"""
测绘坐标转换核心数学引擎单元测试与三方对拍测试套件。
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pyproj
import pytest

SRC_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC_ROOT))

from core import (
    ELLIPSOIDS,
    Ellipsoid,
    FourParam,
    ProjectionParams,
    SevenParam,
    TransformScheme,
    apply_four_param,
    apply_four_param_inverse,
    apply_height_fit,
    apply_seven_param,
    apply_seven_param_inverse,
    bd09_to_gcj02,
    bd09_to_wgs84,
    blh_to_xyz,
    calc_central_meridian,
    calc_compensation_height,
    calc_convergence_and_scale,
    format_dd,
    format_dms,
    gauss_forward,
    gauss_inverse,
    gauss_zone_transform,
    gcj02_to_bd09,
    gcj02_to_wgs84,
    get_ellipsoid,
    molodensky_transform,
    parse_angle,
    scheme_needs_datum_warning,
    solve_four_param,
    solve_height_fit,
    solve_seven_param,
    solve_three_param,
    transform_point,
    wgs84_to_bd09,
    wgs84_to_gcj02,
    xyz_to_blh,
)


def test_ellipsoids_and_aliases() -> None:
    assert get_ellipsoid("CGCS2000") == ELLIPSOIDS["CGCS2000"]
    assert get_ellipsoid("国家2000").a == 6378137.0
    assert get_ellipsoid("北京54").rf == pytest.approx(298.3)
    assert get_ellipsoid("西安80").a == 6378140.0
    assert get_ellipsoid("WGS-84").rf == pytest.approx(298.257223563)

    custom = Ellipsoid.custom("TestEll", 6378000.0, 298.0)
    assert custom.b < custom.a
    assert custom.e2 > 0


def test_angle_parsing_and_formatting() -> None:
    assert parse_angle(31.234567) == pytest.approx(31.234567)
    assert parse_angle("31°14′04.4″") == pytest.approx(31 + 14 / 60 + 4.4 / 3600, abs=1e-12)
    assert parse_angle("31:14:04.4") == pytest.approx(31 + 14 / 60 + 4.4 / 3600, abs=1e-12)
    assert parse_angle("N 31°14′04.4″") == pytest.approx(31 + 14 / 60 + 4.4 / 3600, abs=1e-12)
    assert parse_angle("118°20′44.4″W") == pytest.approx(-(118 + 20 / 60 + 44.4 / 3600), abs=1e-12)
    assert parse_angle("-0°30′00″") == pytest.approx(-0.5, abs=1e-12)

    assert format_dms(-0.5, 2) == "-0°30′00.00″"
    # 测试 59.99999 秒向分进位
    assert format_dms(31 + 14 / 60 + 59.99999 / 3600, 2) == "31°15′00.00″"
    assert format_dd(31.234567891, 6) == "31.234568"

    with pytest.raises(ValueError):
        parse_angle("31°65′00″")
    with pytest.raises(ValueError):
        parse_angle("")


def test_gauss_roundtrip_and_zone_number() -> None:
    cgcs = get_ellipsoid("CGCS2000")
    params = ProjectionParams(ellipsoid=cgcs, central_meridian_deg=117.0, zone_width=3, include_zone_number=False)

    test_pts = [(22.5, 115.8), (31.234567, 118.345678), (45.0, 119.9), (53.2, 117.0)]
    for b, l in test_pts:
        x, y = gauss_forward(b, l, params)
        b2, l2 = gauss_inverse(x, y, params)
        assert abs(b2 - b) * 3600.0 < 1e-6
        assert abs(l2 - l) * 3600.0 < 1e-6

    # 测试 3 度带带号附加与剥离
    z3, l0_3 = calc_central_meridian(118.345678, 3)
    assert (z3, l0_3) == (39, 117.0)
    params_z = ProjectionParams(ellipsoid=cgcs, central_meridian_deg=117.0, zone_width=3, include_zone_number=True)
    xz, yz = gauss_forward(31.234567, 118.345678, params_z)
    assert int(yz // 1_000_000) == 39
    bz, lz = gauss_inverse(xz, yz, params_z)
    assert abs(bz - 31.234567) * 3600.0 < 1e-7
    assert abs(lz - 118.345678) * 3600.0 < 1e-7

    # 测试换带计算（3°带 L0=117 <-> 6°带 L0=117 或 123）
    p_dst = ProjectionParams(ellipsoid=cgcs, central_meridian_deg=120.0, zone_width=3, include_zone_number=False)
    x_src, y_src = gauss_forward(31.234567, 118.345678, params)
    x_dst, y_dst = gauss_zone_transform(x_src, y_src, params, p_dst)
    x_back, y_back = gauss_zone_transform(x_dst, y_dst, p_dst, params)
    assert math.hypot(x_back - x_src, y_back - y_src) < 1e-5


def test_gauss_compare_with_pyproj() -> None:
    """与权威库 pyproj 对拍 CGCS2000 3度带（EPSG:4548 无带号 / EPSG:4526 38带含带号）和 6度带（EPSG:4508 L0=111）。"""
    cgcs = get_ellipsoid("CGCS2000")

    # 1) CGCS2000 3度带 L0=117 (EPSG:4548，无带号假东 500000)
    tf_4548 = pyproj.Transformer.from_crs("EPSG:4490", "EPSG:4548", always_xy=False)
    p_117 = ProjectionParams(ellipsoid=cgcs, central_meridian_deg=117.0, zone_width=3, include_zone_number=False)
    for b, l in [(23.1, 115.6), (31.234567, 118.345678), (39.9, 116.4), (48.0, 118.2)]:
        py_x, py_y = tf_4548.transform(b, l)
        my_x, my_y = gauss_forward(b, l, p_117)
        assert abs(my_x - py_x) < 0.0005  # < 0.5 mm
        assert abs(my_y - py_y) < 0.0005

    # 2) CGCS2000 3度带 38带 L0=114 (EPSG:4526，带带号 38500000)
    tf_4526 = pyproj.Transformer.from_crs("EPSG:4490", "EPSG:4526", always_xy=False)
    p_114_z = ProjectionParams(ellipsoid=cgcs, central_meridian_deg=114.0, zone_width=3, include_zone_number=True)
    for b, l in [(22.8, 113.5), (34.2, 114.0), (40.5, 115.2)]:
        py_x, py_y = tf_4526.transform(b, l)
        my_x, my_y = gauss_forward(b, l, p_114_z)
        assert abs(my_x - py_x) < 0.0005
        assert abs(my_y - py_y) < 0.0005

    # 3) CGCS2000 6度带 CM 111E (EPSG:4508)
    tf_4508 = pyproj.Transformer.from_crs("EPSG:4490", "EPSG:4508", always_xy=False)
    p_111 = ProjectionParams(ellipsoid=cgcs, central_meridian_deg=111.0, zone_width=6, include_zone_number=False)
    for b, l in [(22.8, 109.5), (34.2, 111.0), (40.5, 113.2)]:
        py_x, py_y = tf_4508.transform(b, l)
        my_x, my_y = gauss_forward(b, l, p_111)
        assert abs(my_x - py_x) < 0.0005
        assert abs(my_y - py_y) < 0.0005


def test_blh_xyz_and_seven_param_with_pyproj() -> None:
    wgs = get_ellipsoid("WGS84")
    b, l, h = 31.234567, 121.456789, 45.678
    x, y, z = blh_to_xyz(b, l, h, wgs)
    b2, l2, h2 = xyz_to_blh(x, y, z, wgs)
    assert abs(b2 - b) * 3600.0 < 1e-8
    assert abs(l2 - l) * 3600.0 < 1e-8
    assert abs(h2 - h) < 1e-6

    # 与 pyproj Helmert (position_vector / coordinate_frame) 对比
    for conv in ("position_vector", "coordinate_frame"):
        sp = SevenParam(dx=12.34, dy=-45.67, dz=89.12, rx=1.23, ry=-0.85, rz=2.14, m_ppm=3.5, convention=conv)
        xd, yd, zd = apply_seven_param(x, y, z, sp)

        proj_str = (
            f"+proj=helmert +convention={conv} "
            f"+x={sp.dx} +y={sp.dy} +z={sp.dz} "
            f"+rx={sp.rx} +ry={sp.ry} +rz={sp.rz} +s={sp.m_ppm}"
        )
        tf_h = pyproj.Transformer.from_pipeline(proj_str)
        px, py_, pz = tf_h.transform(x, y, z)
        assert math.sqrt((xd - px) ** 2 + (yd - py_) ** 2 + (zd - pz) ** 2) < 1e-4  # < 0.1 mm

        # 严格反算闭环
        xb, yb, zb = apply_seven_param_inverse(xd, yd, zd, sp)
        assert math.sqrt((xb - x) ** 2 + (yb - y) ** 2 + (zb - z) ** 2) < 1e-9

    # 模拟公共点求解七参数与三参数（含点位剔除测试）
    true_sp = SevenParam(dx=-25.1, dy=118.4, dz=62.3, rx=0.85, ry=-1.42, rz=2.05, m_ppm=-2.3, convention="position_vector")
    pts_blh = [
        (23.05, 112.90, 20.0),
        (23.15, 113.10, 45.0),
        (23.00, 113.05, 10.0),
        (23.22, 112.88, 65.0),
        (23.10, 113.00, 999.0),  # 故意制造粗差点 index=4
    ]
    src_xyz = [blh_to_xyz(*p, wgs) for p in pts_blh]
    dst_xyz = [apply_seven_param(*xyz, true_sp) for xyz in src_xyz]
    # 第 5 点加入 50m 粗差
    dst_xyz[4] = (dst_xyz[4][0] + 50.0, dst_xyz[4][1], dst_xyz[4][2])

    solved_sp, rep = solve_seven_param(src_xyz, dst_xyz, convention="position_vector", enabled_mask=[True, True, True, True, False])
    assert rep.used_count == 4
    assert rep.rms_3d < 1e-6
    assert abs(solved_sp.dx - true_sp.dx) < 1e-4
    assert abs(solved_sp.rx - true_sp.rx) < 1e-4
    assert rep.residuals[4].v3d > 40.0

    tp, rep3 = solve_three_param(src_xyz[:3], [apply_seven_param(*xyz, SevenParam(dx=10, dy=-20, dz=30)) for xyz in src_xyz[:3]])
    assert rep3.rms_3d < 1e-9
    assert tp.dx == pytest.approx(10.0)


def test_real_foshan_wgs84_to_bj54_seven_param() -> None:
    """使用 CooRD MG 2.0 归档的《中国-佛山WGS84转北京54.cod》4 个真实控制点验算七参数求解精度。"""
    wgs = get_ellipsoid("WGS84")
    bj54 = get_ellipsoid("BEIJING54")
    p54_114 = ProjectionParams(ellipsoid=bj54, central_meridian_deg=114.0, zone_width=3)

    # (X54_north, Y54_east, H54, Lat84_str, Lon84_str, H84)
    foshan_pts = [
        (2562648.399, 390174.958, 70.359, "23:09:33.6274", "112:55:41.2119", 62.536),
        (2564087.502, 406588.270, 3.919,  "23:10:24.0367", "113:05:17.8387", -3.190),
        (2548372.373, 380834.111, 41.023, "23:01:47.3305", "112:50:16.8823", 33.123),
        (2549346.443, 391471.634, 15.675, "23:02:21.6048", "112:56:30.1789", 8.226),
    ]
    src_xyz = []
    dst_xyz = []
    for x54, y54, h54, b84_s, l84_s, h84 in foshan_pts:
        src_xyz.append(blh_to_xyz(parse_angle(b84_s), parse_angle(l84_s), h84, wgs))
        b54, l54 = gauss_inverse(x54, y54, p54_114)
        dst_xyz.append(blh_to_xyz(b54, l54, h54, bj54))

    sp, rep = solve_seven_param(src_xyz, dst_xyz, convention="position_vector")
    assert rep.rms_3d < 0.15  # 实测城市控制点七参数平差中误差在分米/厘米级 (< 15 cm)


def test_real_shanghai_wgs84_to_city_four_param() -> None:
    """使用《中国-上海WGS到城建.cod》4 个真实控制点验算高斯投影 + 平面四参数平差。"""
    wgs = get_ellipsoid("WGS84")
    p_sh = ProjectionParams(ellipsoid=wgs, central_meridian_deg=121.4666666667, false_easting=0.0, false_northing=0.0)

    shanghai_pts = [
        (60000.001, -22000.000, "31:46:30.3480532", "121:14:03.8934938"),
        (54000.002,   2499.998, "31:43:16.3030006", "121:29:34.9571075"),
        (31000.002,  38999.999, "31:30:47.2022422", "121:52:38.0342712"),
        (10000.000, -30000.000, "31:19:26.3540990", "121:09:05.3277814"),
    ]
    src_xy = [gauss_forward(parse_angle(b), parse_angle(l), p_sh) for _, _, b, l in shanghai_pts]
    dst_xy = [(x_c, y_c) for x_c, y_c, _, _ in shanghai_pts]

    fp, rep = solve_four_param(src_xy, dst_xy)
    assert rep.prms < 0.02  # 上海市域大尺度四参数残差 < 2 cm
    xb, yb = apply_four_param_inverse(*apply_four_param(*src_xy[0], fp), fp)
    assert math.hypot(xb - src_xy[0][0], yb - src_xy[0][1]) < 1e-8


def test_height_fit_and_web_coords_and_pipeline() -> None:
    # 高程二次曲面拟合无噪验证
    pts = [(3400000.0 + i * 500.0, 500000.0 + j * 400.0) for i in range(3) for j in range(3)]
    dhs = [2.5 + 1e-4 * (x - 3400000.0) - 2e-4 * (y - 500000.0) + 1e-8 * (x - 3400000.0) ** 2 for x, y in pts]
    hp, hrep = solve_height_fit(pts, dhs, mode="quadratic")
    assert hrep.hrms < 1e-9
    assert apply_height_fit(pts[4][0], pts[4][1], hp) == pytest.approx(dhs[4], abs=1e-9)

    # GCJ02 / BD09 往返闭环
    lat, lon = 31.2304, 121.4737
    glat, glon = wgs84_to_gcj02(lat, lon)
    wlat, wlon = gcj02_to_wgs84(glat, glon)
    assert abs(wlat - lat) < 1e-8
    assert abs(wlon - lon) < 1e-8

    blat, blon = wgs84_to_bd09(lat, lon)
    wlat2, wlon2 = bd09_to_wgs84(blat, blon)
    assert abs(wlat2 - lat) < 1e-7
    assert abs(wlon2 - lon) < 1e-7
    assert gcj02_to_bd09(*bd09_to_gcj02(blat, blon))[0] == pytest.approx(blat, abs=1e-6)

    # TransformScheme 序列化与全链路转换
    cgcs = get_ellipsoid("CGCS2000")
    bj54 = get_ellipsoid("BEIJING54")
    scheme = TransformScheme(
        name="CGCS2000转北京54测试",
        src_coord_type="BLH",
        dst_coord_type="XYH",
        src_ellipsoid=cgcs,
        dst_ellipsoid=bj54,
        dst_projection=ProjectionParams(ellipsoid=bj54, central_meridian_deg=114.0),
        seven_param=SevenParam(dx=10.0, dy=-20.0, dz=30.0, rx=0.5, ry=-0.3, rz=0.2, m_ppm=1.0),
        four_param=FourParam(dx=100.0, dy=-50.0, alpha_sec=15.0, scale=1.00001),
    )
    loaded = TransformScheme.from_dict(json.loads(json.dumps(scheme.to_dict(), ensure_ascii=False)))
    res_x, res_y, res_h = transform_point(23.1, 113.2, 35.0, loaded)
    assert 2_500_000 < res_x < 2_600_000
    assert 350_000 < res_y < 500_000


def test_central_meridian_json() -> None:
    json_path = SRC_ROOT / "data" / "central_meridian_cn.json"
    assert json_path.exists()
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert len(data) > 1500
    sample = next((r for r in data if r["city"] == "杭州"), None)
    assert sample is not None
    assert sample["zone_3"] == 40
    assert sample["l0_3"] == 120.0


def test_exact_seven_param_and_molodensky_and_github_sample() -> None:
    """验证严密正交七参数（小角与1度大角）与 pyproj +exact 偏差 <0.001mm，以及莫洛金斯基和 GitHub 样本。"""
    wgs = get_ellipsoid("WGS84")
    bj54 = get_ellipsoid("BEIJING54")
    x0, y0, z0 = blh_to_xyz(31.2, 121.4, 50.0, wgs)

    for rx_sec in (5.0, 3600.0):
        for conv in ("position_vector", "coordinate_frame"):
            sp = SevenParam(
                dx=100.0, dy=-50.0, dz=80.0,
                rx=rx_sec, ry=-0.6 * rx_sec, rz=0.4 * rx_sec,
                m_ppm=5.0, convention=conv, exact_rotation=True,
            )
            mx, my, mz = apply_seven_param(x0, y0, z0, sp)
            tf = pyproj.Transformer.from_pipeline(
                f"+proj=helmert +exact +convention={conv} "
                f"+x={sp.dx} +y={sp.dy} +z={sp.dz} "
                f"+rx={sp.rx} +ry={sp.ry} +rz={sp.rz} +s={sp.m_ppm}"
            )
            px, py_, pz = tf.transform(x0, y0, z0)
            assert math.sqrt((mx - px) ** 2 + (my - py_) ** 2 + (mz - pz) ** 2) * 1000.0 < 0.001

            xb, yb, zb = apply_seven_param_inverse(mx, my, mz, sp)
            assert math.sqrt((xb - x0) ** 2 + (yb - y0) ** 2 + (zb - z0) ** 2) < 1e-8

    # 大角度（1°）非共线 4 点严密求解验证
    true_big = SevenParam(dx=150.0, dy=-220.0, dz=95.0, rx=3600.0, ry=-1800.0, rz=2400.0, m_ppm=12.0, exact_rotation=True)
    pts_s = [
        blh_to_xyz(30.1, 120.1, 20.0, wgs),
        blh_to_xyz(30.3, 120.4, 80.0, wgs),
        blh_to_xyz(30.0, 120.5, 10.0, wgs),
        blh_to_xyz(30.4, 120.0, 150.0, wgs),
    ]
    pts_d = [apply_seven_param(*p, true_big) for p in pts_s]
    solved_big, rep_big = solve_seven_param(pts_s, pts_d, convention="position_vector", exact_rotation=True)
    assert rep_big.rms_3d < 1e-6
    assert abs(solved_big.rx - 3600.0) < 1e-3
    assert abs(solved_big.dx - 150.0) < 1e-3

    # 莫洛金斯基公式与空间平移三参数一致度（厘米级）
    dx, dy, dz = 25.0, -110.0, -60.0
    mb, ml, mh = molodensky_transform(31.2, 121.4, 50.0, wgs, bj54, dx, dy, dz)
    x_t, y_t, z_t = apply_seven_param(*blh_to_xyz(31.2, 121.4, 50.0, wgs), SevenParam(dx=dx, dy=dy, dz=dz))
    cb, cl, ch = xyz_to_blh(x_t, y_t, z_t, bj54)
    assert abs(mb - cb) * 3600.0 < 0.005
    assert abs(ml - cl) * 3600.0 < 0.005
    assert abs(mh - ch) < 0.05

    # InoriJam/coordinate-trans 七参数求解测试.txt 样本验算
    gh_src = [
        (-2850017.472, 4690744.5225, 3237959.9725),
        (-2838514.0744, 4704426.8235, 3228266.3341),
        (-2865534.8833, 4672522.4133, 3250504.9271),
    ]
    gh_dst = [
        (-2850023.9497, 4680915.4702, 3237036.8089),
        (-2838520.557, 4694597.9568, 3227343.6466),
        (-2865541.3037, 4662693.0793, 3249581.2094),
    ]
    _, gh_rep = solve_seven_param(gh_src, gh_dst, convention="coordinate_frame")
    assert gh_rep.rms_3d < 0.05  # 实测 3 点残差约 1.94 cm


def test_compensation_height_and_full_pipeline_roundtrip() -> None:
    """验证抵偿高程面投影与 pyproj 对拍、长度变形计算、跨椭球告警及全管线含高程拟合正反算闭环。"""
    cgcs = get_ellipsoid("CGCS2000")
    h0 = 1500.0
    p_comp = ProjectionParams(ellipsoid=cgcs, central_meridian_deg=102.0, projection_height=h0)
    x_my, y_my = gauss_forward(25.04, 102.71, p_comp)
    b_rt, l_rt = gauss_inverse(x_my, y_my, p_comp)
    assert abs(b_rt - 25.04) * 3600.0 < 1e-6
    assert abs(l_rt - 102.71) * 3600.0 < 1e-6

    src_crs = pyproj.CRS.from_proj4(f"+proj=longlat +a={cgcs.a + h0} +rf={cgcs.rf} +no_defs")
    dst_crs = pyproj.CRS.from_proj4(
        f"+proj=tmerc +lat_0=0 +lon_0=102 +k=1 +x_0=500000 +y_0=0 +a={cgcs.a + h0} +rf={cgcs.rf} +units=m +no_defs"
    )
    tf_comp = pyproj.Transformer.from_crs(src_crs, dst_crs, always_xy=True)
    # always_xy=True -> 输入 (lon, lat) 输出 (E, N)
    py_y, py_x = tf_comp.transform(102.71, 25.04)
    assert abs(x_my - py_x) < 0.0005
    assert abs(y_my - py_y) < 0.0005

    geom = calc_convergence_and_scale(25.04, 102.71, p_comp, ground_height=1890.0)
    assert geom["proj_scale"] > 1.0
    h_rec = calc_compensation_height(1890.0, geom["y_offset_m"], cgcs, lat_deg=25.04)
    assert 1400.0 < h_rec < 1900.0

    # 跨椭球无七参数告警检查
    bj54 = get_ellipsoid("BEIJING54")
    warn_sc = TransformScheme(
        name="warn",
        src_coord_type="BLH",
        dst_coord_type="XYH",
        src_ellipsoid=cgcs,
        dst_ellipsoid=bj54,
        dst_projection=ProjectionParams(bj54, 117.0),
    )
    assert scheme_needs_datum_warning(warn_sc) is not None

    # 全管线含七参数 + 四参数 + 高程拟合 正反算闭环
    from core import HeightFitParam
    pts = [(2500000.0 + i * 200.0, 400000.0 + j * 200.0) for i in range(3) for j in range(3)]
    hp, _ = solve_height_fit(pts, [12.5 + 1e-5 * (x - 2500000.0) for x, _ in pts], mode="plane")

    fwd_sc = TransformScheme(
        name="full_fwd",
        src_coord_type="BLH",
        dst_coord_type="XYH",
        src_ellipsoid=cgcs,
        dst_ellipsoid=bj54,
        dst_projection=ProjectionParams(bj54, 114.0),
        seven_param=SevenParam(dx=15.0, dy=-25.0, dz=35.0, rx=1.2, ry=-0.8, rz=0.5, m_ppm=2.0, exact_rotation=True),
        four_param=FourParam(dx=500.0, dy=-300.0, alpha_sec=36.0, scale=1.00002),
        height_fit=hp,
    )
    inv_sc = TransformScheme(
        name="full_inv",
        src_coord_type="XYH",
        dst_coord_type="BLH",
        src_ellipsoid=bj54,
        dst_ellipsoid=cgcs,
        src_projection=ProjectionParams(bj54, 114.0),
        seven_param=fwd_sc.seven_param,
        seven_param_inverse=True,
        four_param=fwd_sc.four_param,
        four_param_inverse=True,
        height_fit=hp,
        height_fit_inverse=True,
    )
    b0, l0, h0_in = 23.1, 113.2, 42.5
    ox, oy, oh = transform_point(b0, l0, h0_in, fwd_sc)
    b1, l1, h1_out = transform_point(ox, oy, oh, inv_sc)
    assert abs(b1 - b0) * 3600.0 < 1e-5
    assert abs(l1 - l0) * 3600.0 < 1e-5
    assert abs(h1_out - h0_in) < 1e-4
