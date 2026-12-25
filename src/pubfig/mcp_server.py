"""Standard stdio MCP Server for PubFig (Claude Code, Codex, Antigravity, Cursor)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from .auditor import lock_spec_fingerprints, run_full_audit
from .codegen import save_standalone_python
from .data_loader import inspect_data_file
from .gallery import build_sample, list_gallery
from .gui.ipc import read_active_session, try_send_open_request
from .host_bridge import complete_gui_request, detect_caller_host, list_gui_requests
from .patching import apply_patch
from .recommender import build_spec_from_recommendation, recommend_for_data
from .renderer import export_figure
from .schema import PlotSpec
from .style_sync import StyleSyncOptions, sync_style
from .themes import FIGURE_SIZE_PRESETS, PALETTES, THEME_DESCRIPTIONS


def _resolve_spec_path(spec_path: Optional[str]) -> Path:
    if spec_path:
        return Path(spec_path).resolve()
    sess = read_active_session(require_live=True)
    active = sess.get("active_file")
    if sess.get("studio_running") and active and Path(active).exists():
        return Path(active).resolve()
    raise ValueError("PubFig Studio is not running and no spec_path was provided. Pass spec_path explicitly or open a figure in PubFig Studio.")


def create_mcp_server():
    try:
        from mcp.server.fastmcp import FastMCP

        mcp = FastMCP("cyanplot")
    except ImportError:
        from mcp.server.mcpserver import MCPServer

        mcp = MCPServer("cyanplot")

    @mcp.tool()
    def pubfig_status() -> str:
        """Return currently focused figure and open tabs in a LIVE PubFig Studio process plus available themes/presets."""
        sess = read_active_session(require_live=True)
        return json.dumps(
            {
                "active_session": sess,
                "themes": list(THEME_DESCRIPTIONS.keys()),
                "palettes": list(PALETTES.keys()),
                "size_presets": list(FIGURE_SIZE_PRESETS.keys()),
            },
            indent=2,
            ensure_ascii=False,
        )

    @mcp.tool()
    def pubfig_inspect(data_path: str, sheet: int = 0, key: Optional[str] = None) -> str:
        """Inspect any scientific data file transparently (columns, shapes, NaNs, SHA-256) and recommend chart types."""
        probe = inspect_data_file(data_path, sheet=sheet, key=key)
        rec = recommend_for_data(data_path).model_dump()
        return json.dumps({"probe": probe, "recommendations": rec}, indent=2, ensure_ascii=False)

    @mcp.tool()
    def pubfig_gallery(category: Optional[str] = None, query: Optional[str] = None) -> str:
        """List or search the 6-category x 21-archetype scientific gallery + personal user templates."""
        items = [
            {
                "sample_id": e.sample_id,
                "title": e.title,
                "category": e.category,
                "theme": e.theme,
                "description": e.description,
                "is_user_sample": e.is_user_sample,
            }
            for e in list_gallery(category=category, query=query)
        ]
        return json.dumps(items, indent=2, ensure_ascii=False)

    @mcp.tool()
    def pubfig_create_from_data(
        data_path: str,
        output_spec: str,
        chart_id: str = "auto",
        theme: str = "ieee_times",
        title: Optional[str] = None,
    ) -> str:
        """Create a new .plot.json figure from a data file with locked SHA-256 data fingerprint."""
        spec = build_spec_from_recommendation(data_path, chart_id=chart_id, theme=theme, title=title)
        saved = spec.save(output_spec)
        return json.dumps({"saved": str(saved.resolve()), "title": spec.meta.title, "theme": spec.style.theme}, ensure_ascii=False)

    @mcp.tool()
    def pubfig_spawn_sample(sample_id: str, output_spec: str) -> str:
        """Instantiate one of the 21 curated gallery archetypes into a .plot.json file."""
        spec = build_sample(sample_id)
        saved = spec.save(output_spec)
        return json.dumps({"saved": str(saved.resolve()), "sample_id": sample_id}, ensure_ascii=False)

    @mcp.tool()
    def pubfig_get_spec(spec_path: Optional[str] = None) -> str:
        """Read the full PlotSpec JSON (including any legend/inset positions dragged by the user in GUI)."""
        p = _resolve_spec_path(spec_path)
        return PlotSpec.load(p).to_json(indent=2)

    @mcp.tool()
    def pubfig_patch(
        spec_path: Optional[str] = None,
        set_fields: Optional[Dict[str, Any]] = None,
        operations: Optional[List[Dict[str, Any]]] = None,
    ) -> str:
        """Apply structured in-place updates to a .plot.json without silently clearing locked data drift warnings."""
        p = _resolve_spec_path(spec_path)
        before = PlotSpec.load(p)
        after = apply_patch(before, set_fields=set_fields, operations=operations)
        # Never overwrite already-locked hashes! Only lock brand-new unlocked sources.
        lock_spec_fingerprints(after, base_dir=p.parent, force=False)
        after.save(p)
        audit = run_full_audit(after, base_dir=p.parent, baseline_spec=before)
        return json.dumps({"saved": str(p), "audit": audit}, indent=2, ensure_ascii=False)

    @mcp.tool()
    def pubfig_relock_data(spec_path: Optional[str] = None) -> str:
        """Explicitly acknowledge updated raw data files and refresh locked SHA-256 fingerprints."""
        p = _resolve_spec_path(spec_path)
        spec = PlotSpec.load(p)
        lock_spec_fingerprints(spec, base_dir=p.parent, force=True)
        spec.save(p)
        audit = run_full_audit(spec, base_dir=p.parent)
        return json.dumps({"relocked": str(p), "audit": audit}, indent=2, ensure_ascii=False)

    @mcp.tool()
    def pubfig_audit(
        spec_path: Optional[str] = None,
        render_preview: bool = True,
        preview_path: Optional[str] = None,
    ) -> str:
        """Audit data integrity (SHA-256 lock, clipping, NaNs, exact series stats) and render a preview PNG for visual inspection."""
        p = _resolve_spec_path(spec_path)
        spec = PlotSpec.load(p)
        report = run_full_audit(spec, base_dir=p.parent)
        if render_preview:
            out_png = Path(preview_path) if preview_path else (Path(tempfile.gettempdir()) / f"pubfig_audit_{p.stem}.png")
            export_figure(spec, out_png, base_dir=p.parent, dpi=180, use_tex=False)
            report["preview_png"] = str(out_png.resolve())
        return json.dumps(report, indent=2, ensure_ascii=False)

    @mcp.tool()
    def pubfig_style_sync(
        source_spec: str,
        target_specs: List[str],
        match_series_by_label: bool = True,
        sync_figure_size: bool = False,
    ) -> str:
        """Sync ONLY visual styling (fonts, palette, markers, axes chrome, label-matched colors) without altering target chart types."""
        src = PlotSpec.load(source_spec)
        opts = StyleSyncOptions(match_series_by_label=match_series_by_label, sync_figure_size=sync_figure_size)
        results = []
        for t in target_specs:
            tp = Path(t).resolve()
            tgt = PlotSpec.load(tp)
            updated, summary = sync_style(src, tgt, opts)
            updated.save(tp)
            results.append({"target": str(tp), "synced": summary})
        return json.dumps(results, indent=2, ensure_ascii=False)

    @mcp.tool()
    def pubfig_open(target_path: Optional[str] = None, caller: Optional[str] = None) -> str:
        """Open or focus a .plot.json / .py / data file in PubFig Studio and bind this Host Agent for deep collaboration."""
        host = detect_caller_host(explicit_caller=caller)
        targets = [str(Path(target_path).resolve())] if target_path else []
        if try_send_open_request(targets, host_info=host.to_dict()):
            return json.dumps({"status": "focused_existing_window", "targets": targets, "host": host.to_dict()}, ensure_ascii=False)
        env = dict(os.environ)
        env["PUBFIG_HOST_JSON"] = json.dumps(host.to_dict(), ensure_ascii=False)
        flags = 0
        if sys.platform == "win32":
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        subprocess.Popen([sys.executable, "-m", "pubfig.cli", "open", "--wait", *targets], creationflags=flags, env=env)
        return json.dumps({"status": "launched_studio", "targets": targets, "host": host.to_dict()}, ensure_ascii=False)

    @mcp.tool()
    def pubfig_get_gui_requests(status: str = "pending") -> str:
        """Read live editing instructions typed by the user inside PubFig Studio's embedded Agent command bar."""
        reqs = list_gui_requests(status=status if status != "all" else None)
        return json.dumps({"requests": reqs}, indent=2, ensure_ascii=False)

    @mcp.tool()
    def pubfig_complete_gui_request(request_id: str, summary: str) -> str:
        """Acknowledge and complete a GUI user command after patching the active figure."""
        updated = complete_gui_request(request_id, summary=summary, status="completed")
        if updated is None:
            raise ValueError(f"Unknown GUI request id: {request_id}")
        return json.dumps({"completed": updated}, indent=2, ensure_ascii=False)

    @mcp.tool()
    def pubfig_export(
        spec_path: Optional[str] = None,
        out_dir: Optional[str] = None,
        formats: Optional[List[str]] = None,
        dpi: int = 600,
        use_tex: bool = False,
    ) -> str:
        """Export publication-grade vector/bitmap figures (PDF/PNG/SVG/EPS) and standalone pure Matplotlib .py code."""
        p = _resolve_spec_path(spec_path)
        spec = PlotSpec.load(p)
        fmts = formats or ["pdf", "png", "py"]
        dst_dir = Path(out_dir).resolve() if out_dir else p.parent
        stem = p.name[: -len(".plot.json")] if p.name.endswith(".plot.json") else p.stem
        img_fmts = [f for f in fmts if f != "py"]
        saved: List[str] = []
        if img_fmts:
            out_paths = [dst_dir / f"{stem}.{ext}" for ext in img_fmts]
            saved.extend(str(x) for x in export_figure(spec, out_paths, base_dir=p.parent, dpi=dpi, use_tex=use_tex))
        if "py" in fmts:
            py_p = save_standalone_python(
                spec,
                dst_dir / f"{stem}.py",
                export_filename=f"{stem}.pdf",
                use_tex=use_tex,
                base_dir=p.parent,
            )
            saved.append(str(py_p))
        return json.dumps({"exported": saved, "dpi": dpi, "use_tex": use_tex}, indent=2, ensure_ascii=False)

    return mcp


def run_stdio() -> None:
    server = create_mcp_server()
    server.run(transport="stdio")


if __name__ == "__main__":
    run_stdio()
