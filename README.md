<div align="center">

# Cyanplot

<p><strong>English</strong> &nbsp;|&nbsp; <a href="README.zh-CN.md">简体中文</a></p>

**Let AI write the code. You shape the figure.**<br/>
Open a Matplotlib figure from Codex or Claude Code. Drag the legend, change a color, or ask Cyanplot’s built-in AI to resize the text.

<p>
  <a href="#installation-windows--macos--linux"><strong>Install</strong></a>
  &nbsp;·&nbsp;
  <a href="#quick-start">Quick Start</a>
  &nbsp;·&nbsp;
  <a href="#ai-agent-integration-claude-code--codex--antigravity">AI Agents &amp; MCP</a>
  &nbsp;·&nbsp;
  <a href="#drawio-style-direct-manipulation">Canvas Controls</a>
  &nbsp;·&nbsp;
  <a href="#cli-reference">CLI Reference</a>
</p>

<p>
  <a href="https://github.com/Yuer-1218/Cyanplot/releases/download/v0.1.0/cyanplot-demo-1080p.mp4">
    <img src="docs/cyanplot-demo.webp" width="864" alt="Cyanplot demo showing a figure opened from Codex, a legend dragged into place, and a font size changed on the canvas"/>
  </a>
</p>

<p>
  <a href="https://github.com/Yuer-1218/Cyanplot/releases/download/v0.1.0/cyanplot-demo-1080p.mp4"><strong>Download the 25-second demo</strong></a>
  &nbsp;·&nbsp; 1080p MP4 &nbsp;·&nbsp; 6.6 MB
</p>

<p>
  <a href="https://github.com/Yuer-1218/Cyanplot/actions/workflows/ci.yml">
    <img src="https://github.com/Yuer-1218/Cyanplot/actions/workflows/ci.yml/badge.svg" alt="CI Status"/>
  </a>
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-161E26?style=flat-square&color=2C626C" alt="Windows | macOS | Linux"/>
  <img src="https://img.shields.io/badge/Python-%E2%89%A5%203.9%20%C2%B7%20Matplotlib-161E26?style=flat-square&color=3FA89A" alt="Python >= 3.9 · Matplotlib"/>
  <img src="https://img.shields.io/badge/Version-v0.1.0-4DC9DE?style=flat-square&labelColor=161E26" alt="v0.1.0"/>
  <img src="https://img.shields.io/badge/UI%20%26%20Figures-English%20%2F%20%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-4DC9DE?style=flat-square&labelColor=161E26" alt="English / 简体中文"/>
  <img src="https://img.shields.io/badge/License-MIT%20(excl.%20Anthropic)-75B9FE?style=flat-square&labelColor=161E26" alt="MIT License (excluding Anthropic)"/>
</p>

</div>

---

## Why Cyanplot?

Writing publication figures inside an AI coding session usually loops through slow, blind trial-and-error: editing a Python script, re-running, checking a PNG, realizing a label collided or an inset drifted, and worrying whether the AI accidentally altered experiment values.

**Cyanplot** separates **data integrity**, **visual styling**, and **interactive layout** into a structured `.plot.json` spec backed by an ultra-responsive Qt + Matplotlib desktop studio and an MCP/CLI control plane:

