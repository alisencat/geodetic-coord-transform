"""
经纬度角度解析与格式化模块。
支持小数度、度分秒（°′″ / : / 空格）、带 N/S/E/W 前后缀及负号输入。
"""

from __future__ import annotations

import math
import re


_NUM_RE = re.compile(r"^[-+]?(?:\d+(?:\.\d*)?|\.\d+)$")


def parse_angle(value: float | int | str) -> float:
    """
    将多种格式的经纬度字符串或数值解析为十进制度（Decimal Degrees）。

    支持格式：
    - 数值：31.234567, -118.5
    - 小数度字符串："31.234567", "N31.234567", "118.3456E", "31.5S"
    - 度分秒："31°14′04.4″", "31:14:04.4", "31 14 04.4", "-0°30′00″"
    """
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        val = float(value)
        if not math.isfinite(val):
            raise ValueError(f"角度值不是有限实数: {value}")
        return val

    if value is None:
        raise ValueError("角度输入为空")

    s = str(value).strip()
    if not s:
        raise ValueError("角度输入为空字符串")

    sign = 1.0
    m = re.match(r"^([NSEWnsew])\s*(.+)$", s)
    if m:
        if m.group(1) in "SWsw":
            sign = -1.0
        s = m.group(2).strip()
    else:
        m = re.match(r"^(.+?)\s*([NSEWnsew])$", s)
        if m:
            if m.group(2) in "SWsw":
                sign = -1.0
            s = m.group(1).strip()

    if s.startswith("-"):
        sign *= -1.0
        s = s[1:].strip()
    elif s.startswith("+"):
        s = s[1:].strip()

    if not s:
        raise ValueError(f"无法解析的角度输入: {value}")

    if _NUM_RE.match(s):
        return sign * float(s)

    # 统一将各种度分秒符号和冒号为空格拆分
    cleaned = re.sub(r"[°º˚′″'\"`´‘’“”：:]", " ", s).strip()
    parts = cleaned.split()
    if not parts or len(parts) > 3:
        raise ValueError(f"无法解析的角度格式: {value}")

    try:
        nums = [float(p) for p in parts]
    except ValueError as exc:
        raise ValueError(f"角度中包含非法数字: {value}") from exc

    if any(not math.isfinite(x) or x < 0 for x in nums):
        raise ValueError(f"度分秒分量存在非法负值或非有限数: {value}")

    deg = nums[0]
    minute = nums[1] if len(nums) >= 2 else 0.0
    sec = nums[2] if len(nums) >= 3 else 0.0
    if minute >= 60.0 or sec >= 60.0:
        raise ValueError(f"分或秒超出 [0, 60) 范围: {value}")

    return sign * (deg + minute / 60.0 + sec / 3600.0)


def format_dms(deg: float, sec_decimals: int = 4) -> str:
    """
    将十进制度格式化为标准度分秒字符串（如 31°14′04.4000″）。
    正确处理 60 秒进位与 -0° 负号保留。
    """
    if not math.isfinite(deg):
        raise ValueError(f"角度值无效: {deg}")

    neg = deg < 0
    v = abs(deg)
    d = int(math.floor(v + 1e-12))
    rem_min = (v - d) * 60.0
    m = int(math.floor(rem_min + 1e-12))
    s = (rem_min - m) * 60.0

    factor = 10 ** sec_decimals
    s = round(s * factor) / factor
    if s >= 60.0:
        s = 0.0
        m += 1
    if m >= 60:
        m = 0
        d += 1

    # 若四舍五入后全为 0，则不输出负号
    prefix = "-" if (neg and (d != 0 or m != 0 or s != 0.0)) else ""
    sec_str = f"{s:0{2 + (1 + sec_decimals if sec_decimals > 0 else 0)}.{sec_decimals}f}"
    return f"{prefix}{d}°{m:02d}′{sec_str}″"


def format_dd(deg: float, decimals: int = 8) -> str:
    """将十进制度格式化为固定小数位字符串。"""
    if not math.isfinite(deg):
        raise ValueError(f"角度值无效: {deg}")
    return f"{deg:.{decimals}f}"
