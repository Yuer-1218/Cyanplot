"""Strict pytest regressions for the 4 critical Save-mechanism bugs, inline text/element editing, and in-app Live AI bar."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from pubfig.auditor import compare_integrity
from pubfig.gallery import build_sample
from pubfig.gui.main_window import PubFigMainWindow
from pubfig.gui.qt_compat import QtWidgets
from pubfig.schema import PlotSpec, ensure_plot_json_path


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _sb():
    return QtWidgets.QMessageBox.StandardButton if hasattr(QtWidgets.QMessageBox, "StandardButton") else QtWidgets.QMessageBox


def _clean_close(win: PubFigMainWindow) -> None:
    for i in range(win.tabs.count()):
        w = win.tabs.widget(i)
        if hasattr(w, "discard_local_changes"):
            w.discard_local_changes()
    win.close()


def test_dotted_directory_save_does_not_overwrite_parent_and_confirms_collision(
    qapp, tmp_path: Path, monkeypatch
) -> None:
    """Save Bug #4: saving inside dotted directory `exp.v1/fig_new` MUST NOT truncate to parent `exp.plot.json`."""
    dotted_dir = tmp_path / "exp.v1"
    dotted_dir.mkdir(parents=True, exist_ok=True)

    # Create a sentinel project in the parent directory that the old `rsplit('.', 1)` bug silently overwrote!
    parent_sentinel = tmp_path / "exp.plot.json"
    sentinel_spec = build_sample("ieee_line_inset")
    sentinel_spec.axes[0].title = "DO NOT OVERWRITE SENTINEL"
    sentinel_spec.save(parent_sentinel)

    # Pure helper checks
    assert ensure_plot_json_path(dotted_dir / "fig_new") == (dotted_dir / "fig_new.plot.json").resolve()
    assert ensure_plot_json_path(dotted_dir / "fig_1.2") == (dotted_dir / "fig_1.2.plot.json").resolve()
    assert ensure_plot_json_path(dotted_dir / "fig_a.json") == (dotted_dir / "fig_a.plot.json").resolve()
    assert ensure_plot_json_path(dotted_dir / "fig_b.plot.json") == (dotted_dir / "fig_b.plot.json").resolve()

    src_spec = build_sample("ieee_line_inset")
    src_spec.axes[0].title = "Fresh Dotted Dir Fig"
    src_path = dotted_dir / "source.plot.json"
    src_spec.save(src_path)

    win = PubFigMainWindow(initial_targets=[str(src_path)])
    sb = _sb()
    try:
        # 1. Save-As via dialog returning `.../exp.v1/fig_new` (NO .plot.json suffix)
        monkeypatch.setattr(
            QtWidgets.QFileDialog,
            "getSaveFileName",
            lambda *a, **k: (str(dotted_dir / "fig_new"), "PubFig Spec (*.plot.json)"),
        )
        saved = win.save_as_current_tab()
        assert saved == (dotted_dir / "fig_new.plot.json").resolve()
        assert saved.exists()
        assert PlotSpec.load(saved).axes[0].title == "Fresh Dotted Dir Fig"
        # CRITICAL: Parent directory sentinel `exp.plot.json` MUST remain 100% untouched!
        assert PlotSpec.load(parent_sentinel).axes[0].title == "DO NOT OVERWRITE SENTINEL"

        # 2. Save-As with version dot in filename `fig_1.2` -> preserves `.2`!
        monkeypatch.setattr(
            QtWidgets.QFileDialog,
            "getSaveFileName",
            lambda *a, **k: (str(dotted_dir / "fig_1.2"), "PubFig Spec (*.plot.json)"),
        )
        saved_ver = win.save_as_current_tab()
        assert saved_ver == (dotted_dir / "fig_1.2.plot.json").resolve()
        assert saved_ver.exists()

        # 3. Save-As again with `fig_new` when `fig_new.plot.json` ALREADY exists -> MUST prompt before overwrite!
        prompts = []

        def _decline_overwrite(*args, **kwargs):
            prompts.append("overwrite")
            return sb.No

        monkeypatch.setattr(QtWidgets.QMessageBox, "question", _decline_overwrite)
        monkeypatch.setattr(
            QtWidgets.QFileDialog,
            "getSaveFileName",
            lambda *a, **k: (str(dotted_dir / "fig_new"), "PubFig Spec (*.plot.json)"),
        )
        win.inspector.ax_title_edit.setText("Should Not Clobber Existing")
        res_declined = win.save_as_current_tab()
        assert prompts == ["overwrite"]
        assert res_declined is None
        assert PlotSpec.load(dotted_dir / "fig_new.plot.json").axes[0].title == "Fresh Dotted Dir Fig"

        # 4. First-time Save on untitled tab into dotted dir
        tab_new = win.open_plot_spec(build_sample("ieee_line_inset"), file_path=None)
        tab_new.current_spec.axes[0].title = "Untitled Saved Safely"
        monkeypatch.setattr(
            QtWidgets.QFileDialog,
            "getSaveFileName",
            lambda *a, **k: (str(dotted_dir / "untitled_fig"), "PubFig Spec (*.plot.json)"),
        )
        assert tab_new.accept_and_save() is True
        assert tab_new.file_path == (dotted_dir / "untitled_fig.plot.json").resolve()
        assert PlotSpec.load(parent_sentinel).axes[0].title == "DO NOT OVERWRITE SENTINEL"
    finally:
        _clean_close(win)


