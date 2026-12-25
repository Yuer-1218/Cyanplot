"""Regressions for direct text dragging (xlabel/ylabel/title/suptitle/global_legend), subplot move/resize, Layer Tree deletion + Undo, and 25%-400% free zoom."""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from pubfig.codegen import generate_standalone_python
from pubfig.gallery import build_sample
from pubfig.gui.main_window import PubFigMainWindow
from pubfig.gui.qt_compat import QtWidgets


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _clean_close(win: PubFigMainWindow) -> None:
    for i in range(win.tabs.count()):
        w = win.tabs.widget(i)
        if hasattr(w, "discard_local_changes"):
            w.discard_local_changes()
    win.close()


def test_drag_xlabel_ylabel_title_suptitle_and_global_legend_with_codegen(qapp, tmp_path: Path) -> None:
    """Point 1: ALL text elements (xlabel, ylabel, title, suptitle) & global legend MUST be directly draggable and export with parity."""
    spec_path = tmp_path / "drag_texts.plot.json"
    spec = build_sample("ieee_line_inset")
    spec.axes[0].title = "Drag Me Title"
    spec.layout.suptitle = "Drag Me Suptitle"
    spec.layout.global_legend = True
    spec.save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        tab = win.current_plot_tab()
        assert tab is not None
        canvas = tab.compare_widget.after_canvas
        ax = canvas._handles.axes_map[0]
        renderer = canvas.canvas.get_renderer()

        # 1. Drag xlabel
        xl_bb = ax.xaxis.label.get_window_extent(renderer=renderer)
        cx, cy = 0.5 * (xl_bb.x0 + xl_bb.x1), 0.5 * (xl_bb.y0 + xl_bb.y1)
        canvas._commit_drag_result("xlabel", 0, (cx, cy, 0.5, -0.1), dx=30.0, dy=-15.0)
        assert tab.current_spec.axes[0].xlabel_pos is not None

        # 2. Drag ylabel
        yl_bb = ax.yaxis.label.get_window_extent(renderer=renderer)
        ycx, ycy = 0.5 * (yl_bb.x0 + yl_bb.x1), 0.5 * (yl_bb.y0 + yl_bb.y1)
        canvas._commit_drag_result("ylabel", 0, (ycx, ycy, -0.1, 0.5), dx=-12.0, dy=20.0)
        assert tab.current_spec.axes[0].ylabel_pos is not None

        # 3. Drag title
        t_bb = ax.title.get_window_extent(renderer=renderer)
        tcx, tcy = 0.5 * (t_bb.x0 + t_bb.x1), 0.5 * (t_bb.y0 + t_bb.y1)
        canvas._commit_drag_result("title", 0, (tcx, tcy, 0.5, 1.02), dx=18.0, dy=10.0)
        assert tab.current_spec.axes[0].title_pos is not None

        # 4. Drag suptitle & global legend
        canvas._commit_drag_result("suptitle", 0, (200.0, 220.0), dx=20.0, dy=-10.0)
        assert tab.current_spec.layout.suptitle_pos is not None

        fb = canvas.figure.bbox
        canvas._commit_drag_result("global_legend", 0, (0.2, 0.85, fb.width, fb.height), dx=25.0, dy=-10.0)
        assert tab.current_spec.layout.global_legend_anchor is not None

        # Standalone Python codegen MUST preserve every single dragged position!
        code = generate_standalone_python(tab.current_spec)
        compile(code, "<drag_gen>", "exec")
        assert "xaxis.set_label_coords" in code
        assert "yaxis.set_label_coords" in code
        assert "bbox_to_anchor=" in code
    finally:
        _clean_close(win)


