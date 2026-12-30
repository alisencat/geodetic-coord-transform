"""
PyInstaller 绿色独立版极致瘦身打包脚本（v2.0）：
1. 排除运行时无用重型库（numpy / PIL / lxml / OpenSSL / 冗余 Qt6 模块）；
2. 构建后执行白名单二次精裁（移除 opengl32sw.dll、QML/Quick/Pdf/非中文翻译包等约 100MB 冗余二进制）；
3. 输出 GeoCoordPro_v2.0_Windows_x64 与纯净发布包 GeoCoordPro_v2.0.0_Windows_x64.zip。
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


SRC_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = SRC_ROOT.parent
RELEASE_DIR = PROJECT_ROOT / "90_发布成品" / "GeoCoordPro_v2.0_Windows_x64"
RELEASE_ZIP = PROJECT_ROOT / "90_发布成品" / "GeoCoordPro_v2.0.0_Windows_x64.zip"
BUILD_WORK = SRC_ROOT / "_build_tmp"
DIST_WORK = SRC_ROOT / "_dist_tmp"

EXCLUDES = [
    # 彻底移除运行时无用的重型科学计算/图像/XML/网络库
    "numpy",
    "scipy",
    "pandas",
    "matplotlib",
    "pyproj",
    "pytest",
    "PIL",
    "Pillow",
    "lxml",
    "yaml",
    "cryptography",
    "ssl",
    "_ssl",
    "charset_normalizer",
    "xlrd",
    "tkinter",
    "IPython",
    # 排除未使用的 PySide6 / Qt6 重型子模块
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
    "PySide6.QtNetwork",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtVirtualKeyboard",
]


def _remove_path(p: Path) -> int:
    """安全删除文件或目录并返回释放的字节数。"""
    if not p.exists():
        return 0
    if p.is_file():
        sz = p.stat().st_size
        p.unlink(missing_ok=True)
        return sz
    sz = sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
    shutil.rmtree(p, ignore_errors=True)
    return sz


def slim_packaged_app(app_dir: Path) -> float:
    """
    构建后二级白名单精裁：
    清理 PyInstaller Qt 钩子自动连带拷入但本软件（纯 QtWidgets 离线桌面端）完全不使用的 DLL/插件/外语包。
    返回释放的 MB 数。
    """
    internal = app_dir / "_internal"
    ps6 = internal / "PySide6"
    freed = 0

    # 1) 移除无用 OpenSSL / 加密库
    for pat in ("libcrypto-*.dll", "libssl-*.dll"):
        for f in internal.glob(pat):
            freed += _remove_path(f)

    if ps6.exists():
        # 2) 移除未使用的 Qt6 重型 DLL（软件 3D 渲染器 / QML / Quick / PDF / 虚拟键盘 / 网络 / OpenGL / SVG）
        unused_globs = (
            "opengl32sw.dll",
            "Qt6Quick*.dll",
            "Qt6Qml*.dll",
            "Qt6Pdf*.dll",
            "Qt6VirtualKeyboard*.dll",
            "Qt6OpenGL*.dll",
            "Qt6Svg*.dll",
            "Qt6Network*.dll",
            "QtNetwork*.pyd",
            "QtOpenGL*.pyd",
            "QtSvg*.pyd",
        )
        for pat in unused_globs:
            for f in ps6.glob(pat):
                freed += _remove_path(f)

        # 3) 翻译包仅保留简体中文（zh_CN），移除其余 30+ 国语言包
        trans_dir = ps6 / "translations"
        if trans_dir.exists():
            for qm in trans_dir.rglob("*.qm"):
                if "zh_cn" not in qm.name.lower():
                    freed += _remove_path(qm)

        # 4) 仅保留必要 Qt 插件（platforms/qwindows.dll, styles, qico/qjpeg），移除冗余插件目录
        plugins_dir = ps6 / "plugins"
        if plugins_dir.exists():
            for sub in ("platforminputcontexts", "qmltooling", "tls", "networkinformation", "iconengines", "generic"):
                freed += _remove_path(plugins_dir / sub)
            img_dir = plugins_dir / "imageformats"
            if img_dir.exists():
                for dll in img_dir.glob("*.dll"):
                    if dll.name.lower() not in ("qico.dll", "qjpeg.dll"):
                        freed += _remove_path(dll)

    return freed / (1024 * 1024)


def _write_user_readme(release_dir: Path) -> None:
    readme = """GeoCoord Pro v2.0（Windows x64 绿色便携精简版）
==================================================

一、软件简介
------------
GeoCoord Pro 是一款面向国内工程测量与外业放样/采点场景的纯离线 Windows 桌面软件，
无需安装 Python 或其他运行环境，解压即可使用，支持跟随 Windows 系统深浅色主题。

