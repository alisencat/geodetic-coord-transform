"""
从《中央子午线查询表.xls》提取全国各省市经纬度并计算 3°/6° 带中央子午线，
输出至 20_软件源码/data/central_meridian_cn.json。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import xlrd

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from core.gauss import calc_central_meridian  # noqa: E402


SKIP_SHEETS = {"经纬度自动查询", "全国经纬度表", "总括"}


def extract_table(xls_path: Path, out_path: Path) -> int:
    wb = xlrd.open_workbook(str(xls_path))
    records: list[dict[str, object]] = []
    seen: set[tuple[str, str]] = set()

    for sheet_name in wb.sheet_names():
        if sheet_name in SKIP_SHEETS:
            continue
        sh = wb.sheet_by_name(sheet_name)
        for r in range(sh.nrows):
            name = str(sh.cell_value(r, 0)).strip()
            lon_val = sh.cell_value(r, 1)
            lat_val = sh.cell_value(r, 2)
            if not name or not isinstance(lon_val, (int, float)) or not isinstance(lat_val, (int, float)):
                continue
            lon = float(lon_val)
            lat = float(lat_val)
            if not (70.0 <= lon <= 140.0 and 0.0 <= lat <= 60.0):
                continue
            key = (sheet_name, name)
            if key in seen:
                continue
            seen.add(key)

            z3, l0_3 = calc_central_meridian(lon, 3)
            z6, l0_6 = calc_central_meridian(lon, 6)
            records.append({
                "province": sheet_name,
                "city": name,
                "lon": round(lon, 4),
                "lat": round(lat, 4),
                "zone_3": z3,
                "l0_3": l0_3,
                "zone_6": z6,
                "l0_6": l0_6,
            })

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(records)


if __name__ == "__main__":
    project_root = ROOT_DIR.parent
    xls_file = project_root / "10_参考软件与资料归档" / "中央子午线查询表.xls"
    json_file = ROOT_DIR / "data" / "central_meridian_cn.json"
    count = extract_table(xls_file, json_file)
    print(f"成功提取 {count} 条全国省市中央子午线记录 -> {json_file}")