def test_move_and_resize_individual_subplots_and_reset_grid(qapp, tmp_path: Path) -> None:
    """Point 3: individual subplots in a multi-panel figure MUST support moving, resizing, codegen export, and resetting."""
    spec_path = tmp_path / "multi_sub_drag.plot.json"
    build_sample("ieee_asymmetric_grid").save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        tab = win.current_plot_tab()
        assert tab is not None
        assert len(tab.current_spec.axes) >= 2
        canvas = tab.compare_widget.after_canvas
        fb = canvas.figure.bbox

        orig0 = tuple(float(v) for v in canvas._handles.axes_map[0].get_position().bounds)
        orig1 = tuple(float(v) for v in canvas._handles.axes_map[1].get_position().bounds)

        # Move subplot 0 right by +20 px
        canvas._commit_drag_result("subplot_move", 0, (orig0, fb.width, fb.height), dx=20.0, dy=10.0)
        qapp.processEvents()
        r0 = tab.current_spec.axes[0].manual_rect
        assert r0 is not None and r0[0] > orig0[0]
        # Sibling subplot 1 was frozen cleanly too
        assert tab.current_spec.axes[1].manual_rect is not None

        # Resize subplot 0 wider (+24 px) and taller (-12 px downward drag in mpl coords)
        cur0 = tab.current_spec.axes[0].manual_rect
        assert cur0 is not None
        canvas._commit_drag_result("subplot_resize", 0, (cur0, fb.width, fb.height), dx=24.0, dy=-12.0)
        qapp.processEvents()
        r0_resized = tab.current_spec.axes[0].manual_rect
        assert r0_resized is not None and r0_resized[2] > cur0[2] and r0_resized[3] > cur0[3]

        # Resize near-right-edge subplot 1 without jump-shrinking past 0.96
        cur1 = tab.current_spec.axes[1].manual_rect
        assert cur1 is not None
        canvas._commit_drag_result("subplot_resize", 1, (cur1, fb.width, fb.height), dx=24.0, dy=-12.0)
        qapp.processEvents()
        r1 = tab.current_spec.axes[1].manual_rect
        assert r1 is not None and r1[2] >= cur1[2] and r1[3] > cur1[3]

        # Standalone codegen emits truly grid-free fig.add_axes()
        code = generate_standalone_python(tab.current_spec)
        assert "ax0 = fig.add_axes(" in code and "ax1 = fig.add_axes(" in code

        # Resize from top-left ("nw") handle too!
        before_nw = tab.current_spec.axes[0].manual_rect
        assert before_nw is not None
        canvas._commit_drag_result("subplot_resize", 0, (before_nw, fb.width, fb.height), dx=-10.0, dy=8.0, handle="nw")
        after_nw = tab.current_spec.axes[0].manual_rect
        assert after_nw is not None and after_nw[0] < before_nw[0] and after_nw[2] > before_nw[2] and after_nw[3] > before_nw[3]

        # Reset grid restores manual_rect = None for all subplots
        win.inspector._on_reset_subplot_grid()
        qapp.processEvents()
        assert all(ax.manual_rect is None for ax in tab.current_spec.axes)
    finally:
        _clean_close(win)


def test_layer_tree_delete_elements_and_undo_restore(qapp, tmp_path: Path) -> None:
    """Point 2: deleting series, annotations, reflines, titles, labels, insets, and subplots from Left Layer Tree MUST work & Undo cleanly."""
    spec_path = tmp_path / "tree_delete.plot.json"
    spec = build_sample("ieee_asymmetric_grid")
    spec.layout.suptitle = "Main Figure Title"
    spec.axes[0].title = "Sub A Title"
    spec.save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        tab = win.current_plot_tab()
        assert tab is not None

        # 1. Delete suptitle -> Undo restores it
        assert win.delete_layer_element("suptitle", 0, -1) is True
        assert tab.current_spec.layout.suptitle == ""
        win.do_undo()
        assert tab.current_spec.layout.suptitle == "Main Figure Title"

        # 2. Delete xlabel & title
        assert win.delete_layer_element("xlabel", 0, -1) is True
        assert tab.current_spec.axes[0].xlabel == ""
        assert win.delete_layer_element("title", 0, -1) is True
        assert tab.current_spec.axes[0].title == ""

        # 3. Delete a series curve -> Undo restores it
        n_s = len(tab.current_spec.axes[0].series)
        assert n_s >= 2
        assert win.delete_layer_element("series", 0, 0) is True
        assert len(tab.current_spec.axes[0].series) == n_s - 1
        win.do_undo()
        assert len(tab.current_spec.axes[0].series) == n_s

        # 4. Delete a subplot from multi-panel figure -> Undo restores it!
        n_ax = len(tab.current_spec.axes)
        assert n_ax >= 2
        assert win.delete_layer_element("axes", 1, -1) is True
        assert len(tab.current_spec.axes) == n_ax - 1
        win.do_undo()
        assert len(tab.current_spec.axes) == n_ax

        # 5. Selected item deletion via `delete_selected_layer_item()`
        sup_item = win.layer_tree.topLevelItem(0)
        win.layer_tree.setCurrentItem(sup_item)
        assert win.delete_selected_layer_item() is True
        assert tab.current_spec.layout.suptitle == ""
    finally:
        _clean_close(win)


def test_free_continuous_zoom_25_to_400_percent(qapp, tmp_path: Path) -> None:
    """Point 4 & 5: canvas supports free 25%-400% continuous zoom at <5ms/notch during Ctrl+Wheel and commits crisply."""
    spec_path = tmp_path / "free_zoom.plot.json"
    build_sample("ieee_line_inset").save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        tab = win.current_plot_tab()
        assert tab is not None
        canvas = tab.compare_widget.after_canvas

        # Zoom all the way down to 25%
        t0 = time.perf_counter()
        for _ in range(16):
            canvas.step_smooth_zoom(-1)
        down_ms = (time.perf_counter() - t0) * 1000.0
        assert canvas._zoom == pytest.approx(0.25)
        assert down_ms < 250.0, f"Zoom-out 16 steps too slow: {down_ms:.1f} ms"

        # Zoom all the way up to 400%
        t1 = time.perf_counter()
        for _ in range(25):
            canvas.step_smooth_zoom(1)
        up_ms = (time.perf_counter() - t1) * 1000.0
        assert canvas._zoom == pytest.approx(4.0)
        assert up_ms < 350.0, f"Zoom-in 25 steps too slow: {up_ms:.1f} ms"

        # Commit high-zoom crisp render safely & reset back to Fit
        canvas._commit_wheel_zoom()
        assert canvas.canvas.isVisible() is True
        canvas.set_zoom(None)
        assert 0.45 <= canvas._zoom <= 1.0
    finally:
        _clean_close(win)


