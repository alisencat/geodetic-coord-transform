"""
Windows 桌面主题自适应与原生沉浸式深色标题栏支持模块。
"""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QWidget


def detect_system_dark_mode(app: QGuiApplication | None = None) -> bool:
    """
    检测当前系统是否处于深色模式。
    优先使用 Qt 6.5+ 原生 colorScheme()，若返回 Unknown 则查询 Windows 注册表 AppsUseLightTheme。
    """
    if app is None:
        app = QGuiApplication.instance()
    if app is not None:
        try:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                return True
            if scheme == Qt.ColorScheme.Light:
                return False
        except Exception:
            pass

    if sys.platform == "win32":
        try:
            import winreg

            key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return int(val) == 0
        except Exception:
            pass
    return False


def apply_win32_titlebar_theme(window: QWidget, dark: bool) -> None:
    """
    调用 Windows DwmSetWindowAttribute 同步原生标题栏深浅色。
    在非 Windows 平台或 offscreen 离屏测试下安全静默返回。
    """
    if sys.platform != "win32":
        return
    try:
        hwnd = int(window.winId())
        if not hwnd:
            return
        value = ctypes.c_int(1 if dark else 0)
        dwmapi = ctypes.windll.dwmapi
        # Windows 11 / Win10 20H1+ 使用 attribute=20，旧版 Win10 使用 19
        for attr in (20, 19):
            res = dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd),
                ctypes.c_uint(attr),
                ctypes.byref(value),
                ctypes.sizeof(value),
            )
            if res == 0:
                break
    except Exception:
        pass
