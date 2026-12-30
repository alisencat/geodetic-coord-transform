"""
多源 RTK / 测绘坐标文件智能嗅探与 7 项测绘质量体检引擎。
支持中海达 Hi-Survey、南方工程之星、华测 LandStar、SurPad、南方 CASS .dat、奥维 3 列无高程 TXT 及 Excel (.xlsx)。
核心能力：
1. 自动探测编码（UTF-8-SIG / UTF-8 / GB18030）、分隔符与表头；
2. 语义表头词典（带黑名单防误伤 σN / 基站B / 全站仪N）+ 无表头数值统计指纹双引擎；
3. 自动识别 3°/6° 带号（含 30/31/35/38/40 等全带号）与中央子午线 L0；
4. 同表双坐标 (N,E,Z)+(B,L,H) 交叉识别与手簿点校正偏移感知；
5. 正常高 Z 与椭球大地高 H 严格物理隔离；
6. 7 项自动测绘体检（N/E反置、带号混用、空测点跳过、非固定解筛查、高程越界、重复点、飞点离群检测）。
"""

from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Sequence

from core.angle import parse_angle
from core.ellipsoid import get_ellipsoid
from core.gauss import ProjectionParams, calc_central_meridian, gauss_forward


@dataclass
class RichPoint:
    """多维测点实体（同时兼容工程平面、大地经纬度及 RTK 质控属性）。"""

    index_no: int
    name: str
    code: str = ""
    n_north: float | None = None
    e_east: float | None = None
    z_elev: float | None = None      # 实用正常高 / 海拔高 Z (m)
    b_lat: float | None = None       # 大地纬度 B (°)
    l_lon: float | None = None       # 大地经度 L (°)
    h_ellip: float | None = None     # 椭球大地高 H (m)
    solution_status: str = ""
    sigma_h: float | None = None     # 平面中误差 (m)
    sigma_z: float | None = None     # 高程中误差 (m)
    line_no: int = 0


@dataclass
class SniffResult:
    """智能嗅探与体检完整结果。"""

    format_label: str = "未识别格式"
    encoding: str = "utf-8"
    delimiter: str = ","
    has_header: bool = False
    coord_mode: str = "XYH"          # "BOTH" | "XYH" | "BLH"
    detected_zone_width: int | None = None
    detected_zone_number: int | None = None
    detected_l0: float | None = None
    e_has_zone_prefix: bool = False
    calibration_offset_m: float | None = None
    geoid_sep_m: float | None = None
    headers: list[str] = field(default_factory=list)
    raw_rows: list[list[str]] = field(default_factory=list)
    mapping: dict[str, int] = field(default_factory=dict)
    points: list[RichPoint] = field(default_factory=list)
    skipped_empty: list[str] = field(default_factory=list)
    non_fixed_count: int = 0
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


# 列名黑名单：包含以下关键词的列绝不匹配为主坐标 N/E/Z/B/L/H
_COORD_BLACKLIST = (
    "基站", "参考站", "全站仪", "天线", "倾角", "方位角", "高度角", "天顶角",
    "测距", "里程", "平滑", "龄期", "卫星", "时间", "utc", "pdop", "hdop", "vdop",
    "设计", "偏差", "差值", "残差", "base", "station", "antenna", "tilt", "azimuth",
    "distance", "time", "date", "design", "delta",
)
_SIGMA_TOKENS = ("σ", "sigma", "标准差", "中误差", "rms", "hrms", "vrms", "误差")

