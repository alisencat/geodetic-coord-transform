"""
下游测绘/GIS/地图软件多格式零依赖标准化导出引擎。
全面支持：
1. 南方 CASS 11 标准 .dat（默认 GB18030/GBK 无 BOM + CRLF，3 种点号/编码策略 + 6/8 位带号切换）；
2. 奥维互动地图 / 91卫图助手 / 图新地球 / Google Earth 通用 .kml / .kmz（WGS84 或 GCJ-02，附属性气泡卡片）；
3. 奥维平面 3 列/4 列文本与经纬度 CSV（自动遵循奥维 E东在前、N北在后 轴序，附带奥维横轴墨卡托参数指引）；
4. AutoCAD / 浩辰 / 中望 CAD 通用分图层 ASCII .dxf（AC1009/R12，零依赖直出，GB18030 防中文乱码）；
5. 标准 GeoJSON (.geojson) 与中海达/通用 RTK 放样回导 CSV。
"""

from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence
from xml.sax.saxutils import escape as xml_escape

from core.ellipsoid import get_ellipsoid
from core.gauss import ProjectionParams, calc_zone_from_meridian, gauss_forward, gauss_inverse
from core.pipeline import TransformScheme, transform_point
from core.web_coords import wgs84_to_gcj02

from .rtk_sniffer import RichPoint, _is_fixed_solution


@dataclass
class ResolvedPoint:
    """已同时备齐工程平面与大地经纬度的统一导出点。"""

    index_no: int
    name: str
    code: str
    n_north: float | None
    e_raw: float | None          # 保留原始带号状态的东坐标
    e_no_zone: float | None      # 剥离带号后的 6 位东坐标
    zone_number: int             # 3° 或 6° 带号
    z_elev: float                # 实用正常高 / 海拔高 Z (m)
    lat_wgs: float | None        # WGS84 / CGCS2000 纬度 (°)
    lon_wgs: float | None        # WGS84 / CGCS2000 经度 (°)
    solution_status: str = ""
    sigma_h: float | None = None
    sigma_z: float | None = None


def _clean_token(text: str) -> str:
    """清洗 CASS/CSV 点名与编码中的非法逗号与换行符。"""
    return re.sub(r"[\r\n,，\t]+", "_", text.strip())


