"""Pytest GUI regression tests (offscreen Qt) for Undo/Redo, Unsaved Close Prompts, and Inspector Layout."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from pubfig.gallery import build_sample
from pubfig.gui.main_window import PubFigMainWindow
from pubfig.gui.qt_compat import QtWidgets
from pubfig.schema import PlotSpec


@pytest.fixture(scope="module")
def qapp():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    return app


def test_gui_undo_redo_restores_fontsize(qapp, tmp_path: Path) -> None:
    """Regression for Bug 4: changing label fontsize 9.0 -> 9.5 and clicking Undo MUST restore 9.0 in both spec and inspector spinbox."""
    spec_path = tmp_path / "undo_case.plot.json"
    spec = build_sample("ieee_line_inset")
    spec.style.label_fontsize = 9.0
    spec.save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        tab = win.current_plot_tab()
        assert tab is not None
        assert tab.current_spec.style.label_fontsize == pytest.approx(9.0)
        assert win.inspector.lbl_size_spin.value() == pytest.approx(9.0)

        # Change fontsize 9.0 -> 9.5 through the real inspector spinbox
        win.inspector.lbl_size_spin.setValue(9.5)
        qapp.processEvents()
        assert tab.current_spec.style.label_fontsize == pytest.approx(9.5)
        assert tab.has_unaccepted_changes is True

        # Undo MUST restore 9.0 in both PlotSpec AND UI spinbox!
        win.do_undo()
        qapp.processEvents()
        assert tab.current_spec.style.label_fontsize == pytest.approx(9.0)
        assert win.inspector.lbl_size_spin.value() == pytest.approx(9.0)
        assert tab.has_unaccepted_changes is False

        # Redo MUST restore 9.5 in both PlotSpec AND UI spinbox!
        win.do_redo()
        qapp.processEvents()
        assert tab.current_spec.style.label_fontsize == pytest.approx(9.5)
        assert win.inspector.lbl_size_spin.value() == pytest.approx(9.5)

        # Clean up dirty state so close doesn't prompt
        tab.discard_and_revert()
    finally:
        win.close()


def test_gui_unsaved_close_prompts_for_tab_and_window(qapp, tmp_path: Path, monkeypatch) -> None:
    """Regression for Bug 2: closing an unsaved tab or main window MUST prompt Save/Discard/Cancel and honor each choice."""
    spec_path = tmp_path / "close_prompt.plot.json"
    spec = build_sample("ieee_line_inset")
    spec.style.label_fontsize = 9.0
    spec.save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    sb = QtWidgets.QMessageBox.StandardButton if hasattr(QtWidgets.QMessageBox, "StandardButton") else QtWidgets.QMessageBox

    try:
        tab = win.current_plot_tab()
        assert tab is not None
        win.inspector.lbl_size_spin.setValue(10.5)
        qapp.processEvents()
        assert tab.has_unaccepted_changes is True

        # 1. Cancel closing tab -> tab MUST stay open!
        prompted = []

        def _mock_cancel(*args, **kwargs):
            prompted.append("tab_cancel")
            return sb.Cancel

        monkeypatch.setattr(QtWidgets.QMessageBox, "question", _mock_cancel)
        win._close_tab(0)
        assert prompted == ["tab_cancel"]
        assert win.tabs.count() == 1

        # 2. Cancel closing main window -> window close MUST be ignored!
        def _mock_win_cancel(*args, **kwargs):
            prompted.append("win_cancel")
            return sb.Cancel

        monkeypatch.setattr(QtWidgets.QMessageBox, "question", _mock_win_cancel)
        closed = win.close()
        assert closed is False
        assert "win_cancel" in prompted

        # 3. Save on window close -> saves 10.5 to disk and closes cleanly!
        def _mock_win_save(*args, **kwargs):
            prompted.append("win_save")
            return sb.Save

        monkeypatch.setattr(QtWidgets.QMessageBox, "question", _mock_win_save)
        closed = win.close()
        assert closed is True
        assert PlotSpec.load(spec_path).style.label_fontsize == pytest.approx(10.5)
    finally:
        if win.isVisible():
            for i in range(win.tabs.count()):
                w = win.tabs.widget(i)
                if hasattr(w, "discard_and_revert"):
                    w.discard_and_revert()
            win.close()


def test_gui_inspector_layout_no_horizontal_clipping_at_default_size(qapp, tmp_path: Path) -> None:
    """Regression for Bug 5: at default 1380x840 window size, all 4 inspector tabs must fit inside viewport without horizontal clipping."""
    spec_path = tmp_path / "layout_check.plot.json"
    build_sample("ieee_line_inset").save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        win.show()
        qapp.processEvents()
        assert win.width() >= 1300
        insp = win.inspector

        clipped = []
        for tab_idx in range(insp.count()):
            insp.setCurrentIndex(tab_idx)
            qapp.processEvents()
            scroll = insp.widget(tab_idx)
            assert isinstance(scroll, QtWidgets.QScrollArea)
            vp_w = scroll.viewport().width()
            inner = scroll.widget()
            assert inner is not None
            # Inner content width must not exceed scroll viewport width by more than 2px rounding
            if inner.width() > vp_w + 2:
                clipped.append(f"tab {tab_idx} ({insp.tabText(tab_idx)}): inner={inner.width()} > viewport={vp_w}")
            # Also check visible child controls do not extend past inner width
            for child in inner.findChildren(QtWidgets.QWidget):
                if child.isVisible() and child.parent() is not None:
                    r_edge = child.mapTo(inner, child.rect().topRight()).x()
                    if r_edge > vp_w + 2:
                        clipped.append(
                            f"tab {tab_idx} child {type(child).__name__} right={r_edge} > viewport={vp_w}"
                        )
        assert not clipped, "Inspector controls clipped horizontally:\n" + "\n".join(clipped)
    finally:
        win.close()