_EXACT_SYNONYMS: dict[str, set[str]] = {
    "index": {"序号", "no", "no.", "index", "sn"},
    "name": {"点名", "点号", "名称", "测点名", "桩号", "name", "pointname", "pointid", "pt", "ptname", "point"},
    "code": {"编码", "代码", "地物编码", "描述", "图例描述信息", "备注", "属性", "code", "desc", "description", "remark", "note"},
    "n": {"n", "x", "北坐标", "北坐标x", "北坐标(x)", "北坐标x(m)", "北方向", "实测n", "实测x", "测量n", "northing", "north", "n(x)"},
    "e": {"e", "y", "东坐标", "东坐标y", "东坐标(y)", "东坐标y(m)", "东方向", "实测e", "实测y", "测量e", "easting", "east", "e(y)"},
    "z": {"z", "高程", "高程z", "高程(z)", "正常高", "海拔", "海拔高", "实测z", "实测高程", "elev", "elevation", "altitude", "z(高程)"},
    "b": {"b", "纬度", "纬度b", "实测b", "lat", "latitude"},
    "l": {"l", "经度", "经度l", "实测l", "lon", "lng", "longitude"},
    "h": {"h", "大地高", "大地高h", "大地高h(m)", "椭球高", "实测h", "ellipheight", "高程h", "高程h(m)", "h(m)"},
    "status": {"解类型", "解状态", "状态", "定位状态", "solution", "status", "qual", "fix", "fixtype"},
}


def _decode_bytes_with_name(raw: bytes) -> tuple[str, str]:
    """探测字节编码并返回 (文本, 编码名)。"""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("gb18030"), "gbk"
    except UnicodeDecodeError:
        return raw.decode("gb18030", errors="replace"), "gb18030"


def _try_float(val: str) -> float | None:
    s = val.strip()
    if not s:
        return None
    try:
        v = float(s)
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def _try_angle(val: str) -> float | None:
    s = val.strip()
    if not s:
        return None
    try:
        return parse_angle(s)
    except Exception:
        return None


def _is_dms_like(val: str) -> bool:
    s = val.strip()
    if not s:
        return False
    return bool(re.search(r"[°º′″:]", s)) and _try_angle(s) is not None


def _detect_delimiter_and_rows(text: str) -> tuple[str, list[list[str]]]:
    """自动探测最优分隔符并解析为原始字符串二维表。"""
    lines = [
        ln.strip()
        for ln in text.splitlines()
        if ln.strip() and not ln.strip().startswith(("#", "//"))
    ]
    if not lines:
        return ",", []

    sample = lines[:25]
    # 若全文不含英文逗号但含中文全角逗号，先归一化
    if not any("," in ln for ln in sample) and any("，" in ln for ln in sample):
        lines = [ln.replace("，", ",") for ln in lines]
        sample = lines[:25]

    best_delim = ","
    best_score = -1.0
    for delim in (",", "\t", ";", "@"):
        counts = [len(next(csv.reader([ln], delimiter=delim))) for ln in sample]
        valid = [c for c in counts if c >= 3]
        if not valid:
            continue
        med_c = median(valid)
        consistent = sum(1 for c in counts if c == med_c) / len(counts)
        score = consistent * 100.0 + min(med_c, 40) * 0.5
        if score > best_score:
            best_score = score
            best_delim = delim

    if best_score < 0:
        # 退回到空白符分隔
        rows = [ln.split() for ln in lines]
        return "space", rows

    rows: list[list[str]] = []
    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=best_delim)
    for row in reader:
        if any(cell.strip() for cell in row):
            rows.append([cell.strip() for cell in row])
    return best_delim, rows


def _norm_header(h: str) -> str:
    return re.sub(r"[\s_\-]+", "", h.strip().lower())


def _is_header_row(row: Sequence[str]) -> bool:
    """判断首行是否为表头。"""
    if not row:
        return False
    # 统计能作为纯数字或度分秒坐标解析的列数
    coord_like = 0
    header_hits = 0
    for cell in row:
        nh = _norm_header(cell)
        if not nh:
            continue
        if _try_float(cell) is not None or _is_dms_like(cell):
            coord_like += 1
        for syn_set in _EXACT_SYNONYMS.values():
            if nh in syn_set:
                header_hits += 1
                break
        if any(k in nh for k in ("点名", "点号", "序号", "北坐标", "东坐标", "高程", "纬度", "经度", "解类型")):
            header_hits += 1
    if header_hits >= 2:
        return True
    if coord_like == 0 and len(row) >= 3:
        return True
    return False


