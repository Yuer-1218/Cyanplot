---
name: cyanplot
description: "Create, edit, audit, and export Matplotlib figures with the Cyanplot CLI. Use for Cyanplot projects, .plot.json files, or requests to prepare editable publication plots with Cyanplot. 支持科研绘图、调整图例和字号、批量统一论文配图风格、导出可复现的 Python 脚本。"
---

# Cyanplot for DeepSeek Harness

Use the local `cyanplot` CLI in the user's project directory. The Skill provides instructions. The CLI and desktop app are installed separately. Check `cyanplot --version` in the active Python environment. If missing, offer the [installation guide](https://github.com/Yuer-1218/Cyanplot#installation-windows--macos--linux). For a new environment with Git, the full install command is `python -m pip install "cyanplot[all] @ git+https://github.com/Yuer-1218/Cyanplot.git"`.

## Choose a starting point

- **Existing figure.** Work on the requested `.plot.json`. Use `cyanplot status` to identify the active figure if the user refers to the current tab. Confirm the target if several figures fit. Preserve manual legend, inset, title, and subplot positions unless asked to move them.
- **Experiment data.** Run `cyanplot inspect "results.csv" --json` with the actual input path. Check column names, units, and shape before choosing a chart. If the mapping is unclear, ask which variables to plot. Keep the source read-only. For a suitable automatic mapping, use `cyanplot init "results.csv" --chart auto -o "fig1.plot.json"` with an unused output name.
- **Demo.** For a request like “用 Cyanplot 打开一个带局部放大图的论文示例”, run `cyanplot open --sample ieee_line_inset` on a desktop. To make an editable example without a display, use `cyanplot gallery spawn ieee_line_inset -o "demo.plot.json"`. Keep example data separate from experiment results.

## Refine the figure

Use the actual project path in place of `fig1.plot.json`. Pick the operation that matches the request.

- Open a desktop canvas with `cyanplot open "fig1.plot.json"`. Let the user save manual changes before exporting. In a headless session, generate a preview with the audit command below.
- Change just one label with `cyanplot patch "fig1.plot.json" --set "axes[0].xlabel=SNR (dB)" --audit`. Check the axis index and units first.
- Apply a requested theme with `cyanplot patch "fig1.plot.json" --theme nature_npg --audit`. Use `cyanplot themes` for available names.
- Match other figures to the approved reference with `cyanplot style-sync --from "fig1.plot.json" --to "fig2.plot.json" "fig3.plot.json"`. Only include requested targets. The command updates them in place.

## Check and deliver

Run `cyanplot audit "fig1.plot.json" --preview "fig1-preview.png" --json` on each changed figure. Check data drift, clipping, and reported errors. Inspect the preview for overlapping labels and misplaced insets when visual inspection is available. Flag unresolved issues before treating a figure as final.

For “导出 PDF、PNG 和可复现的 Python 脚本”, use `cyanplot export "fig1.plot.json" --formats pdf,png,py --dpi 300`. Match the requested formats and resolution. Verify the outputs and report their paths together with the editable project.
