"""Classic gray desktop theme (Windows-2000 / early process-simulator look)."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

GRAY = "#d4d0c8"        # classic button-face gray
GRAY_LIGHT = "#e4e1db"
GRAY_DARK = "#808080"
SHADOW = "#404040"
NAVY = "#0a246a"        # classic selection / title blue
WHITE = "#ffffff"

STYLESHEET = f"""
QMainWindow, QDialog {{ background: {GRAY}; }}
QGroupBox {{
    border: 1px solid {GRAY_DARK};
    border-radius: 0px;
    margin-top: 9px;
    padding: 6px 6px 4px 6px;
    font-weight: bold;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 3px;
}}
QTabWidget::pane {{ border: 1px solid {GRAY_DARK}; top: -1px; background: {GRAY}; }}
QTabBar::tab {{
    background: {GRAY}; border: 1px solid {GRAY_DARK}; border-bottom: none;
    padding: 3px 10px; margin-right: 1px;
}}
QTabBar::tab:selected {{ background: {GRAY_LIGHT}; font-weight: bold; }}
QTabBar::tab:!selected {{ margin-top: 2px; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    border: 1px solid {GRAY_DARK}; border-radius: 0px; padding: 1px 3px;
    background: {WHITE}; min-height: 18px;
}}
QLineEdit:read-only {{ background: {GRAY_LIGHT}; }}
QLineEdit[invalid="true"] {{ background: #ffd8d8; }}
QPushButton {{
    border: 1px solid {SHADOW}; border-radius: 0px; padding: 3px 12px;
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #f0eee9, stop:1 {GRAY});
    min-width: 64px;
}}
QPushButton:pressed {{ background: #bfbbb2; }}
QPushButton:disabled {{ color: {GRAY_DARK}; }}
QToolBar {{ background: {GRAY}; border-bottom: 1px solid {GRAY_DARK}; spacing: 3px; }}
QToolButton {{ border: 1px solid transparent; padding: 2px 4px; }}
QToolButton:hover {{ border: 1px solid {GRAY_DARK}; background: {GRAY_LIGHT}; }}
QToolButton:pressed {{ background: #bfbbb2; }}
QHeaderView::section {{
    background: {GRAY}; border: 1px solid {GRAY_DARK}; border-left: none;
    border-top: none; padding: 2px 4px;
}}
QTableWidget {{ gridline-color: #b8b4ac; background: {WHITE}; border: 1px solid {GRAY_DARK}; }}
QPlainTextEdit {{ background: {WHITE}; border: 1px solid {GRAY_DARK};
                  font-family: "DejaVu Sans Mono", "Consolas", monospace; }}
QStatusBar {{ border-top: 1px solid {GRAY_DARK}; }}
QStatusBar QLabel {{ border: 1px solid {GRAY_DARK}; padding: 0 6px; background: {GRAY}; }}
QDockWidget::title {{ background: {NAVY}; color: white; padding: 2px 6px; }}
QSplitter::handle {{ background: {GRAY}; }}
QLabel#hint {{ color: #404040; font-style: italic; }}
QLabel#warn {{ color: #a00000; }}
"""


def apply(app: QApplication):
    app.setStyle("Fusion")
    pal = QPalette()
    c = QColor
    pal.setColor(QPalette.Window, c(GRAY))
    pal.setColor(QPalette.WindowText, c("#000000"))
    pal.setColor(QPalette.Base, c(WHITE))
    pal.setColor(QPalette.AlternateBase, c("#f2f0ec"))
    pal.setColor(QPalette.Text, c("#000000"))
    pal.setColor(QPalette.Button, c(GRAY))
    pal.setColor(QPalette.ButtonText, c("#000000"))
    pal.setColor(QPalette.Highlight, c(NAVY))
    pal.setColor(QPalette.HighlightedText, c(WHITE))
    pal.setColor(QPalette.ToolTipBase, c("#ffffe1"))
    pal.setColor(QPalette.ToolTipText, c("#000000"))
    pal.setColor(QPalette.Light, c(WHITE))
    pal.setColor(QPalette.Midlight, c(GRAY_LIGHT))
    pal.setColor(QPalette.Mid, c(GRAY_DARK))
    pal.setColor(QPalette.Dark, c(GRAY_DARK))
    pal.setColor(QPalette.Shadow, c(SHADOW))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, c(GRAY_DARK))
    app.setPalette(pal)
    f = QFont("DejaVu Sans", 9)
    app.setFont(f)
    app.setStyleSheet(STYLESHEET)