def _match_mapping_from_headers(headers: Sequence[str]) -> dict[str, int]:
    """基于精确同义词表与黑名单隔离规则解析表头映射。"""
    mapping: dict[str, int] = {}
    h_col_idx: int | None = None
    z_col_idx: int | None = None

    for idx, raw_h in enumerate(headers):
        nh = _norm_header(raw_h)
        if not nh:
            continue

        # 先处理中误差列（σN / σE / σZ）
        if any(tok in nh for tok in _SIGMA_TOKENS):
            if "n" in nh or "x" in nh or "北" in nh:
                mapping.setdefault("sigma_n", idx)
            elif "e" in nh or "y" in nh or "东" in nh:
                mapping.setdefault("sigma_e", idx)
            elif "z" in nh or "h" in nh or "高" in nh:
                mapping.setdefault("sigma_z", idx)
            continue

        # 黑名单列绝不参与主坐标匹配
        if any(blk in nh for blk in _COORD_BLACKLIST):
            continue

        matched_role: str | None = None
        for role, syns in _EXACT_SYNONYMS.items():
            if nh in syns:
                matched_role = role
                break

        if matched_role is None:
            # 次级安全模糊匹配（仅在未命中黑名单前提下）
            if nh.startswith(("点名", "点号", "point")):
                matched_role = "name"
            elif nh.startswith(("北坐标", "实测n", "northing")):
                matched_role = "n"
            elif nh.startswith(("东坐标", "实测e", "easting")):
                matched_role = "e"
            elif nh.startswith(("正常高", "海拔", "高程z")):
                matched_role = "z"
            elif nh.startswith(("大地高", "椭球高")):
                matched_role = "h"
            elif nh.startswith(("纬度", "lat")):
                matched_role = "b"
            elif nh.startswith(("经度", "lon", "lng")):
                matched_role = "l"
            elif nh.startswith(("编码", "代码", "描述", "备注")):
                matched_role = "code"
            elif nh.startswith(("解类型", "解状态")):
                matched_role = "status"

        if matched_role == "z":
            if z_col_idx is None:
                z_col_idx = idx
                mapping["z"] = idx
        elif matched_role == "h":
            if h_col_idx is None:
                h_col_idx = idx
                mapping["h"] = idx
        elif matched_role is not None:
            mapping.setdefault(matched_role, idx)

    # 若表中仅有 H 而无 Z，且存在平面坐标 N/E，则 H 亦作为实用高程 z
    if "z" not in mapping and "h" in mapping and ("n" in mapping or "e" in mapping):
        mapping["z"] = mapping["h"]

    # 若无点名列但有序号列，降级用序号作点名
    if "name" not in mapping and "index" in mapping:
        mapping["name"] = mapping["index"]

    return mapping


