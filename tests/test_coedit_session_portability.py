"""Targeted regression tests for Human-AI co-editing conflict merge, post-exit MCP guard, and cross-directory portability."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pandas as pd
import pytest

from pubfig.auditor import run_full_audit
from pubfig.gallery import build_sample
from pubfig.gui.ipc import ACTIVE_SESSION_FILE, SERVER_INFO_FILE, read_active_session
from pubfig.gui.main_window import PubFigMainWindow
from pubfig.gui.qt_compat import QtWidgets
from pubfig.mcp_server import create_mcp_server
from pubfig.renderer import export_figure
from pubfig.schema import AxesSpec, DataSourceSpec, PlotSpec, SeriesSpec


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_coedit_gui_fontsize_and_ai_title_merge_and_safe_discard(qapp, tmp_path: Path, monkeypatch) -> None:
    """Bug A regression: GUI edits fontsize + AI edits title -> 3-way merge keeps BOTH; Close+Discard preserves AI disk edit!"""
    spec_path = tmp_path / "coedit.plot.json"
    spec = build_sample("ieee_line_inset")
    spec.style.label_fontsize = 9.0
    spec.axes[0].title = "Original Title"
    spec.save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    sb = QtWidgets.QMessageBox.StandardButton if hasattr(QtWidgets.QMessageBox, "StandardButton") else QtWidgets.QMessageBox

    try:
        tab = win.current_plot_tab()
        assert tab is not None

        # 1. Human edits fontsize 9.0 -> 11.0 in GUI (NOT saved to disk)
        win.inspector.lbl_size_spin.setValue(11.0)
        qapp.processEvents()
        assert tab.current_spec.style.label_fontsize == pytest.approx(11.0)
        assert PlotSpec.load(spec_path).style.label_fontsize == pytest.approx(9.0)

        # 2. AI edits title on disk via MCP `pubfig_patch`
        mcp = create_mcp_server()
        tools = {t.name: t.fn for t in mcp._tool_manager.list_tools()}
        tools["pubfig_patch"](spec_path=str(spec_path), set_fields={"axes[0].title": "AI Updated Title"})

        # 3. GUI polls external change -> MUST preserve user's unsaved fontsize=11.0 AND apply AI's title!
        changed = tab.poll_external_change()
        qapp.processEvents()
        assert changed is True
        assert tab.current_spec.style.label_fontsize == pytest.approx(11.0), "AI edit clobbered unsaved GUI fontsize!"
        assert tab.current_spec.axes[0].title == "AI Updated Title", "AI title edit was not merged!"
        assert win.inspector.lbl_size_spin.value() == pytest.approx(11.0)

        # 4. User closes window and chooses Discard -> MUST drop ONLY local fontsize=11.0 and NOT revert AI's disk title!
        monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *a, **k: sb.Discard)
        closed = win.close()
        assert closed is True

        disk_after = PlotSpec.load(spec_path)
        assert disk_after.axes[0].title == "AI Updated Title", "Close+Discard reverted AI's already-committed disk edit!"
        assert disk_after.style.label_fontsize == pytest.approx(9.0)
    finally:
        if win.isVisible():
            for i in range(win.tabs.count()):
                w = win.tabs.widget(i)
                if hasattr(w, "discard_local_changes"):
                    w.discard_local_changes()
            win.close()


def test_coedit_same_field_conflict_resolution(qapp, tmp_path: Path, monkeypatch) -> None:
    """True same-field conflict prompts user and merges remaining non-conflicting fields cleanly."""
    spec_path = tmp_path / "conflict.plot.json"
    spec = build_sample("ieee_line_inset")
    spec.axes[0].title = "Base Title"
    spec.style.line_width = 1.5
    spec.save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    sb = QtWidgets.QMessageBox.StandardButton if hasattr(QtWidgets.QMessageBox, "StandardButton") else QtWidgets.QMessageBox

    try:
        tab = win.current_plot_tab()
        assert tab is not None

        # Human sets title = "Human Title"
        win.inspector.ax_title_edit.setText("Human Title")
        win.inspector._on_axes_edited()
        qapp.processEvents()

        # AI sets SAME field title = "AI Title" AND non-conflicting line_width = 2.4
        ai_spec = PlotSpec.load(spec_path)
        ai_spec.axes[0].title = "AI Title"
        ai_spec.style.line_width = 2.4
        ai_spec.save(spec_path)

        prompts = []

        def _prefer_local(*args, **kwargs):
            prompts.append("conflict")
            return sb.Yes

        monkeypatch.setattr(QtWidgets.QMessageBox, "question", _prefer_local)
        assert tab.poll_external_change() is True
        assert prompts == ["conflict"]
        assert tab.current_spec.axes[0].title == "Human Title"
        assert tab.current_spec.style.line_width == pytest.approx(2.4)

        tab.discard_local_changes()
    finally:
        win.close()


def test_mcp_refuses_stale_session_after_independent_process_exit(tmp_path: Path) -> None:
    """Bug B regression: after PubFig Studio exits OR is force-killed in an independent process, MCP without spec_path MUST fail and not touch the old file."""
    spec_path = tmp_path / "stale_guard.plot.json"
    spec = build_sample("ieee_line_inset")
    spec.axes[0].title = "Untouched Title"
    spec.save(spec_path)

    child_code = f"""
import os, sys, time
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from pubfig.gui.qt_compat import QtWidgets
from pubfig.gui.main_window import PubFigMainWindow
app = QtWidgets.QApplication([])
win = PubFigMainWindow(initial_targets=[{str(spec_path)!r}])
win.show()
app.processEvents()
print("READY", flush=True)
mode = sys.argv[1]
if mode == "clean":
    time.sleep(0.3)
    win.close()
    app.processEvents()
