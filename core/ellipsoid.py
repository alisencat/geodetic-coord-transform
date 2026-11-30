"""
椭球基准定义模块。
聚焦中国测绘常用四大基准（CGCS2000、WGS84、西安80、北京54）及自定义椭球。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Ellipsoid:
    """参考椭球参数定义。"""

    name: str
    a: float   # 长半轴 (m)
    rf: float  # 扁率倒数 (1/f)

    def __post_init__(self) -> None:
        if self.a <= 0:
            raise ValueError(f"椭球长半轴 a 必须大于 0，当前值: {self.a}")
        if self.rf <= 1.0:
            raise ValueError(f"椭球扁率倒数 1/f 必须大于 1，当前值: {self.rf}")

    @property
    def f(self) -> float:
        """扁率 f = 1 / (1/f)。"""
        return 1.0 / self.rf

    @property
    def b(self) -> float:
        """短半轴 b = a * (1 - f)。"""
        return self.a * (1.0 - self.f)

    @property
    def e2(self) -> float:
        """第一偏心率平方 e² = f * (2 - f)。"""
        f = self.f
        return f * (2.0 - f)

    @property
    def e2_prime(self) -> float:
        """第二偏心率平方 e'² = e² / (1 - e²)。"""
        e2 = self.e2
        return e2 / (1.0 - e2)

    @classmethod
    def custom(cls, name: str, a: float, rf: float) -> "Ellipsoid":
        """构造自定义椭球。"""
        return cls(name=name.strip() or "Custom", a=float(a), rf=float(rf))

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。"""
        return {"name": self.name, "a": self.a, "rf": self.rf}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Ellipsoid":
        """从字典反序列化。"""
        name = str(data.get("name", "CGCS2000"))
        if "a" in data and "rf" in data:
            return cls(name=name, a=float(data["a"]), rf=float(data["rf"]))
        return get_ellipsoid(name)


ELLIPSOIDS: dict[str, Ellipsoid] = {
    "CGCS2000": Ellipsoid(name="CGCS2000", a=6378137.0, rf=298.257222101),
    "WGS84": Ellipsoid(name="WGS84", a=6378137.0, rf=298.257223563),
    "XIAN80": Ellipsoid(name="XIAN80", a=6378140.0, rf=298.257),
    "BEIJING54": Ellipsoid(name="BEIJING54", a=6378245.0, rf=298.3),
}

_ALIASES: dict[str, str] = {
    "CGCS2000": "CGCS2000",
    "2000": "CGCS2000",
    "国家2000": "CGCS2000",
    "WGS84": "WGS84",
    "WGS-84": "WGS84",
    "XIAN80": "XIAN80",
    "西安80": "XIAN80",
    "国家80": "XIAN80",
    "80": "XIAN80",
    "BEIJING54": "BEIJING54",
    "北京54": "BEIJING54",
    "54": "BEIJING54",
}


def get_ellipsoid(name: str) -> Ellipsoid:
    """根据标准名称或中文别名获取预置椭球对象。"""
    key = _ALIASES.get(name.strip().upper(), _ALIASES.get(name.strip(), ""))
    if key in ELLIPSOIDS:
        return ELLIPSOIDS[key]
    raise KeyError(f"未找到预置椭球: {name}，可用选项: {list(ELLIPSOIDS.keys())}")
