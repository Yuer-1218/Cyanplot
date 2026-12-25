"""Seamless PySide6 / PyQt6 / PyQt5 compatibility layer and refined modern studio design system."""

from __future__ import annotations

QT_API = ""

try:
    from PySide6 import QtCore, QtGui, QtWidgets
    from PySide6.QtCore import Signal
    from PySide6.QtGui import QShortcut
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT

    QT_API = "PySide6"
except ImportError:
    try:
        from PyQt6 import QtCore, QtGui, QtWidgets
        from PyQt6.QtCore import pyqtSignal as Signal
        from PyQt6.QtGui import QShortcut
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT

        QT_API = "PyQt6"
    except ImportError:
        from PyQt5 import QtCore, QtGui, QtWidgets
        from PyQt5.QtCore import pyqtSignal as Signal
        from PyQt5.QtWidgets import QShortcut
        from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg, NavigationToolbar2QT

        QT_API = "PyQt5"


def make_shortcut(key_str: str, parent: QtWidgets.QWidget, slot, context=None) -> QShortcut:
    """Create a keyboard shortcut cleanly across PySide6, PyQt6, and PyQt5."""
    sc = QShortcut(QtGui.QKeySequence(key_str), parent)
    if context is not None:
        sc.setContext(context)
    sc.activated.connect(slot)
    return sc


def qt_no_frame():
    return QtWidgets.QFrame.Shape.NoFrame if hasattr(QtWidgets.QFrame, "Shape") else QtWidgets.QFrame.NoFrame


def qt_vline():
    return QtWidgets.QFrame.Shape.VLine if hasattr(QtWidgets.QFrame, "Shape") else QtWidgets.QFrame.VLine


def exec_dialog(dlg: QtWidgets.QDialog) -> int:
    return dlg.exec() if hasattr(dlg, "exec") else dlg.exec_()


def exec_app(app: QtWidgets.QApplication) -> int:
    return app.exec() if hasattr(app, "exec") else app.exec_()


def qt_horiz():
    return QtCore.Qt.Orientation.Horizontal if hasattr(QtCore.Qt, "Orientation") else QtCore.Qt.Horizontal


def qt_align_center():
    return QtCore.Qt.AlignmentFlag.AlignCenter if hasattr(QtCore.Qt, "AlignmentFlag") else QtCore.Qt.AlignCenter


def qt_user_role():
    return QtCore.Qt.ItemDataRole.UserRole if hasattr(QtCore.Qt, "ItemDataRole") else QtCore.Qt.UserRole


def qt_keep_aspect():
    return QtCore.Qt.AspectRatioMode.KeepAspectRatio if hasattr(QtCore.Qt, "AspectRatioMode") else QtCore.Qt.KeepAspectRatio


def qt_smooth_transform():
    return QtCore.Qt.TransformationMode.SmoothTransformation if hasattr(QtCore.Qt, "TransformationMode") else QtCore.Qt.SmoothTransformation