def _split_easting_zone(e_val: float, default_zone: int) -> tuple[float, int, bool]:
    """拆分东坐标中的 8 位带号前缀，返回 (6位东坐标, 带号, 原始是否含带号)。"""
    if e_val >= 10_000_000.0:
        z = int(e_val // 1_000_000.0)
        return e_val - z * 1_000_000.0, z, True
    return e_val, default_zone, False


def _select_easting(pt: ResolvedPoint, zone_mode: str) -> float:
    """根据带号策略（keep / strip_6 / add_8）返回目标东坐标。"""
    if pt.e_no_zone is None or pt.e_raw is None:
        raise ValueError(f"点 {pt.name} 缺少平面东坐标，无法导出平面格式")
    if zone_mode == "strip_6":
        return pt.e_no_zone
    if zone_mode == "add_8":
        return pt.zone_number * 1_000_000.0 + pt.e_no_zone
    return pt.e_raw


def resolve_export_points(
    points: Sequence[RichPoint],
    *,
    ellipsoid_name: str = "CGCS2000",
    zone_width: int = 3,
    central_meridian: float = 117.0,
    prefer_raw_bl_for_wgs: bool = True,
    only_fixed: bool = False,
    scheme: TransformScheme | None = None,
) -> list[ResolvedPoint]:
    """
    将嗅探得到的 RichPoint 统一解算为同时包含工程平面 (N,E,Z) 与大地经纬度 (B,L,Z) 的 ResolvedPoint。
    核心分流规则：
    - 若原表已含工程平面 (N,E)，平面输出默认无损保留原手簿平差成果；
    - 若原表已含 GNSS 原始经纬度 (B,L) 且 prefer_raw_bl_for_wgs=True，经纬度输出优先直取原表实测 (B,L)；
    - 若原表仅含单轨坐标，则自动调用高斯正/反算（或用户指定 scheme）补齐另一轨坐标。
    """
    ell = get_ellipsoid(ellipsoid_name)
    default_zone = calc_zone_from_meridian(central_meridian, zone_width)
    proj_no_zone = ProjectionParams(
        ellipsoid=ell,
        central_meridian_deg=central_meridian,
        zone_width=zone_width,
        include_zone_number=False,
    )

    resolved: list[ResolvedPoint] = []
    for idx, pt in enumerate(points, start=1):
        if only_fixed and not _is_fixed_solution(pt.solution_status):
            continue

        z_elev = float(pt.z_elev) if pt.z_elev is not None else (float(pt.h_ellip) if pt.h_ellip is not None else 0.0)
        n_val = pt.n_north
        e_raw = pt.e_east
        e_6: float | None = None
        znum = default_zone

        lat_val = pt.b_lat
        lon_val = pt.l_lon

        # 1) 处理平面坐标轨
        if n_val is not None and e_raw is not None:
            e_6, znum, _ = _split_easting_zone(e_raw, default_zone)
        elif lat_val is not None and lon_val is not None:
            n_val, e_6 = gauss_forward(lat_val, lon_val, proj_no_zone)
            e_raw = e_6
            znum = default_zone

        # 2) 处理经纬度轨
        if (lat_val is None or lon_val is None or not prefer_raw_bl_for_wgs) and n_val is not None and e_6 is not None:
            # 若点自身带了 8 位带号，优先按该带号对应 L0 反算
            l0_inv = central_meridian
            if e_raw is not None and e_raw >= 10_000_000.0:
                if 25 <= znum <= 45:
                    l0_inv = float(znum * 3)
                    zw_inv = 3
                elif 13 <= znum <= 23:
                    l0_inv = float(znum * 6 - 3)
                    zw_inv = 6
                else:
                    zw_inv = zone_width
            else:
                zw_inv = zone_width

            if scheme is not None and scheme.src_coord_type == "XYH" and scheme.dst_coord_type == "BLH":
                lat_val, lon_val, _ = transform_point(n_val, e_raw if e_raw is not None else e_6, z_elev, scheme)
            else:
                proj_inv = ProjectionParams(
                    ellipsoid=ell,
                    central_meridian_deg=l0_inv,
                    zone_width=zw_inv,
                    include_zone_number=False,
                )
                lat_val, lon_val = gauss_inverse(n_val, e_6, proj_inv)

        resolved.append(
            ResolvedPoint(
                index_no=pt.index_no or idx,
                name=pt.name,
                code=pt.code,
                n_north=n_val,
                e_raw=e_raw,
                e_no_zone=e_6,
                zone_number=znum,
                z_elev=z_elev,
                lat_wgs=lat_val,
                lon_wgs=lon_val,
                solution_status=pt.solution_status,
                sigma_h=pt.sigma_h,
                sigma_z=pt.sigma_z,
            )
        )
    return resolved


def export_cass11_dat(
    path: str | Path,
    points: Sequence[ResolvedPoint],
    *,
    code_mode: str = "seq_name_as_code",
    zone_mode: str = "keep",
    decimals: int = 3,
    encoding: str = "gb18030",
) -> int:
    """
    导出南方 CASS 11 标准展点 .dat 文件（默认 GB18030/GBK 无 BOM + CRLF）。
    code_mode:
    - "seq_name_as_code": 序号(1..N), 原点名(或编码), E东, N北, Z高程（对齐颇章乡实测标准）
    - "keep_name_and_code": 原点名, 原编码, E东, N北, Z高程（适合钻孔/控制点）
    - "seq_empty_code": 序号(1..N), , E东, N北, Z高程（纯高程点无码）
    """
    lines: list[str] = []
    for idx, pt in enumerate(points, start=1):
        if pt.n_north is None or pt.e_no_zone is None:
            continue
        e_out = _select_easting(pt, zone_mode)
        n_out = pt.n_north
        clean_name = _clean_token(pt.name)
        clean_code = _clean_token(pt.code)

        if code_mode == "seq_name_as_code":
            # 若原点名本身是纯数字序号且存在地物编码，则编码位放地物编码，否则放原点名
            col1 = str(idx)
            col2 = clean_code if (clean_name.isdigit() and clean_code) else clean_name
        elif code_mode == "seq_empty_code":
            col1 = str(idx)
            col2 = ""
        else:
            col1 = clean_name or str(idx)
            col2 = clean_code

        lines.append(f"{col1},{col2},{e_out:.{decimals}f},{n_out:.{decimals}f},{pt.z_elev:.{decimals}f}")

    text = "\r\n".join(lines) + ("\r\n" if lines else "")
    Path(path).write_bytes(text.encode(encoding, errors="replace"))
    return len(lines)


def _build_kml_xml(
    points: Sequence[ResolvedPoint],
    *,
    datum_mode: str = "WGS84",
    doc_title: str = "RTK实测点位",
) -> str:
    """生成 OGC KML 2.2 标准 XML 文本（兼容奥维、91卫图、图新地球、Google Earth）。"""
    header = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<kml xmlns="http://www.opengis.net/kml/2.2">\n'
        "  <Document>\n"
        f"    <name>{xml_escape(doc_title)}</name>\n"
        '    <Style id="rtkPin">\n'
        "      <IconStyle>\n"
        "        <scale>0.9</scale>\n"
        "        <Icon><href>http://maps.google.com/mapfiles/kml/paddle/red-circle.png</href></Icon>\n"
        "      </IconStyle>\n"
        "      <LabelStyle><scale>0.85</scale></LabelStyle>\n"
        "    </Style>\n"
    )
    chunks: list[str] = [header]
    datum_label = "GCJ-02 (火星/高德底图)" if datum_mode == "GCJ02" else "WGS84 / CGCS2000 (无偏移)"

    for pt in points:
        if pt.lat_wgs is None or pt.lon_wgs is None:
            continue
        lat, lon = pt.lat_wgs, pt.lon_wgs
        if datum_mode == "GCJ02":
            lat, lon = wgs84_to_gcj02(lat, lon)

        desc_rows = [
            f"<b>点名</b>: {xml_escape(pt.name)}",
            f"<b>高程 Z</b>: {pt.z_elev:.3f} m",
        ]
        if pt.code:
            desc_rows.append(f"<b>编码/描述</b>: {xml_escape(pt.code)}")
        if pt.n_north is not None and pt.e_raw is not None:
            desc_rows.append(f"<b>北坐标 N</b>: {pt.n_north:.3f} m")
            desc_rows.append(f"<b>东坐标 E</b>: {pt.e_raw:.3f} m")
        desc_rows.append(f"<b>经纬度 ({datum_label})</b>: {lat:.8f}°, {lon:.8f}°")
        if pt.solution_status:
            desc_rows.append(f"<b>解类型</b>: {xml_escape(pt.solution_status)}")
        if pt.sigma_h is not None:
            sz_str = f", σZ={pt.sigma_z * 1000:.1f}mm" if pt.sigma_z is not None else ""
            desc_rows.append(f"<b>精度</b>: σP={pt.sigma_h * 1000:.1f}mm{sz_str}")

        desc_html = "<br/>".join(desc_rows)
        chunks.append(
            "    <Placemark>\n"
            f"      <name>{xml_escape(pt.name)}</name>\n"
            f"      <description><![CDATA[{desc_html}]]></description>\n"
            "      <styleUrl>#rtkPin</styleUrl>\n"
            f"      <Point><coordinates>{lon:.8f},{lat:.8f},{pt.z_elev:.3f}</coordinates></Point>\n"
            "    </Placemark>\n"
        )

    chunks.append("  </Document>\n</kml>\n")
    return "".join(chunks)


