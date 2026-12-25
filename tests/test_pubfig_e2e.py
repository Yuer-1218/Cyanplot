"""Comprehensive pytest suite for PubFig core engine, 21-template codegen parity, data drift protection, CLI, and MCP."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.io import savemat

from pubfig.auditor import compare_integrity, run_full_audit
from pubfig.codegen import save_standalone_python
from pubfig.data_loader import inspect_data_file
from pubfig.gallery import BUILTIN_GALLERY, build_sample, list_gallery
from pubfig.mcp_server import create_mcp_server
from pubfig.patching import apply_patch
from pubfig.recommender import build_spec_from_recommendation, recommend_for_data
from pubfig.renderer import export_figure
from pubfig.schema import PlotSpec
from pubfig.script_host import render_custom_script
from pubfig.style_sync import StyleSyncOptions, sync_style


def test_all_21_gallery_archetypes_render(tmp_path: Path) -> None:
    """All 21 built-in scientific templates must render cleanly to non-blank PNGs."""
    assert len(BUILTIN_GALLERY) == 21
    for sample_id, entry in BUILTIN_GALLERY.items():
        spec = entry.builder()
        out_png = tmp_path / f"{sample_id}.png"
        export_figure(spec, out_png, dpi=100, use_tex=False)
        assert out_png.exists() and out_png.stat().st_size > 2000, f"Failed rendering {sample_id}"


def test_all_21_gallery_standalone_python_codegen_non_empty(tmp_path: Path) -> None:
    """Regression for Bug 3: ALL 21 templates' exported standalone .py scripts must run with zero pubfig dependency and draw non-empty plots."""
    manifest = []
    for sample_id, entry in BUILTIN_GALLERY.items():
        spec = entry.builder()
        py_path = tmp_path / f"{sample_id}.py"
        png_path = tmp_path / f"{sample_id}_standalone.png"
        save_standalone_python(spec, py_path, export_filename=str(png_path.resolve()), use_tex=False)
        code = py_path.read_text(encoding="utf-8")
        assert "import pubfig" not in code and "from pubfig" not in code
        manifest.append((sample_id, str(py_path), str(png_path)))

    # Execute all 21 standalone scripts in a fresh Python subprocess with ZERO pubfig imported
    runner = r"""
import json, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.image as mpimg

manifest = json.loads(sys.argv[1])
plt.show = lambda *a, **k: None
failures = []

for sid, py_path, png_path in manifest:
    plt.close("all")
    ns = {"__name__": "__main__", "__file__": py_path}
    code = open(py_path, encoding="utf-8").read()
    try:
        exec(compile(code, py_path, "exec"), ns)
    except Exception as exc:
        failures.append(f"{sid}: execution error: {exc}")
        continue

    assert "pubfig" not in sys.modules, f"{sid}: unexpectedly imported pubfig!"
    fig = ns.get("fig")
    if fig is None or not fig.axes:
        failures.append(f"{sid}: no figure or axes created")
        continue

    # Check every primary subplot has drawn artists (lines, collections, patches, images, or containers)
    empty_axes = []
    for i, ax in enumerate(ns.get("axes_list", fig.axes)):
        n_drawn = len(ax.lines) + len(ax.collections) + len(ax.patches) + len(ax.images) + len(ax.containers)
        # Also account for twinx right axis attached to same subplot
        for sibling in fig.axes:
            if sibling is not ax and sibling.get_position().bounds == ax.get_position().bounds:
                n_drawn += len(sibling.lines) + len(sibling.collections) + len(sibling.patches) + len(sibling.images) + len(sibling.containers)
        if n_drawn == 0:
            empty_axes.append(i)
    if empty_axes:
        failures.append(f"{sid}: empty axes indices {empty_axes}")
        continue

    img = mpimg.imread(png_path)
    rgb = img[..., :3]
    # Verify image actually contains drawn content (not blank solid canvas)
    if float(np.std(rgb)) < 0.015:
        failures.append(f"{sid}: rendered PNG appears blank (std={float(np.std(rgb)):.4f})")

if failures:
    print("\n".join(failures), file=sys.stderr)
    sys.exit(1)
print(f"VERIFIED_ALL_{len(manifest)}_STANDALONE_SCRIPTS")
"""
    env = dict(os.environ, MPLBACKEND="Agg")
    proc = subprocess.run([sys.executable, "-c", runner, json.dumps(manifest)], env=env, capture_output=True, text=True, timeout=90)
    assert proc.returncode == 0, f"Standalone codegen parity failures:\n{proc.stderr}\n{proc.stdout}"
    assert "VERIFIED_ALL_21_STANDALONE_SCRIPTS" in proc.stdout