APP_STYLESHEET = """
QWidget {
    font-family: "Microsoft YaHei UI", "PingFang SC", "SF Pro Text", "Helvetica Neue", "Noto Sans CJK SC", "WenQuanYi Micro Hei", sans-serif;
    font-size: 12px;
    color: #0F172A;
}

QMainWindow {
    background-color: #F1F5F9;
}

/* ---------- Top Studio Header Toolbar ---------- */
QToolBar {
    background-color: #FFFFFF;
    border: none;
    border-bottom: 1px solid #E2E8F0;
    spacing: 3px;
    padding: 5px 10px;
}
QToolBar::separator {
    background-color: #E2E8F0;
    width: 1px;
    margin: 5px 6px;
}
QToolButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 5px 10px;
    font-size: 12px;
    font-weight: 500;
    color: #334155;
}
QToolButton:hover {
    background-color: #F1F5F9;
    color: #0F172A;
}
QToolButton:pressed {
    background-color: #E2E8F0;
}
QToolButton:checked {
    background-color: #EFF6FF;
    border: 1px solid #BFDBFE;
    color: #1D4ED8;
    font-weight: 600;
}

/* ---------- Splitters ---------- */
QSplitter::handle {
    background-color: #E2E8F0;
}
QSplitter::handle:horizontal {
    width: 1px;
}
QSplitter::handle:hover {
    background-color: #3B82F6;
}

/* ---------- Workspace & Inspector Tabs ---------- */
QTabWidget::pane {
    border: none;
    background-color: #FFFFFF;
}
QTabBar {
    background-color: #F8FAFC;
}
QTabBar::tab {
    background: transparent;
    color: #64748B;
    padding: 7px 11px;
    margin: 2px 2px 0 2px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 500;
}
QTabBar::tab:hover {
    color: #0F172A;
    background-color: #F1F5F9;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}
QTabBar::tab:selected {
    color: #1D4ED8;
    font-weight: 600;
    background-color: #FFFFFF;
    border-bottom: 2px solid #2563EB;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}

/* ---------- Flat Modern Section GroupBoxes ---------- */
QGroupBox {
    font-weight: 600;
    font-size: 11px;
    color: #475569;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    margin-top: 10px;
    padding: 12px 6px 6px 6px;
    background-color: #FFFFFF;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 5px;
    background-color: #FFFFFF;
    color: #334155;
}

/* ---------- Buttons ---------- */
QPushButton {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 4px 10px;
    color: #1E293B;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #F8FAFC;
    border-color: #94A3B8;
}
QPushButton:pressed {
    background-color: #F1F5F9;
}
QPushButton:disabled {
    background-color: #F8FAFC;
    color: #94A3B8;
    border-color: #E2E8F0;
}
QPushButton:checked {
    background-color: #EFF6FF;
    border-color: #60A5FA;
    color: #1D4ED8;
    font-weight: 600;
}
QPushButton#primaryBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #2563EB;
    font-weight: 600;
    padding: 5px 12px;
}
QPushButton#primaryBtn:hover {
    background-color: #1D4ED8;
    border-color: #1D4ED8;
}
QPushButton#primaryBtn:disabled {
    background-color: #93C5FD;
    border-color: #93C5FD;
    color: #FFFFFF;
}
QPushButton#acceptBtn {
    background-color: #059669;
    color: #FFFFFF;
    border: 1px solid #059669;
    font-weight: 600;
    padding: 4px 11px;
}
QPushButton#acceptBtn:hover {
    background-color: #047857;
}
QPushButton#acceptBtn:disabled {
    background-color: #E2E8F0;
    border-color: #E2E8F0;
    color: #94A3B8;
}
QPushButton#revertBtn {
    background-color: #FFFFFF;
    color: #B91C1C;
    border: 1px solid #FECACA;
    font-weight: 500;
    padding: 4px 10px;
}
QPushButton#revertBtn:hover {
    background-color: #FEF2F2;
    border-color: #F87171;
}
QPushButton#revertBtn:disabled {
    background-color: #F8FAFC;
    color: #CBD5E1;
    border-color: #E2E8F0;
}
QPushButton#ghostBtn {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 3px 8px;
    color: #475569;
}
QPushButton#ghostBtn:hover {
    background-color: #F1F5F9;
    color: #0F172A;
}
QPushButton#ghostBtn:checked {
    background-color: #EFF6FF;
    border-color: #BFDBFE;
    color: #1D4ED8;
}
QPushButton#chipBtn {
    font-size: 11px;
    padding: 2px 9px;
    background-color: #F8FAFC;
    color: #475569;
    border: 1px solid #E2E8F0;
    border-radius: 11px;
}
QPushButton#chipBtn:hover {
    background-color: #EFF6FF;
    border-color: #93C5FD;
    color: #1D4ED8;
}

/* ---------- Inputs, Combos, Spinboxes & Sliders ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 3px 7px;
    min-height: 22px;
    color: #0F172A;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 1px solid #3B82F6;
    background-color: #FFFFFF;
}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {
    background-color: #F8FAFC;
    color: #94A3B8;
}
QComboBox::drop-down {
    border: none;
    width: 18px;
}
QSlider::groove:horizontal {
    height: 4px;
    background: #E2E8F0;
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: #3B82F6;
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: #FFFFFF;
    border: 2px solid #2563EB;
    width: 12px;
    height: 12px;
    margin: -5px 0;
    border-radius: 7px;
}
QSlider::handle:horizontal:hover {
    background: #EFF6FF;
}

/* ---------- Layer Tree ---------- */
QTreeWidget {
    background-color: #FFFFFF;
    border: none;
    outline: none;
    padding: 2px;
}
QTreeWidget::item {
    padding: 4px 4px;
    border-radius: 5px;
}
QTreeWidget::item:hover {
    background-color: #F1F5F9;
}
QTreeWidget::item:selected {
    background-color: #EFF6FF;
    color: #1D4ED8;
    font-weight: 600;
}

/* ---------- Sleek Minimal Scrollbars ---------- */
QScrollBar:vertical {
    background: transparent;
    width: 7px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #CBD5E1;
    border-radius: 3px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: #94A3B8;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QScrollBar:horizontal {
    background: transparent;
    height: 7px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: #CBD5E1;
    border-radius: 3px;
    min-width: 28px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0px;
}

/* ---------- Frames & StatusBar ---------- */
QWidget#centerDesk, QWidget#studioDesk {
    background-color: #ECEFF4;
}
QWidget#dockWrap {
    background-color: transparent;
}
QFrame#panelCard {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
}
QFrame#artboardCard {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-bottom: 2px solid #94A3B8;
    border-radius: 7px;
}
QFrame#agentDock {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-bottom: 2px solid #94A3B8;
    border-radius: 10px;
}
QStatusBar {
    background-color: #FFFFFF;
    border-top: 1px solid #E2E8F0;
    color: #64748B;
    font-size: 11px;
    padding-left: 8px;
}
"""
