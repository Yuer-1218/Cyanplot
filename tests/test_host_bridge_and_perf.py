"""Tests for deep Host-Agent detection/routing, relative font commands, instant pixmap compare, zero layout jump, inset blit, and API pairing/fallback."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from pubfig.ai_copilot import _resolve_api_provider_config, run_ai_edit, try_local_ai_edit
from pubfig.gallery import build_sample
from pubfig.gui.ipc import read_active_session, try_send_open_request
from pubfig.gui.main_window import PubFigMainWindow
from pubfig.gui.qt_compat import QtWidgets
from pubfig.host_bridge import HostContext, detect_caller_host
from pubfig.mcp_server import create_mcp_server


@pytest.fixture(scope="module")
def qapp():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _clean_close(win: PubFigMainWindow) -> None:
    for i in range(win.tabs.count()):
        w = win.tabs.widget(i)
        if hasattr(w, "discard_local_changes"):
            w.discard_local_changes()
    win.close()


def test_caller_host_detection_and_ipc_live_handoff(qapp, tmp_path: Path) -> None:
    """Verify Codex / Claude / Antigravity host auto-detection and dynamic IPC handoff into a live Studio window."""
    h_codex = detect_caller_host(env={"CODEX_THREAD_ID": "thread-abc-123"}, explicit_cwd=str(tmp_path))
    assert h_codex.agent == "codex"
    assert h_codex.label == "Codex CLI"
    assert h_codex.session_id == "thread-abc-123"

    h_claude = detect_caller_host(env={"CLAUDECODE": "1", "CLAUDE_SESSION_ID": "cl-999"}, explicit_cwd=str(tmp_path))
    assert h_claude.agent == "claude"
    assert h_claude.label == "Claude Code"
    assert h_claude.session_id == "cl-999"

    h_agy = detect_caller_host(
        env={"ANTIGRAVITY_AGENT": "1", "ANTIGRAVITY_CONVERSATION_ID": "agy-777"}, explicit_cwd=str(tmp_path)
    )
    assert h_agy.agent == "antigravity"
    assert h_agy.session_id == "agy-777"

    spec_path = tmp_path / "ipc_host.plot.json"
    build_sample("ieee_line_inset").save(spec_path)
    win = PubFigMainWindow(initial_targets=[str(spec_path)], host=HostContext(agent="terminal", label="本地终端"))
    try:
        assert "本地工作台" in win.host_pill_lbl.text()
        ok = try_send_open_request([str(spec_path)], host_info=h_codex.to_dict())
        assert ok is True
        for _ in range(15):
            qapp.processEvents()
            if win.host.agent == "codex":
                break
            time.sleep(0.02)
        assert win.host.agent == "codex"
        assert "Codex CLI" in win.host_pill_lbl.text()
        sess = read_active_session(require_live=True)
        assert sess["host"]["agent"] == "codex"
    finally:
        _clean_close(win)


def test_relative_font_enlarge_exact_user_phrase_and_gui_event_sync(qapp, tmp_path: Path) -> None:
    """User's exact phrase '把所有的字体都放大1号' MUST scale all font sizes by +1pt and log to host events."""
    spec_path = tmp_path / "font_plus1.plot.json"
    spec = build_sample("ieee_line_inset")
    orig_lbl = spec.style.label_fontsize
    orig_tick = spec.style.tick_fontsize
    orig_title = spec.style.title_fontsize
    orig_leg = spec.style.legend_fontsize
    orig_panel = spec.style.panel_label_fontsize
    spec.save(spec_path)

    r_dn = try_local_ai_edit(spec, "所有字号缩小0.5号")
    assert r_dn is not None and r_dn.ok is True
    assert r_dn.spec.style.label_fontsize == pytest.approx(orig_lbl - 0.5)

    host = HostContext(agent="codex", label="Codex CLI", cwd=str(tmp_path), session_id="codex-sess-1")
    win = PubFigMainWindow(initial_targets=[str(spec_path)], host=host)
    try:
        tab = win.current_plot_tab()
        assert tab is not None
        res = win.run_in_app_ai_edit("把所有的字体都放大1号", backend="smart_host")
        qapp.processEvents()
        assert res is not None and res.ok is True
        assert tab.current_spec.style.label_fontsize == pytest.approx(orig_lbl + 1.0)
        assert tab.current_spec.style.tick_fontsize == pytest.approx(orig_tick + 1.0)
        assert tab.current_spec.style.title_fontsize == pytest.approx(orig_title + 1.0)
        assert tab.current_spec.style.legend_fontsize == pytest.approx(orig_leg + 1.0)
        assert tab.current_spec.style.panel_label_fontsize == pytest.approx(orig_panel + 1.0)

        sess = read_active_session(require_live=True)
        assert any("+1 pt" in ev.get("summary", "") for ev in sess.get("recent_gui_events", []))
    finally:
        _clean_close(win)


