"""
三维大地坐标与空间直角坐标转换模块（BLH <-> XYZ）、三参数、布尔莎七参数（线性与严密正交）及莫洛金斯基公式。
显式支持位置矢量法（Position Vector / EPSG:9606）与坐标框架法（Coordinate Frame / EPSG:9607）。
采用纯标准库双精度矩阵引擎，零 NumPy 运行时依赖。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Sequence

from .ellipsoid import Ellipsoid
from .linalg_lite import Mat3, invert_3x3, matmul_3x3, solve_least_squares, transpose_3x3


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


def _rx(a: float) -> Mat3:
    c, s = math.cos(a), math.sin(a)
    return ((1.0, 0.0, 0.0), (0.0, c, -s), (0.0, s, c))


def _ry(a: float) -> Mat3:
    c, s = math.cos(a), math.sin(a)
    return ((c, 0.0, s), (0.0, 1.0, 0.0), (-s, 0.0, c))


def _rz(a: float) -> Mat3:
    c, s = math.cos(a), math.sin(a)
    return ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))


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

    def rotation_matrix(self) -> Mat3:
        """
        构造 3x3 旋转矩阵 R。
        - 线性小角矩阵（exact_rotation=False）：R_PV = [[1, -ez, ey], [ez, 1, -ex], [-ey, ex, 1]]；
        - 严密正交矩阵（exact_rotation=True）：R_PV = Rx(ex) @ Ry(ey) @ Rz(ez)（与 PROJ +exact 完全一致）；
        坐标框架法均为对应位置矢量矩阵的转置。
        """
        ex = self.rx * ARCSEC_TO_RAD
        ey = self.ry * ARCSEC_TO_RAD
        ez = self.rz * ARCSEC_TO_RAD
        if self.exact_rotation:
            r_pv = matmul_3x3(matmul_3x3(_rx(ex), _ry(ey)), _rz(ez))
        else:
            r_pv = (
                (1.0, -ez, ey),
                (ez, 1.0, -ex),
                (-ey, ex, 1.0),
            )
        return r_pv if self.convention == "position_vector" else transpose_3x3(r_pv)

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


@lru_cache(maxsize=128)
def _compiled_seven_param(
    param: SevenParam,
) -> tuple[
    tuple[float, float, float, float, float, float, float, float, float],
    tuple[float, float, float, float, float, float, float, float, float],
]:
    """预计算并缓存缩放后的正算 3x3 矩阵与闭式精确反算逆矩阵，消除逐点转换的对象分配开销。"""
    scale = 1.0 + param.m_ppm * 1e-6
    rot = param.rotation_matrix()
    fwd: Mat3 = (
        (scale * rot[0][0], scale * rot[0][1], scale * rot[0][2]),
        (scale * rot[1][0], scale * rot[1][1], scale * rot[1][2]),
        (scale * rot[2][0], scale * rot[2][1], scale * rot[2][2]),
    )
    inv = invert_3x3(fwd)
    f_flat = (
        fwd[0][0], fwd[0][1], fwd[0][2],
        fwd[1][0], fwd[1][1], fwd[1][2],
        fwd[2][0], fwd[2][1], fwd[2][2],
    )
    i_flat = (
        inv[0][0], inv[0][1], inv[0][2],
        inv[1][0], inv[1][1], inv[1][2],
        inv[2][0], inv[2][1], inv[2][2],
    )
    return f_flat, i_flat


@dataclass
class PointResidual3D:
    """三维公共点平差残差。"""

    index: int
    used: bool
    vx: float
    vy: float
    vz: float
    v3d: float


@dataclass
class SolveReport3D:
    """七参数/三参数平差精度报告。"""

    rms_x: float
    rms_y: float
    rms_z: float
    rms_3d: float
    used_count: int
    total_count: int
    residuals: list[PointResidual3D]


def apply_seven_param(x: float, y: float, z: float, param: SevenParam) -> tuple[float, float, float]:
    """应用七参数正算：X_dst = T + (1 + m * 1e-6) * R * X_src。"""
    (f00, f01, f02, f10, f11, f12, f20, f21, f22), _ = _compiled_seven_param(param)
    return (
        param.dx + f00 * x + f01 * y + f02 * z,
        param.dy + f10 * x + f11 * y + f12 * z,
        param.dz + f20 * x + f21 * y + f22 * z,
    )


def apply_seven_param_inverse(x: float, y: float, z: float, param: SevenParam) -> tuple[float, float, float]:
    """应用七参数严格反算（闭式 3x3 逆矩阵 + 一步残差精化，保证亚纳米级可逆闭环）。"""
    (f00, f01, f02, f10, f11, f12, f20, f21, f22), (i00, i01, i02, i10, i11, i12, i20, i21, i22) = _compiled_seven_param(param)
    ux = x - param.dx
    uy = y - param.dy
    uz = z - param.dz
    x0 = i00 * ux + i01 * uy + i02 * uz
    y0 = i10 * ux + i11 * uy + i12 * uz
    z0 = i20 * ux + i21 * uy + i22 * uz
    # 一步迭代精化消除大坐标（~5e6 m）最后 1 ULP 舍入误差
    rx = ux - (f00 * x0 + f01 * y0 + f02 * z0)
    ry = uy - (f10 * x0 + f11 * y0 + f12 * z0)
    rz = uz - (f20 * x0 + f21 * y0 + f22 * z0)
    return (
        x0 + i00 * rx + i01 * ry + i02 * rz,
        y0 + i10 * rx + i11 * ry + i12 * rz,
        z0 + i20 * rx + i21 * ry + i22 * rz,
    )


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
    sb = math.sin(b)
    cb = math.cos(b)
    sl = math.sin(l)
    cl = math.cos(l)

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


def _validate_xyz_pairs(
    src_xyz: Sequence[tuple[float, float, float]],
    dst_xyz: Sequence[tuple[float, float, float]],
) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]]]:
    src_list = [(float(p[0]), float(p[1]), float(p[2])) for p in src_xyz]
    dst_list = [(float(p[0]), float(p[1]), float(p[2])) for p in dst_xyz]
    if len(src_list) != len(dst_list) or len(src_list) == 0:
        raise ValueError("控制点坐标数组必须为同形状的 (N, 3)")
    return src_list, dst_list


def _build_report_3d(
    src_list: Sequence[tuple[float, float, float]],
    dst_list: Sequence[tuple[float, float, float]],
    param: SevenParam,
    mask: list[bool],
) -> SolveReport3D:
    residuals: list[PointResidual3D] = []
    used_sq_x, used_sq_y, used_sq_z = [], [], []
    for idx, (s_pt, d_pt, used) in enumerate(zip(src_list, dst_list, mask)):
        px, py, pz = apply_seven_param(s_pt[0], s_pt[1], s_pt[2], param)
        vx = d_pt[0] - px
        vy = d_pt[1] - py
        vz = d_pt[2] - pz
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
        total_count=len(src_list),
        residuals=residuals,
    )


def solve_three_param(
    src_xyz: Sequence[tuple[float, float, float]],
    dst_xyz: Sequence[tuple[float, float, float]],
    enabled_mask: Sequence[bool] | None = None,
) -> tuple[SevenParam, SolveReport3D]:
    """求解空间平移三参数（至少需要 1 个启用公共点）。"""
    src_list, dst_list = _validate_xyz_pairs(src_xyz, dst_xyz)
    mask = _normalize_mask(len(src_list), enabled_mask)
    idx_used = [i for i, u in enumerate(mask) if u]
    if len(idx_used) < 1:
        raise ValueError("求解三参数至少需要 1 个启用控制点")

    cnt = float(len(idx_used))
    mean_dx = sum(dst_list[i][0] - src_list[i][0] for i in idx_used) / cnt
    mean_dy = sum(dst_list[i][1] - src_list[i][1] for i in idx_used) / cnt
    mean_dz = sum(dst_list[i][2] - src_list[i][2] for i in idx_used) / cnt
    param = SevenParam(dx=mean_dx, dy=mean_dy, dz=mean_dz)
    return param, _build_report_3d(src_list, dst_list, param, mask)


def _refine_seven_param_exact(
    src_used: Sequence[tuple[float, float, float]],
    dst_used: Sequence[tuple[float, float, float]],
    init_param: SevenParam,
) -> SevenParam:
    """使用高斯-牛顿数值雅可比迭代求解严密正交七参数，消除大角度旋转非线性误差。"""
    theta = [
        init_param.dx,
        init_param.dy,
        init_param.dz,
        init_param.rx,
        init_param.ry,
        init_param.rz,
        init_param.m_ppm,
    ]

    def eval_res(th: list[float]) -> list[float]:
        p = SevenParam(
            dx=th[0],
            dy=th[1],
            dz=th[2],
            rx=th[3],
            ry=th[4],
            rz=th[5],
            m_ppm=th[6],
            convention=init_param.convention,
            exact_rotation=True,
        )
        res: list[float] = []
        for s_pt, d_pt in zip(src_used, dst_used):
            px, py, pz = apply_seven_param(s_pt[0], s_pt[1], s_pt[2], p)
            res.extend((d_pt[0] - px, d_pt[1] - py, d_pt[2] - pz))
        return res

    steps = (1e-5, 1e-5, 1e-5, 1e-4, 1e-4, 1e-4, 1e-4)
    for _ in range(15):
        r0 = eval_res(theta)
        m_rows = len(r0)
        # 观测方程 pred(th) = dst => r0 = dst - pred => J_pred * dth = r0，故 -jac = J_pred
        neg_jac = [[0.0] * 7 for _ in range(m_rows)]
        for j in range(7):
            tp = list(theta)
            tp[j] += steps[j]
            r_p = eval_res(tp)
            inv_step = 1.0 / steps[j]
            for i in range(m_rows):
                neg_jac[i][j] = -(r_p[i] - r0[i]) * inv_step
        dth = solve_least_squares(neg_jac, r0)
        for j in range(7):
            theta[j] += dth[j]
        if max(abs(dth[0]), abs(dth[1]), abs(dth[2])) < 1e-9 and max(abs(x) for x in dth[3:]) < 1e-9:
            break

    return SevenParam(
        dx=theta[0],
        dy=theta[1],
        dz=theta[2],
        rx=theta[3],
        ry=theta[4],
        rz=theta[5],
        m_ppm=theta[6],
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

    src_list, dst_list = _validate_xyz_pairs(src_xyz, dst_xyz)
    mask = _normalize_mask(len(src_list), enabled_mask)
    idx_used = [i for i, u in enumerate(mask) if u]
    if len(idx_used) < 3:
        raise ValueError("求解七参数至少需要 3 个启用控制点")

    sgn = 1.0 if convention == "position_vector" else -1.0
    rows_a: list[list[float]] = []
    rows_l: list[float] = []
    for i in idx_used:
        xs, ys, zs = src_list[i]
        xd, yd, zd = dst_list[i]
        rows_a.append([1.0, 0.0, 0.0, 0.0, sgn * zs, -sgn * ys, xs])
        rows_a.append([0.0, 1.0, 0.0, -sgn * zs, 0.0, sgn * xs, ys])
        rows_a.append([0.0, 0.0, 1.0, sgn * ys, -sgn * xs, 0.0, zs])
        rows_l.extend([xd - xs, yd - ys, zd - zs])

    sol = solve_least_squares(rows_a, rows_l)

    dm = sol[6]
    scale = 1.0 + dm
    ex = sol[3] / scale
    ey = sol[4] / scale
    ez = sol[5] / scale

    param = SevenParam(
        dx=sol[0],
        dy=sol[1],
        dz=sol[2],
        rx=ex * RAD_TO_ARCSEC,
        ry=ey * RAD_TO_ARCSEC,
        rz=ez * RAD_TO_ARCSEC,
        m_ppm=dm * 1e6,
        convention=convention,
        exact_rotation=exact_rotation,
    )
    if exact_rotation:
        src_used = [src_list[i] for i in idx_used]
        dst_used = [dst_list[i] for i in idx_used]
        param = _refine_seven_param_exact(src_used, dst_used, param)

    return param, _build_report_3d(src_list, dst_list, param, mask)
