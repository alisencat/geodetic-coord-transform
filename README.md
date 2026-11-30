# Geodetic Coordinate Transform（大地测量坐标转换工具 / GeoCoord Pro）

面向中国测绘外业与内业生产的现代化 Windows 桌面端坐标转换软件（基于 `Python 3.12 + PySide6 + NumPy + OpenPyXL`），支持 **CGCS2000、WGS84、西安80、北京54** 及地方独立坐标系之间的高精度单点与批量坐标转换、高斯投影正反算与换带计算、三/四/七参数求解、高程拟合及全国中央子午线速查。

---

## 核心特性

1. **主流基准与自定义椭球**：
   - 原生支持 `CGCS2000`、`WGS84`、`西安80`、`北京54` 四大基准及自定义椭球（$a, 1/f$）。
   - 涉及参心坐标系跨椭球转换且未配置转换参数时，自动触发醒目防错告警。
2. **高精度高斯-克吕格投影与几何分析**：
   - 支持正反算（10 阶子午线弧长展开 + 局部雅可比残差精化，往返角秒误差 $< 10^{-10}\text{″}$，与 `PROJ` 偏差 $< 0.003\text{ mm}$）。
   - 支持 3°/6° 带自动推算、Y 含 8 位带号前缀识别与剥离、任意中央子午线换带、**抵偿高程面（$H_0$）**投影，并实时输出子午线收敛角与综合长度变形（`cm/km`）。
3. **跨椭球与地方坐标系参数求解**：
   - **空间七参数（布尔莎）**：同时支持位置矢量法（`EPSG:9606`）与坐标框架法（`EPSG:9607`），提供标准线性小角与**严密正交矩阵（Exact）**双模式，大角度旋转同样无损求解。
   - **空间三参数**：平移平均与标准莫洛金斯基（Molodensky）大地坐标直转。
   - **平面四参数 & 高程异常拟合**：支持固定差/平面/二次曲面高程拟合，控制点表支持勾选剔除粗差点重算，并导出 Markdown/文本残差报告。
4. **工程级批量数据处理与安全体检**：
   - 支持直接拖拽导入与导出南方 CASS `.dat`、CSV（`UTF-8-SIG`）、TXT 及 Excel（`.xlsx`）。
   - 内置多编码自动探测（`UTF-8` / `GB18030` / `GBK`），并自动检测 `X(北)/Y(东)` 疑似反置及 8 位带号缺失问题。
5. **全国中央子午线速查 & 网图坐标辅助**：
   - 内置 2,275 条覆盖全国各省市区县的 3°/6° 带中央子午线字典，一键检索应用。
   - 支持 `WGS84 / CGCS2000 ↔ GCJ-02（高德/腾讯） ↔ BD-09（百度）` 单点与多行批量可逆互转。
6. **现代桌面体验**：
   - 支持 **跟随系统 / 浅色 / 深色** 三档自适应主题（同步 Windows 原生沉浸式深浅标题栏）与测区转换方案 JSON 持久化管理。

---

## 界面预览

### ① 单点转换与投影参数工作台
![单点转换工作台](docs/images/ui_single.png)

### ② 工程方案库管理
![工程方案库](docs/images/ui_schemes.png)

---

## 目录结构

- `main.py`：程序主入口（支持 `--self-check` 无界面全项精度与万点性能自检）
- `build_release.py`：PyInstaller Windows 绿色独立版打包脚本
- `core/`：核心大地测量算法引擎（`ellipsoid.py`, `angle.py`, `gauss.py`, `datum3d.py`, `plane2d.py`, `height_fit.py`, `web_coords.py`, `pipeline.py`, `app_paths.py`）
- `ui/`：PySide6 图形界面模块（单点转换、批量处理、参数求解、中央子午线与网图坐标、方案库管理、系统主题适配）
- `io_handlers/`：CASS `.dat`/CSV/Excel 表格读写与方案/设置持久化
- `data/`：中国 2,275 条省市区县中央子午线字典（`central_meridian_cn.json`）及预设转换方案模板（`schemes/`）
- `tools/`：辅助脚本（`extract_meridian_table.py` 子午线表提取、`make_icon.py` 矢量图标生成）
- `tests/`：单元测试与离屏 Qt GUI 集成测试套件
- `assets/`：程序多尺寸矢量图标资源

---

## 快速开始

### 1. 安装依赖

```powershell
# 运行桌面端必需依赖
pip install PySide6 numpy openpyxl

# 开发校验与打包可选依赖
pip install pytest pyproj pyinstaller
```

### 2. 启动软件与自检

```powershell
# 启动图形界面
python main.py

# 运行核心算法往返精度与 10,000 点全链路性能自检
python main.py --self-check
```

### 3. 运行单元测试（含离屏 Qt GUI 测试）

```powershell
$env:QT_QPA_PLATFORM="offscreen"
pytest -v tests
```

### 4. 打包 Windows 绿色版

```powershell
python build_release.py
```
