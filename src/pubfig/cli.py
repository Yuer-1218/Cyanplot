"""PubFig CLI: designed for effortless invocation inside Codex, Claude Code, DSH, Antigravity, and terminal."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .agent_setup import format_setup_guide, install_agent_integrations
from .auditor import lock_spec_fingerprints, run_full_audit
from .codegen import save_standalone_python
from .data_loader import inspect_data_file
from .gallery import build_sample, list_gallery
from .gui.ipc import read_active_session, try_send_open_request
from .host_bridge import HostContext, detect_caller_host
from .patching import apply_patch
from .recommender import build_spec_from_recommendation, recommend_for_data
from .renderer import export_figure
from .schema import PlotSpec
from .style_sync import StyleSyncOptions, sync_style
from .themes import FIGURE_SIZE_PRESETS, PALETTES, THEME_DESCRIPTIONS


def _parse_scalar(text: str) -> Any:
    try:
        return json.loads(text)
    except Exception:
        return text


def _resolve_active_or_arg(spec_arg: Optional[str]) -> Path:
    if spec_arg:
        return Path(spec_arg).resolve()
    sess = read_active_session(require_live=True)
    active = sess.get("active_file")
    if sess.get("studio_running") and active and Path(active).exists():
        return Path(active).resolve()
    raise SystemExit("Error: PubFig Studio is not running and no .plot.json path was provided.")


def _spawn_detached_gui(targets: List[str], host: Optional[HostContext] = None) -> None:
    exe = Path(sys.executable)
    if sys.platform == "win32":
        pyw = exe.with_name("pythonw.exe")
        if pyw.exists():
            exe = pyw
    cmd = [str(exe), "-m", "pubfig.cli", "open", "--wait", *targets]
    log_dir = Path.home() / ".pubfig"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = (log_dir / "gui.log").open("ab")
    env = dict(os.environ)
    if host is not None:
        env["CYANPLOT_HOST_JSON"] = json.dumps(host.to_dict(), ensure_ascii=False)
        env["PUBFIG_HOST_JSON"] = env["CYANPLOT_HOST_JSON"]
    kwargs: Dict[str, Any] = {"env": env}
    if sys.platform == "win32":
        kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        )
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(cmd, stdout=log_file, stderr=log_file, **kwargs)


def cmd_open(args: argparse.Namespace) -> int:
    host = detect_caller_host(
        explicit_caller=getattr(args, "caller", None),
        explicit_session_id=getattr(args, "session_id", None),
    )
    targets: List[str] = []
    if args.sample:
        targets.append(f"sample:{args.sample}")
    for t in args.targets:
        targets.append(str(Path(t).resolve()) if Path(t).exists() else t)

    if not args.wait:
        if try_send_open_request(targets, host_info=host.to_dict()):
            print(f"[Cyanplot] Sent to existing studio window (host={host.label}): {', '.join(targets) or 'focus'}")
            return 0
        _spawn_detached_gui(targets, host=host)
        print(f"[Cyanplot] Launched desktop studio in background (host={host.label}, targets={', '.join(targets) or 'default'}).")
        return 0

    from .gui.main_window import launch_gui

    return launch_gui(targets=targets or None, host=host)


def cmd_status(args: argparse.Namespace) -> int:
    sess = read_active_session(require_live=True)
    if args.json:
        print(json.dumps(sess, indent=2, ensure_ascii=False))
    else:
        print(f"Studio running: {sess.get('studio_running', False)}")
        print(f"Active figure : {sess.get('active_file') or '(none)'}")
        print(f"Open tabs     : {len(sess.get('open_files', []))}")
        for fp in sess.get("open_files", []):
            print(f"  - {fp}")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    probe = inspect_data_file(args.data_file, sheet=args.sheet, key=args.key)
    rec = recommend_for_data(args.data_file)
    if args.json:
        print(json.dumps({"probe": probe, "recommendations": rec.model_dump()}, indent=2, ensure_ascii=False))
        return 0

    print(f"File   : {probe['file']}")
    print(f"SHA256 : {probe['sha256']} | Rows: {probe['nrows']} | Cols: {probe['ncols']}")
    if probe["columns"]:
        print("\nColumns:")
        for c in probe["columns"]:
            extra = f"[{c['min']:.4g}, {c['max']:.4g}]" if c.get("min") is not None else f"sample={c['sample'][:3]}"
            print(f"  - {c['name']} ({c['dtype']}, valid={c['n_valid']}, nan={c['n_nan']}): {extra}")
    if probe["matrices"]:
        print("\n2D Matrices:")
        for m in probe["matrices"]:
            print(f"  - {m['name']} shape={m['shape']} range=[{m['min']}, {m['max']}] nan={m['n_nan']}")
    print("\n★ Recommended Charts:")
    for opt in rec.recommended:
        print(f"  [{int(opt.score*100):2d}%] {opt.chart_id:<15} {opt.title} — {opt.reason}")
    if rec.feasible:
        print("\n✓ Feasible Charts:")
        for opt in rec.feasible:
            print(f"  [{int(opt.score*100):2d}%] {opt.chart_id:<15} {opt.title} — {opt.reason}")
    return 0


def cmd_recommend(args: argparse.Namespace) -> int:
    rec = recommend_for_data(args.data_file)
    if args.json:
        print(json.dumps(rec.model_dump(), indent=2, ensure_ascii=False))
        return 0
    print(f"Data: {rec.profile.source} ({rec.profile.nrows}x{rec.profile.ncols}, sha={rec.profile.sha256})")
    print("\n★ Recommended:")
    for opt in rec.recommended:
        print(f"  - {opt.chart_id:<15} {opt.title} ({opt.category}): {opt.reason}")
    print("\n✓ Feasible:")
    for opt in rec.feasible:
        print(f"  - {opt.chart_id:<15} {opt.title} ({opt.category}): {opt.reason}")
    if rec.excluded:
        print("\n✗ Excluded:")
        for k, v in rec.excluded.items():
            print(f"  - {k}: {v}")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    p = Path(args.data_file)
    out = Path(args.output) if args.output else p.with_name(f"{p.stem}.plot.json")
    spec = build_spec_from_recommendation(p, chart_id=args.chart, theme=args.theme, title=args.title)
    saved = spec.save(out)
    print(f"[PubFig] Created {saved.resolve()} (theme={spec.style.theme}, title={spec.meta.title})")
    if args.open:
        if not try_send_open_request([str(saved.resolve())]):
            _spawn_detached_gui([str(saved.resolve())])
    return 0


def cmd_patch(args: argparse.Namespace) -> int:
    p = _resolve_active_or_arg(args.spec)
    before = PlotSpec.load(p)
    set_fields: Dict[str, Any] = {}
    for item in args.set or []:
        if "=" not in item:
            raise SystemExit(f"Invalid --set syntax (expected key=value): {item}")
        k, v = item.split("=", 1)
        set_fields[k.strip()] = _parse_scalar(v.strip())

    ops: List[Dict[str, Any]] = []
    if args.theme:
        ops.append({"op": "set_theme", "theme": args.theme, "keep_times_font": not args.allow_theme_font})
    if args.palette:
        ops.append({"op": "set_palette", "palette": args.palette})
    if args.size:
        ops.append({"op": "set_size_preset", "preset": args.size})
    if args.ops:
        ops.extend(json.loads(args.ops))

    after = apply_patch(before, set_fields=set_fields, operations=ops)
    # Preserve existing locked data hashes so SOURCE_FILE_DRIFT is never silently cleared
    lock_spec_fingerprints(after, base_dir=p.parent, force=False)
    after.save(p)
    print(f"[PubFig] Patched in-place: {p}")

    if args.audit:
        rep = run_full_audit(after, base_dir=p.parent, baseline_spec=before)
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    p = _resolve_active_or_arg(args.spec)
    spec = PlotSpec.load(p)
    if args.relock:
        lock_spec_fingerprints(spec, base_dir=p.parent, force=True)
        spec.save(p)
        print(f"[PubFig] Explicitly relocked data SHA-256 fingerprints for: {p}")
    baseline = PlotSpec.load(args.baseline) if args.baseline else None
    report = run_full_audit(spec, base_dir=p.parent, baseline_spec=baseline)
    if args.preview:
        out_png = Path(args.preview).resolve()
        export_figure(spec, out_png, base_dir=p.parent, dpi=args.dpi, use_tex=False)
        report["preview_png"] = str(out_png)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        cnt = report["issue_counts"]
        print(f"Spec   : {p}")
        print(f"SHA256 : {report['overall_data_sha256']} | Errors={cnt['error']} Warnings={cnt['warning']} Info={cnt['info']}")
        for st in report["series_summary"]:
            print(f"  • {st['ax_id']}/{st['label']} ({st['chart_type']}): n={st['n_valid']}, nan={st['n_nan']}, y=[{st['y_min']}, {st['y_max']}]")
        for iss in report["issues"]:
            print(f"  [{iss['severity'].upper()}] {iss['location']}: {iss['message']}")
        if "preview_png" in report:
            print(f"Preview: {report['preview_png']}")
    return 0


def cmd_style_sync(args: argparse.Namespace) -> int:
    src = PlotSpec.load(args.source)
    opts = StyleSyncOptions(
        sync_typography=not args.no_typography,
        sync_palette=not args.no_palette,
        sync_markers_and_lines=not args.no_markers,
        match_series_by_label=not args.no_label_match,
        sync_axes_chrome=not args.no_chrome,
        sync_figure_size=args.sync_size,
    )
    for t in args.targets:
        tp = Path(t).resolve()
        tgt = PlotSpec.load(tp)
        updated, summary = sync_style(src, tgt, opts)
        updated.save(tp)
        print(f"[PubFig] Synced style -> {tp.name}: {' | '.join(summary)}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    p = _resolve_active_or_arg(args.spec)
    spec = PlotSpec.load(p)
    fmts = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    dst_dir = Path(args.out_dir).resolve() if args.out_dir else p.parent
    stem = args.name or (p.name[: -len(".plot.json")] if p.name.endswith(".plot.json") else p.stem)

    img_fmts = [f for f in fmts if f != "py"]
    saved: List[Path] = []
    if img_fmts:
        targets = [dst_dir / f"{stem}.{ext}" for ext in img_fmts]
        saved.extend(export_figure(spec, targets, base_dir=p.parent, dpi=args.dpi, use_tex=args.usetex))
    if "py" in fmts:
        saved.append(
            save_standalone_python(
                spec,
                dst_dir / f"{stem}.py",
                export_filename=f"{stem}.pdf",
                use_tex=args.usetex,
                base_dir=p.parent,
            )
        )
    for s in saved:
        print(f"[PubFig] Exported: {s}")
    return 0


def cmd_gallery(args: argparse.Namespace) -> int:
    if args.gallery_cmd == "spawn":
        spec = build_sample(args.sample_id)
        out = Path(args.output) if args.output else Path(f"{args.sample_id.replace(':', '_')}.plot.json")
        saved = spec.save(out)
        print(f"[PubFig] Spawned sample '{args.sample_id}' -> {saved.resolve()}")
        if args.open:
            if not try_send_open_request([str(saved.resolve())]):
                _spawn_detached_gui([str(saved.resolve())])
        return 0

    items = list_gallery(category=args.category, query=args.query)
    if args.json:
        print(
            json.dumps(
                [{"id": e.sample_id, "title": e.title, "category": e.category, "theme": e.theme, "description": e.description} for e in items],
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        for e in items:
            print(f"  {e.sample_id:<24} [{e.category}] ({e.theme}) — {e.title}")
    return 0


def cmd_themes(_args: argparse.Namespace) -> int:
    print("Themes:")
    for k, d in THEME_DESCRIPTIONS.items():
        print(f"  {k:<20} {d}")
    print("\nPalettes:")
    for k, (lbl, cols) in PALETTES.items():
        print(f"  {k:<20} {lbl} ({len(cols)} colors)")
    print("\nJournal Size Presets:")
    for k, pr in FIGURE_SIZE_PRESETS.items():
        print(f"  {k:<20} {pr.label}")
    return 0


def cmd_mcp(_args: argparse.Namespace) -> int:
    from .mcp_server import run_stdio

    run_stdio()
    return 0


def cmd_setup_agent(args: argparse.Namespace) -> int:
    if args.install:
        targets = [t.strip() for t in args.install.split(",") if t.strip()]
        res = install_agent_integrations(targets)
        for k, paths in res.items():
            print(f"[Cyanplot] Installed hybrid /cyanplot skill for '{k}':")
            for fp in paths:
                print(f"  ✓ {fp}")
        print("\nMCP Config Snippet:")
        print(format_setup_guide())
    else:
        print(format_setup_guide())
    return 0


def build_parser() -> argparse.ArgumentParser:
    from . import __version__

    parser = argparse.ArgumentParser(
        prog="cyanplot",
        description="Cyanplot — Cross-Platform Agent-Native Scientific Plotting Studio for Matplotlib",
    )
    parser.add_argument("-V", "--version", action="version", version=f"cyanplot {__version__}")
    sub = parser.add_subparsers(dest="command")

    p_open = sub.add_parser("open", help="Open Cyanplot desktop studio (non-blocking single-instance by default)")
    p_open.add_argument("targets", nargs="*", help=".plot.json, .py script, or data files")
    p_open.add_argument("--sample", help="Open a built-in gallery sample directly by ID")
    p_open.add_argument("--caller", default=None, help="Explicit calling Agent host (codex, claude, antigravity, cursor, dsh)")
    p_open.add_argument("--session-id", default=None, help="Optional host conversation/thread ID for deep session resume")
    p_open.add_argument("--wait", action="store_true", help="Run GUI in foreground and wait until closed")
    p_open.set_defaults(func=cmd_open)

    p_st = sub.add_parser("status", help="Show active figure focused in Cyanplot Studio")
    p_st.add_argument("--json", action="store_true")
    p_st.set_defaults(func=cmd_status)

    p_ins = sub.add_parser("inspect", help="Transparently inspect any scientific data file + SHA-256 + chart suggestions")
    p_ins.add_argument("data_file")
    p_ins.add_argument("--sheet", default=0)
    p_ins.add_argument("--key", default=None)
    p_ins.add_argument("--json", action="store_true")
    p_ins.set_defaults(func=cmd_inspect)

    p_rec = sub.add_parser("recommend", help="Get Recommended vs Feasible chart types for a dataset")
    p_rec.add_argument("data_file")
    p_rec.add_argument("--json", action="store_true")
    p_rec.set_defaults(func=cmd_recommend)

    p_init = sub.add_parser("init", help="Create a .plot.json figure from a data file with locked SHA-256")
    p_init.add_argument("data_file")
    p_init.add_argument("-o", "--output", help="Output .plot.json path")
    p_init.add_argument("--chart", default="auto", help="Chart ID from `pubfig recommend` or `auto`")
    p_init.add_argument("--theme", default="ieee_times")
    p_init.add_argument("--title", default=None)
    p_init.add_argument("--open", action="store_true")
    p_init.set_defaults(func=cmd_init)

    p_pat = sub.add_parser("patch", help="Apply structured in-place edits to a .plot.json (auto-triggers live compare in GUI)")
    p_pat.add_argument("spec", nargs="?", default=None, help="Target .plot.json (defaults to active GUI tab)")
    p_pat.add_argument("--set", action="append", help="Dot-path assignment e.g. axes[0].xlabel='SNR (dB)'")
    p_pat.add_argument("--theme", help="Switch theme")
    p_pat.add_argument("--allow-theme-font", action="store_true", help="Allow theme to replace Times New Roman")
    p_pat.add_argument("--palette", help="Switch palette name")
    p_pat.add_argument("--size", help="Apply journal size preset")
    p_pat.add_argument("--ops", help="JSON array of high-level patch operations")
    p_pat.add_argument("--audit", action="store_true", help="Print integrity audit diff after patching")
    p_pat.set_defaults(func=cmd_patch)

    p_aud = sub.add_parser("audit", help="Audit data fingerprint, silent clipping, NaNs, and optionally render preview PNG")
    p_aud.add_argument("spec", nargs="?", default=None)
    p_aud.add_argument("--preview", help="Render preview PNG to this path for AI visual audit")
    p_aud.add_argument("--dpi", type=int, default=180)
    p_aud.add_argument("--baseline", help="Optional baseline .plot.json to diff against")
    p_aud.add_argument("--relock", action="store_true", help="Explicitly accept drifted data files and update locked SHA-256")
    p_aud.add_argument("--json", action="store_true")
    p_aud.set_defaults(func=cmd_audit)

    p_sync = sub.add_parser("style-sync", help="Sync ONLY visual style across figures without changing target chart types")
    p_sync.add_argument("--from", dest="source", required=True, help="Source .plot.json")
    p_sync.add_argument("--to", dest="targets", nargs="+", required=True, help="Target .plot.json files")
    p_sync.add_argument("--no-typography", action="store_true")
    p_sync.add_argument("--no-palette", action="store_true")
    p_sync.add_argument("--no-markers", action="store_true")
    p_sync.add_argument("--no-label-match", action="store_true")
    p_sync.add_argument("--no-chrome", action="store_true")
    p_sync.add_argument("--sync-size", action="store_true", help="Also sync width/height inches (off by default)")
    p_sync.set_defaults(func=cmd_style_sync)

    p_exp = sub.add_parser("export", help="Export publication PDF/PNG/SVG/EPS and standalone pure Matplotlib .py code")
    p_exp.add_argument("spec", nargs="?", default=None)
    p_exp.add_argument("--formats", default="pdf,png,py", help="Comma-separated formats: pdf,png,svg,eps,py")
    p_exp.add_argument("--dpi", type=int, default=600)
    p_exp.add_argument("--usetex", action="store_true", help="Enable true LaTeX (usetex=True) via TeX Live")
    p_exp.add_argument("--out-dir", default=None)
    p_exp.add_argument("--name", default=None, help="Output file stem")
    p_exp.set_defaults(func=cmd_export)

    p_gal = sub.add_parser("gallery", help="Browse or spawn from the 21-archetype gallery + personal templates")
    gal_sub = p_gal.add_subparsers(dest="gallery_cmd")
    p_gl = gal_sub.add_parser("list", help="List available samples")
    p_gl.add_argument("--category", default=None)
    p_gl.add_argument("--query", default=None)
    p_gl.add_argument("--json", action="store_true")
    p_gs = gal_sub.add_parser("spawn", help="Instantiate a sample into a .plot.json file")
    p_gs.add_argument("sample_id")
    p_gs.add_argument("-o", "--output", default=None)
    p_gs.add_argument("--open", action="store_true")
    p_gal.set_defaults(func=cmd_gallery, gallery_cmd="list", category=None, query=None, json=False)

    p_th = sub.add_parser("themes", help="List all 13 built-in themes, palettes, and journal size presets")
    p_th.set_defaults(func=cmd_themes)

    p_mcp = sub.add_parser("mcp", help="Run the stdio MCP Server for Claude Code / Codex / Antigravity")
    p_mcp.set_defaults(func=cmd_mcp)

    p_ag = sub.add_parser("setup-agent", help="Install or print hybrid /cyanplot skill & MCP config for Agents")
    p_ag.add_argument("--install", help="Comma-separated agents: claude,codex,antigravity,dsh")
    p_ag.set_defaults(func=cmd_setup_agent)

    return parser


def _ensure_utf8_stdio() -> None:
    """Prevent UnicodeEncodeError on non-UTF-8 Windows consoles (e.g., cp1252)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main(argv: Optional[List[str]] = None) -> int:
    _ensure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 0
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