def test_save_and_save_as_abort_on_incomplete_disk_json(qapp, tmp_path: Path, monkeypatch) -> None:
    """Save Bug #2: saving or Save-As MUST abort with warning instead of overwriting a half-written JSON on disk."""
    spec_path = tmp_path / "half_written.plot.json"
    spec = build_sample("ieee_line_inset")
    spec.style.label_fontsize = 9.0
    spec.save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    warnings = []
    monkeypatch.setattr(QtWidgets.QMessageBox, "warning", lambda *a, **k: warnings.append(a[1] if len(a) > 1 else "warn"))

    try:
        tab = win.current_plot_tab()
        assert tab is not None
        win.inspector.lbl_size_spin.setValue(11.0)
        qapp.processEvents()

        # Simulate an external writer crashing or pausing mid-write (truncated JSON)
        partial_json = '{"schema_version": "1.0", "axes": [{"id": "ax1", "title": "Half'
        spec_path.write_text(partial_json, encoding="utf-8")

        # Even if poll_external_change runs first, it MUST NOT cache the broken hash!
        assert tab.poll_external_change() is False

        # accept_and_save MUST fail closed and leave the partial file untouched!
        assert tab.accept_and_save() is False
        assert len(warnings) >= 1
        assert spec_path.read_text(encoding="utf-8") == partial_json

        # save_as_current_tab MUST also abort rather than copying stale state while source disk is half-written!
        copy_dst = tmp_path / "should_not_exist.plot.json"
        assert win.save_as_current_tab(target_path=copy_dst) is None
        assert not copy_dst.exists()
        assert spec_path.read_text(encoding="utf-8") == partial_json
    finally:
        _clean_close(win)


def test_conflict_dialog_cas_prevents_overwriting_concurrent_disk_write(
    qapp, tmp_path: Path, monkeypatch
) -> None:
    """Save Bug #1: if AI writes newer T2 while user is answering T1 conflict dialog, CAS loop MUST re-merge T2 instead of clobbering it!"""
    spec_path = tmp_path / "cas_conflict.plot.json"
    base = build_sample("ieee_line_inset")
    base.axes[0].title = "Base Title"
    base.axes[0].xlabel = "Base X"
    base.axes[0].ylabel = "Base Y"
    base.save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    sb = _sb()

    try:
        tab = win.current_plot_tab()
        assert tab is not None

        # Human edits title in GUI (unsaved)
        win.inspector.ax_title_edit.setText("Human Title")
        win.inspector._on_axes_edited()
        qapp.processEvents()

        # External AI writes T1 to disk (conflicts on title + updates xlabel)
        t1 = PlotSpec.load(spec_path)
        t1.axes[0].title = "AI T1 Title"
        t1.axes[0].xlabel = "AI T1 X"
        t1.save(spec_path)

        dialog_texts = []

        def _mock_conflict_with_concurrent_t2(*args, **kwargs):
            text = str(args[2]) if len(args) > 2 else ""
            dialog_texts.append(text)
            if len(dialog_texts) == 1:
                # WHILE T1 conflict confirmation dialog is open, AI writes newer T2!
                t2 = PlotSpec.load(spec_path)
                t2.axes[0].title = "AI T2 Title"
                t2.axes[0].xlabel = "AI T2 X"
                t2.axes[0].ylabel = "AI T2 Y"
                t2.save(spec_path)
            return sb.Yes  # Keep Human title, merge non-conflicting AI changes

        monkeypatch.setattr(QtWidgets.QMessageBox, "question", _mock_conflict_with_concurrent_t2)

        assert tab.accept_and_save() is True
        # CAS MUST have detected T2 after the first dialog and re-checked against T2!
        assert len(dialog_texts) == 2
        assert "AI T1 Title" in dialog_texts[0]
        assert "AI T2 Title" in dialog_texts[1]

        saved_disk = PlotSpec.load(spec_path)
        assert saved_disk.axes[0].title == "Human Title"
        assert saved_disk.axes[0].xlabel == "AI T2 X", "Stale T1 save clobbered T2 xlabel!"
        assert saved_disk.axes[0].ylabel == "AI T2 Y", "Stale T1 save clobbered T2 ylabel!"
    finally:
        _clean_close(win)


