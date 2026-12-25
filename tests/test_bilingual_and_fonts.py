"""Tests for font preset switching, CJK fallback fonts, lossless EN <-> ZH figure bilingual toggle, and Studio UI EN/ZH switch."""

from __future__ import annotations

import os
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from pubfig.ai_copilot import try_local_ai_edit
from pubfig.auditor import compare_integrity
from pubfig.bilingual import detect_spec_language, switch_spec_language
from pubfig.gallery import build_sample
from pubfig.gui.main_window import PubFigMainWindow
from pubfig.gui.qt_compat import QtWidgets
from pubfig.schema import PlotSpec


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _clean_close(win: PubFigMainWindow) -> None:
    for i in range(win.tabs.count()):
        w = win.tabs.widget(i)
        if hasattr(w, "discard_local_changes"):
            w.discard_local_changes()
    win.close()


def test_font_presets_cjk_fallback_and_ai_font_commands(qapp, tmp_path: Path) -> None:
    """Verify 1-click font presets (toolbar + inspector), CJK font selector, and Chinese AI font commands."""
    spec_path = tmp_path / "font_switch.plot.json"
    build_sample("ieee_line_inset").save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        tab = win.current_plot_tab()
        assert tab is not None

        # 1. Switch font preset from top toolbar (`arial_yahei`)
        idx_ay = win.font_quick_combo.findData("arial_yahei")
        assert idx_ay >= 0
        win.font_quick_combo.setCurrentIndex(idx_ay)
        qapp.processEvents()
        assert tab.current_spec.style.font_family == "Arial"
        assert tab.current_spec.style.cjk_fallback == "Microsoft YaHei"
        assert tab.current_spec.style.math_fontset == "dejavusans"

        # 2. Switch CJK fallback directly in Inspector (`KaiTi`)
        idx_kt = win.inspector.cjk_font_combo.findData("KaiTi")
        assert idx_kt >= 0
        win.inspector.cjk_font_combo.setCurrentIndex(idx_kt)
        qapp.processEvents()
        assert tab.current_spec.style.cjk_fallback == "KaiTi"
        assert tab.current_spec.style.font_family == "Arial"

        # 3. Natural-language AI font commands
        r1 = try_local_ai_edit(tab.current_spec, "中文字体改成微软雅黑")
        assert r1 is not None and r1.ok and r1.spec.style.cjk_fallback == "Microsoft YaHei"
        assert r1.spec.style.font_family == "Arial"

        r2 = try_local_ai_edit(tab.current_spec, "字体换成黑体")
        assert r2 is not None and r2.ok and r2.spec.style.font_family == "SimHei"
        assert r2.spec.style.cjk_fallback == "SimHei"
    finally:
        _clean_close(win)


def test_lossless_bilingual_en_zh_roundtrip_preserves_math_edits_and_sha256(qapp, tmp_path: Path) -> None:
    """Verify EN -> ZH -> EN -> ZH preserves $LaTeX$ math, manual edits in both languages, and SHA-256 data integrity."""
    spec_path = tmp_path / "bilingual_fig.plot.json"
    spec = build_sample("ieee_line_inset")
    spec.axes[0].title = "Surface Roughness Comparison"
    spec.axes[0].xlabel = r"Surface Roughness $\sigma_h$ (m)"
    spec.axes[0].ylabel = r"Depth RMSE $\sigma_z$ (m)"
    spec.axes[0].annotations[0].text = r"$2.54\times$ tighter"
    spec.save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        tab = win.current_plot_tab()
        assert tab is not None
        baseline = tab.baseline_spec.model_copy(deep=True)
        assert detect_spec_language(tab.current_spec) == "en"

        # 1. Switch EN -> ZH (offline deterministic glossary for fast test)
        zh_spec = win.switch_figure_language("zh", use_ai=False)
        qapp.processEvents()
        assert zh_spec is not None
        assert detect_spec_language(tab.current_spec) == "zh"
        assert "海面粗糙度" in tab.current_spec.axes[0].xlabel
        assert r"$\sigma_h$" in tab.current_spec.axes[0].xlabel
        assert r"$\sigma_z$" in tab.current_spec.axes[0].ylabel
        assert r"$2.54\times$" in tab.current_spec.axes[0].annotations[0].text
        assert "en" in tab.current_spec.i18n_texts and "zh" in tab.current_spec.i18n_texts

        # Data SHA-256 MUST be 100% untouched!
        diff = compare_integrity(baseline, tab.current_spec, base_dir=tab.base_dir)
        assert diff.status == "unchanged"

        # 2. Manually customize Chinese title via real inline canvas edit, then switch ZH -> EN -> MUST restore exact English!
        assert tab.compare_widget.after_canvas.edit_text_element("title", 0, -1, "定制中文标题") is True
        qapp.processEvents()
        t0 = time.perf_counter()
        en_back = win.switch_figure_language("en", use_ai=False)
        qapp.processEvents()
        assert en_back is not None
        assert tab.current_spec.axes[0].title == "Surface Roughness Comparison"
        assert tab.current_spec.axes[0].xlabel == r"Surface Roughness $\sigma_h$ (m)"

        # 3. Switch EN -> ZH again -> MUST restore our custom Chinese title from cache!
        zh_back = win.switch_figure_language("zh", use_ai=False)
        qapp.processEvents()
        assert zh_back is not None
        assert tab.current_spec.axes[0].title == "定制中文标题"
        assert (time.perf_counter() - t0) < 5.0

        # 4. Also verify saving & reloading preserves BOTH bilingual layers cleanly!
        assert tab.accept_and_save() is True
        reloaded = PlotSpec.load(spec_path)
        assert "en" in reloaded.i18n_texts and "zh" in reloaded.i18n_texts
        switched_back, _, used_cache = switch_spec_language(reloaded, "en", use_ai=False)
        assert used_cache is True
        assert switched_back.axes[0].title == "Surface Roughness Comparison"
    finally:
        _clean_close(win)


def test_studio_ui_bilingual_toggle_and_no_clipping(qapp, tmp_path: Path) -> None:
    """Verify Studio UI switches cleanly between Chinese and English with zero horizontal clipping across all 5 tabs."""
    spec_path = tmp_path / "ui_lang.plot.json"
    build_sample("ieee_line_inset").save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        win.show()
        qapp.processEvents()
        assert win.ui_lang == "zh"
        assert win.inspector.tabText(0) == "风格"

        for lang, expected_tab0 in (("en", "Style"), ("zh", "风格")):
            win.set_ui_language(lang)
            qapp.processEvents()
            assert win.inspector.tabText(0) == expected_tab0
            for idx in range(win.inspector.count()):
                win.inspector.setCurrentIndex(idx)
                qapp.processEvents()
                scroll = win.inspector.widget(idx)
                assert isinstance(scroll, QtWidgets.QScrollArea)
                vp_w = scroll.viewport().width()
                inner = scroll.widget()
                assert inner is not None
                assert inner.width() <= vp_w + 2, f"Clipped in {lang} UI tab {idx}: {inner.width()} > {vp_w}"
    finally:
        _clean_close(win)