- **Draw.io-Style Direct Canvas Manipulation (1000+ FPS Native Qt Overlay)** — Click any text (`xlabel`, `ylabel`, `title`, `suptitle`, `(a)(b)` panel label, annotation), legend, zoom inset, or individual subplot to get a blue selection frame with **8-point resize handles**, **grid-free drag & drop**, **arrow-key pixel nudging (`↑↓←→`)**, and **dynamic smart alignment guides** (magenta/cyan snap lines).
- **In-Place Refinement + Live Before/After Diff** — No fork clutter: edits update in place with instant `< 15 ms` Before/After snapshot comparison, atomic Accept/Revert, and full `Ctrl+Z` / `Ctrl+Y` undo history.
- **Deep Host-Agent Linkage ("Whoever Launches It Drives It")** — Launching `cyanplot open` from **Claude Code**, **Codex CLI**, **Antigravity**, or **Cursor** automatically binds the Studio command dock to that calling Agent (with a shared GUI event timeline and bidirectional MCP queue).
- **SHA-256 Scientific Data Integrity Lock** — Raw CSV/Excel/JSON/NPZ/MAT datasets stay read-only and SHA-256 fingerprinted; `cyanplot audit` detects silent axis clipping, NaNs, and unexpected data drift before you export.
- **Lossless Bilingual Figures (EN ⇄ 中文) & Font Presets** — One-click switching between English journal figures (Times New Roman + STIX) and Chinese thesis/journal figures (SimSun / Songti SC / Noto Serif CJK SC + `$LaTeX$` math with zero missing-glyph boxes), plus live EN/ZH Studio UI toggle.
- **21 Curated Publication Templates & Orthogonal Style Sync** — IEEE, Nature, Science, Lancet, Origin, Seaborn, and Plotly styles. `cyanplot style-sync` harmonizes typography, palettes, markers, and label-matched colors across all figures in a paper **without altering target chart types**.
- **Pure Standalone `.py` Export** — Every figure exports to 600+ DPI PDF/PNG/SVG/EPS (optional local TeX Live `usetex`) **plus** a zero-dependency pure Matplotlib Python script that reproduces every dragged position and subplot rect.

---

## Preview

<p align="center">
  <img src="docs/studio-en.png" alt="Cyanplot Studio Desktop UI (English)" width="94%"/>
</p>

<details>
<summary><strong>More screenshots: Simplified Chinese UI &amp; 21-Template Publication Gallery</strong></summary>

<br/>

<p align="center">
  <img src="docs/studio-zh.png" alt="Cyanplot Studio Desktop UI (Simplified Chinese)" width="94%"/>
</p>

<br/>

<p align="center">
  <img src="docs/gallery-showcase.png" alt="Cyanplot Built-in Publication Gallery Showcase" width="94%"/>
</p>

</details>

---

## Installation (Windows / macOS / Linux)

Cyanplot requires **Python 3.9+** and supports **Windows 10/11**, **macOS (Apple Silicon & Intel)**, and **Linux (Ubuntu / Debian / Fedora / Arch)**.  
The desktop GUI supports **PySide6** (recommended cross-platform default), **PyQt6**, and **PyQt5** automatically.

### Windows (10 / 11 — PowerShell / Anaconda / venv)

```powershell
# Recommended: install full studio (GUI + MCP server + live file watcher)
pip install "cyanplot[all] @ git+https://github.com/Yuer-1218/Cyanplot.git"

# Or if you already use Anaconda with PyQt5 installed:
pip install "cyanplot[mcp,watch] @ git+https://github.com/Yuer-1218/Cyanplot.git"

# Verify installation
cyanplot --version
cyanplot open --sample ieee_line_inset
```

