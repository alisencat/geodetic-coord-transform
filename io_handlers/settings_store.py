"""
软件用户偏好设置持久化模块（主题模式、默认输出选项等）。
"""

from __future__ import annotations

import json
from pathlib import Path

from core.app_paths import get_user_data_dir


VALID_THEMES = ("auto", "light", "dark")


class SettingsStore:
    """用户配置 JSON 持久化管理。"""

    def __init__(self, file_path: Path | None = None) -> None:
        if file_path is None:
            file_path = get_user_data_dir() / "settings.json"
        self.file_path = Path(file_path)
        self.file_path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> dict[str, object]:
        """读取配置字典，不存在或损坏时返回安全默认值。"""
        defaults: dict[str, object] = {"theme_mode": "auto"}
        if not self.file_path.exists():
            return defaults
        try:
            data = json.loads(self.file_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                theme = str(data.get("theme_mode", "auto"))
                if theme not in VALID_THEMES:
                    theme = "auto"
                defaults.update(data)
                defaults["theme_mode"] = theme
        except Exception:
            pass
        return defaults

    def save(self, data: dict[str, object]) -> None:
        """保存配置字典到 JSON。"""
        self.file_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_theme_mode(self) -> str:
        return str(self.load().get("theme_mode", "auto"))

    def set_theme_mode(self, mode: str) -> None:
        if mode not in VALID_THEMES:
            raise ValueError(f"不支持的主题模式: {mode}")
        data = self.load()
        data["theme_mode"] = mode
        self.save(data)