def export_kml(
    path: str | Path,
    points: Sequence[ResolvedPoint],
    *,
    datum_mode: str = "WGS84",
    doc_title: str = "RTK实测点位",
    as_kmz: bool = False,
) -> int:
    """导出标准 .kml 或压缩 .kmz 文件。"""
    valid_cnt = sum(1 for pt in points if pt.lat_wgs is not None and pt.lon_wgs is not None)
    kml_text = _build_kml_xml(points, datum_mode=datum_mode, doc_title=doc_title)
    out = Path(path)
    if as_kmz or out.suffix.lower() == ".kmz":
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("doc.kml", kml_text.encode("utf-8"))
    else:
        out.write_text(kml_text, encoding="utf-8")
    return valid_cnt


def get_ovital_projection_tip(
    ellipsoid_name: str,
    zone_width: int,
    zone_number: int,
    central_meridian: float,
    has_zone_prefix: bool,
) -> str:
    """生成奥维互动地图【系统设置 -> 系统坐标系 -> 横轴墨卡托】配套参数提示。"""
    ell_tag = ellipsoid_name.upper()
    if has_zone_prefix:
        param_name = f"{ell_tag}_{zone_width}_Degree_GK_Zone_{zone_number}"
    else:
        l0_int = int(round(central_meridian))
        param_name = f"{ell_tag}_{zone_width}_Degree_GK_CM_{l0_int}E"
    return (
        f"奥维导入平面文本提示：请先在奥维【系统设置 → 系统坐标系 → 横轴墨卡托投影坐标】中选择 "
        f"“{param_name}”，导入列顺序为：名称, X(东坐标E), Y(北坐标N)。"
    )


