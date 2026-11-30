"""
PySide6 现代桌面端亮/暗双主题样式表定义。
"""

LIGHT_QSS = """
QMainWindow, QWidget {
    background-color: #f4f6f9;
    color: #1f2328;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif;
    font-size: 13px;
}
#Sidebar {
    background-color: #ffffff;
    border-right: 1px solid #d8dee4;
}
#AppTitle {
    font-size: 15px;
    font-weight: 700;
    color: #0969da;
    padding: 8px 6px;
}
QPushButton.NavBtn {
    text-align: left;
    padding: 10px 14px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
    color: #333b44;
    font-weight: 500;
}
QPushButton.NavBtn:hover {
    background-color: #eaeef2;
}
QPushButton.NavBtn:checked {
    background-color: #dff0ff;
    color: #0969da;
    font-weight: 700;
}
QGroupBox {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 8px;
    margin-top: 12px;
    padding: 12px 12px 10px 12px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #0969da;
}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QPlainTextEdit {
    background-color: #ffffff;
    border: 1px solid #cfd7df;
    border-radius: 5px;
    padding: 5px 8px;
    color: #1f2328;
}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {
    border: 1px solid #0969da;
}
QPushButton {
    background-color: #0969da;
    color: #ffffff;
    border: none;
    border-radius: 5px;
    padding: 6px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #0755b3;
}
QPushButton[secondary="true"] {
    background-color: #ffffff;
    color: #24292f;
    border: 1px solid #cfd7df;
}
QPushButton[secondary="true"]:hover {
    background-color: #f3f4f6;
}
QTableWidget {
    background-color: #ffffff;
    alternate-background-color: #f8fafc;
    border: 1px solid #d0d7de;
    border-radius: 6px;
    gridline-color: #e6ebf1;
}
QHeaderView::section {
    background-color: #f0f3f6;
    color: #24292f;
    border: none;
    border-bottom: 1px solid #d0d7de;
    border-right: 1px solid #e6ebf1;
    padding: 6px 8px;
    font-weight: 600;
}
QTabWidget::pane {
    border: 1px solid #d0d7de;
    border-radius: 6px;
    background-color: #ffffff;
}
QTabBar::tab {
    background-color: #eaeef2;
    padding: 7px 16px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 3px;
}
QTabBar::tab:selected {
    background-color: #0969da;
    color: #ffffff;
    font-weight: 600;
}
QStatusBar {
    background-color: #ffffff;
    border-top: 1px solid #d8dee4;
    color: #57606a;
}
"""

DARK_QSS = """
QMainWindow, QWidget {
    background-color: #161b22;
    color: #e6edf3;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif;
    font-size: 13px;
}
#Sidebar {
    background-color: #0d1117;
    border-right: 1px solid #30363d;
}
#AppTitle {
    font-size: 15px;
    font-weight: 700;
    color: #58a6ff;
    padding: 8px 6px;
}
QPushButton.NavBtn {
    text-align: left;
    padding: 10px 14px;
    border: none;
    border-radius: 6px;
    background-color: transparent;
    color: #c9d1d9;
    font-weight: 500;
}
QPushButton.NavBtn:hover {
    background-color: #21262d;
}
QPushButton.NavBtn:checked {
    background-color: #1f3a5f;
    color: #79c0ff;
    font-weight: 700;
}
QGroupBox {
    background-color: #1c2128;
    border: 1px solid #30363d;
    border-radius: 8px;
    margin-top: 12px;
    padding: 12px 12px 10px 12px;
    font-weight: 600;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #58a6ff;
}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox, QPlainTextEdit {
    background-color: #0d1117;
    border: 1px solid #30363d;
    border-radius: 5px;
    padding: 5px 8px;
    color: #e6edf3;
}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {
    border: 1px solid #58a6ff;
}
QPushButton {
    background-color: #1f6feb;
    color: #ffffff;
    border: none;
    border-radius: 5px;
    padding: 6px 14px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #388bfd;
}
QPushButton[secondary="true"] {
    background-color: #21262d;
    color: #e6edf3;
    border: 1px solid #30363d;
}
QPushButton[secondary="true"]:hover {
    background-color: #30363d;
}
QTableWidget {
    background-color: #0d1117;
    alternate-background-color: #161b22;
    border: 1px solid #30363d;
    border-radius: 6px;
    gridline-color: #21262d;
    color: #e6edf3;
}
QHeaderView::section {
    background-color: #21262d;
    color: #e6edf3;
    border: none;
    border-bottom: 1px solid #30363d;
    border-right: 1px solid #30363d;
    padding: 6px 8px;
    font-weight: 600;
}
QTabWidget::pane {
    border: 1px solid #30363d;
    border-radius: 6px;
    background-color: #1c2128;
}
QTabBar::tab {
    background-color: #21262d;
    color: #c9d1d9;
    padding: 7px 16px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 3px;
}
QTabBar::tab:selected {
    background-color: #1f6feb;
    color: #ffffff;
    font-weight: 600;
}
QStatusBar {
    background-color: #0d1117;
    border-top: 1px solid #30363d;
    color: #8b949e;
}
"""