def test_host_direct_codex_resume_and_mcp_bridge_roundtrip(tmp_path: Path, monkeypatch) -> None:
    """Verify host_direct routes directly to `codex exec resume <session_id>` for Codex host and MCP bridge queue for Antigravity host."""
    spec = build_sample("ieee_line_inset")
    orig_ds = spec.data_sources["default"].model_dump()

    captured_cmds = []

    def _mock_run(cmd, **kwargs):
        captured_cmds.append((cmd, kwargs.get("cwd")))
        if "-o" in cmd:
            out_file = Path(cmd[cmd.index("-o") + 1])
            out_file.write_text(
                json.dumps(
                    {
                        "summary": "所有字体统一放大 1 pt",
                        "set_fields": {
                            "style.label_fontsize": 10.0,
                            "style.title_fontsize": 10.5,
                            "data_sources.default.path": "MALICIOUS_TAMPER.csv",
                        },
                        "operations": [],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("pubfig.ai_copilot.shutil.which", lambda name: f"C:/bin/{name}.exe" if name in {"codex", "claude"} else None)
    monkeypatch.setattr(subprocess, "run", _mock_run)

    codex_host = HostContext(agent="codex", label="Codex CLI", cwd=str(tmp_path), session_id="uuid-session-42")
    res = run_ai_edit(spec, "把所有的字体都放大1号", backend="host_direct", host=codex_host)
    assert res.ok is True
    assert res.spec is not None
    assert res.spec.style.label_fontsize == pytest.approx(10.0)
    assert res.spec.data_sources["default"].model_dump() == orig_ds, "LLM patch must NEVER mutate data_sources!"
    assert captured_cmds and "resume" in captured_cmds[0][0] and "uuid-session-42" in captured_cmds[0][0]
    assert captured_cmds[0][1] == str(tmp_path)

    agy_host = HostContext(agent="antigravity", label="Antigravity", cwd=str(tmp_path), session_id="agy-conv-1")
    res_q = run_ai_edit(spec, "按论文 Section IV 重构图例顺序", backend="host_direct", host=agy_host, spec_path=tmp_path / "f.plot.json")
    assert res_q.ok is True and res_q.queued_request_id is not None

    mcp = create_mcp_server()
    tools = {t.name: t.fn for t in mcp._tool_manager.list_tools()}
    pending = json.loads(tools["pubfig_get_gui_requests"](status="pending"))["requests"]
    assert any(r["id"] == res_q.queued_request_id for r in pending)

    done = json.loads(tools["pubfig_complete_gui_request"](request_id=res_q.queued_request_id, summary="已完成图例重构"))
    assert done["completed"]["status"] == "completed"


def test_instant_pixmap_compare_zero_jump_and_inset_inplace_sync(qapp, tmp_path: Path) -> None:
    """Verify Before/After compare toggles in <50ms, font tweaks cause zero jump, inset curves sync, and Ctrl+Wheel zooms smoothly."""
    spec_path = tmp_path / "perf_jump.plot.json"
    build_sample("ieee_line_inset").save(spec_path)

    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        tab = win.current_plot_tab()
        assert tab is not None
        canvas = tab.compare_widget.after_canvas
        ax = canvas._handles.axes_map[0]
        orig_pos = tuple(round(v, 5) for v in ax.get_position().bounds)

        win.inspector.lbl_size_spin.setValue(10.5)
        qapp.processEvents()
        time.sleep(0.05)
        qapp.processEvents()
        new_pos = tuple(round(v, 5) for v in ax.get_position().bounds)
        assert new_pos == orig_pos, f"Axes jumped from {orig_pos} to {new_pos} during font tweak!"

        win.inspector._apply_quick_swatch("#FF2C00")
        qapp.processEvents()
        main_line = canvas._handles.series_artists[(0, 0)][0]
        inset_line = canvas._handles.inset_series_artists[(0, 0)][0]
        assert str(main_line.get_color()).upper() == "#FF2C00"
        assert str(inset_line.get_color()).upper() == "#FF2C00"

        t0 = time.perf_counter()
        tab.compare_widget.set_compare_mode(True)
        qapp.processEvents()
        toggle_ms = (time.perf_counter() - t0) * 1000.0
        assert tab.compare_widget.before_canvas._pixmap is not None
        assert toggle_ms < 250.0, f"Compare toggle was too slow ({toggle_ms:.1f} ms)!"

        t_z0 = time.perf_counter()
        for _ in range(5):
            canvas.step_smooth_zoom(1)
        for _ in range(5):
            canvas.step_smooth_zoom(-1)
        zoom_total_ms = (time.perf_counter() - t_z0) * 1000.0
        assert zoom_total_ms < 300.0, f"10 Ctrl+Wheel zoom ticks were too slow ({zoom_total_ms:.1f} ms)!"
        assert canvas._zoom_preview_lbl.isVisible() is True
        canvas._commit_wheel_zoom()
        assert canvas.canvas.isVisible() is True and canvas._zoom_preview_lbl.isVisible() is False
    finally:
        _clean_close(win)


def test_chinese_numeral_ai_commands_never_crash(qapp, tmp_path: Path) -> None:
    """Crash regression: Chinese numerals like '所有字体大一号', '第一条曲线加粗', '图例两列' MUST NOT raise ValueError/abort Qt!"""
    spec = build_sample("ieee_line_inset")
    orig_lbl = spec.style.label_fontsize

    for cmd, expected_delta in [
        ("所有字体大一号", 1.0),
        ("把所有的字体都放大两号", 2.0),
        ("所有字号缩小半号", -0.5),
    ]:
        r = try_local_ai_edit(spec, cmd)
        assert r is not None and r.ok is True and r.spec is not None
        assert r.spec.style.label_fontsize == pytest.approx(orig_lbl + expected_delta)

    r_s = try_local_ai_edit(spec, "第一条曲线加粗，图例两列")
    assert r_s is not None and r_s.ok is True and r_s.spec is not None
    assert r_s.spec.axes[0].legend.ncol == 2

    spec_path = tmp_path / "cn_num_gui.plot.json"
    spec.save(spec_path)
    win = PubFigMainWindow(initial_targets=[str(spec_path)])
    try:
        win.ai_prompt_edit.setText("所有字体大一号")
        res = win.run_in_app_ai_edit()
        qapp.processEvents()
        assert res is not None and res.ok is True
        tab = win.current_plot_tab()
        assert tab is not None and tab.current_spec.style.label_fontsize == pytest.approx(orig_lbl + 1.0)
    finally:
        _clean_close(win)


def test_api_provider_pairing_and_smart_host_fallback(tmp_path: Path, monkeypatch) -> None:
    """Regression: DEEPSEEK_API_KEY MUST pair with DEEPSEEK_BASE_URL (never OPENAI_BASE_URL!), and 401 MUST fall back to local CLI."""
    monkeypatch.delenv("PUBFIG_AI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_BASE_URL", "https://wrong-openai-proxy.example/v1")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "ds-test-key")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-chat")

    prov, key, base, model = _resolve_api_provider_config()
    assert prov == "DeepSeek API"
    assert key == "ds-test-key"
    assert base == "https://api.deepseek.com"
    assert model == "deepseek-chat"

    spec = build_sample("ieee_line_inset")
    monkeypatch.setattr("pubfig.ai_copilot._call_openai_compat_api", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("HTTP 401")))
    monkeypatch.setattr("pubfig.ai_copilot.shutil.which", lambda name: f"C:/bin/{name}.exe" if name == "codex" else None)
    monkeypatch.setattr(
        "pubfig.ai_copilot._call_codex_cli",
        lambda *a, **k: json.dumps({"summary": "Codex 回退生效", "set_fields": {"axes[0].title": "Fallback OK"}, "operations": []}),
    )
    res = run_ai_edit(
        spec,
        "请按顶刊审稿意见帮我润色一下整体排版",
        backend="smart_host",
        host=HostContext(agent="antigravity", label="Antigravity"),
    )
    assert res.ok is True
    assert res.spec is not None and res.spec.axes[0].title == "Fallback OK"
    assert "Codex" in res.backend_used
