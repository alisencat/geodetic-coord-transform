"""
高斯-克吕格（Gauss-Kruger）投影正反算、抵偿高程面、收敛角/长度变形与换带计算模块。
严格遵守测绘坐标系约定：X 为北坐标（Northing），Y 为东坐标（Easting）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .ellipsoid import Ellipsoid, get_ellipsoid


D2R = math.pi / 180.0
R2D = 180.0 / math.pi
RAD_TO_ARCSEC = (180.0 * 3600.0) / math.pi


@dataclass(frozen=True)
class ProjectionParams:
    """高斯-克吕格投影参数配置（含抵偿高程面支持）。"""

    ellipsoid: Ellipsoid
    central_meridian_deg: float
    false_easting: float = 500000.0
    false_northing: float = 0.0
    scale_factor: float = 1.0
    zone_width: int = 3
    include_zone_number: bool = False
    projection_height: float = 0.0  # 抵偿高程面/投影面大地高 H0 (m)

    def __post_init__(self) -> None:
        if self.zone_width not in (3, 6):
            raise ValueError(f"分带宽度仅支持 3° 或 6° 带，当前值: {self.zone_width}")
        if self.scale_factor <= 0:
            raise ValueError(f"比例因子 k0 必须大于 0，当前值: {self.scale_factor}")

    def zone_number(self) -> int:
        """由当前中央子午线推算带号。"""
        return calc_zone_from_meridian(self.central_meridian_deg, self.zone_width)

    def effective_ellipsoid(self) -> Ellipsoid:
        """
        返回应用抵偿高程面 H0 后的等效椭球。
        按我国测绘规范，将参考椭球长半轴等扁率扩大至投影面高程：a' = a + H0。
        """
        if abs(self.projection_height) < 1e-12:
            return self.ellipsoid
        return Ellipsoid(
            name=self.ellipsoid.name,
            a=self.ellipsoid.a + self.projection_height,
            rf=self.ellipsoid.rf,
        )

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。"""
        return {
            "ellipsoid": self.ellipsoid.to_dict(),
            "central_meridian_deg": self.central_meridian_deg,
            "false_easting": self.false_easting,
            "false_northing": self.false_northing,
            "scale_factor": self.scale_factor,
            "zone_width": self.zone_width,
            "include_zone_number": self.include_zone_number,
            "projection_height": self.projection_height,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProjectionParams":
        """从字典反序列化。"""
        ell_raw = data.get("ellipsoid", "CGCS2000")
        ell = Ellipsoid.from_dict(ell_raw) if isinstance(ell_raw, dict) else get_ellipsoid(str(ell_raw))
        return cls(
            ellipsoid=ell,
            central_meridian_deg=float(data["central_meridian_deg"]),
            false_easting=float(data.get("false_easting", 500000.0)),
            false_northing=float(data.get("false_northing", 0.0)),
            scale_factor=float(data.get("scale_factor", 1.0)),
            zone_width=int(data.get("zone_width", 3)),
            include_zone_number=bool(data.get("include_zone_number", False)),
            projection_height=float(data.get("projection_height", 0.0)),
        )


def calc_central_meridian(lon_deg: float, zone_width: int = 3) -> tuple[int, float]:
    """
    根据经度推算所属 3° 带或 6° 带的带号及中央子午线。

    - 3° 带：zone = floor((L + 1.5) / 3), L0 = 3 * zone
    - 6° 带：zone = floor(L / 6) + 1, L0 = 6 * zone - 3
    """
    if zone_width == 3:
        zone = int(math.floor((lon_deg + 1.5) / 3.0))
        return zone, 3.0 * zone
    if zone_width == 6:
        zone = int(math.floor(lon_deg / 6.0)) + 1
        return zone, 6.0 * zone - 3.0
    raise ValueError(f"不支持的分带宽度: {zone_width}")


def calc_zone_from_meridian(central_meridian_deg: float, zone_width: int = 3) -> int:
    """根据中央子午线推算标准带号（用于 Y 坐标加带号前缀）。"""
    if zone_width == 3:
        return int(round(central_meridian_deg / 3.0))
    if zone_width == 6:
        return int(round((central_meridian_deg + 3.0) / 6.0))
    raise ValueError(f"不支持的分带宽度: {zone_width}")


def meridian_arc(b_rad: float, ell: Ellipsoid) -> float:
    """计算赤道至纬度 B（弧度）的子午线弧长 X（10 阶展开式）。"""
    e2 = ell.e2
    e4 = e2 * e2
    e6 = e4 * e2
    e8 = e6 * e2
    e10 = e8 * e2

    a0 = 1.0 + 3.0 / 4.0 * e2 + 45.0 / 64.0 * e4 + 175.0 / 256.0 * e6 + 11025.0 / 16384.0 * e8 + 43659.0 / 65536.0 * e10
    b0 = 3.0 / 4.0 * e2 + 15.0 / 16.0 * e4 + 525.0 / 512.0 * e6 + 2205.0 / 2048.0 * e8 + 72765.0 / 65536.0 * e10
    c0 = 15.0 / 64.0 * e4 + 105.0 / 256.0 * e6 + 2205.0 / 4096.0 * e8 + 10395.0 / 16384.0 * e10
    d0 = 35.0 / 512.0 * e6 + 315.0 / 2048.0 * e8 + 31185.0 / 131072.0 * e10
    e0 = 315.0 / 16384.0 * e8 + 3465.0 / 65536.0 * e10
    f0 = 693.0 / 1310720.0 * e10

    return ell.a * (1.0 - e2) * (
        a0 * b_rad
        - b0 / 2.0 * math.sin(2.0 * b_rad)
        + c0 / 4.0 * math.sin(4.0 * b_rad)
        - d0 / 6.0 * math.sin(6.0 * b_rad)
        + e0 / 8.0 * math.sin(8.0 * b_rad)
        - f0 / 10.0 * math.sin(10.0 * b_rad)
    )


def meridian_arc_inverse(x_arc: float, ell: Ellipsoid) -> float:
    """由子午线弧长反算底点纬度 Bf（弧度），采用牛顿迭代收敛至 < 1e-15 rad。"""
    e2 = ell.e2
    b_rad = x_arc / (ell.a * (1.0 - e2))
    for _ in range(30):
        sin_b = math.sin(b_rad)
        m_curv = ell.a * (1.0 - e2) / ((1.0 - e2 * sin_b * sin_b) ** 1.5)
        db = (x_arc - meridian_arc(b_rad, ell)) / m_curv
        b_rad += db
        if abs(db) < 1e-15:
            break
    return b_rad


def _gauss_forward_raw(lat_deg: float, lon_deg: float, central_meridian_deg: float, ell: Ellipsoid) -> tuple[float, float]:
    b_rad = lat_deg * D2R
    l_rad = (lon_deg - central_meridian_deg) * D2R

    sb = math.sin(b_rad)
    cb = math.cos(b_rad)
    t = math.tan(b_rad)
    eta2 = ell.e2_prime * cb * cb
    n_curv = ell.a / math.sqrt(1.0 - ell.e2 * sb * sb)
    x_arc = meridian_arc(b_rad, ell)

    c2 = cb * cb
    c4 = c2 * c2
    c6 = c4 * c2
    c8 = c6 * c2

    l2 = l_rad * l_rad
    l3 = l2 * l_rad
    l4 = l2 * l2
    l5 = l4 * l_rad
    l6 = l4 * l2
    l7 = l6 * l_rad
    l8 = l6 * l2

    t2 = t * t
    t4 = t2 * t2
    t6 = t4 * t2

    x_raw = (
        x_arc
        + n_curv / 2.0 * t * c2 * l2
        + n_curv / 24.0 * t * (5.0 - t2 + 9.0 * eta2 + 4.0 * eta2 * eta2) * c4 * l4
        + n_curv / 720.0 * t * (61.0 - 58.0 * t2 + t4 + 270.0 * eta2 - 330.0 * eta2 * t2) * c6 * l6
        + n_curv / 40320.0 * t * (1385.0 - 3111.0 * t2 + 543.0 * t4 - t6) * c8 * l8
    )
    y_raw = (
        n_curv * cb * l_rad
        + n_curv / 6.0 * (1.0 - t2 + eta2) * c2 * cb * l3
        + n_curv / 120.0 * (5.0 - 18.0 * t2 + t4 + 14.0 * eta2 - 58.0 * eta2 * t2) * c4 * cb * l5
        + n_curv / 5040.0 * (61.0 - 479.0 * t2 + 179.0 * t4 - t6) * c6 * cb * l7
    )
    return x_raw, y_raw


def gauss_forward(lat_deg: float, lon_deg: float, params: ProjectionParams) -> tuple[float, float]:
    """
    高斯-克吕格投影正算：大地经纬度 (B, L) -> 测绘平面坐标 (X_north, Y_east)。
    支持抵偿高程面（projection_height）及带号前缀。
    """
    ell = params.effective_ellipsoid()
    x_raw, y_raw = _gauss_forward_raw(lat_deg, lon_deg, params.central_meridian_deg, ell)

    x_north = x_raw * params.scale_factor + params.false_northing
    y_east = y_raw * params.scale_factor + params.false_easting

    if params.include_zone_number:
        y_east += params.zone_number() * 1_000_000.0

    return x_north, y_east


def gauss_inverse(x_north: float, y_east: float, params: ProjectionParams) -> tuple[float, float]:
    """
    高斯-克吕格投影反算：测绘平面坐标 (X_north, Y_east) -> 大地经纬度 (B, L)（度）。
    """
    ell = params.effective_ellipsoid()
    y_clean = y_east
    if params.include_zone_number and abs(y_clean) >= 1_000_000.0:
        zone = int(y_clean // 1_000_000.0)
        y_clean = y_clean - zone * 1_000_000.0

    x_raw = (x_north - params.false_northing) / params.scale_factor
    y_raw = (y_clean - params.false_easting) / params.scale_factor

    bf = meridian_arc_inverse(x_raw, ell)
    sbf = math.sin(bf)
    cbf = math.cos(bf)
    tf = math.tan(bf)
    tf2 = tf * tf
    tf4 = tf2 * tf2
    eta2 = ell.e2_prime * cbf * cbf
    denom = 1.0 - ell.e2 * sbf * sbf
    nf = ell.a / math.sqrt(denom)
    mf = ell.a * (1.0 - ell.e2) / (denom ** 1.5)

    d = y_raw / nf
    d2 = d * d
    d3 = d2 * d
    d4 = d2 * d2
    d5 = d4 * d
    d6 = d4 * d2

    b_rad = bf - (nf * tf / mf) * (
        d2 / 2.0
        - (5.0 + 3.0 * tf2 + eta2 - 9.0 * eta2 * tf2) * d4 / 24.0
        + (61.0 + 90.0 * tf2 + 45.0 * tf4) * d6 / 720.0
    )
    l_rad = (1.0 / cbf) * (
        d
        - (1.0 + 2.0 * tf2 + eta2) * d3 / 6.0
        + (5.0 + 28.0 * tf2 + 24.0 * tf4 + 6.0 * eta2 + 8.0 * eta2 * tf2) * d5 / 120.0
    )

    lat_deg = b_rad * R2D
    lon_deg = params.central_meridian_deg + l_rad * R2D
    for _ in range(5):
        px, py = _gauss_forward_raw(lat_deg, lon_deg, params.central_meridian_deg, ell)
        dx = x_raw - px
        dy = y_raw - py
        if abs(dx) < 1e-11 and abs(dy) < 1e-11:
            break
        b_cur = lat_deg * D2R
        sb_c = math.sin(b_cur)
        cb_c = math.cos(b_cur)
        denom_c = 1.0 - ell.e2 * sb_c * sb_c
        n_c = ell.a / math.sqrt(denom_c)
        m_c = ell.a * (1.0 - ell.e2) / (denom_c ** 1.5)
        lat_deg += (dx / m_c) * R2D
        lon_deg += (dy / (n_c * cb_c)) * R2D

    return lat_deg, lon_deg


def gauss_zone_transform(
    x_north: float,
    y_east: float,
    src_params: ProjectionParams,
    dst_params: ProjectionParams,
) -> tuple[float, float]:
    """同椭球平面坐标换带计算（如 3° 带 <-> 6° 带，或任意中央子午线切换）。"""
    lat_deg, lon_deg = gauss_inverse(x_north, y_east, src_params)
    return gauss_forward(lat_deg, lon_deg, dst_params)


def calc_convergence_and_scale(
    lat_deg: float,
    lon_deg: float,
    params: ProjectionParams,
    ground_height: float = 0.0,
) -> dict[str, float]:
    """
    计算高斯投影点位的子午线收敛角、投影尺度比与综合长度变形（cm/km）。
    """
    ell = params.effective_ellipsoid()
    b_rad = lat_deg * D2R
    l_rad = (lon_deg - params.central_meridian_deg) * D2R
    sb = math.sin(b_rad)
    cb = math.cos(b_rad)
    t = math.tan(b_rad)
    eta2 = ell.e2_prime * cb * cb
    denom = 1.0 - ell.e2 * sb * sb
    n_curv = ell.a / math.sqrt(denom)
    m_curv = ell.a * (1.0 - ell.e2) / (denom ** 1.5)
    r_mean = math.sqrt(m_curv * n_curv)

    # 子午线收敛角 γ（弧度 -> 角秒）
    l3 = l_rad ** 3
    l5 = l_rad ** 5
    gamma_rad = (
        l_rad * sb
        + (l3 / 3.0) * sb * (cb ** 2) * (1.0 + 3.0 * eta2 + 2.0 * eta2 * eta2)
        + (l5 / 15.0) * sb * (cb ** 4) * (2.0 - t * t)
    )
    _, y_raw = _gauss_forward_raw(lat_deg, lon_deg, params.central_meridian_deg, ell)
    ym = y_raw * params.scale_factor
    proj_scale = params.scale_factor * (1.0 + (ym * ym) / (2.0 * r_mean * r_mean) + (ym ** 4) / (24.0 * (r_mean ** 4)))

    # 综合长度变形 (cm/km)：高程归化至投影面 + 高斯投影伸长
    elev_deform = (params.projection_height - ground_height) / r_mean
    total_deform_cm_km = (elev_deform + (proj_scale - 1.0)) * 1e5

    return {
        "convergence_sec": gamma_rad * RAD_TO_ARCSEC,
        "proj_scale": proj_scale,
        "y_offset_m": ym,
        "deformation_cm_km": total_deform_cm_km,
    }


def calc_compensation_height(
    avg_height_m: float,
    y_offset_m: float,
    ell: Ellipsoid,
    lat_deg: float = 35.0,
) -> float:
    """
    计算推荐的抵偿高程面（投影面大地高 H0）：
    H0 = H_avg - ym^2 / (2 * Rm)
    """
    b_rad = lat_deg * D2R
    denom = 1.0 - ell.e2 * (math.sin(b_rad) ** 2)
    r_mean = ell.a * math.sqrt(1.0 - ell.e2) / denom
    return avg_height_m - (y_offset_m * y_offset_m) / (2.0 * r_mean)