def test_universal_data_loader_and_recommender(tmp_path: Path) -> None:
    """Universal data probe & Data-to-Viz Recommended vs Feasible classification for CSV, MAT, and NPZ."""
    csv_path = tmp_path / "exp_depth.csv"
    snr = np.linspace(0, 18, 19)
    pd.DataFrame(
        {
            "SNR": snr,
            "Proposed": 4.0 * np.exp(-0.2 * snr) + 0.15,
            "Proposed_std": 0.18 * np.exp(-0.12 * snr) + 0.02,
            "MMSE": 4.8 * np.exp(-0.14 * snr) + 0.45,
            "MMSE_std": 0.25 * np.exp(-0.10 * snr) + 0.03,
        }
    ).to_csv(csv_path, index=False)

    probe_csv = inspect_data_file(csv_path)
    assert probe_csv["nrows"] == 19 and len(probe_csv["sha256"]) == 16
    rec_csv = recommend_for_data(csv_path)
    assert any(r.chart_id == "line_band" for r in rec_csv.recommended)
    assert len(rec_csv.feasible) > 0

    mat_path = tmp_path / "field.mat"
    savemat(mat_path, {"x": np.linspace(-1, 1, 12), "y": np.linspace(-1, 1, 10), "gain": np.random.default_rng(0).random((10, 12))})
    probe_mat = inspect_data_file(mat_path)
    assert any(m["name"] == "gain" for m in probe_mat["matrices"])
    assert any(r.chart_id == "heatmap" for r in recommend_for_data(mat_path).recommended)

    npz_path = tmp_path / "bundle.npz"
    np.savez(npz_path, x=np.arange(10), y=np.linspace(1, 10, 10), mat=np.eye(8))
    probe_npz = inspect_data_file(npz_path)
    assert probe_npz["nrows"] == 10 and len(probe_npz["matrices"]) == 1


