"""
组合坐标转换管线模块。
封装完整的转换方案配置（TransformScheme），支持 JSON 持久化与一键单点/批量全链路正反算转换。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .datum3d import (
    SevenParam,
    apply_seven_param,
    apply_seven_param_inverse,
    blh_to_xyz,
    xyz_to_blh,
)
from .ellipsoid import Ellipsoid, get_ellipsoid
from .gauss import ProjectionParams, gauss_forward, gauss_inverse
from .height_fit import HeightFitParam, apply_height_fit
from .plane2d import FourParam, apply_four_param, apply_four_param_inverse


VALID_COORD_TYPES = ("BLH", "XYZ", "XYH")


@dataclass
class TransformScheme:
    """
    坐标转换方案定义。
    坐标分量顺序统一约定：
    - BLH: (纬度 B°, 经度 L°, 大地高 H m)
    - XYZ: (空间直角 X m, Y m, Z m)
    - XYH: (平面北坐标 X m, 平面东坐标 Y m, 高程 H m)
    """

    name: str
    src_coord_type: str
    dst_coord_type: str
    src_ellipsoid: Ellipsoid
    dst_ellipsoid: Ellipsoid
    src_projection: ProjectionParams | None = None
    dst_projection: ProjectionParams | None = None
    seven_param: SevenParam | None = None
    seven_param_inverse: bool = False
    four_param: FourParam | None = None
    four_param_inverse: bool = False
    height_fit: HeightFitParam | None = None
    height_fit_inverse: bool = False
    description: str = ""

    def __post_init__(self) -> None:
        if self.src_coord_type not in VALID_COORD_TYPES:
            raise ValueError(f"不支持的源坐标类型: {self.src_coord_type}")
        if self.dst_coord_type not in VALID_COORD_TYPES:
            raise ValueError(f"不支持的目标坐标类型: {self.dst_coord_type}")
        if self.src_coord_type == "XYH" and self.src_projection is None:
            raise ValueError("源坐标类型为 XYH 时必须提供 src_projection")
        if self.dst_coord_type == "XYH" and self.dst_projection is None:
            raise ValueError("目标坐标类型为 XYH 时必须提供 dst_projection")

    def to_dict(self) -> dict[str, Any]:
        """序列化为可保存为 JSON 的字典。"""
        return {
            "name": self.name,
            "description": self.description,
            "src_coord_type": self.src_coord_type,
            "dst_coord_type": self.dst_coord_type,
            "src_ellipsoid": self.src_ellipsoid.to_dict(),
            "dst_ellipsoid": self.dst_ellipsoid.to_dict(),
            "src_projection": self.src_projection.to_dict() if self.src_projection else None,
            "dst_projection": self.dst_projection.to_dict() if self.dst_projection else None,
            "seven_param": self.seven_param.to_dict() if self.seven_param else None,
            "seven_param_inverse": self.seven_param_inverse,
            "four_param": self.four_param.to_dict() if self.four_param else None,
            "four_param_inverse": self.four_param_inverse,
            "height_fit": self.height_fit.to_dict() if self.height_fit else None,
            "height_fit_inverse": self.height_fit_inverse,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TransformScheme":
        """从字典反序列化构造 TransformScheme。"""
        src_ell_raw = data.get("src_ellipsoid", "CGCS2000")
        dst_ell_raw = data.get("dst_ellipsoid", "CGCS2000")
        src_ell = Ellipsoid.from_dict(src_ell_raw) if isinstance(src_ell_raw, dict) else get_ellipsoid(str(src_ell_raw))
        dst_ell = Ellipsoid.from_dict(dst_ell_raw) if isinstance(dst_ell_raw, dict) else get_ellipsoid(str(dst_ell_raw))
        return cls(
            name=str(data.get("name", "未命名方案")),
            description=str(data.get("description", "")),
            src_coord_type=str(data["src_coord_type"]),
            dst_coord_type=str(data["dst_coord_type"]),
            src_ellipsoid=src_ell,
            dst_ellipsoid=dst_ell,
            src_projection=ProjectionParams.from_dict(data["src_projection"]) if data.get("src_projection") else None,
            dst_projection=ProjectionParams.from_dict(data["dst_projection"]) if data.get("dst_projection") else None,
            seven_param=SevenParam.from_dict(data["seven_param"]) if data.get("seven_param") else None,
            seven_param_inverse=bool(data.get("seven_param_inverse", False)),
            four_param=FourParam.from_dict(data["four_param"]) if data.get("four_param") else None,
            four_param_inverse=bool(data.get("four_param_inverse", False)),
            height_fit=HeightFitParam.from_dict(data["height_fit"]) if data.get("height_fit") else None,
            height_fit_inverse=bool(data.get("height_fit_inverse", False)),
        )


def scheme_needs_datum_warning(scheme: TransformScheme) -> str | None:
    """
    检查是否属于不同基准框架（涉及参心北京54/西安80跨椭球转换）但未配置七/三参数。
    若有潜在数十米级系统偏差风险，返回中文提示文本；否则返回 None。
    """
    s_name = scheme.src_ellipsoid.name
    d_name = scheme.dst_ellipsoid.name
    if s_name == d_name and abs(scheme.src_ellipsoid.a - scheme.dst_ellipsoid.a) < 1e-6:
        return None
    if scheme.seven_param is not None:
        return None
    if {"BEIJING54", "XIAN80"} & {s_name, d_name}:
        return (
            f"提示：{s_name} 与 {d_name} 属于不同大地基准（含参心坐标系），当前未配置七参数/三参数，"
            "直接转换仅按同地心椭球面几何投影，可能存在数十米至百余米偏差！"
        )
    return None


def transform_point(c1: float, c2: float, c3: float, scheme: TransformScheme) -> tuple[float, float, float]:
    """
    按照转换方案执行完整链路单点转换（支持七参数、四参数与高程拟合的正反算严格闭环）。
    """
    # Step 1: 源坐标统一转到源椭球下的 (X, Y, Z) 与 (B, L, H)
    if scheme.src_coord_type == "BLH":
        lat_s, lon_s, h_s = c1, c2, c3
        x_s, y_s, z_s = blh_to_xyz(lat_s, lon_s, h_s, scheme.src_ellipsoid)
    elif scheme.src_coord_type == "XYZ":
        x_s, y_s, z_s = c1, c2, c3
        lat_s, lon_s, h_s = xyz_to_blh(x_s, y_s, z_s, scheme.src_ellipsoid)
    else:  # XYH
        assert scheme.src_projection is not None
        x_proj, y_proj = c1, c2
        h_s = c3
        if scheme.height_fit is not None and scheme.height_fit_inverse:
            h_s = c3 - apply_height_fit(x_proj, y_proj, scheme.height_fit)
        if scheme.four_param is not None and scheme.four_param_inverse:
            x_proj, y_proj = apply_four_param_inverse(x_proj, y_proj, scheme.four_param)
        lat_s, lon_s = gauss_inverse(x_proj, y_proj, scheme.src_projection)
        x_s, y_s, z_s = blh_to_xyz(lat_s, lon_s, h_s, scheme.src_ellipsoid)

    # Step 2: 跨椭球七参数 / 三参数转换
    if scheme.seven_param is not None:
        if scheme.seven_param_inverse:
            x_d, y_d, z_d = apply_seven_param_inverse(x_s, y_s, z_s, scheme.seven_param)
        else:
            x_d, y_d, z_d = apply_seven_param(x_s, y_s, z_s, scheme.seven_param)
        lat_d, lon_d, h_d = xyz_to_blh(x_d, y_d, z_d, scheme.dst_ellipsoid)
    elif scheme.src_ellipsoid == scheme.dst_ellipsoid:
        x_d, y_d, z_d = x_s, y_s, z_s
        lat_d, lon_d, h_d = lat_s, lon_s, h_s
    else:
        x_d, y_d, z_d = x_s, y_s, z_s
        lat_d, lon_d, h_d = xyz_to_blh(x_d, y_d, z_d, scheme.dst_ellipsoid)

    # Step 3: 输出目标坐标
    if scheme.dst_coord_type == "XYZ":
        return x_d, y_d, z_d
    if scheme.dst_coord_type == "BLH":
        return lat_d, lon_d, h_d

    assert scheme.dst_projection is not None
    x_out, y_out = gauss_forward(lat_d, lon_d, scheme.dst_projection)
    if scheme.four_param is not None and not scheme.four_param_inverse:
        x_out, y_out = apply_four_param(x_out, y_out, scheme.four_param)
    h_out = h_d
    if scheme.height_fit is not None and not scheme.height_fit_inverse:
        h_out = h_d + apply_height_fit(x_out, y_out, scheme.height_fit)
    return x_out, y_out, h_out