def test_save_as_includes_uncommitted_inspector_text_and_latest_disk_ai_edit(qapp, tmp_path: Path) -> None:
    """Save Bug #3: Save-As MUST include BOTH uncommitted QLineEdit text AND unpolled AI edits written to disk."""
    orig_path = tmp_path / "orig.plot.json"
    spec = build_sample("ieee_line_inset")
    spec.axes[0].title = "Original Title"
    spec.axes[0].xlabel = "Original X"
    spec.save(orig_path)

    win = PubFigMainWindow(initial_targets=[str(orig_path)])
    try:
        # 1. Human types into title QLineEdit WITHOUT pressing Enter or firing editingFinished!
        win.inspector.ax_title_edit.setText("Uncommitted Typed Title")

        # 2. Simultaneously, external AI updates xlabel on disk BEFORE 600ms poll ticks!
        ai_spec = PlotSpec.load(orig_path)
        ai_spec.axes[0].xlabel = "Latest AI XLabel"
        ai_spec.save(orig_path)

        # 3. User immediately triggers Save-As!
        copy_path = tmp_path / "subdir" / "copied_latest.plot.json"
        saved = win.save_as_current_tab(target_path=copy_path)
        assert saved == copy_path.resolve()

        copied_spec = PlotSpec.load(saved)
        assert copied_spec.axes[0].title == "Uncommitted Typed Title", "Save-As missed uncommitted inspector input!"
        assert copied_spec.axes[0].xlabel == "Latest AI XLabel", "Save-As missed latest unpolled AI disk edit!"
    finally:
        _clean_close(win)


def test_inline_text_edit_separable_elements_and_in_app_live_ai_bar(qapp, tmp_path: Path) -> None:
    """Verify expanded separable layer elements, direct inline text editing, and built-in live AI bar with SHA-256 preservation."""
    spec_path = tmp_path / "ai_and_text.plot.json"
    spec = build_sample("ieee_line_inset")
    spec.save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        tab = win.current_plot_tab()
        assert tab is not None
        baseline_copy = tab.baseline_spec.model_copy(deep=True)

        # 1. Expanded layer tree lists separable texts (Suptitle + Subplot Title / X / Y / Legend / Series / Inset)
        assert win.layer_tree.topLevelItemCount() >= 2
        ax_item = win.layer_tree.topLevelItem(1)
        child_labels = [ax_item.child(i).text(0) for i in range(ax_item.childCount())]
        assert any("标题:" in t for t in child_labels)
        assert any("X 轴:" in t for t in child_labels)
        assert any("Y 轴:" in t for t in child_labels)

        # 2. Direct on-canvas inline text editing (Title & Suptitle)
        canvas = tab.compare_widget.after_canvas
        assert canvas.edit_text_element("title", 0, -1, "Inline Canvas Title") is True
        assert tab.current_spec.axes[0].title == "Inline Canvas Title"
        assert canvas.edit_text_element("suptitle", 0, -1, "Inline Global Suptitle") is True
        assert tab.current_spec.layout.suptitle == "Inline Global Suptitle"

        # 3. Inspector Text/Annotation tab: add & edit Annotation + Reference Line
        prev_ann_count = len(tab.current_spec.axes[0].annotations)
        win.inspector._add_annotation()
        qapp.processEvents()
        assert len(tab.current_spec.axes[0].annotations) == prev_ann_count + 1
        win.inspector.ann_text_edit.setText("Peak Gain")
        win.inspector._on_ann_edited()
        assert tab.current_spec.axes[0].annotations[-1].text == "Peak Gain"

        # Inline edit on existing annotation & panel label
        assert canvas.edit_text_element("annotation", 0, len(tab.current_spec.axes[0].annotations) - 1, "Inline Peak") is True
        assert tab.current_spec.axes[0].annotations[-1].text == "Inline Peak"

        prev_rl_count = len(tab.current_spec.axes[0].reference_lines)
        win.inspector._add_refline()
        qapp.processEvents()
        assert len(tab.current_spec.axes[0].reference_lines) == prev_rl_count + 1
        win.inspector.rl_val_edit.setText("1e-3")
        win.inspector._on_rl_edited()
        assert tab.current_spec.axes[0].reference_lines[-1].value == pytest.approx(1e-3)

        # 4. Built-in Live AI Instant Edit Bar (compound Chinese natural-language instruction!)
        res = win.run_in_app_ai_edit(
            "切换 Nature 风格，字号改成 10，加一条 y=0.5 红色虚线参考线，加注释 'Best SNR'",
            backend="local",
        )
        qapp.processEvents()
        assert res is not None and res.ok is True
        assert tab.current_spec.style.theme == "nature_npg"
        assert tab.current_spec.style.label_fontsize == pytest.approx(10.0)
        assert any(rl.value == pytest.approx(0.5) and rl.orientation == "h" for rl in tab.current_spec.axes[0].reference_lines)
        assert any(a.text == "Best SNR" for a in tab.current_spec.axes[0].annotations)
        assert tab.compare_widget.is_compare_mode is True

        # Verify SHA-256 data integrity remained 100% untouched by AI edits!
        diff = compare_integrity(baseline_copy, tab.current_spec, base_dir=tab.base_dir)
        assert diff.status == "unchanged"

        # 5. Ctrl+Z Undo cleanly rolls back the AI edit!
        win.do_undo()
        qapp.processEvents()
        assert tab.current_spec.style.theme != "nature_npg"
    finally:
        _clean_close(win)