else:
    # Stay alive until parent force-kills us (simulating crash / taskkill /F)
    while True:
        app.processEvents()
        time.sleep(0.05)
"""

    mcp = create_mcp_server()
    tools = {t.name: t.fn for t in mcp._tool_manager.list_tools()}

    # Subcase 1: Clean exit of independent Studio process
    p_clean = subprocess.run([sys.executable, "-c", child_code, "clean"], capture_output=True, text=True, timeout=60)
    assert p_clean.returncode == 0 and "READY" in p_clean.stdout

    sess_after_clean = read_active_session(require_live=True)
    assert sess_after_clean["studio_running"] is False
    assert sess_after_clean["active_file"] is None
    with pytest.raises(ValueError, match="not running"):
        tools["pubfig_patch"](spec_path=None, set_fields={"axes[0].title": "SHOULD NOT HAPPEN"})
    assert PlotSpec.load(spec_path).axes[0].title == "Untouched Title"

    # Subcase 2: Force-killed independent Studio process (closeEvent NEVER runs!)
    proc = subprocess.Popen([sys.executable, "-c", child_code, "kill"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        line = proc.stdout.readline().strip() if proc.stdout else ""
        assert line == "READY", f"Child failed to start: {proc.stderr.read() if proc.stderr else ''}"
        # While child is alive, session MUST be live
        live_sess = read_active_session(require_live=True)
        assert live_sess["studio_running"] is True
        assert Path(live_sess["active_file"]).resolve() == spec_path.resolve()
    finally:
        proc.terminate()
        proc.wait(timeout=10)

    # Immediately after force termination, MCP without spec_path MUST reject and clean stale files!
    status = json.loads(tools["pubfig_status"]())
    assert status["active_session"]["studio_running"] is False
    assert status["active_session"]["active_file"] is None
    with pytest.raises(ValueError, match="not running"):
        tools["pubfig_patch"](spec_path=None, set_fields={"axes[0].title": "SHOULD NOT HAPPEN EITHER"})
    assert PlotSpec.load(spec_path).axes[0].title == "Untouched Title"


def test_cross_directory_save_as_and_portable_python_export(qapp, tmp_path: Path) -> None:
    """Bug C regression: relative CSV path survives cross-directory Save-As AND cross-directory standalone .py export executed from another CWD."""
    dir_a = tmp_path / "exp_a"
    dir_b = tmp_path / "paper_figs" / "sec4"
    dir_c = tmp_path / "exports"
    dir_d = tmp_path / "unrelated_cwd"
    for d in (dir_a, dir_b, dir_c, dir_d):
        d.mkdir(parents=True, exist_ok=True)

    csv_file = dir_a / "exp_depth.csv"
    snr = np.linspace(0, 15, 16)
    pd.DataFrame({"SNR": snr, "Proposed": np.exp(-0.25 * snr) + 0.02, "MMSE": np.exp(-0.15 * snr) + 0.08}).to_csv(csv_file, index=False)

    # Create original spec in dir_a using a RELATIVE path "exp_depth.csv"
    orig_spec_path = dir_a / "fig_orig.plot.json"
    orig_spec = PlotSpec(
        data_sources={"default": DataSourceSpec(kind="file", path="exp_depth.csv")},
        axes=[
            AxesSpec(
                id="ax1",
                xlabel="SNR (dB)",
                ylabel="BER",
                series=[
                    SeriesSpec(id="s1", label="Proposed", type="line", x="SNR", y="Proposed"),
                    SeriesSpec(id="s2", label="MMSE", type="line", x="SNR", y="MMSE"),
                ],
            )
        ],
    )
    orig_spec.save(orig_spec_path)

    # 1. Open in GUI and Save-As into a completely different nested directory dir_b
    moved_spec_path = dir_b / "fig_moved.plot.json"
    win = PubFigMainWindow(initial_targets=[str(orig_spec_path)])
    try:
        saved_dst = win.save_as_current_tab(target_path=moved_spec_path)
        assert saved_dst == moved_spec_path.resolve()
    finally:
        win.close()

    # Verify moved spec finds data cleanly, passes audit with 0 errors, and renders!
    moved_spec = PlotSpec.load(moved_spec_path)
    assert moved_spec.data_sources["default"].path != "exp_depth.csv"
    audit = run_full_audit(moved_spec, base_dir=moved_spec_path.parent)
    assert audit["issue_counts"]["error"] == 0
    assert audit["series_summary"][0]["n_valid"] == 16
    export_figure(moved_spec, dir_b / "moved_render.png", base_dir=moved_spec_path.parent, dpi=110)
    assert (dir_b / "moved_render.png").exists()

    # 2. Export standalone .py into dir_c via CLI, then execute it from unrelated dir_d!
    r_exp = subprocess.run(
        [sys.executable, "-m", "pubfig.cli", "export", str(moved_spec_path), "--formats", "py", "--out-dir", str(dir_c)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert r_exp.returncode == 0, f"Export failed: {r_exp.stderr}"
    exported_py = dir_c / "fig_moved.py"
    assert exported_py.exists()

    env = dict(os.environ, MPLBACKEND="Agg")
    r_run = subprocess.run(
        [sys.executable, str(exported_py)],
        cwd=str(dir_d),  # Completely unrelated CWD!
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert r_run.returncode == 0, f"Exported standalone script failed from unrelated CWD:\n{r_run.stderr}"
    assert (dir_c / "fig_moved.pdf").exists() and (dir_c / "fig_moved.pdf").stat().st_size > 2000