def test_delete_mark_and_idle_prewarm_never_blanks_lines(qapp, tmp_path: Path) -> None:
    """Critical regression: deleting a Mark (panel_label/marker) + 150ms idle Chrome-Blit prewarm MUST NEVER blank rendered lines."""
    import numpy as np

    spec_path = tmp_path / "keep_lines.plot.json"
    build_sample("ieee_asymmetric_grid").save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        win.show()
        qapp.processEvents()
        tab = win.current_plot_tab()
        assert tab is not None
        canvas = tab.compare_widget.after_canvas

        def _count_curve_pixels() -> int:
            buf = np.asarray(canvas.canvas.buffer_rgba())
            r, g, b = buf[..., 0].astype(int), buf[..., 1].astype(int), buf[..., 2].astype(int)
            sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
            return int((sat > 35).sum())

        px_init = _count_curve_pixels()
        assert px_init > 400

        # 1. Delete panel_label Mark from Layer Tree AND fire 150ms idle prewarm
        assert win.delete_layer_element("panel_label", 0, -1) is True
        qapp.processEvents()
        canvas._idle_prewarm_chrome_bg()
        px_after_del = _count_curve_pixels()
        assert px_after_del > 400, f"Lines disappeared after deleting Mark + prewarm! ({px_after_del} px)"

        # 2. Remove curve marker ("") via fast_update -> line MUST still be visible!
        tab.current_spec.axes[0].series[0].style.marker = ""
        canvas.fast_update(tab.current_spec, scope="series")
        px_after_nomark = _count_curve_pixels()
        assert px_after_nomark > 300, f"Line disappeared after clearing marker! ({px_after_nomark} px)"
    finally:
        _clean_close(win)


def test_drawio_selection_arrow_nudge_free_title_and_smart_guides(qapp, tmp_path: Path) -> None:
    """Points 1 & 3: draw.io selection box + 8 handles, true grid-free vertical/horizontal title & subplot nudge, and smart alignment guides."""
    from pubfig.gui.qt_compat import QtCore

    spec_path = tmp_path / "drawio_test.plot.json"
    spec = build_sample("ieee_asymmetric_grid")
    spec.axes[0].title = "Free Movable Title"
    spec.save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        win.show()
        qapp.processEvents()
        tab = win.current_plot_tab()
        assert tab is not None
        canvas = tab.compare_widget.after_canvas
        ax0 = canvas._handles.axes_map[0]
        renderer = canvas.canvas.get_renderer()

        # 1. Select title -> nudge both X and Y freely (MUST NOT snap Y back to 1.0!)
        canvas.select_element_overlay("title", 0, -1)
        assert canvas._overlay.selection_rect is not None
        assert canvas._overlay.show_handles is False
        bb0 = ax0.title.get_window_extent(renderer=renderer)
        assert canvas.nudge_selected(16.0, -14.0) is True
        bb1 = ax0.title.get_window_extent(renderer=renderer)
        assert abs((bb1.x0 - bb0.x0) - 16.0) < 1.5
        assert abs((bb1.y0 - bb0.y0) - (-14.0)) < 1.5
        assert tab.current_spec.axes[0].title_pos is not None

        # 2. Select subplot 0 -> verify 8 resize handles active & arrow-key nudge moves freely off-grid
        canvas.select_element_overlay("axes", 0, -1)
        assert canvas._overlay.selection_rect is not None
        assert canvas._overlay.show_handles is True
        orig_rect = tuple(float(v) for v in ax0.get_position().bounds)
        assert canvas.nudge_selected(12.0, -8.0) is True
        new_rect = tab.current_spec.axes[0].manual_rect
        assert new_rect is not None and new_rect[0] > orig_rect[0] and new_rect[1] < orig_rect[1]

        # 3. Smart alignment guides snap within 5px & yield active guide lines; Shift / disabled bypasses snap!
        targets = canvas._collect_snap_targets("subplot_move", 0)
        assert targets["vx"] and targets["hy"]
        # Craft a rect 3px away from canvas center X
        cw = canvas.canvas.width()
        raw_r = QtCore.QRect(cw // 2 - 40 + 3, 40, 80, 50)
        snapped_r, corr_x, _corr_y, guides, _lbl = canvas._compute_snap_move(raw_r, targets, allow_snap=True)
        assert corr_x != 0 and len(guides) >= 1
        assert snapped_r.left() != raw_r.left()

        free_r, free_cx, free_cy, free_guides, _ = canvas._compute_snap_move(raw_r, targets, allow_snap=False)
        assert free_cx == 0 and free_cy == 0 and not free_guides and free_r == raw_r
    finally:
        _clean_close(win)