二、六大核心功能
----------------
1. ① 单点转换：支持 CGCS2000 / WGS84 / 西安80 / 北京54 及自定义椭球；高斯正反算、
   3°/6° 带号处理、任意换带、抵偿高程面 (H0)、子午线收敛角与长度变形 (cm/km) 实时计算。
2. ② 批量文件转换：支持 .dat / .csv / .txt / .xlsx 拖拽批量转换与 X/Y 反置自动告警。
3. ③ 参数求解与残差：布尔莎七参数（位置矢量法/坐标框架法，支持线性小角与严密正交 Exact）、
   莫洛金斯基三参数、平面四参数、高程异常拟合，支持剔除粗差点重算与导出残差报告。
4. ④ 子午线与网图坐标：内置全国 2,275 条省市区县中央子午线速查，及 WGS84/CGCS2000 ↔
   GCJ-02 ↔ BD-09 单点/批量辅助互转。
5. ⑤ 工程方案库：保存与导入/导出测区 JSON 转换方案，跨项目一键切换。
6. ⑥ 外业快转（奥维 / CASS 11 / 91卫图 / AutoCAD）【v2.0 新增】：
   - 支持直接拖入中海达（Hi-Survey）、南方（工程之星）、华测（LandStar）、SurPad、
     CASS .dat 及奥维 3 列文本，自动探测编码、分隔符、列结构、3°/6°带号与中央子午线 L0；
   - 自动识别双坐标同表（N/E/Z + B/L/H）：导图纸保原手簿工程平面，导卫星图直取原实测经纬度；
   - 严格区分正常高 Z（海拔）与椭球大地高 H，内置 7 项测绘防错体检与一键互换 N/E；
   - 一键同时导出：南方 CASS 11 标准 .dat（GBK无BOM，支持序号+原点名转编码及 6/8 位带号切换）、
     奥维/91卫图/图新地球通用 .kml/.kmz（免配投影，支持 WGS84/GCJ-02）、奥维 3/4 列平面文本、
     AutoCAD 分图层套图 .dxf、GeoJSON 及 RTK 放样回导 CSV。

三、使用注意事项（Windows 10 / 11 必读）
----------------------------------------
1. 必须整包解压后再运行：保持 GeoCoordPro.exe 与同级 _internal 文件夹在一起，切勿单独拷贝 exe。
2. 建议解压到桌面、文档或 D/E/F 盘（避免放在 C:\\Program Files 等受权限保护目录，以便自动保存
   user_data/ 下的个人方案与主题配置）。
3. 首次运行若弹出 Windows SmartScreen“已保护你的电脑”提示，点击“更多信息 → 仍要运行”即可。
4. 命令行自检（可选）：GeoCoordPro.exe --self-check

开源仓库：https://github.com/alisencat/geodetic-coord-transform
"""
    (release_dir / "使用说明_README.txt").write_text(readme, encoding="utf-8")


def _build_release_zip(release_dir: Path, zip_path: Path) -> float:
    """将纯净发布目录压缩为 ZIP（自动排除测试产生的 user_data/），返回 ZIP 大小 MB。"""
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for f in sorted(release_dir.rglob("*")):
            if not f.is_file():
                continue
            rel = f.relative_to(release_dir)
            if rel.parts and rel.parts[0] == "user_data":
                continue
            zf.write(f, arcname=str(Path(release_dir.name) / rel))
    return zip_path.stat().st_size / (1024 * 1024)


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

    print("开始执行 PyInstaller 精简打包...")
    subprocess.run(cmd, check=True)

    built_app = DIST_WORK / "GeoCoordPro"
    if not built_app.exists():
        raise RuntimeError(f"未找到打包产物: {built_app}")

    freed_mb = slim_packaged_app(built_app)
    print(f"构建后白名单精裁完成，额外释放冗余二进制：{freed_mb:.2f} MB")

    if RELEASE_DIR.exists():
        shutil.rmtree(RELEASE_DIR)
    RELEASE_DIR.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(built_app, RELEASE_DIR)

    _write_user_readme(RELEASE_DIR)
    zip_mb = _build_release_zip(RELEASE_DIR, RELEASE_ZIP)

    # 清理临时构建目录
    shutil.rmtree(BUILD_WORK, ignore_errors=True)
    shutil.rmtree(DIST_WORK, ignore_errors=True)

    total_bytes = sum(f.stat().st_size for f in RELEASE_DIR.rglob("*") if f.is_file())
    print(f"打包完成！发布目录：{RELEASE_DIR}（解压总大小：{total_bytes / (1024 * 1024):.2f} MB）")
    print(f"纯净发布包：{RELEASE_ZIP}（ZIP 大小：{zip_mb:.2f} MB）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
