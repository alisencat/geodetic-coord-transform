"""
测绘坐标转换工具 Pro · Windows 桌面端主程序入口（支持 --self-check 成品自动化验收）。
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

SRC_ROOT = Path(__file__).resolve().parent
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from core import (
    ProjectionParams,
    SevenParam,
    TransformScheme,
    apply_seven_param,
    apply_seven_param_inverse,
    bd09_to_wgs84,
    blh_to_xyz,
    gauss_forward,
    gauss_inverse,
    get_ellipsoid,
    get_resource_path,
    transform_point,
    wgs84_to_bd09,
    xyz_to_blh,
)
from io_handlers import (
    SchemeStore,
    export_autocad_dxf,
    export_cass11_dat,
    export_kml,
    resolve_export_points,
    sniff_coordinate_text,
)
from ui import MainWindow


def run_self_check() -> int:
    """运行无 GUI 自检与 10,000 点转换性能压测（用于打包成品自动化验收）。"""
    meridian_path = get_resource_path("data/central_meridian_cn.json")
    if not meridian_path.exists():
        print(f"FAIL: missing resource {meridian_path}")
        return 2
    meridian_data = json.loads(meridian_path.read_text(encoding="utf-8"))
    assert len(meridian_data) >= 2000

    store = SchemeStore()
    schemes = store.list_schemes()
    assert len(schemes) >= 4

    cgcs = get_ellipsoid("CGCS2000")
    proj = ProjectionParams(ellipsoid=cgcs, central_meridian_deg=117.0, projection_height=500.0)
    x, y = gauss_forward(31.234567, 118.345678, proj)
    b2, l2 = gauss_inverse(x, y, proj)
    assert abs(b2 - 31.234567) * 3600.0 < 1e-6
    assert abs(l2 - 118.345678) * 3600.0 < 1e-6

    x0, y0, z0 = blh_to_xyz(31.2, 121.4, 50.0, cgcs)
    b_rt, l_rt, _ = xyz_to_blh(x0, y0, z0, cgcs)
    assert abs(b_rt - 31.2) * 3600.0 < 1e-7

    sp = SevenParam(dx=100, dy=-50, dz=80, rx=3600, ry=-2400, rz=1800, m_ppm=5, exact_rotation=True)
    xb, yb, zb = apply_seven_param_inverse(*apply_seven_param(x0, y0, z0, sp), sp)
    assert math.sqrt((xb - x0) ** 2 + (yb - y0) ** 2 + (zb - z0) ** 2) < 1e-8

    wlat, wlon = bd09_to_wgs84(*wgs84_to_bd09(31.2304, 121.4737))
    assert abs(wlat - 31.2304) < 1e-8

    # v2.0 外业嗅探与多软件导出自检（内存/临时目录）
    import tempfile

    demo_csv = (
        "序号,点名,N,E,Z,B,L,H,解类型,描述\n"
        "1,ZK32,,,,,,,,\n"
        "2,ZK26,3245069.885,432478.318,3817.792, 29:19:16.27070, 89:18:17.57525,3786.716,RTK固定解,钻孔\n"
    )
    sr = sniff_coordinate_text(demo_csv, source_name="self_check.csv")
    assert len(sr.points) == 1 and sr.skipped_empty == ["ZK32"] and sr.detected_l0 == 90.0
    resolved = resolve_export_points(sr.points, zone_width=3, central_meridian=90.0)
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        assert export_cass11_dat(td_p / "c.dat", resolved) == 1
        assert b"\xef\xbb\xbf" not in (td_p / "c.dat").read_bytes()
        assert export_kml(td_p / "o.kml", resolved) == 1
        assert export_autocad_dxf(td_p / "a.dxf", resolved) == 1

    # 10,000 点全链路性能压测
    sc = TransformScheme(
        name="bench",
        src_coord_type="BLH",
        dst_coord_type="XYH",
        src_ellipsoid=get_ellipsoid("WGS84"),
        dst_ellipsoid=cgcs,
        dst_projection=ProjectionParams(ellipsoid=cgcs, central_meridian_deg=117.0),
        seven_param=SevenParam(dx=10.0, dy=-5.0, dz=8.0, rx=0.5, ry=-0.3, rz=0.2, m_ppm=1.0),
    )
    t0 = time.perf_counter()
    for i in range(10000):
        transform_point(30.0 + (i % 100) * 0.01, 117.0 + (i // 100) * 0.01, 20.0, sc)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    print(
        f"SELF_CHECK_OK: meridian_records={len(meridian_data)}, "
        f"schemes={len(schemes)}, bench_10k_ms={elapsed_ms:.1f}"
    )
    return 0


def main() -> int:
    if "--self-check" in sys.argv:
        return run_self_check()

    app = QApplication(sys.argv)
    app.setApplicationName("GeoCoord Pro")
    icon_path = get_resource_path("assets/app_icon.ico")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
