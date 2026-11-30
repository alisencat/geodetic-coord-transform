"""
坐标转换方案库（TransformScheme）JSON 持久化管理模块。
首次初始化为空目录时，自动生成 4 套中国测绘典型预设方案。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from core import (
    ProjectionParams,
    SevenParam,
    TransformScheme,
    blh_to_xyz,
    gauss_inverse,
    get_ellipsoid,
    get_user_data_dir,
    parse_angle,
    solve_seven_param,
)


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name.strip())
    return cleaned or "unnamed_scheme"


def _build_default_schemes() -> list[TransformScheme]:
    cgcs = get_ellipsoid("CGCS2000")
    wgs = get_ellipsoid("WGS84")
    bj54 = get_ellipsoid("BEIJING54")
    x80 = get_ellipsoid("XIAN80")

    # 使用佛山实测控制点预设示例七参数
    p54_114 = ProjectionParams(ellipsoid=bj54, central_meridian_deg=114.0, zone_width=3)
    foshan_pts = [
        (2562648.399, 390174.958, 70.359, "23:09:33.6274", "112:55:41.2119", 62.536),
        (2564087.502, 406588.270, 3.919, "23:10:24.0367", "113:05:17.8387", -3.190),
        (2548372.373, 380834.111, 41.023, "23:01:47.3305", "112:50:16.8823", 33.123),
        (2549346.443, 391471.634, 15.675, "23:02:21.6048", "112:56:30.1789", 8.226),
    ]
    src_xyz, dst_xyz = [], []
    for x54, y54, h54, b84_s, l84_s, h84 in foshan_pts:
        src_xyz.append(blh_to_xyz(parse_angle(b84_s), parse_angle(l84_s), h84, wgs))
        b54, l54 = gauss_inverse(x54, y54, p54_114)
        dst_xyz.append(blh_to_xyz(b54, l54, h54, bj54))
    foshan_sp, _ = solve_seven_param(src_xyz, dst_xyz, convention="position_vector")

    return [
        TransformScheme(
            name="CGCS2000_经纬度转3度带平面(L0=117)",
            description="国家 2000 经纬度投影至 3° 带 L0=117° 标准高斯平面（假东 500000）",
            src_coord_type="BLH",
            dst_coord_type="XYH",
            src_ellipsoid=cgcs,
            dst_ellipsoid=cgcs,
            dst_projection=ProjectionParams(ellipsoid=cgcs, central_meridian_deg=117.0, zone_width=3),
        ),
        TransformScheme(
            name="CGCS2000_3度带换带(117转120)",
            description="同椭球 3° 带 L0=117° 与 L0=120° 之间平面坐标直接换带",
            src_coord_type="XYH",
            dst_coord_type="XYH",
            src_ellipsoid=cgcs,
            dst_ellipsoid=cgcs,
            src_projection=ProjectionParams(ellipsoid=cgcs, central_meridian_deg=117.0, zone_width=3),
            dst_projection=ProjectionParams(ellipsoid=cgcs, central_meridian_deg=120.0, zone_width=3),
        ),
        TransformScheme(
            name="WGS84转北京54_佛山示例(七参数)",
            description="基于 CooRD MG 2.0 佛山 4 控制点求得的 WGS84 -> 北京54 布尔莎七参数方案",
            src_coord_type="BLH",
            dst_coord_type="XYH",
            src_ellipsoid=wgs,
            dst_ellipsoid=bj54,
            dst_projection=p54_114,
            seven_param=foshan_sp,
        ),
        TransformScheme(
            name="CGCS2000转西安80_模板",
            description="CGCS2000 经纬度转换至西安80 3°带平面坐标模板（使用前请在参数求解页解算七参数）",
            src_coord_type="BLH",
            dst_coord_type="XYH",
            src_ellipsoid=cgcs,
            dst_ellipsoid=x80,
            dst_projection=ProjectionParams(ellipsoid=x80, central_meridian_deg=117.0, zone_width=3),
            seven_param=SevenParam(),
        ),
    ]


class SchemeStore:
    """工程坐标转换方案持久化仓库。"""

    def __init__(self, base_dir: Path | None = None) -> None:
        if base_dir is None:
            base_dir = get_user_data_dir() / "schemes"
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_defaults()

    def _ensure_defaults(self) -> None:
        if not list(self.base_dir.glob("*.json")):
            for scheme in _build_default_schemes():
                self.save_scheme(scheme)

    def list_schemes(self) -> list[TransformScheme]:
        """读取全部已保存方案，按名称排序。"""
        items: list[TransformScheme] = []
        for path in sorted(self.base_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                items.append(TransformScheme.from_dict(data))
            except Exception:
                continue
        return items

    def load_scheme(self, name: str) -> TransformScheme:
        """按方案名称加载方案。"""
        path = self.base_dir / f"{_safe_filename(name)}.json"
        if not path.exists():
            for p in self.base_dir.glob("*.json"):
                data = json.loads(p.read_text(encoding="utf-8"))
                if data.get("name") == name:
                    return TransformScheme.from_dict(data)
            raise FileNotFoundError(f"未找到方案: {name}")
        return TransformScheme.from_dict(json.loads(path.read_text(encoding="utf-8")))

    def save_scheme(self, scheme: TransformScheme) -> Path:
        """保存或覆盖方案 JSON 文件。"""
        path = self.base_dir / f"{_safe_filename(scheme.name)}.json"
        path.write_text(json.dumps(scheme.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def delete_scheme(self, name: str) -> bool:
        """删除指定名称方案。"""
        path = self.base_dir / f"{_safe_filename(name)}.json"
        if path.exists():
            path.unlink()
            return True
        for p in self.base_dir.glob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if data.get("name") == name:
                    p.unlink()
                    return True
            except Exception:
                continue
        return False

    def export_scheme(self, scheme: TransformScheme, target_path: str | Path) -> None:
        """导出方案到外部 JSON 文件。"""
        Path(target_path).write_text(json.dumps(scheme.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    def import_scheme(self, src_path: str | Path) -> TransformScheme:
        """从外部 JSON 文件导入并保存到仓库。"""
        data = json.loads(Path(src_path).read_text(encoding="utf-8"))
        scheme = TransformScheme.from_dict(data)
        self.save_scheme(scheme)
        return scheme
