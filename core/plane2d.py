"""
平面四参数相似变换与求解模块（适用于地方独立坐标系/城建坐标系 <-> 标准高斯平面坐标）。
坐标严格约定为 (X_north, Y_east)。采用纯标准库最小二乘引擎，零 NumPy 运行时依赖。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

from .linalg_lite import solve_least_squares


ARCSEC_TO_RAD = math.pi / (180.0 * 3600.0)
RAD_TO_ARCSEC = (180.0 * 3600.0) / math.pi


@dataclass(frozen=True)
class FourParam:
    """
    平面四参数相似变换：
      X_dst = dx + k * (cos(α)*X_src - sin(α)*Y_src)
      Y_dst = dy + k * (sin(α)*X_src + cos(α)*Y_src)
    """

    dx: float = 0.0         # 北向平移 (m)
    dy: float = 0.0         # 东向平移 (m)
    alpha_sec: float = 0.0  # 旋转角 (角秒 ″)
    scale: float = 1.0      # 尺度因子 k

    def to_dict(self) -> dict[str, Any]:
        return {
            "dx": self.dx,
            "dy": self.dy,
            "alpha_sec": self.alpha_sec,
            "scale": self.scale,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FourParam":
        return cls(
            dx=float(data.get("dx", 0.0)),
            dy=float(data.get("dy", 0.0)),
            alpha_sec=float(data.get("alpha_sec", 0.0)),
            scale=float(data.get("scale", 1.0)),
        )


@dataclass
class PointResidual2D:
    """平面控制点残差。"""

    index: int
    used: bool
    vx: float
    vy: float
    vp: float


@dataclass
class SolveReport2D:
    """平面四参数求解精度报告。"""

    rms_x: float
    rms_y: float
    prms: float
    used_count: int
    total_count: int
    residuals: list[PointResidual2D]


def apply_four_param(x_north: float, y_east: float, param: FourParam) -> tuple[float, float]:
    """平面四参数正算。"""
    alpha = param.alpha_sec * ARCSEC_TO_RAD
    c = param.scale * math.cos(alpha)
    d = param.scale * math.sin(alpha)
    x_dst = param.dx + c * x_north - d * y_east
    y_dst = param.dy + d * x_north + c * y_east
    return x_dst, y_dst


def apply_four_param_inverse(x_north: float, y_east: float, param: FourParam) -> tuple[float, float]:
    """平面四参数严格反算。"""
    if abs(param.scale) < 1e-15:
        raise ValueError("尺度因子 scale 接近 0，无法求逆")
    alpha = param.alpha_sec * ARCSEC_TO_RAD
    c = math.cos(alpha) / param.scale
    d = math.sin(alpha) / param.scale
    dx = x_north - param.dx
    dy = y_east - param.dy
    x_src = c * dx + d * dy
    y_src = -d * dx + c * dy
    return x_src, y_src


def solve_four_param(
    src_xy: Sequence[tuple[float, float]],
    dst_xy: Sequence[tuple[float, float]],
    enabled_mask: Sequence[bool] | None = None,
) -> tuple[FourParam, SolveReport2D]:
    """
    最小二乘法求解平面四参数（至少需要 2 个不重合启用控制点）。
    注意：对坐标先做局部中心化以避免大数（300万米北坐标）导致法方程条件数恶化，再还原原始原点平移参数。
    """
    src_list = [(float(p[0]), float(p[1])) for p in src_xy]
    dst_list = [(float(p[0]), float(p[1])) for p in dst_xy]
    if len(src_list) != len(dst_list) or len(src_list) == 0:
        raise ValueError("平面控制点数组必须为同形状的 (N, 2)")

    n = len(src_list)
    if enabled_mask is None:
        mask = [True] * n
    else:
        if len(enabled_mask) != n:
            raise ValueError("enabled_mask 长度与控制点数量不一致")
        mask = [bool(v) for v in enabled_mask]

    idx_used = [i for i, u in enumerate(mask) if u]
    if len(idx_used) < 2:
        raise ValueError("求解平面四参数至少需要 2 个启用控制点")

    # 中心化以提高数值稳定性
    cnt_f = float(len(idx_used))
    s_mean_x = sum(src_list[i][0] for i in idx_used) / cnt_f
    s_mean_y = sum(src_list[i][1] for i in idx_used) / cnt_f
    d_mean_x = sum(dst_list[i][0] for i in idx_used) / cnt_f
    d_mean_y = sum(dst_list[i][1] for i in idx_used) / cnt_f

    rows_a: list[list[float]] = []
    rows_l: list[float] = []
    for i in idx_used:
        xs = src_list[i][0] - s_mean_x
        ys = src_list[i][1] - s_mean_y
        xd = dst_list[i][0] - d_mean_x
        yd = dst_list[i][1] - d_mean_y
        rows_a.append([1.0, 0.0, xs, -ys])
        rows_a.append([0.0, 1.0, ys, xs])
        rows_l.extend([xd, yd])

    tx_c, ty_c, c, d = solve_least_squares(rows_a, rows_l)
    scale = math.hypot(c, d)
    if scale < 1e-12:
        raise ValueError("求解失败：控制点可能退化或共点")
    alpha_rad = math.atan2(d, c)

    # 还原回未中心化的 dx, dy
    dx = d_mean_x + tx_c - (c * s_mean_x - d * s_mean_y)
    dy = d_mean_y + ty_c - (d * s_mean_x + c * s_mean_y)

    param = FourParam(dx=dx, dy=dy, alpha_sec=alpha_rad * RAD_TO_ARCSEC, scale=scale)

    residuals: list[PointResidual2D] = []
    sq_x, sq_y = [], []
    for idx, (sp, dp, used) in enumerate(zip(src_list, dst_list, mask)):
        px, py = apply_four_param(sp[0], sp[1], param)
        vx = dp[0] - px
        vy = dp[1] - py
        vp = math.hypot(vx, vy)
        residuals.append(PointResidual2D(index=idx, used=used, vx=vx, vy=vy, vp=vp))
        if used:
            sq_x.append(vx * vx)
            sq_y.append(vy * vy)

    cnt = len(sq_x)
    rms_x = math.sqrt(sum(sq_x) / cnt)
    rms_y = math.sqrt(sum(sq_y) / cnt)
    prms = math.sqrt(rms_x * rms_x + rms_y * rms_y)
    return param, SolveReport2D(
        rms_x=rms_x,
        rms_y=rms_y,
        prms=prms,
        used_count=cnt,
        total_count=n,
        residuals=residuals,
    )
