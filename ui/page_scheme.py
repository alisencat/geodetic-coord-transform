"""
工程转换方案库管理页面（预设与自定义测区方案的加载、保存、导入、导出与删除）。
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core import TransformScheme
from io_handlers import SchemeStore

from .widgets import SchemeConfigBar


class PageScheme(QWidget):
    """转换方案库管理页面。"""

    scheme_loaded = Signal(str)

    def __init__(self, store: SchemeStore, scheme_bar: SchemeConfigBar, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.scheme_bar = scheme_bar
        self._schemes: list[TransformScheme] = []
        self._build_ui()
        self.refresh_list()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        grp = QGroupBox("已保存测区坐标转换方案库")
        v = QVBoxLayout(grp)

        self.tbl = QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(["方案名称", "源基准/类型", "目标基准/类型", "附加参数", "说明"])
        self.tbl.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        v.addWidget(self.tbl, 1)

        btns = QHBoxLayout()
        btn_load = QPushButton("加载并应用选中方案")
        btn_save = QPushButton("将当前配置另存为方案")
        btn_save.setProperty("secondary", True)
        btn_imp = QPushButton("导入 JSON...")
        btn_imp.setProperty("secondary", True)
        btn_exp = QPushButton("导出选中 JSON...")
        btn_exp.setProperty("secondary", True)
        btn_del = QPushButton("删除选中")
        btn_del.setProperty("secondary", True)
        btns.addWidget(btn_load)
        btns.addWidget(btn_save)
        btns.addWidget(btn_imp)
        btns.addWidget(btn_exp)
        btns.addStretch(1)
        btns.addWidget(btn_del)
        v.addLayout(btns)
        root.addWidget(grp)

        btn_load.clicked.connect(self.load_selected)
        btn_save.clicked.connect(self.save_current)
        btn_imp.clicked.connect(self._import_json)
        btn_exp.clicked.connect(self._export_json)
        btn_del.clicked.connect(self._delete_selected)

    def refresh_list(self) -> None:
        self._schemes = self.store.list_schemes()
        self.tbl.setRowCount(len(self._schemes))
        for idx, sc in enumerate(self._schemes):
            tags = []
            if sc.seven_param is not None:
                tags.append("七/三参数")
            if sc.four_param is not None:
                tags.append("四参数")
            if sc.height_fit is not None:
                tags.append("高程拟合")
            vals = [
                sc.name,
                f"{sc.src_ellipsoid.name} ({sc.src_coord_type})",
                f"{sc.dst_ellipsoid.name} ({sc.dst_coord_type})",
                " + ".join(tags) if tags else "无",
                sc.description,
            ]
            for c, val in enumerate(vals):
                self.tbl.setItem(idx, c, QTableWidgetItem(val))

    def _current_scheme(self) -> TransformScheme | None:
        row = self.tbl.currentRow()
        if 0 <= row < len(self._schemes):
            return self._schemes[row]
        return None

    def load_selected(self) -> None:
        sc = self._current_scheme()
        if sc is None:
            QMessageBox.information(self, "提示", "请先选中一个方案。")
            return
        self.scheme_bar.load_scheme(sc)
        self.scheme_loaded.emit(sc.name)

    def save_current(self) -> None:
        name, ok = QInputDialog.getText(self, "另存转换方案", "请输入方案名称：")
        if not ok or not name.strip():
            return
        sc = self.scheme_bar.get_scheme(name.strip())
        self.store.save_scheme(sc)
        self.refresh_list()
        self.scheme_loaded.emit(sc.name)

    def _import_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入方案 JSON", "", "JSON (*.json)")
        if path:
            sc = self.store.import_scheme(path)
            self.refresh_list()
            self.scheme_bar.load_scheme(sc)
            self.scheme_loaded.emit(sc.name)

    def _export_json(self) -> None:
        sc = self._current_scheme()
        if sc is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出方案 JSON", f"{sc.name}.json", "JSON (*.json)")
        if path:
            self.store.export_scheme(sc, path)

    def _delete_selected(self) -> None:
        sc = self._current_scheme()
        if sc is None:
            return
        self.store.delete_scheme(sc.name)
        self.refresh_list()