def export_ovital_text(
    path: str | Path,
    points: Sequence[ResolvedPoint],
    *,
    fmt: str = "plane_3col",
    delimiter: str = ",",
    zone_mode: str = "keep",
    datum_mode: str = "WGS84",
    decimals: int = 3,
    encoding: str = "utf-8",
) -> int:
    """
    导出奥维互动地图原生文本/CSV 坐标文件：
    - "plane_3col": 点名,E东,N北（无表头，与用户奥维样本完全一致）
    - "plane_4col": 点名,E东,N北,Z高程（无表头）
    - "lonlat_csv": 名称,经度,纬度,海拔,备注（UTF-8-SIG 带表头，免配奥维投影）
    """
    sep = " " if delimiter == "space" else delimiter
    lines: list[str] = []

    if fmt == "lonlat_csv":
        lines.append("名称,经度,纬度,海拔,备注")
        for pt in points:
            if pt.lat_wgs is None or pt.lon_wgs is None:
                continue
            lat, lon = pt.lat_wgs, pt.lon_wgs
            if datum_mode == "GCJ02":
                lat, lon = wgs84_to_gcj02(lat, lon)
            lines.append(f"{_clean_token(pt.name)},{lon:.8f},{lat:.8f},{pt.z_elev:.{decimals}f},{_clean_token(pt.code)}")
        text = "\r\n".join(lines) + "\r\n"
        Path(path).write_bytes(text.encode("utf-8-sig"))
        return len(lines) - 1

    for pt in points:
        if pt.n_north is None or pt.e_no_zone is None:
            continue
        e_out = _select_easting(pt, zone_mode)
        name_clean = _clean_token(pt.name)
        if fmt == "plane_4col":
            lines.append(f"{name_clean}{sep}{e_out:.{decimals}f}{sep}{pt.n_north:.{decimals}f}{sep}{pt.z_elev:.{decimals}f}")
        else:
            lines.append(f"{name_clean}{sep}{e_out:.{decimals}f}{sep}{pt.n_north:.{decimals}f}")

    text = "\r\n".join(lines) + ("\r\n" if lines else "")
    Path(path).write_bytes(text.encode(encoding, errors="replace"))
    return len(lines)


