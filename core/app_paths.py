"""
应用便携路径与资源定位模块。
统一处理源码运行与 PyInstaller 冻结打包后的只读资源路径及可写用户数据路径。
"""

from __future__ import annotations

import sys
from pathlib import Path


def is_frozen() -> bool:
    """判断当前是否运行于 PyInstaller 冻结打包环境中。"""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def get_app_base_dir() -> Path:
    """返回应用代码根目录（源码态为 20_软件源码，打包态为 exe 所在目录）。"""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def get_resource_path(rel_path: str) -> Path:
    """获取内置只读资源（如 central_meridian_cn.json、图标）的绝对路径。"""
    if is_frozen():
        base = Path(getattr(sys, "_MEIPASS"))
    else:
        base = Path(__file__).resolve().parents[1]
    return base / rel_path


def get_user_data_dir() -> Path:
    """
    获取可写的用户数据目录（保存方案库与软件设置）。
    打包绿色版写入 exe 同级 user_data/ 目录，确保绿色便携不污染系统盘。
    """
    if is_frozen():
        target = Path(sys.executable).resolve().parent / "user_data"
    else:
        target = Path(__file__).resolve().parents[1] / "data"
    target.mkdir(parents=True, exist_ok=True)
    return target
