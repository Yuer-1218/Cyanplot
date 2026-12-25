"""Hybrid /pubfig Skill + Slash Command + MCP configuration generator & installer for Claude Code, Codex, Antigravity, and DSH."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Dict, List

PUBFIG_SKILL_MD = """---
name: cyanplot
description: Create, refine, audit, style-sync, and export publication-grade Matplotlib scientific figures (.plot.json) via Cyanplot. Trigger explicitly via /cyanplot (or /pubfig) or automatically when the user asks to plot experiment data for a paper, adjust an existing .plot.json figure, synchronize figure styles across paper panels, or audit figure-data consistency.
---

# Cyanplot — Agent-Native Publication Plotting Protocol

When the user invokes `/cyanplot` (or `/pubfig`) OR asks to create/edit/audit/export a scientific figure (including follow-up turns after an initial `/cyanplot` request — the user does NOT need to repeat `/cyanplot`):

## Mandatory 5-Step Scientific Integrity Workflow

1. **Inspect Data Transparently (Never Guess Columns or Values)**
   - Run `cyanplot inspect <data_file> --json` (or MCP `pubfig_inspect`) before building any figure.
   - Read exact column names, matrix shapes, NaN counts, value ranges, SHA-256 hash, and the Recommended vs. Feasible chart list.
   - Combine the conversation's experiment/paper context (method names like Proposed/MMSE, physical units, LaTeX notation, target section/journal) with the inspected schema.

2. **Initialize from Data or a Curated Gallery Archetype**
   - Default typography is **Times New Roman + STIX fast mathtext** (`ieee_times`, 3.5 in single-column or 7.16 in double-column).
   - Either run `cyanplot init <data_file> --chart <id> --theme ieee_times -o <fig.plot.json>` or start from one of the 21 gallery archetypes (`cyanplot gallery list` / `cyanplot gallery spawn <id> -o <fig.plot.json>`) and bind real read-only data files.
   - NEVER hardcode fabricated numbers or silently alter raw experiment data.

3. **In-Place Refinement (No Fork Clutter)**
   - On follow-up edits ("move inset", "switch to Nature colors", "add CRLB bound"), check `cyanplot status` if the user did not repeat the filename, then apply targeted edits via `cyanplot patch <spec.plot.json> ...` (or MCP `pubfig_patch`).
   - Respect any user-dragged coordinates (`manual_rect`, `title_pos`, `xlabel_pos`, `ylabel_pos`, `legend.bbox_to_anchor`, `insets[].bounds`, `annotations[]`) unless the user explicitly asks to move them.
   - When syncing styles across multiple figures (`Fig. 1 -> Fig. 2, 3`), ALWAYS use `cyanplot style-sync --from <src> --to <targets...>` so visual styling (palette, markers, typography, label-matched colors) syncs WITHOUT changing target chart types.

4. **Mandatory Data + Visual Self-Audit BEFORE Presenting**
   - Always run `cyanplot audit <spec.plot.json> --preview <preview.png> --json` (or MCP `pubfig_audit`).
   - Verify: zero `error` issues, no unintended `SILENT_X_CLIP` / `SILENT_Y_CLIP`, intact SHA-256 data fingerprint.
   - Inspect `<preview.png>` visually (if multimodal) for legend overlap, label collision, cramped ticks, or clipping, and fix issues proactively.
   - When drafting paper prose or `\\caption{}`, quote exact numerical values from `series_summary` so figure, data, and manuscript match 100%.

5. **Non-Blocking Live Preview, Bidirectional Host Bridge & Final Export**
   - Call `cyanplot open <spec.plot.json>` (non-blocking single-instance IPC). Cyanplot Studio automatically binds to you as its active Host Agent so instructions typed inside the Studio command dock route directly back to your session, and `cyanplot status` / MCP `pubfig_status` exposes `recent_gui_events` and `pending_gui_requests` (handled via `pubfig_get_gui_requests` / `pubfig_complete_gui_request`).
   - On final sign-off, export via `cyanplot export <spec.plot.json> --formats pdf,png,py --dpi 600` (add `--usetex` only when true TeX Live compilation is requested).
"""


def get_mcp_config_snippet() -> Dict[str, object]:
    exe = shutil.which("cyanplot-mcp") or shutil.which("pubfig-mcp")
    if exe:
        return {"mcpServers": {"cyanplot": {"command": exe, "args": []}}}
    return {
        "mcpServers": {
            "cyanplot": {
                "command": sys.executable,
                "args": ["-m", "pubfig.mcp_server"],
            }
        }
    }


def install_agent_integrations(targets: List[str]) -> Dict[str, List[str]]:
    """Install the hybrid /cyanplot SKILL.md and command files for requested AI coding agents."""
    home = Path.home()
    installed: Dict[str, List[str]] = {}

    for raw_t in targets:
        t = raw_t.strip().lower()
        paths: List[Path] = []
        if t in {"claude", "cc", "claude-code"}:
            paths = [
                home / ".claude" / "skills" / "cyanplot" / "SKILL.md",
                home / ".claude" / "commands" / "cyanplot.md",
            ]
        elif t in {"codex", "codex-cli"}:
            paths = [
                home / ".codex" / "skills" / "cyanplot" / "SKILL.md",
                home / ".codex" / "prompts" / "cyanplot.md",
            ]
        elif t in {"antigravity", "agy", "gemini"}:
            paths = [
                home / ".gemini" / "config" / "skills" / "cyanplot" / "SKILL.md",
            ]
        elif t in {"dsh", "generic", "local"}:
            paths = [Path.cwd() / "CYANPLOT_AGENT.md"]
        else:
            continue

        written: List[str] = []
        for p in paths:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(PUBFIG_SKILL_MD, encoding="utf-8")
            written.append(str(p))
        installed[t] = written

    return installed


def format_setup_guide() -> str:
    mcp_json = json.dumps(get_mcp_config_snippet(), indent=2, ensure_ascii=False)
    return (
        "=== Cyanplot Agent Integration Guide (Claude Code / Codex / Antigravity / Cursor / DSH) ===\n\n"
        "1) Install hybrid `/cyanplot` Skill (explicit `/cyanplot` on turn 1, zero-prefix follow-ups):\n"
        "   cyanplot setup-agent --install claude,codex,antigravity\n\n"
        "2) MCP Server config (Claude Code / Codex / Cursor / Antigravity):\n"
        f"{mcp_json}\n\n"
        "   Claude Code one-liner:\n"
        "   claude mcp add cyanplot -- cyanplot-mcp\n\n"
        "3) Daily workflow example:\n"
        "   Turn 1: /cyanplot Plot results/exp_depth.csv as an IEEE single-column figure highlighting Proposed vs MMSE\n"
        "   Turn 2: Add a zoom inset at bottom-right and sync the style to fig2.plot.json\n"
        "   Turn 3: Export 600 DPI PDF and clean standalone .py script\n"
    )
