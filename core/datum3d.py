"""
三维大地坐标与空间直角坐标转换模块（BLH <-> XYZ）、三参数、布尔莎七参数（线性与严密正交）及莫洛金斯基公式。
显式支持位置矢量法（Position Vector / EPSG:9606）与坐标框架法（Coordinate Frame / EPSG:9607）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from .ellipsoid import Ellipsoid


D2R = math.pi / 180.0
R2D = 180.0 / math.pi
ARCSEC_TO_RAD = math.pi / (180.0 * 3600.0)
RAD_TO_ARCSEC = (180.0 * 3600.0) / math.pi


def blh_to_xyz(lat_deg: float, lon_deg: float, h: float, ell: Ellipsoid) -> tuple[float, float, float]:
    """大地坐标 (B°, L°, H m) 转空间直角坐标 (X, Y, Z m)。"""
    b = lat_deg * D2R
    l = lon_deg * D2R
    sb = math.sin(b)
    cb = math.cos(b)
    n_curv = ell.a / math.sqrt(1.0 - ell.e2 * sb * sb)
    x = (n_curv + h) * cb * math.cos(l)
    y = (n_curv + h) * cb * math.sin(l)
    z = (n_curv * (1.0 - ell.e2) + h) * sb
    return x, y, z


def xyz_to_blh(x: float, y: float, z: float, ell: Ellipsoid) -> tuple[float, float, float]:
    """空间直角坐标 (X, Y, Z m) 反算大地坐标 (B°, L°, H m)，高精度迭代收敛。"""
    p = math.hypot(x, y)
    l = math.atan2(y, x)
    if p < 1e-12:
        lat = 90.0 if z >= 0 else -90.0
        h = abs(z) - ell.b
        return lat, 0.0, h

    e2 = ell.e2
    b = math.atan2(z, p * (1.0 - e2))
    n_curv = ell.a
    for _ in range(30):
        sb = math.sin(b)
        n_curv = ell.a / math.sqrt(1.0 - e2 * sb * sb)
        b_next = math.atan2(z + n_curv * e2 * sb, p)
        if abs(b_next - b) < 1e-13:
            b = b_next
            break
        b = b_next

    sb = math.sin(b)
    cb = math.cos(b)
    n_curv = ell.a / math.sqrt(1.0 - e2 * sb * sb)
    h = p / cb - n_curv if abs(cb) > 1e-10 else abs(z) / abs(sb) - n_curv * (1.0 - e2)
    return b * R2D, l * R2D, h


def _rx(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=float)


def _ry(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=float)


def _rz(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=float)


@dataclass(frozen=True)
class SevenParam:
    """
    布尔莎（Bursa-Wolf）七参数定义。
    - dx, dy, dz: 平移参数 (m)
    - rx, ry, rz: 旋转参数 (角秒 ″)
    - m_ppm: 尺度变化 (ppm，即 1e-6)
    - convention: "position_vector"（位置矢量法 EPSG:9606）或 "coordinate_frame"（坐标框架法 EPSG:9607）
    - exact_rotation: False 为标准线性化小角矩阵；True 为严密正交旋转矩阵（与 pyproj +exact 一致，大角度无失真）
    """

    dx: float = 0.0
    dy: float = 0.0
    dz: float = 0.0
    rx: float = 0.0
    ry: float = 0.0
    rz: float = 0.0
    m_ppm: float = 0.0
    convention: str = "position_vector"
    exact_rotation: bool = False

    def __post_init__(self) -> None:
        if self.convention not in ("position_vector", "coordinate_frame"):
            raise ValueError(f"不支持的旋转符号约定: {self.convention}")

    def rotation_matrix(self) -> np.ndarray:
        """
        构造旋转矩阵 R。
        - 线性小角矩阵（exact_rotation=False）：R_PV = [[1, -ez, ey], [ez, 1, -ex], [-ey, ex, 1]]；
        - 严密正交矩阵（exact_rotation=True）：R_PV = Rx(ex) @ Ry(ey) @ Rz(ez)（与 PROJ +exact 完全一致）；
        坐标框架法均为对应位置矢量矩阵的转置。
        """
        ex = self.rx * ARCSEC_TO_RAD
        ey = self.ry * ARCSEC_TO_RAD
        ez = self.rz * ARCSEC_TO_RAD
        if self.exact_rotation:
            r_pv = _rx(ex) @ _ry(ey) @ _rz(ez)
        else:
            r_pv = np.array([
                [1.0, -ez, ey],
                [ez, 1.0, -ex],
                [-ey, ex, 1.0],
            ], dtype=float)
        return r_pv if self.convention == "position_vector" else r_pv.T

    def to_dict(self) -> dict[str, Any]:
        return {
            "dx": self.dx,
            "dy": self.dy,
            "dz": self.dz,
            "rx": self.rx,
            "ry": self.ry,
            "rz": self.rz,
            "m_ppm": self.m_ppm,
            "convention": self.convention,
            "exact_rotation": self.exact_rotation,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SevenParam":
        return cls(
            dx=float(data.get("dx", 0.0)),
            dy=float(data.get("dy", 0.0)),
            dz=float(data.get("dz", 0.0)),
            rx=float(data.get("rx", 0.0)),
            ry=float(data.get("ry", 0.0)),
            rz=float(data.get("rz", 0.0)),
            m_ppm=float(data.get("m_ppm", 0.0)),
            convention=str(data.get("convention", "position_vector")),
            exact_rotation=bool(data.get("exact_rotation", False)),
        )


@dataclass
class PointResidual3D:
    """三维转换控制点残差。"""

    index: int
    used: bool
    vx: float
    vy: float
    vz: float
    v3d: float


@dataclass
class SolveReport3D:
    """三参数/七参数平差求解报告。"""

    rms_x: float
    rms_y: float
    rms_z: float
    rms_3d: float
    used_count: int
    total_count: int
    residuals: list[PointResidual3D]


def apply_seven_param(x: float, y: float, z: float, param: SevenParam) -> tuple[float, float, float]:
    """应用七参数正算：X_dst = T + (1 + m * 1e-6) * R * X_src。"""
    scale = 1.0 + param.m_ppm * 1e-6
    rot = param.rotation_matrix()
    vec = np.array([x, y, z], dtype=float)
    t = np.array([param.dx, param.dy, param.dz], dtype=float)
    res = t + scale * (rot @ vec)
    return float(res[0]), float(res[1]), float(res[2])


def apply_seven_param_inverse(x: float, y: float, z: float, param: SevenParam) -> tuple[float, float, float]:
    """应用七参数严格反算（基于矩阵求解，保证正反算完全可逆闭环）。"""
    scale = 1.0 + param.m_ppm * 1e-6
    rot = param.rotation_matrix()
    vec = np.array([x, y, z], dtype=float)
    t = np.array([param.dx, param.dy, param.dz], dtype=float)
    res = np.linalg.solve(scale * rot, vec - t)
    return float(res[0]), float(res[1]), float(res[2])


def molodensky_transform(
    lat_deg: float,
    lon_deg: float,
    h: float,
    src_ell: Ellipsoid,
    dst_ell: Ellipsoid,
    dx: float,
    dy: float,
    dz: float,
) -> tuple[float, float, float]:
    """
    标准莫洛金斯基（Standard Molodensky）三参数大地坐标直转公式：
    无需经 XYZ 中转，直接由平移参数 (ΔX, ΔY, ΔZ) 与椭球差 (Δa, Δf) 求取目标 (B, L, H)。
    """
    b = lat_deg * D2R
    l = lon_deg * D2R
    sb, cb = math.sin(b), math.cos(b)
    sl, cl = math.sin(l), math.cos(l)

    a = src_ell.a
    f = src_ell.f
    e2 = src_ell.e2
    da = dst_ell.a - src_ell.a
    df = dst_ell.f - src_ell.f

    w = math.sqrt(1.0 - e2 * sb * sb)
    rn = a / w
    rm = a * (1.0 - e2) / (w ** 3)
    b_over_a = 1.0 - f
    a_over_b = 1.0 / b_over_a

    db_rad = (
        -dx * sb * cl
        - dy * sb * sl
        + dz * cb
        + da * (rn * e2 * sb * cb) / a
        + df * (rm * a_over_b + rn * b_over_a) * sb * cb
    ) / (rm + h)

    dl_rad = (-dx * sl + dy * cl) / ((rn + h) * cb)

    dh = (
        dx * cb * cl
        + dy * cb * sl
        + dz * sb
        - da * (a / rn)
        + df * b_over_a * rn * sb * sb
    )

    return lat_deg + db_rad * R2D, lon_deg + dl_rad * R2D, h + dh


def _normalize_mask(n: int, enabled_mask: Sequence[bool] | None) -> list[bool]:
    if enabled_mask is None:
        return [True] * n
    if len(enabled_mask) != n:
        raise ValueError(f"enabled_mask 长度 ({len(enabled_mask)}) 与控制点数量 ({n}) 不一致")
    return [bool(x) for x in enabled_mask]


def _build_report_3d(
    src_arr: np.ndarray,
    dst_arr: np.ndarray,
    param: SevenParam,
    mask: list[bool],
) -> SolveReport3D:
    residuals: list[PointResidual3D] = []
    used_sq_x, used_sq_y, used_sq_z = [], [], []
    for idx, (s_pt, d_pt, used) in enumerate(zip(src_arr, dst_arr, mask)):
        px, py, pz = apply_seven_param(float(s_pt[0]), float(s_pt[1]), float(s_pt[2]), param)
        vx = float(d_pt[0]) - px
        vy = float(d_pt[1]) - py
        vz = float(d_pt[2]) - pz
        v3d = math.sqrt(vx * vx + vy * vy + vz * vz)
        residuals.append(PointResidual3D(index=idx, used=used, vx=vx, vy=vy, vz=vz, v3d=v3d))
        if used:
            used_sq_x.append(vx * vx)
            used_sq_y.append(vy * vy)
            used_sq_z.append(vz * vz)

    cnt = len(used_sq_x)
    rms_x = math.sqrt(sum(used_sq_x) / cnt)
    rms_y = math.sqrt(sum(used_sq_y) / cnt)
    rms_z = math.sqrt(sum(used_sq_z) / cnt)
    rms_3d = math.sqrt(rms_x * rms_x + rms_y * rms_y + rms_z * rms_z)
    return SolveReport3D(
        rms_x=rms_x,
        rms_y=rms_y,
        rms_z=rms_z,
        rms_3d=rms_3d,
        used_count=cnt,
        total_count=len(src_arr),
        residuals=residuals,
    )


def solve_three_param(
    src_xyz: Sequence[tuple[float, float, float]],
    dst_xyz: Sequence[tuple[float, float, float]],
    enabled_mask: Sequence[bool] | None = None,
) -> tuple[SevenParam, SolveReport3D]:
    """求解空间平移三参数（至少需要 1 个启用公共点）。"""
    src_arr = np.asarray(src_xyz, dtype=float)
    dst_arr = np.asarray(dst_xyz, dtype=float)
    if src_arr.ndim != 2 or src_arr.shape != dst_arr.shape or src_arr.shape[1] != 3:
        raise ValueError("控制点坐标数组必须为同形状的 (N, 3)")
    mask = _normalize_mask(len(src_arr), enabled_mask)
    idx_used = [i for i, u in enumerate(mask) if u]
    if len(idx_used) < 1:
        raise ValueError("求解三参数至少需要 1 个启用控制点")

    diff = dst_arr[idx_used] - src_arr[idx_used]
    mean_d = np.mean(diff, axis=0)
    param = SevenParam(dx=float(mean_d[0]), dy=float(mean_d[1]), dz=float(mean_d[2]))
    return param, _build_report_3d(src_arr, dst_arr, param, mask)


def _refine_seven_param_exact(
    src_used: np.ndarray,
    dst_used: np.ndarray,
    init_param: SevenParam,
) -> SevenParam:
    """使用高斯-牛顿数值雅可比迭代求解严密正交七参数，消除大角度旋转非线性误差。"""
    theta = np.array([
        init_param.dx,
        init_param.dy,
        init_param.dz,
        init_param.rx,
        init_param.ry,
        init_param.rz,
        init_param.m_ppm,
    ], dtype=float)

    def eval_res(th: np.ndarray) -> np.ndarray:
        p = SevenParam(
            dx=float(th[0]),
            dy=float(th[1]),
            dz=float(th[2]),
            rx=float(th[3]),
            ry=float(th[4]),
            rz=float(th[5]),
            m_ppm=float(th[6]),
            convention=init_param.convention,
            exact_rotation=True,
        )
        scale = 1.0 + p.m_ppm * 1e-6
        rot = p.rotation_matrix()
        t = np.array([p.dx, p.dy, p.dz], dtype=float)
        pred = (scale * (src_used @ rot.T)) + t
        return (dst_used - pred).reshape(-1)

    steps = np.array([1e-5, 1e-5, 1e-5, 1e-4, 1e-4, 1e-4, 1e-4], dtype=float)
    for _ in range(15):
        r0 = eval_res(theta)
        jac = np.zeros((len(r0), 7), dtype=float)
        for j in range(7):
            tp = theta.copy()
            tp[j] += steps[j]
            jac[:, j] = (eval_res(tp) - r0) / steps[j]
        # 观测方程 pred(th) = dst => r0 = dst - pred => J_pred * dth = r0, 而 jac = d(dst-pred)/dth = -J_pred
        dth, _, _, _ = np.linalg.lstsq(-jac, r0, rcond=None)
        theta += dth
        if np.max(np.abs(dth[:3])) < 1e-9 and np.max(np.abs(dth[3:])) < 1e-9:
            break

    return SevenParam(
        dx=float(theta[0]),
        dy=float(theta[1]),
        dz=float(theta[2]),
        rx=float(theta[3]),
        ry=float(theta[4]),
        rz=float(theta[5]),
        m_ppm=float(theta[6]),
        convention=init_param.convention,
        exact_rotation=True,
    )


def solve_seven_param(
    src_xyz: Sequence[tuple[float, float, float]],
    dst_xyz: Sequence[tuple[float, float, float]],
    convention: str = "position_vector",
    enabled_mask: Sequence[bool] | None = None,
    exact_rotation: bool = False,
) -> tuple[SevenParam, SolveReport3D]:
    """
    求解空间布尔莎七参数（至少需要 3 个非共线启用公共点）。
    当 exact_rotation=True 时，以线性解为初值通过高斯-牛顿法精化严密正交旋转矩阵参数。
    """
    if convention not in ("position_vector", "coordinate_frame"):
        raise ValueError(f"不支持的旋转符号约定: {convention}")

    src_arr = np.asarray(src_xyz, dtype=float)
    dst_arr = np.asarray(dst_xyz, dtype=float)
    if src_arr.ndim != 2 or src_arr.shape != dst_arr.shape or src_arr.shape[1] != 3:
        raise ValueError("控制点坐标数组必须为同形状的 (N, 3)")

    mask = _normalize_mask(len(src_arr), enabled_mask)
    idx_used = [i for i, u in enumerate(mask) if u]
    if len(idx_used) < 3:
        raise ValueError("求解七参数至少需要 3 个启用控制点")

    sgn = 1.0 if convention == "position_vector" else -1.0
    rows_a = []
    rows_l = []
    for i in idx_used:
        xs, ys, zs = src_arr[i]
        xd, yd, zd = dst_arr[i]
        rows_a.append([1.0, 0.0, 0.0, 0.0, sgn * zs, -sgn * ys, xs])
        rows_a.append([0.0, 1.0, 0.0, -sgn * zs, 0.0, sgn * xs, ys])
        rows_a.append([0.0, 0.0, 1.0, sgn * ys, -sgn * xs, 0.0, zs])
        rows_l.extend([xd - xs, yd - ys, zd - zs])

    mat_a = np.asarray(rows_a, dtype=float)
    vec_l = np.asarray(rows_l, dtype=float)
    sol, _, _, _ = np.linalg.lstsq(mat_a, vec_l, rcond=None)

    dm = float(sol[6])
    scale = 1.0 + dm
    ex = float(sol[3]) / scale
    ey = float(sol[4]) / scale
    ez = float(sol[5]) / scale

    param = SevenParam(
        dx=float(sol[0]),
        dy=float(sol[1]),
        dz=float(sol[2]),
        rx=ex * RAD_TO_ARCSEC,
        ry=ey * RAD_TO_ARCSEC,
        rz=ez * RAD_TO_ARCSEC,
        m_ppm=dm * 1e6,
        convention=convention,
        exact_rotation=exact_rotation,
    )
    if exact_rotation:
        param = _refine_seven_param_exact(src_arr[idx_used], dst_arr[idx_used], param)

    return param, _build_report_3d(src_arr, dst_arr, param, mask)
