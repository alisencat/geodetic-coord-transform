"""
PyInstaller 绿色独立版打包脚本：
生成精简版 GeoCoordPro_v1.0_Windows_x64 并部署至 90_发布成品\。
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


SRC_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = SRC_ROOT.parent
RELEASE_DIR = PROJECT_ROOT / "90_发布成品" / "GeoCoordPro_v1.0_Windows_x64"
BUILD_WORK = SRC_ROOT / "_build_tmp"
DIST_WORK = SRC_ROOT / "_dist_tmp"

EXCLUDES = [
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuickControls2",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation",
    "PySide6.Qt3DExtras",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtPositioning",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "scipy",
    "pandas",
    "matplotlib",
    "pyproj",
    "pytest",
    "xlrd",
    "tkinter",
    "IPython",
]


def main() -> int:
    icon_script = SRC_ROOT / "tools" / "make_icon.py"
    subprocess.run([sys.executable, str(icon_script)], check=True)

    icon_path = SRC_ROOT / "assets" / "app_icon.ico"
    meridian_json = SRC_ROOT / "data" / "central_meridian_cn.json"
    if not meridian_json.exists():
        raise FileNotFoundError(f"缺少资源文件: {meridian_json}")

    for d in (BUILD_WORK, DIST_WORK):
        if d.exists():
            shutil.rmtree(d)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        "GeoCoordPro",
        "--icon",
        str(icon_path),
        "--distpath",
        str(DIST_WORK),
        "--workpath",
        str(BUILD_WORK),
        "--specpath",
        str(BUILD_WORK),
        "--add-data",
        f"{meridian_json};data",
        "--add-data",
        f"{icon_path};assets",
    ]
    for mod in EXCLUDES:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(SRC_ROOT / "main.py"))

    print("开始执行 PyInstaller 打包...")
    subprocess.run(cmd, check=True)

    built_app = DIST_WORK / "GeoCoordPro"
    if not built_app.exists():
        raise RuntimeError(f"未找到打包产物: {built_app}")

    if RELEASE_DIR.exists():
        shutil.rmtree(RELEASE_DIR)
    RELEASE_DIR.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(built_app, RELEASE_DIR)

    readme = """GeoCoord Pro v1.0（Windows 绿色便携版）
========================================

1. 启动方式
   直接双击 GeoCoordPro.exe 即可运行（无需安装 Python 或其他运行库）。

2. 绿色便携目录说明
   软件运行后会在同级目录自动生成 user_data/ 文件夹，用于保存您的：
   - 自定义测区转换方案（user_data/schemes/*.json）
   - 界面主题偏好设置（user_data/settings.json，默认跟随 Windows 系统深浅色）

3. 核心功能概览
   - 支持四大中国常用基准：CGCS2000 / WGS84 / 西安80 / 北京54（含自定义椭球）
   - 同椭球高斯-克吕格正反算、3°/6°带推算、Y含带号处理、任意换带、抵偿高程面 H0、子午线收敛角与长度变形计算
   - 跨椭球布尔莎七参数（支持位置矢量法/坐标框架法，含线性小角与严密正交 Exact 矩阵）及莫洛金斯基三参数
   - 地方独立/城建坐标系平面四参数求解、高程异常拟合（常数/平面/二次曲面）与公共点残差剔除重算
   - 南方 CASS .dat / CSV / TXT / Excel (.xlsx) 批量导入导出（拖拽导入 + X/Y 反置与带号自动体检）
   - 全国 2,275 条省市区县中央子午线速查 + WGS84/CGCS2000 ↔ GCJ-02 ↔ BD-09 辅助转换

4. 命令行自检（可选）
   在终端执行：GeoCoordPro.exe --self-check
"""
    (RELEASE_DIR / "使用说明.txt").write_text(readme, encoding="utf-8")

    # 清理临时构建目录
    shutil.rmtree(BUILD_WORK, ignore_errors=True)
    shutil.rmtree(DIST_WORK, ignore_errors=True)

    total_bytes = sum(f.stat().st_size for f in RELEASE_DIR.rglob("*") if f.is_file())
    print(f"打包完成！发布目录：{RELEASE_DIR}（总大小：{total_bytes / (1024 * 1024):.1f} MB）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
