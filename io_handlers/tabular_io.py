"""
批量测绘数据读写与格式校验模块。
支持南方 CASS (.dat)、CSV/TXT 自定义列映射以及 Excel (.xlsx) 的导入与导出，
并内置 X/Y 坐标反置体检与多编码自动识别。
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from core.angle import format_dd, format_dms, parse_angle


@dataclass
class PointRow:
    """
    统一批量测点数据行。
    内部坐标顺序约定：
    - XYH（平面坐标）：c1=北坐标 X (m), c2=东坐标 Y (m), c3=高程 H (m)
    - BLH（大地坐标）：c1=纬度 B (°), c2=经度 L (°), c3=大地高 H (m)
    - XYZ（空间直角）：c1=X (m), c2=Y (m), c3=Z (m)
    """

    name: str
    code: str
    c1: float
    c2: float
    c3: float = 0.0
    line_no: int = 0


@dataclass
class ParseResult:
    """批量文件解析结果。"""

    rows: list[PointRow] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# 预置输入列映射：{key: (显示名称, 坐标类型, {字段: 列索引})}
INPUT_PRESETS: dict[str, tuple[str, str, dict[str, int]]] = {
    "cass_dat": (
        "点名,编码,东坐标Y,北坐标X,高程（标准CASS）",
        "XYH",
        {"name": 0, "code": 1, "c2": 2, "c1": 3, "c3": 4},
    ),
    "xyh_name_x_y_h": (
        "点名,北坐标X,东坐标Y,高程",
        "XYH",
        {"name": 0, "c1": 1, "c2": 2, "c3": 3},
    ),
    "xyh_name_code_x_y_h": (
        "点名,编码,北坐标X,东坐标Y,高程",
        "XYH",
        {"name": 0, "code": 1, "c1": 2, "c2": 3, "c3": 4},
    ),
    "xyh_name_y_x_h": (
        "点名,东坐标Y,北坐标X,高程",
        "XYH",
        {"name": 0, "c2": 1, "c1": 2, "c3": 3},
    ),
    "blh_name_b_l_h": (
        "点名,纬度B,经度L,高程",
        "BLH",
        {"name": 0, "c1": 1, "c2": 2, "c3": 3},
    ),
    "blh_name_l_b_h": (
        "点名,经度L,纬度B,高程",
        "BLH",
        {"name": 0, "c2": 1, "c1": 2, "c3": 3},
    ),
    "blh_name_code_b_l_h": (
        "点名,编码,纬度B,经度L,高程",
        "BLH",
        {"name": 0, "code": 1, "c1": 2, "c2": 3, "c3": 4},
    ),
    "xyz_name_x_y_z": (
        "点名,X,Y,Z",
        "XYZ",
        {"name": 0, "c1": 1, "c2": 2, "c3": 3},
    ),
}


def read_text_auto(path: str | Path) -> str:
    """自动探测 UTF-8-SIG / UTF-8 / GB18030 / GBK 编码并读取文本。"""
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("gb18030", errors="replace")


def _split_line(line: str) -> list[str]:
    norm = line.strip().replace("，", ",").replace("；", ";")
    if re.search(r"[,;\t]", norm):
        return [x.strip() for x in re.split(r"[,;\t]", norm)]
    return norm.split()


def _parse_float(val: object) -> float | None:
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _check_xy_swap_warning(rows: Sequence[PointRow]) -> list[str]:
    """检测平面坐标是否存在典型的 X(北) 与 Y(东) 疑似反置。"""
    swapped = []
    for r in rows:
        # 中国境内通常 X(北) 在 150万~600万 m，Y(东) 不带带号约 15万~85万 m
        if r.c1 < 1_000_000.0 and r.c2 > 1_500_000.0:
            swapped.append(r.line_no or r.name)
    if swapped:
        sample = ", ".join(str(x) for x in swapped[:5])
        return [f"检测到 {len(swapped)} 个点（如行/点 {sample}）疑似北坐标X与东坐标Y反置（X < 100万 且 Y > 150万），请核查列格式！"]
    return []


def _parse_record(
    fields: Sequence[str],
    line_no: int,
    coord_type: str,
    mapping: dict[str, int],
) -> PointRow:
    def get_str(key: str) -> str:
        idx = mapping.get(key, -1)
        if 0 <= idx < len(fields):
            return str(fields[idx]).strip()
        return ""

    name = get_str("name") or f"P{line_no}"
    code = get_str("code")
    s1 = get_str("c1")
    s2 = get_str("c2")
    s3 = get_str("c3")

    if coord_type == "BLH":
        c1 = parse_angle(s1)
        c2 = parse_angle(s2)
    else:
        v1 = _parse_float(s1)
        v2 = _parse_float(s2)
        if v1 is None or v2 is None:
            raise ValueError("坐标数值无法解析")
        c1, c2 = v1, v2

    c3 = _parse_float(s3)
    if c3 is None:
        c3 = 0.0

    return PointRow(name=name, code=code, c1=c1, c2=c2, c3=c3, line_no=line_no)


def parse_text_points(text: str, preset_key: str) -> ParseResult:
    """按指定列格式预设解析批量坐标文本（跳过空行、#/; 注释行及中文表头）。"""
    if preset_key not in INPUT_PRESETS:
        raise KeyError(f"未知的输入格式预设: {preset_key}")
    _, coord_type, mapping = INPUT_PRESETS[preset_key]

    result = ParseResult()
    for idx, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        fields = _split_line(line)
        # 自动跳过首行中文或英文表头
        if idx == 1 and any(k in "".join(fields) for k in ("点名", "点号", "北坐标", "东坐标", "纬度", "经度", "Name", "Lat", "Lon")):
            continue
        try:
            row = _parse_record(fields, idx, coord_type, mapping)
            result.rows.append(row)
        except Exception as exc:
            result.errors.append(f"第 {idx} 行解析失败: {exc}")

    if coord_type == "XYH":
        result.warnings.extend(_check_xy_swap_warning(result.rows))
    return result


