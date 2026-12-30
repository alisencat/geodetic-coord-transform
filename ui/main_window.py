"""
桌面端主窗口模块：左侧导航 + 共享坐标方案配置栏 + 五大工作台页面 + 跟随系统/手动三档主题切换。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from io_handlers import SchemeStore, SettingsStore

from .page_batch import PageBatch
from .page_field_hub import PageFieldHub
from .page_meridian import PageMeridian
from .page_scheme import PageScheme
from .page_single import PageSingle
from .page_solver import PageSolver
from .styles import DARK_QSS, LIGHT_QSS
from .theme import apply_win32_titlebar_theme, detect_system_dark_mode
from .widgets import SchemeConfigBar


class MainWindow(QMainWindow):
    """测绘坐标转换大师桌面主窗口。"""

    def __init__(
        self,
        scheme_dir: Path | None = None,
        settings_path: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("GeoCoord Pro v2.0 — 测绘坐标转换与外业快转工具（CGCS2000 / 西安80 / 北京54 / WGS84）")
        self.resize(1220, 820)
        self._is_dark = False
        self.store = SchemeStore(scheme_dir)
        self.settings = SettingsStore(settings_path)
        self._theme_mode = self.settings.get_theme_mode()

        self._build_ui()
        self.set_theme_mode(self._theme_mode, persist=False)
        self._connect_system_theme_signal()
        self._update_status_bar()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_h = QHBoxLayout(central)
        main_h.setContentsMargins(0, 0, 0, 0)
        main_h.setSpacing(0)

        # 左侧导航栏
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(214)
        side_v = QVBoxLayout(sidebar)
        side_v.setContentsMargins(10, 14, 10, 14)
        side_v.setSpacing(6)

        title = QLabel("GeoCoord Pro\n测绘坐标转换软件")
        title.setObjectName("AppTitle")
        side_v.addWidget(title)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        nav_labels = [
            "① 单点转换",
            "② 批量文件转换",
            "③ 参数求解与残差",
            "④ 子午线与网图坐标",
            "⑤ 工程方案库",
            "⑥ 外业快转(奥维/CASS)",
        ]
        self.nav_buttons: list[QPushButton] = []
        for idx, text in enumerate(nav_labels):
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setProperty("class", "NavBtn")
            btn.setObjectName(f"NavBtn_{idx}")
            self.nav_group.addButton(btn, idx)
            self.nav_buttons.append(btn)
            side_v.addWidget(btn)
        self.nav_buttons[0].setChecked(True)

        side_v.addStretch(1)
        side_v.addWidget(QLabel("界面主题:"))
        self.cmb_theme = QComboBox()
        self.cmb_theme.addItem("🌗 跟随系统", "auto")
        self.cmb_theme.addItem("☀️ 浅色主题", "light")
        self.cmb_theme.addItem("🌙 深色主题", "dark")
        idx_th = self.cmb_theme.findData(self._theme_mode)
        if idx_th >= 0:
            self.cmb_theme.setCurrentIndex(idx_th)
        side_v.addWidget(self.cmb_theme)
        main_h.addWidget(sidebar)

        # 右侧主工作区
        content_w = QWidget()
        content_v = QVBoxLayout(content_w)
        content_v.setContentsMargins(14, 12, 14, 12)
        content_v.setSpacing(10)

        self.scheme_bar = SchemeConfigBar()
        content_v.addWidget(self.scheme_bar)

        self.stack = QStackedWidget()
        self.page_single = PageSingle(self.scheme_bar)
        self.page_batch = PageBatch(self.scheme_bar)
        self.page_solver = PageSolver(self.scheme_bar)
        self.page_meridian = PageMeridian(self.scheme_bar)
        self.page_scheme = PageScheme(self.store, self.scheme_bar)
        self.page_field_hub = PageFieldHub(self.scheme_bar)

        self.stack.addWidget(self.page_single)
        self.stack.addWidget(self.page_batch)
        self.stack.addWidget(self.page_solver)
        self.stack.addWidget(self.page_meridian)
        self.stack.addWidget(self.page_scheme)
        self.stack.addWidget(self.page_field_hub)
        content_v.addWidget(self.stack, 1)
        main_h.addWidget(content_w, 1)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        self.nav_group.idClicked.connect(self._on_nav_clicked)
        self.cmb_theme.currentIndexChanged.connect(self._on_theme_combo_changed)
        self.scheme_bar.scheme_changed.connect(self._update_status_bar)
        self.page_scheme.scheme_loaded.connect(self._on_scheme_loaded)

    def _connect_system_theme_signal(self) -> None:
        app = QApplication.instance()
        if app is not None:
            try:
                app.styleHints().colorSchemeChanged.connect(self._on_system_color_scheme_changed)
            except Exception:
                pass

    def _on_system_color_scheme_changed(self, _scheme=None) -> None:
        if self._theme_mode == "auto":
            self.apply_theme(detect_system_dark_mode(QApplication.instance()))

    def _on_theme_combo_changed(self) -> None:
        mode = str(self.cmb_theme.currentData())
        self.set_theme_mode(mode, persist=True)

    def set_theme_mode(self, mode: str, persist: bool = True) -> None:
        """设置主题模式：auto（跟随系统）/ light / dark。"""
        if mode not in ("auto", "light", "dark"):
            mode = "auto"
        self._theme_mode = mode
        self.cmb_theme.blockSignals(True)
        idx = self.cmb_theme.findData(mode)
        if idx >= 0:
            self.cmb_theme.setCurrentIndex(idx)
        self.cmb_theme.blockSignals(False)

        if persist:
            self.settings.set_theme_mode(mode)

        if mode == "auto":
            dark = detect_system_dark_mode(QApplication.instance())
        else:
            dark = mode == "dark"
        self.apply_theme(dark)

    def apply_theme(self, dark: bool) -> None:
        self._is_dark = dark
        self.setStyleSheet(DARK_QSS if dark else LIGHT_QSS)
        apply_win32_titlebar_theme(self, dark)

    def _on_nav_clicked(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        self.scheme_bar.setVisible(idx in (0, 1))

    def _on_scheme_loaded(self, name: str) -> None:
        self.status_bar.showMessage(f"已加载方案：{name}", 4000)
        self._update_status_bar()

    def _update_status_bar(self) -> None:
        sc = self.scheme_bar.get_scheme()
        txt = f"当前管线：{sc.src_ellipsoid.name} ({sc.src_coord_type}) → {sc.dst_ellipsoid.name} ({sc.dst_coord_type})"
        if sc.dst_projection:
            h0_str = f", H₀={sc.dst_projection.projection_height:.1f}m" if abs(sc.dst_projection.projection_height) > 1e-6 else ""
            txt += f" | 目标 L₀={sc.dst_projection.central_meridian_deg}° ({sc.dst_projection.zone_width}°带{h0_str})"
        self.status_bar.showMessage(txt)