def test_data_drift_warning_persists_across_mcp_and_cli_theme_patch(tmp_path: Path) -> None:
    """Regression for Bug 1: mutating raw CSV then patching theme via MCP/CLI MUST preserve SOURCE_FILE_DRIFT warning until explicit relock."""
    csv_path = tmp_path / "exp_drift.csv"
    snr = np.linspace(0, 10, 11)
    pd.DataFrame({"SNR": snr, "Proposed": np.exp(-0.2 * snr), "MMSE": np.exp(-0.1 * snr)}).to_csv(csv_path, index=False)

    spec_path = tmp_path / "fig_drift.plot.json"
    spec = build_spec_from_recommendation(csv_path, chart_id="line", theme="ieee_times")
    orig_sha = spec.data_sources["default"].sha256
    assert orig_sha is not None
    spec.save(spec_path)

    # 1. Modify raw CSV data on disk!
    pd.DataFrame({"SNR": snr, "Proposed": 2.5 * np.exp(-0.2 * snr), "MMSE": np.exp(-0.1 * snr)}).to_csv(csv_path, index=False)

    # Audit before patch must flag SOURCE_FILE_DRIFT
    aud1 = run_full_audit(PlotSpec.load(spec_path), base_dir=tmp_path)
    assert len(aud1["drift_alerts"]) == 1
    assert any(i["code"] == "SOURCE_FILE_DRIFT" for i in aud1["issues"])

    # 2. Patch theme via MCP tool `pubfig_patch` -> drift alert MUST NOT be cleared!
    mcp = create_mcp_server()
    tools = {t.name: t.fn for t in mcp._tool_manager.list_tools()}
    res_json = tools["pubfig_patch"](
        spec_path=str(spec_path),
        operations=[{"op": "set_theme", "theme": "nature_npg", "keep_times_font": True}],
    )
    res = json.loads(res_json)
    assert len(res["audit"]["drift_alerts"]) == 1, "MCP theme patch silently cleared SOURCE_FILE_DRIFT!"
    assert any(i["code"] == "SOURCE_FILE_DRIFT" for i in res["audit"]["issues"])

    reloaded = PlotSpec.load(spec_path)
    assert reloaded.data_sources["default"].sha256 == orig_sha, "Locked SHA-256 was silently overwritten!"

    # 3. Also verify CLI `pubfig patch --theme ...` preserves drift warning!
    r_cli = subprocess.run(
        [sys.executable, "-m", "pubfig.cli", "patch", str(spec_path), "--theme", "science_tol", "--audit"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    assert r_cli.returncode == 0
    assert "SOURCE_FILE_DRIFT" in r_cli.stdout
    assert PlotSpec.load(spec_path).data_sources["default"].sha256 == orig_sha

    # 4. Also verify GUI-level `compare_integrity` flags drift!
    diff = compare_integrity(spec, reloaded, base_dir=tmp_path)
    assert diff.data_unchanged is False and diff.status == "data_changed"
    assert any(w.code == "SOURCE_FILE_DRIFT" for w in diff.warnings)

    # 5. Explicit relock via MCP `pubfig_relock_data` clears drift alert intentionally
    relock_res = json.loads(tools["pubfig_relock_data"](spec_path=str(spec_path)))
    assert len(relock_res["audit"]["drift_alerts"]) == 0
    assert PlotSpec.load(spec_path).data_sources["default"].sha256 != orig_sha


def test_silent_clipping_and_tampering_audit(tmp_path: Path) -> None:
    csv_path = tmp_path / "clip.csv"
    snr = np.linspace(0, 18, 19)
    pd.DataFrame({"SNR": snr, "Proposed": np.exp(-0.2 * snr) + 0.01, "MMSE": np.exp(-0.1 * snr) + 0.05}).to_csv(csv_path, index=False)
    spec_orig = build_spec_from_recommendation(csv_path, chart_id="line", theme="ieee_times")

    # Style-only change -> unchanged
    spec_styled = apply_patch(spec_orig, operations=[{"op": "set_theme", "theme": "nature_npg", "keep_times_font": True}])
    diff_ok = compare_integrity(spec_orig, spec_styled, base_dir=tmp_path)
    assert diff_ok.data_unchanged is True and diff_ok.status == "unchanged"

    # Tight xlim -> SILENT_X_CLIP
    spec_clipped = apply_patch(spec_orig, set_fields={"axes[0].xlim": [0.0, 10.0]})
    diff_clip = compare_integrity(spec_orig, spec_clipped, base_dir=tmp_path)
    assert diff_clip.status == "warning" and any(w.code == "SILENT_X_CLIP" for w in diff_clip.warnings)

    # Removing a series -> data_changed
    spec_removed = apply_patch(spec_orig, operations=[{"op": "remove_series", "ax": 0, "series_index": 1}])
    diff_rm = compare_integrity(spec_orig, spec_removed, base_dir=tmp_path)
    assert diff_rm.data_unchanged is False and diff_rm.status == "data_changed"


def test_orthogonal_style_sync_preserves_target_geometry() -> None:
    src_line = build_sample("ieee_line_inset")
    tgt_bar = build_sample("seaborn_grouped_bar")
    tgt_heat = build_sample("plotly_heatmap_contour")

    synced_bar, _ = sync_style(src_line, tgt_bar, StyleSyncOptions())
    assert all(s.type == "bar" for s in synced_bar.axes[0].series)
    assert synced_bar.style.font_family == "Times New Roman"
    assert synced_bar.axes[0].series[0].style.color == "#D62728"
    assert synced_bar.axes[0].series[1].style.color == "#0C5DA5"

    synced_heat, _ = sync_style(src_line, tgt_heat, StyleSyncOptions())
    assert synced_heat.axes[0].series[0].type == "heatmap"
    assert synced_heat.axes[0].series[1].type == "contour"


def test_custom_script_host_and_cli_commands(tmp_path: Path) -> None:
    custom_py = tmp_path / "custom_acoustic.py"
    custom_py.write_text(
        "import numpy as np, matplotlib.pyplot as plt\n"
        "x = np.linspace(0, 10, 80)\n"
        "fig, ax = plt.subplots(figsize=(3.5, 2.5))\n"
        "ax.plot(x, np.sin(x), label=r'$\\sin(x)$')\n"
        "ax.legend(); plt.show()\n",
        encoding="utf-8",
    )
    out = render_custom_script(custom_py, output_path=tmp_path / "custom.png", theme="ieee_times", dpi=130)
    assert out.exists() and out.stat().st_size > 2000

    for cmd in [
        [sys.executable, "-m", "pubfig.cli", "themes"],
        [sys.executable, "-m", "pubfig.cli", "gallery", "list", "--json"],
        [sys.executable, "-m", "pubfig.cli", "setup-agent"],
    ]:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        assert r.returncode == 0, f"CLI failed ({cmd}): {r.stderr}"
