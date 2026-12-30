"""
高程异常拟合模块（用于大地高 H 与正常高 h 之间局部改正）。
支持常数平移、平面拟合（>=3点）、二次曲面拟合（>=6点），并通过坐标中心化与归一化防止病态矩阵。
采用纯标准库最小二乘引擎，零 NumPy 运行时依赖。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

from .linalg_lite import solve_least_squares


@dataclass(frozen=True)
class HeightFitParam:
    """高程拟合模型参数。"""

    mode: str                 # "constant" | "plane" | "quadratic"
    x0: float                 # 中心化基准 X
    y0: float                 # 中心化基准 Y
    scale_xy: float           # 归一化尺度 (m)
    coeffs: tuple[float, ...] # 拟合多项式系数

    def __post_init__(self) -> None:
        if self.mode not in ("constant", "plane", "quadratic"):
            raise ValueError(f"不支持的高程拟合模式: {self.mode}")
        if self.scale_xy <= 0:
            raise ValueError(f"归一化尺度必须大于 0: {self.scale_xy}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "x0": self.x0,
            "y0": self.y0,
            "scale_xy": self.scale_xy,
            "coeffs": list(self.coeffs),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HeightFitParam":
        return cls(
            mode=str(data["mode"]),
            x0=float(data.get("x0", 0.0)),
            y0=float(data.get("y0", 0.0)),
            scale_xy=float(data.get("scale_xy", 1.0)),
            coeffs=tuple(float(v) for v in data["coeffs"]),
        )


@dataclass
class HeightResidual:
    """高程拟合单点残差。"""

    index: int
    used: bool
    vh: float


@dataclass
class HeightFitReport:
    """高程拟合精度报告。"""

    hrms: float
    used_count: int
    total_count: int
    residuals: list[HeightResidual]


def _design_row(u: float, v: float, mode: str) -> list[float]:
    if mode == "constant":
        return [1.0]
    if mode == "plane":
        return [1.0, u, v]
    if mode == "quadratic":
        return [1.0, u, v, u * u, u * v, v * v]
    raise ValueError(f"不支持的拟合模式: {mode}")


def apply_height_fit(x: float, y: float, param: HeightFitParam) -> float:
    """计算给定平面位置 (X, Y) 处的高程改正值 Δh（目标高程 = 源高程 + Δh）。"""
    u = (x - param.x0) / param.scale_xy
    v = (y - param.y0) / param.scale_xy
    row = _design_row(u, v, param.mode)
    return sum(c * f for c, f in zip(param.coeffs, row))


def solve_height_fit(
    xy_points: Sequence[tuple[float, float]],
    dh_values: Sequence[float],
    mode: str = "plane",
    enabled_mask: Sequence[bool] | None = None,
) -> tuple[HeightFitParam, HeightFitReport]:
    """
    根据公共水准点求解高程拟合参数。
    dh_values 为目标高程与源高程之差 (H_dst - H_src)。
    """
    xy_list = [(float(p[0]), float(p[1])) for p in xy_points]
    dh_list = [float(v) for v in dh_values]
    if len(xy_list) != len(dh_list) or len(xy_list) == 0:
        raise ValueError("xy_points 必须为 (N, 2) 且与 dh_values 长度一致")

    min_pts = {"constant": 1, "plane": 3, "quadratic": 6}
    if mode not in min_pts:
        raise ValueError(f"不支持的高程拟合模式: {mode}")

    n = len(xy_list)
    if enabled_mask is None:
        mask = [True] * n
    else:
        if len(enabled_mask) != n:
            raise ValueError("enabled_mask 长度与点数不一致")
        mask = [bool(v) for v in enabled_mask]

    idx_used = [i for i, u in enumerate(mask) if u]
    if len(idx_used) < min_pts[mode]:
        raise ValueError(f"{mode} 高程拟合至少需要 {min_pts[mode]} 个启用点")

    used_xs = [xy_list[i][0] for i in idx_used]
    used_ys = [xy_list[i][1] for i in idx_used]
    x0 = sum(used_xs) / len(used_xs)
    y0 = sum(used_ys) / len(used_ys)
    span = max(max(used_xs) - min(used_xs), max(used_ys) - min(used_ys), 1.0)

    mat_a = [_design_row((xy_list[i][0] - x0) / span, (xy_list[i][1] - y0) / span, mode) for i in idx_used]
    vec_l = [dh_list[i] for i in idx_used]
    sol = solve_least_squares(mat_a, vec_l)

    param = HeightFitParam(
        mode=mode,
        x0=x0,
        y0=y0,
        scale_xy=span,
        coeffs=tuple(sol),
    )

    residuals: list[HeightResidual] = []
    sq_h = []
    for idx, (pt, dh, used) in enumerate(zip(xy_list, dh_list, mask)):
        pred = apply_height_fit(pt[0], pt[1], param)
        vh = dh - pred
        residuals.append(HeightResidual(index=idx, used=used, vh=vh))
        if used:
            sq_h.append(vh * vh)

    hrms = math.sqrt(sum(sq_h) / len(sq_h))
    return param, HeightFitReport(hrms=hrms, used_count=len(sq_h), total_count=n, residuals=residuals)