def _is_valid_easting_val(v: float) -> bool:
    """判断单个数值是否符合中国高斯东坐标特征（6位无带号 或 8位含3°/6°带号）。"""
    if 100_000.0 <= v <= 900_000.0:
        return True
    if 13_000_000.0 <= v <= 45_999_999.9:
        prefix = int(v // 1_000_000.0)
        rem = v - prefix * 1_000_000.0
        if (13 <= prefix <= 23 or 25 <= prefix <= 45) and (100_000.0 <= rem <= 900_000.0):
            return True
    return False


def _is_valid_northing_val(v: float) -> bool:
    """判断单个数值是否符合中国陆域高斯北坐标特征（7位，约 150万~600万 m）。"""
    return 1_500_000.0 <= v <= 6_000_000.0


def _infer_mapping_from_values(data_rows: Sequence[Sequence[str]]) -> tuple[dict[str, int], str]:
    """无表头文本的数值统计指纹推断，返回 (列映射, 格式标签)。"""
    sample = [r for r in data_rows[:60] if len(r) >= 3]
    if not sample:
        return {}, "空数据文件"

    ncols = max(len(r) for r in sample)
    col_stats: list[dict[str, float]] = []
    for c in range(ncols):
        vals_raw = [r[c].strip() for r in sample if c < len(r)]
        non_empty = [s for s in vals_raw if s]
        nums = [v for s in non_empty if (v := _try_float(s)) is not None]
        angs = [a for s in non_empty if (a := _try_angle(s)) is not None]
        dms_cnt = sum(1 for s in non_empty if _is_dms_like(s))
        n_total = max(len(non_empty), 1)
        col_stats.append({
            "non_empty_ratio": len(non_empty) / max(len(vals_raw), 1),
            "num_ratio": len(nums) / n_total,
            "ang_ratio": len(angs) / n_total,
            "dms_ratio": dms_cnt / n_total,
            "n_hit": sum(1 for v in nums if _is_valid_northing_val(v)) / max(len(nums), 1) if nums else 0.0,
            "e_hit": sum(1 for v in nums if _is_valid_easting_val(v)) / max(len(nums), 1) if nums else 0.0,
            "b_hit": sum(1 for a in angs if 3.0 <= a <= 55.0) / max(len(angs), 1) if angs else 0.0,
            "l_hit": sum(1 for a in angs if 72.0 <= a <= 136.0) / max(len(angs), 1) if angs else 0.0,
            "z_hit": sum(1 for v in nums if -500.0 <= v <= 9000.0) / max(len(nums), 1) if nums else 0.0,
            "med": median(nums) if nums else float("nan"),
        })

    # 特判 1：标准 5 列南方 CASS .dat（点名, 编码/可空, E东, N北, H高程）
    if ncols == 5:
        s1, s2, s3, s4 = col_stats[1], col_stats[2], col_stats[3], col_stats[4]
        col1_is_code = s1["n_hit"] < 0.5 and s1["e_hit"] < 0.5
        if col1_is_code and s2["e_hit"] >= 0.8 and s3["n_hit"] >= 0.8 and s4["z_hit"] >= 0.8:
            return {"name": 0, "code": 1, "e": 2, "n": 3, "z": 4}, "南方 CASS 11 标准 .dat (5列: 点号,编码,E东,N北,H)"

    # 特判 2：3 列无高程格式（奥维平面 TXT：点名,E,N 或 点名,N,E 或 点名,L,B）
    if ncols == 3:
        s1, s2 = col_stats[1], col_stats[2]
        if s1["e_hit"] >= 0.8 and s2["n_hit"] >= 0.8:
            return {"name": 0, "e": 1, "n": 2}, "奥维/平面坐标文本 (3列无高程: 点名,E东,N北)"
        if s1["n_hit"] >= 0.8 and s2["e_hit"] >= 0.8:
            return {"name": 0, "n": 1, "e": 2}, "平面坐标文本 (3列无高程: 点名,N北,E东)"
        if s1["l_hit"] >= 0.8 and s2["b_hit"] >= 0.8:
            return {"name": 0, "l": 1, "b": 2}, "经纬度坐标文本 (3列无高程: 点名,经度L,纬度B)"
        if s1["b_hit"] >= 0.8 and s2["l_hit"] >= 0.8:
            return {"name": 0, "b": 1, "l": 2}, "经纬度坐标文本 (3列无高程: 点名,纬度B,经度L)"

    # 通用多列指纹识别
    mapping: dict[str, int] = {}
    used: set[int] = set()

    # 优先锁定 N 和 E
    for c, st in enumerate(col_stats):
        if st["num_ratio"] >= 0.8 and st["n_hit"] >= 0.8 and "n" not in mapping:
            mapping["n"] = c
            used.add(c)
    for c, st in enumerate(col_stats):
        if c not in used and st["num_ratio"] >= 0.8 and st["e_hit"] >= 0.8 and "e" not in mapping:
            mapping["e"] = c
            used.add(c)

    # 再锁定 B 和 L（若有度分秒或经纬度区间）
    if "n" not in mapping or "e" not in mapping:
        for c, st in enumerate(col_stats):
            if c not in used and st["ang_ratio"] >= 0.8 and st["l_hit"] >= 0.8 and "l" not in mapping:
                mapping["l"] = c
                used.add(c)
        for c, st in enumerate(col_stats):
            if c not in used and st["ang_ratio"] >= 0.8 and st["b_hit"] >= 0.8 and "b" not in mapping:
                mapping["b"] = c
                used.add(c)

    # 锁定首列为点名（若未被坐标占用）
    if 0 not in used:
        mapping["name"] = 0
        used.add(0)

    # 锁定高程列 Z（在坐标列之后的纯数值列，优先落在 [-500, 9000] 且不是 1,2,3 序号）
    coord_cols = [mapping[k] for k in ("n", "e", "b", "l") if k in mapping]
    min_coord_col = min(coord_cols) if coord_cols else 1
    for c, st in enumerate(col_stats):
        if c not in used and c > min_coord_col and st["num_ratio"] >= 0.8 and st["z_hit"] >= 0.8:
            mapping["z"] = c
            used.add(c)
            break

    # 剩余文本列作为编码/描述
    for c, st in enumerate(col_stats):
        if c not in used and st["num_ratio"] < 0.8:
            mapping["code"] = c
            used.add(c)
            break

    if "n" in mapping and "e" in mapping:
        order = "E东在前,N北在后" if mapping["e"] < mapping["n"] else "N北在前,E东在后"
        label = f"无表头平面坐标文本 ({ncols}列, {order})"
    elif "b" in mapping and "l" in mapping:
        order = "经度L在前,纬度B在后" if mapping["l"] < mapping["b"] else "纬度B在前,经度L在后"
        label = f"无表头经纬度文本 ({ncols}列, {order})"
    else:
        label = f"通用文本表格 ({ncols}列)"
    return mapping, label


def _is_fixed_solution(status: str) -> bool:
    """判断解类型文本是否为固定解（若无状态文本默认视为有效）。"""
    s = status.strip().lower()
    if not s:
        return True
    if "固定" in s or "fixed" in s or s in ("fix", "rtk", "4"):
        return True
    return False


def _detect_zone_and_audit(result: SniffResult) -> None:
    """执行带号/中央子午线自动推算、双坐标点校正偏移评估与 7 项测绘质量体检。"""
    pts = result.points
    if not pts:
        return

    has_ne = any(p.n_north is not None and p.e_east is not None for p in pts)
    has_bl = any(p.b_lat is not None and p.l_lon is not None for p in pts)
    if has_ne and has_bl:
        result.coord_mode = "BOTH"
    elif has_ne:
        result.coord_mode = "XYH"
    elif has_bl:
        result.coord_mode = "BLH"

    # 1) 统计东坐标 8 位带号情况与带号混用告警
    ne_pts = [p for p in pts if p.n_north is not None and p.e_east is not None]
    if ne_pts:
        prefixes_8: set[int] = set()
        has_6 = False
        has_8 = False
        for p in ne_pts:
            e = float(p.e_east)  # type: ignore[arg-type]
            if e >= 10_000_000.0:
                has_8 = True
                prefixes_8.add(int(e // 1_000_000.0))
            else:
                has_6 = True

        result.e_has_zone_prefix = has_8 and not has_6
        if has_6 and has_8:
            result.warnings.append("检测到东坐标 E 存在 6 位（无带号）与 8 位（含带号）混用，请核查异常行！")
        elif len(prefixes_8) > 1:
            result.warnings.append(f"检测到东坐标 E 跨多个带号：{sorted(prefixes_8)}，建议按带拆分或统一换带！")
        elif len(prefixes_8) == 1:
            znum = next(iter(prefixes_8))
            if 25 <= znum <= 45:
                result.detected_zone_width = 3
                result.detected_zone_number = znum
                result.detected_l0 = float(znum * 3)
            elif 13 <= znum <= 23:
                result.detected_zone_width = 6
                result.detected_zone_number = znum
                result.detected_l0 = float(znum * 6 - 3)

        # 2) N/E 反置检测
        swapped = [p.name for p in ne_pts if float(p.n_north) < 1_000_000.0 and float(p.e_east) > 1_500_000.0]  # type: ignore[arg-type]
        if swapped:
            sample = ", ".join(swapped[:5])
            result.warnings.append(
                f"检测到 {len(swapped)} 个点（如 {sample}）疑似北坐标 N 与东坐标 E 反置（N<100万 且 E>150万），可点击“一键互换 N/E”修复！"
            )

    # 3) 双坐标同表：利用 (B, L) 自动反推 3°/6° 带中央子午线，并评估手簿点校正偏移与高程异常
    both_pts = [p for p in pts if p.n_north is not None and p.e_east is not None and p.b_lat is not None and p.l_lon is not None]
    if both_pts:
        mean_l = sum(float(p.l_lon) for p in both_pts) / len(both_pts)  # type: ignore[arg-type]
        cgcs = get_ellipsoid("CGCS2000")
        best_zw, best_zn, best_l0, best_err = 3, 39, 117.0, float("inf")
        for zw in (3, 6):
            zn, l0 = calc_central_meridian(mean_l, zw)
            proj = ProjectionParams(ellipsoid=cgcs, central_meridian_deg=l0, zone_width=zw, include_zone_number=False)
            errs = []
            for p in both_pts[:30]:
                xn, ye = gauss_forward(float(p.b_lat), float(p.l_lon), proj)  # type: ignore[arg-type]
                e_raw = float(p.e_east)  # type: ignore[arg-type]
                e_no_zone = e_raw - int(e_raw // 1_000_000.0) * 1_000_000.0 if e_raw >= 10_000_000.0 else e_raw
                errs.append(math.hypot(float(p.n_north) - xn, e_no_zone - ye))  # type: ignore[arg-type]
            avg_err = sum(errs) / len(errs)
            if avg_err < best_err:
                best_err = avg_err
                best_zw, best_zn, best_l0 = zw, zn, l0

        result.detected_zone_width = best_zw
        result.detected_zone_number = best_zn
        result.detected_l0 = best_l0
        result.calibration_offset_m = best_err

        # 统计正常高 Z 与大地高 H 之差
        zh_diffs = [float(p.z_elev) - float(p.h_ellip) for p in both_pts if p.z_elev is not None and p.h_ellip is not None]
        if zh_diffs:
            result.geoid_sep_m = sum(zh_diffs) / len(zh_diffs)
    elif has_bl and not has_ne:
        bl_pts = [p for p in pts if p.l_lon is not None]
        mean_l = sum(float(p.l_lon) for p in bl_pts) / len(bl_pts)  # type: ignore[arg-type]
        zn, l0 = calc_central_meridian(mean_l, 3)
        result.detected_zone_width = 3
        result.detected_zone_number = zn
        result.detected_l0 = l0

    # 4) 空点与非固定解体检
    if result.skipped_empty:
        sample = ", ".join(result.skipped_empty[:5])
        result.warnings.append(f"已自动跳过 {len(result.skipped_empty)} 个未实测空坐标点（如 {sample}）。")

    non_fixed = [p for p in pts if not _is_fixed_solution(p.solution_status)]
    result.non_fixed_count = len(non_fixed)
    if non_fixed:
        sample = ", ".join(p.name for p in non_fixed[:5])
        result.warnings.append(f"检测到 {len(non_fixed)} 个非固定解点（如 {sample}），可勾选“仅保留 RTK 固定解”过滤。")

    # 5) 高程越界检测
    bad_z = [p.name for p in pts if p.z_elev is not None and (p.z_elev < -500.0 or p.z_elev > 9000.0)]
    if bad_z:
        result.warnings.append(f"检测到 {len(bad_z)} 个点高程超出合理范围 [-500, 9000]m（如 {', '.join(bad_z[:5])}）。")

    # 6) 重复点名检测
    seen_names: set[str] = set()
    dup_names: list[str] = []
    for p in pts:
        if p.name in seen_names:
            dup_names.append(p.name)
        else:
            seen_names.add(p.name)
    if dup_names:
        result.warnings.append(f"检测到 {len(dup_names)} 个重复点名（如 {', '.join(dup_names[:5])}）。")

    # 7) 飞点（离群点）检测（基于中位数绝对偏差 MAD）
    if len(ne_pts) >= 5:
        med_n = median(float(p.n_north) for p in ne_pts)  # type: ignore[arg-type]
        med_e = median(float(p.e_east) for p in ne_pts)   # type: ignore[arg-type]
        dists = [math.hypot(float(p.n_north) - med_n, float(p.e_east) - med_e) for p in ne_pts]  # type: ignore[arg-type]
        mad = median(dists)
        threshold = max(50_000.0, mad * 10.0)
        outliers = [p.name for p, d in zip(ne_pts, dists) if d > threshold]
        if outliers:
            result.warnings.append(
                f"检测到 {len(outliers)} 个疑似飞点（偏离测区中心 > {threshold / 1000.0:.1f} km，如 {', '.join(outliers[:5])}）！"
            )


def reparse_with_mapping(
    raw_rows: Sequence[Sequence[str]],
    has_header: bool,
    mapping: dict[str, int],
    *,
    encoding: str = "utf-8",
    delimiter: str = ",",
    format_label: str = "自定义列映射",
    only_fixed: bool = False,
) -> SniffResult:
    """按指定列映射重新解析二维原始字符串表并执行全套 7 项测绘体检。"""
    headers = list(raw_rows[0]) if (has_header and raw_rows) else []
    start_idx = 1 if has_header else 0
    res = SniffResult(
        format_label=format_label,
        encoding=encoding,
        delimiter=delimiter,
        has_header=has_header,
        headers=headers,
        raw_rows=[list(r) for r in raw_rows],
        mapping=dict(mapping),
    )

    def get_cell(row: Sequence[str], key: str) -> str:
        idx = mapping.get(key, -1)
        if 0 <= idx < len(row):
            return row[idx].strip()
        return ""

    seq = 0
    for row_idx in range(start_idx, len(raw_rows)):
        row = raw_rows[row_idx]
        line_no = row_idx + 1
        if not any(cell.strip() for cell in row):
            continue

        raw_name = get_cell(row, "name")
        raw_idx = get_cell(row, "index")
        raw_code = get_cell(row, "code")
        s_n = get_cell(row, "n")
        s_e = get_cell(row, "e")
        s_z = get_cell(row, "z")
        s_b = get_cell(row, "b")
        s_l = get_cell(row, "l")
        s_h = get_cell(row, "h")
        status = get_cell(row, "status")

        # 空坐标占位行识别（如中海达第 2 行 "1,ZK32,,,,,,,,..."）
        if not any((s_n, s_e, s_b, s_l)):
            if raw_name or raw_idx:
                res.skipped_empty.append(raw_name or raw_idx)
            continue

        n_val = _try_float(s_n) if s_n else None
        e_val = _try_float(s_e) if s_e else None
        z_val = _try_float(s_z) if s_z else None
        b_val = _try_angle(s_b) if s_b else None
        l_val = _try_angle(s_l) if s_l else None
        h_val = _try_float(s_h) if s_h else None

        if (n_val is None or e_val is None) and (b_val is None or l_val is None):
            res.errors.append(f"第 {line_no} 行坐标无法解析（点名: {raw_name or raw_idx or '?'}）")
            continue

        if only_fixed and not _is_fixed_solution(status):
            continue

        seq += 1
        idx_no = int(raw_idx) if raw_idx.isdigit() else seq
        name = raw_name or raw_idx or f"P{seq}"

        # 若无高程列则默认 0.0（如 3 列奥维平面坐标文本）
        if z_val is None:
            z_val = h_val if h_val is not None else 0.0

        sn_v = _try_float(get_cell(row, "sigma_n"))
        se_v = _try_float(get_cell(row, "sigma_e"))
        sz_v = _try_float(get_cell(row, "sigma_z"))
        sigma_h = math.hypot(sn_v, se_v) if (sn_v is not None and se_v is not None) else None

        res.points.append(
            RichPoint(
                index_no=idx_no,
                name=name,
                code=raw_code,
                n_north=n_val,
                e_east=e_val,
                z_elev=z_val,
                b_lat=b_val,
                l_lon=l_val,
                h_ellip=h_val,
                solution_status=status,
                sigma_h=sigma_h,
                sigma_z=sz_v,
                line_no=line_no,
            )
        )

    _detect_zone_and_audit(res)
    return res


def sniff_coordinate_text(
    text: str,
    encoding_hint: str = "utf-8",
    source_name: str = "",
    only_fixed: bool = False,
) -> SniffResult:
    """对文本内容执行自动分隔符、表头/无表头指纹识别与全套测绘体检。"""
    delim, raw_rows = _detect_delimiter_and_rows(text)
    if not raw_rows:
        return SniffResult(format_label="空文件", encoding=encoding_hint, delimiter=delim, errors=["文件内容为空"])

    has_header = _is_header_row(raw_rows[0])
    if has_header:
        mapping = _match_mapping_from_headers(raw_rows[0])
        ncols = len(raw_rows[0])
        if "n" in mapping and "e" in mapping and "b" in mapping and "l" in mapping:
            label = f"RTK 全量双坐标表 ({ncols}列, 含平面 N/E/Z 与经纬度 B/L/H)"
        elif "n" in mapping and "e" in mapping:
            label = f"带表头平面坐标表 ({ncols}列)"
        elif "b" in mapping and "l" in mapping:
            label = f"带表头经纬度坐标表 ({ncols}列)"
        else:
            # 表头未能识别出坐标列时，自动回退到数值指纹推断
            mapping, label = _infer_mapping_from_values(raw_rows[1:])
    else:
        mapping, label = _infer_mapping_from_values(raw_rows)

    if source_name and "全量双坐标" in label and len(raw_rows[0]) >= 20:
        label = f"中海达/RTK 全量原始导出表 ({len(raw_rows[0])}列, 双坐标 N/E/Z + B/L/H)"

    return reparse_with_mapping(
        raw_rows,
        has_header=has_header,
        mapping=mapping,
        encoding=encoding_hint,
        delimiter=delim,
        format_label=label,
        only_fixed=only_fixed,
    )


def sniff_coordinate_file(path: str | Path, only_fixed: bool = False) -> SniffResult:
    """自动识别 .csv / .txt / .dat / .xlsx 测绘坐标文件并执行 7 项测绘体检。"""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"文件不存在: {p}")

    if p.suffix.lower() == ".xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
        ws = wb.active
        raw_rows: list[list[str]] = []
        try:
            for row_vals in ws.iter_rows(values_only=True):
                cells = ["" if v is None else str(v).strip() for v in row_vals]
                if any(cells):
                    raw_rows.append(cells)
        finally:
            wb.close()
        if not raw_rows:
            return SniffResult(format_label="空 Excel 工作表", encoding="xlsx", delimiter="xlsx", errors=["工作表为空"])
        has_header = _is_header_row(raw_rows[0])
        if has_header:
            mapping = _match_mapping_from_headers(raw_rows[0])
            label = f"Excel 坐标表 ({len(raw_rows[0])}列)"
        else:
            mapping, label = _infer_mapping_from_values(raw_rows)
        return reparse_with_mapping(
            raw_rows,
            has_header=has_header,
            mapping=mapping,
            encoding="xlsx",
            delimiter="xlsx",
            format_label=label,
            only_fixed=only_fixed,
        )

    raw_bytes = p.read_bytes()
    text, enc = _decode_bytes_with_name(raw_bytes)
    return sniff_coordinate_text(text, encoding_hint=enc, source_name=p.name, only_fixed=only_fixed)