def read_excel_points(path: str | Path, preset_key: str) -> ParseResult:
    """读取 Excel (.xlsx) 第一张工作表中的批量坐标（按需延迟导入 openpyxl）。"""
    import openpyxl

    if preset_key not in INPUT_PRESETS:
        raise KeyError(f"未知的输入格式预设: {preset_key}")
    _, coord_type, mapping = INPUT_PRESETS[preset_key]

    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    ws = wb.active
    result = ParseResult()
    try:
        for idx, row_vals in enumerate(ws.iter_rows(values_only=True), start=1):
            fields = ["" if v is None else str(v).strip() for v in row_vals]
            if not any(fields):
                continue
            if idx == 1 and any(k in "".join(fields) for k in ("点名", "点号", "北坐标", "东坐标", "纬度", "经度", "Name", "Lat", "Lon")):
                continue
            try:
                row = _parse_record(fields, idx, coord_type, mapping)
                result.rows.append(row)
            except Exception as exc:
                result.errors.append(f"第 {idx} 行解析失败: {exc}")
    finally:
        wb.close()

    if coord_type == "XYH":
        result.warnings.extend(_check_xy_swap_warning(result.rows))
    return result


def format_point_fields(
    row: PointRow,
    coord_type: str,
    dms_mode: bool = False,
    plane_decimals: int = 3,
    dms_decimals: int = 4,
) -> tuple[str, str, str]:
    """将坐标三元组按目标类型格式化为文本。"""
    if coord_type == "BLH":
        s1 = format_dms(row.c1, dms_decimals) if dms_mode else format_dd(row.c1, 8)
        s2 = format_dms(row.c2, dms_decimals) if dms_mode else format_dd(row.c2, 8)
        s3 = f"{row.c3:.{plane_decimals}f}"
        return s1, s2, s3
    return f"{row.c1:.{plane_decimals}f}", f"{row.c2:.{plane_decimals}f}", f"{row.c3:.{plane_decimals}f}"


def export_cass_dat(
    path: str | Path,
    rows: Sequence[PointRow],
    decimals: int = 3,
    encoding: str = "gb18030",
) -> None:
    """严格按照南方 CASS .dat 格式导出：点名,编码,东坐标Y,北坐标X,高程H（默认 GB18030/GBK 无 BOM + CRLF）。"""
    lines = [
        f"{r.name},{r.code},{r.c2:.{decimals}f},{r.c1:.{decimals}f},{r.c3:.{decimals}f}"
        for r in rows
    ]
    text = "\r\n".join(lines) + ("\r\n" if lines else "")
    Path(path).write_bytes(text.encode(encoding, errors="replace"))


def _headers_for_coord_type(coord_type: str) -> list[str]:
    if coord_type == "XYH":
        return ["点名", "编码", "北坐标X(m)", "东坐标Y(m)", "高程H(m)"]
    if coord_type == "BLH":
        return ["点名", "编码", "纬度B", "经度L", "大地高H(m)"]
    return ["点名", "编码", "空间直角X(m)", "空间直角Y(m)", "空间直角Z(m)"]


def export_csv(
    path: str | Path,
    rows: Sequence[PointRow],
    coord_type: str,
    dms_mode: bool = False,
    plane_decimals: int = 3,
    dms_decimals: int = 4,
) -> None:
    """导出 UTF-8-SIG 带中文表头 CSV（Excel 双击打开无乱码）。"""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(_headers_for_coord_type(coord_type))
        for r in rows:
            s1, s2, s3 = format_point_fields(r, coord_type, dms_mode, plane_decimals, dms_decimals)
            writer.writerow([r.name, r.code, s1, s2, s3])


def export_excel(
    path: str | Path,
    rows: Sequence[PointRow],
    coord_type: str,
    dms_mode: bool = False,
    plane_decimals: int = 3,
    dms_decimals: int = 4,
) -> None:
    """导出格式化 Excel (.xlsx) 表格（按需延迟导入 openpyxl）。"""
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "坐标转换结果"
    headers = _headers_for_coord_type(coord_type)
    ws.append(headers)
    for r in rows:
        if coord_type == "BLH" and dms_mode:
            s1, s2, s3 = format_point_fields(r, coord_type, True, plane_decimals, dms_decimals)
            ws.append([r.name, r.code, s1, s2, float(s3)])
        else:
            ws.append([
                r.name,
                r.code,
                round(r.c1, 8 if coord_type == "BLH" else plane_decimals),
                round(r.c2, 8 if coord_type == "BLH" else plane_decimals),
                round(r.c3, plane_decimals),
            ])

    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        ws.column_dimensions[col[0].column_letter].width = max(max_len + 4, 12)
    wb.save(str(path))