> **Optional TeX Live (`--usetex`)**: Install [TeX Live](https://tug.org/texlive/) or MiKTeX if you need true LaTeX compilation on final PDF export. Interactive editing uses fast STIX mathtext and needs no LaTeX installation.

---

### macOS (Apple Silicon arm64 & Intel x86_64)

```bash
# Create or activate a Python 3.9+ virtual environment (Homebrew / conda / uv)
python3 -m venv .venv && source .venv/bin/activate

# Install with PySide6 (native arm64 & x86_64 wheels on macOS) + MCP
pip install "cyanplot[all] @ git+https://github.com/Yuer-1218/Cyanplot.git"

# Verify & launch Studio
cyanplot --version
cyanplot open --sample ieee_line_inset
```

> **macOS Fonts**: Cyanplot automatically maps CJK text to built-in macOS fonts (`Songti SC` / `PingFang SC` / `STSong`) alongside `Times New Roman` and `STIXGeneral` — no extra font setup required.  
> **Optional TeX Live**: `brew install --cask mactex-no-gui` if you want `--usetex` final PDF export.

---

### Linux (Ubuntu / Debian / Fedora / Arch)

#### 1. Install Qt system runtime libraries (desktop GUI) & CJK fonts (optional for Chinese labels)

```bash
# Ubuntu / Debian
sudo apt-get update
sudo apt-get install -y \
  libegl1 libgl1 libxkbcommon-x11-0 libxcb-cursor0 \
  libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 \
  libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libdbus-1-3 \
  fonts-liberation fonts-noto-cjk

# Fedora / RHEL
sudo dnf install -y libxkbcommon-x11 xcb-util-cursor mesa-libGL liberation-serif-fonts google-noto-serif-cjk-sc-fonts

# Arch Linux
sudo pacman -S libxkbcommon-x11 xcb-util-cursor ttf-liberation noto-fonts-cjk
```

#### 2. Install Cyanplot

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install "cyanplot[all] @ git+https://github.com/Yuer-1218/Cyanplot.git"

# Verify & launch Studio
cyanplot --version
cyanplot open --sample ieee_line_inset
```

> **Headless Linux Servers / SSH / CI**: All CLI, MCP, audit, style-sync, and export commands work completely headless without a display (`QT_QPA_PLATFORM=offscreen` for automated GUI tests).

---

## Quick Start

### 1. Open Studio with a Built-In Publication Archetype

```bash
# Launch with an IEEE single-column figure + zoom inset
cyanplot open --sample ieee_line_inset

# Launch with a 3-panel asymmetric IEEE GridSpec main figure
cyanplot open --sample ieee_asymmetric_grid

# List all 21 built-in archetypes across 6 scientific categories
cyanplot gallery list
```

### 2. Plot Directly From Your Experiment Data

```bash
# 1. Inspect columns, NaN counts, value ranges, SHA-256, and Recommended vs Feasible chart types
cyanplot inspect results/exp_depth.csv

# 2. Initialize a locked .plot.json figure (Times New Roman + IEEE theme by default)
cyanplot init results/exp_depth.csv --theme ieee_times -o fig_depth.plot.json

# 3. Audit data integrity & render an AI-checkable preview PNG
cyanplot audit fig_depth.plot.json --preview preview.png

# 4. Open interactively in Cyanplot Studio (non-blocking single-instance IPC)
cyanplot open fig_depth.plot.json

# 5. Export 600 DPI PDF + PNG + pure standalone Matplotlib .py script
cyanplot export fig_depth.plot.json --formats pdf,png,py --dpi 600
```

### 3. Synchronize Visual Style Across All Figures in a Paper

```bash
# Sync typography, palette, markers & label-matched colors WITHOUT changing target chart types!
cyanplot style-sync --from fig1_line.plot.json --to fig2_bar.plot.json fig3_heatmap.plot.json
```

---

## AI Agent Integration (Claude Code / Codex / Antigravity)

Cyanplot is built to live directly inside your paper-writing and experiment workflow:

### 1. One-Command Skill & Slash-Command Setup

```bash
# Installs hybrid /cyanplot skills (use /cyanplot on turn 1; follow-up turns need no prefix)
cyanplot setup-agent --install claude,codex,antigravity
```

### 2. MCP Server Registration

```bash
# Claude Code one-liner
claude mcp add cyanplot -- cyanplot-mcp
```

Or add to your MCP config (`~/.claude.json`, Codex MCP config, Cursor, or Antigravity):

```json
{
  "mcpServers": {
    "cyanplot": {
      "command": "cyanplot-mcp",
      "args": []
    }
  }
}
```

### 3. Natural Multi-Turn Paper Workflow

- **Turn 1**: `/cyanplot Plot results/exp_depth.csv as an IEEE single-column figure for Section IV-A highlighting Proposed vs MMSE`
- **Turn 2** *(no prefix needed)*: `Add a bottom-right zoom inset on SNR 10–20 dB and switch to Nature colors`
- **Inside Studio**: Drag labels/subplots with draw.io smart guides, press arrow keys to fine-tune, or type directly into the bottom **Live AI Command Dock** (e.g. `increase all fonts by 1pt` — executes in `< 10 ms` locally or resumes your calling Agent session seamlessly).
- **Turn 3**: `Looks great — export 600 DPI PDF and standalone .py script`

---

## Draw.io-Style Direct Manipulation

| Action | Interaction |
|---|---|
| **Select any element** | Click any title, axis label (`xlabel`/`ylabel`), suptitle, `(a)(b)` panel label, annotation, legend, zoom inset, subplot border/blank area, or Left Layer Tree item |
| **Free grid-free drag** | Drag any selected element smoothly anywhere on the canvas (zero GridSpec lock; `1000+ FPS` native Qt overlay) |
| **8-handle resize** | Drag any of the 8 blue square handles (4 corners + 4 edges) on a selected subplot or zoom inset |
| **Smart alignment guides** | Cyan canvas-center & magenta sibling-edge/equal-size snap guides appear automatically while dragging; **hold `Shift`** (or toggle **Guides**) to bypass snapping |
| **Arrow-key pixel nudging** | `↑ ↓ ← →` nudges **`2 px`** · `Ctrl + Arrow` (or `Alt + Arrow`) nudges **`1 px`** · `Shift + Arrow` nudges **`10 px`** |
| **Inline text edit** | **Double-click** any canvas text (title, axis label, annotation, suptitle, panel label) |
| **Delete & Undo** | Press **`Delete` / `Backspace`** on canvas or right-click in Left Layer Tree → full **`Ctrl + Z` / `Ctrl + Y`** undo/redo |
| **Free canvas zoom** | **`Ctrl + Mouse Wheel`** cursor-anchored continuous zoom (**25% – 400%**), or `−` / dropdown / `+` / `Ctrl + 0` |
| **Instant Before/After Diff** | Toggle **`⇄ Diff`** (`< 15 ms` snapshot compare), then click **Accept** or **Revert** |

---

## CLI Reference

Both `cyanplot` (primary) and `pubfig` (compatibility alias) expose the full CLI:

| Command | Purpose |
|---|---|
| `cyanplot open [files...] [--sample ID] [--wait]` | Open Cyanplot Studio (non-blocking single-instance IPC by default) |
| `cyanplot inspect <data_file> [--json]` | Inspect schema, NaNs, ranges, SHA-256, and chart recommendations |
| `cyanplot recommend <data_file>` | Print Recommended vs Feasible chart archetypes for a dataset |
| `cyanplot init <data_file> [-o fig.plot.json] [--chart auto] [--theme ieee_times]` | Initialize a SHA-256 locked figure spec |
| `cyanplot patch [fig.plot.json] [--set k=v] [--theme ...] [--palette ...] [--size ...]` | Apply atomic in-place edits (auto-reloads live in Studio) |
| `cyanplot audit [fig.plot.json] [--preview out.png] [--relock]` | Check SHA-256 fingerprint, silent clipping, NaNs & visual preview |
| `cyanplot style-sync --from <src> --to <targets...>` | Sync visual style & label-matched colors without changing target chart types |
| `cyanplot export [fig.plot.json] [--formats pdf,png,svg,eps,py] [--dpi 600] [--usetex]` | Export publication figures + pure standalone Matplotlib `.py` script |
| `cyanplot gallery list \| spawn <id>` | Browse or instantiate from the 21 built-in + personal templates |
| `cyanplot themes` | List all 13 built-in journal/framework themes, palettes & size presets |
| `cyanplot setup-agent [--install claude,codex,antigravity,dsh]` | Install `/cyanplot` skills & print MCP configuration |
| `cyanplot mcp` / `cyanplot-mcp` | Start the stdio MCP server |

---

## Development & Testing

```bash
git clone https://github.com/Yuer-1218/Cyanplot.git
cd Cyanplot
pip install -e ".[all]" pytest

# Run all 34 automated regression & 21-template standalone-script tests
QT_QPA_PLATFORM=offscreen pytest -v
```

GitHub Actions automatically runs the full test suite and CLI smoke tests across **Ubuntu (Linux)**, **macOS**, and **Windows** on every push.

---

<div align="center">
  <sub>Cyanplot is an independent open-source project released under the <a href="LICENSE">MIT License (excluding Anthropic, PBC)</a>.</sub>
</div>