def export_autocad_dxf(
    path: str | Path,
    points: Sequence[ResolvedPoint],
    *,
    zone_mode: str = "keep",
    text_height: float = 1.5,
    decimals: int = 3,
    encoding: str = "gb18030",
) -> int:
    """
    零外部依赖生成 AutoCAD R12 (AC1009) ASCII DXF 分图层展点文件。
    严格按 CAD 数学直角坐标写入：CAD_X = E(东坐标), CAD_Y = N(北坐标), CAD_Z = Z(高程)。
    图层：RTK_POINT(红1) / RTK_NAME(绿3) / RTK_ELEV(黄2) / RTK_CODE(青4)。
    """
    layers = [
        ("RTK_POINT", 1),
        ("RTK_NAME", 3),
        ("RTK_ELEV", 2),
        ("RTK_CODE", 4),
    ]
    out: list[str] = [
        "0", "SECTION",
        "2", "HEADER",
        "9", "$ACADVER", "1", "AC1009",
        "9", "$PDMODE", "70", "35",
        "9", "$PDSIZE", "40", f"{max(text_height * 0.5, 0.3):.3f}",
        "0", "ENDSEC",
        "0", "SECTION",
        "2", "TABLES",
        "0", "TABLE",
        "2", "LAYER",
        "70", str(len(layers)),
    ]
    for lname, color in layers:
        out.extend([
            "0", "LAYER",
            "2", lname,
            "70", "0",
            "62", str(color),
            "6", "CONTINUOUS",
        ])
    out.extend([
        "0", "ENDTAB",
        "0", "ENDSEC",
        "0", "SECTION",
        "2", "ENTITIES",
    ])

    th = max(float(text_height), 0.1)
    dx_off = th * 0.6
    dy_off = th * 0.4
    cnt = 0

    for pt in points:
        if pt.n_north is None or pt.e_no_zone is None:
            continue
        x_cad = _select_easting(pt, zone_mode)
        y_cad = pt.n_north
        z_cad = pt.z_elev
        cnt += 1

        # 点元 POINT
        out.extend([
            "0", "POINT",
            "8", "RTK_POINT",
            "10", f"{x_cad:.{decimals}f}",
            "20", f"{y_cad:.{decimals}f}",
            "30", f"{z_cad:.{decimals}f}",
        ])
        # 点名 TEXT
        out.extend([
            "0", "TEXT",
            "8", "RTK_NAME",
            "10", f"{x_cad + dx_off:.{decimals}f}",
            "20", f"{y_cad + dy_off:.{decimals}f}",
            "30", f"{z_cad:.{decimals}f}",
            "40", f"{th:.3f}",
            "1", pt.name.strip() or str(cnt),
        ])
        # 高程 TEXT
        out.extend([
            "0", "TEXT",
            "8", "RTK_ELEV",
            "10", f"{x_cad + dx_off:.{decimals}f}",
            "20", f"{y_cad - th * 1.15:.{decimals}f}",
            "30", f"{z_cad:.{decimals}f}",
            "40", f"{th * 0.85:.3f}",
            "1", f"{z_cad:.{decimals}f}",
        ])
        # 编码/描述 TEXT（存在时写出）
        if pt.code.strip():
            out.extend([
                "0", "TEXT",
                "8", "RTK_CODE",
                "10", f"{x_cad + dx_off:.{decimals}f}",
                "20", f"{y_cad + th * 1.65:.{decimals}f}",
                "30", f"{z_cad:.{decimals}f}",
                "40", f"{th * 0.85:.3f}",
                "1", pt.code.strip(),
            ])

    out.extend(["0", "ENDSEC", "0", "EOF", ""])
    Path(path).write_bytes("\r\n".join(out).encode(encoding, errors="replace"))
    return cnt


def export_geojson(
    path: str | Path,
    points: Sequence[ResolvedPoint],
    *,
    datum_mode: str = "WGS84",
) -> int:
    """导出标准 GeoJSON (RFC 7946 FeatureCollection)。"""
    features: list[dict[str, object]] = []
    for pt in points:
        if pt.lat_wgs is None or pt.lon_wgs is None:
            continue
        lat, lon = pt.lat_wgs, pt.lon_wgs
        if datum_mode == "GCJ02":
            lat, lon = wgs84_to_gcj02(lat, lon)
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [round(lon, 8), round(lat, 8), round(pt.z_elev, 3)],
            },
            "properties": {
                "name": pt.name,
                "code": pt.code,
                "N": round(pt.n_north, 4) if pt.n_north is not None else None,
                "E": round(pt.e_raw, 4) if pt.e_raw is not None else None,
                "Z": round(pt.z_elev, 4),
                "status": pt.solution_status,
            },
        })
    fc = {"type": "FeatureCollection", "features": features}
    Path(path).write_text(json.dumps(fc, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(features)


def export_rtk_stakeout_csv(
    path: str | Path,
    points: Sequence[ResolvedPoint],
    *,
    zone_mode: str = "keep",
    decimals: int = 3,
    encoding: str = "gb18030",
) -> int:
    """反向导出中海达/通用 RTK 手簿放样点 CSV（无表头：点名,N北,E东,Z高程,编码）。"""
    lines: list[str] = []
    for pt in points:
        if pt.n_north is None or pt.e_no_zone is None:
            continue
        e_out = _select_easting(pt, zone_mode)
        lines.append(
            f"{_clean_token(pt.name)},{pt.n_north:.{decimals}f},{e_out:.{decimals}f},"
            f"{pt.z_elev:.{decimals}f},{_clean_token(pt.code)}"
        )
    text = "\r\n".join(lines) + ("\r\n" if lines else "")
    Path(path).write_bytes(text.encode(encoding, errors="replace"))
    return len(lines)
