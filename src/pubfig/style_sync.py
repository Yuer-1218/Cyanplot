"""Orthogonal Style-Only Synchronization.

Transfers ONLY visual styling (typography, palette, colormap, line/marker rules,
axes/grid/spine chrome, and semantic label->style mapping) from a source figure
to target figures WITHOUT EVER altering target chart types or data bindings.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from .schema import PlotSpec, SeriesSpec, StyleProfile


@dataclass
class StyleSyncOptions:
    sync_typography: bool = True
    sync_palette: bool = True
    sync_markers_and_lines: bool = True
    match_series_by_label: bool = True
    sync_axes_chrome: bool = True
    sync_figure_size: bool = False  # Off by default to protect multi-subplot layouts
    clear_target_overrides: bool = True


_LINE_LIKE = {"line", "step", "stem", "scatter", "cdf", "kde", "radar", "polar"}
_PATCH_LIKE = {"bar", "barh", "stacked_bar", "lollipop", "hist", "box", "violin", "area"}
_FIELD_LIKE = {"heatmap", "annotated_heatmap", "contour", "contourf", "surface3d", "quiver"}


def _norm_label(label: str) -> str:
    return " ".join(label.strip().lower().split())


def extract_semantic_series_styles(spec: PlotSpec) -> Dict[str, Dict[str, Any]]:
    """Build a label -> resolved visual style map from a source PlotSpec."""
    style_map: Dict[str, Dict[str, Any]] = dict(spec.style.series_style_map)
    palette = spec.style.palette or ["#0C5DA5"]
    linestyles = spec.style.line_styles or ["-"]
    markers = spec.style.markers or ["o"]

    for ax in spec.axes:
        for idx, s in enumerate(ax.series):
            key = _norm_label(s.label)
            if not key:
                continue
            resolved_color = s.style.color or palette[idx % len(palette)]
            resolved_ls = s.style.linestyle or linestyles[idx % len(linestyles)]
            resolved_mk = s.style.marker
            if resolved_mk is None and spec.style.use_markers_cycle and s.type in _LINE_LIKE:
                resolved_mk = markers[idx % len(markers)]
            entry = {
                "color": resolved_color,
                "linestyle": resolved_ls,
                "marker": resolved_mk,
                "linewidth": s.style.linewidth or spec.style.line_width,
                "markersize": s.style.markersize or spec.style.marker_size,
                "hatch": s.style.hatch,
                "alpha": s.style.alpha,
                "cmap": s.style.cmap or spec.style.colormap,
            }
            if key not in style_map:
                style_map[key] = entry
    return style_map


def _apply_style_to_series(
    series: SeriesSpec,
    idx: int,
    src_style: StyleProfile,
    semantic_map: Dict[str, Dict[str, Any]],
    opts: StyleSyncOptions,
) -> None:
    key = _norm_label(series.label)
    matched = semantic_map.get(key) if (opts.match_series_by_label and key) else None
    palette = src_style.palette or ["#0C5DA5"]
    linestyles = src_style.line_styles or ["-"]
    markers = src_style.markers or ["o"]

    if series.type in _FIELD_LIKE:
        if opts.sync_palette and series.type != "contour":
            series.style.cmap = (matched.get("cmap") if matched else None) or src_style.colormap
        return

    if opts.sync_palette:
        if matched and matched.get("color"):
            series.style.color = matched["color"]
        elif opts.clear_target_overrides:
            series.style.color = palette[idx % len(palette)]

    if series.type in _LINE_LIKE and opts.sync_markers_and_lines:
        if matched:
            if matched.get("linestyle") is not None:
                series.style.linestyle = matched["linestyle"]
            if matched.get("marker") is not None:
                series.style.marker = matched["marker"]
            if matched.get("linewidth") is not None:
                series.style.linewidth = matched["linewidth"]
            if matched.get("markersize") is not None:
                series.style.markersize = matched["markersize"]
        elif opts.clear_target_overrides:
            series.style.linestyle = linestyles[idx % len(linestyles)]
            series.style.marker = markers[idx % len(markers)] if src_style.use_markers_cycle else None
            series.style.linewidth = None
            series.style.markersize = None

    elif series.type in _PATCH_LIKE and opts.sync_markers_and_lines:
        # Strictly preserve bar/box/violin/area geometry! Never convert to line/marker.
        if matched and matched.get("hatch"):
            series.style.hatch = matched["hatch"]
        elif opts.clear_target_overrides:
            series.style.hatch = None


def sync_style(
    source: PlotSpec,
    target: PlotSpec,
    options: StyleSyncOptions | None = None,
) -> Tuple[PlotSpec, List[str]]:
    """Return a style-synced deep copy of `target` plus a concise summary of applied visual rules."""
    opts = options or StyleSyncOptions()
    updated = target.model_copy(deep=True)
    src_s = source.style
    dst_s = updated.style
    summary: List[str] = []

    dst_s.theme = src_s.theme

    if opts.sync_typography:
        dst_s.font_family = src_s.font_family
        dst_s.cjk_fallback = src_s.cjk_fallback
        dst_s.math_fontset = src_s.math_fontset
        dst_s.base_fontsize = src_s.base_fontsize
        dst_s.title_fontsize = src_s.title_fontsize
        dst_s.label_fontsize = src_s.label_fontsize
        dst_s.tick_fontsize = src_s.tick_fontsize
        dst_s.legend_fontsize = src_s.legend_fontsize
        dst_s.panel_label_fontsize = src_s.panel_label_fontsize
        dst_s.panel_label_bold = src_s.panel_label_bold
        summary.append(f"字体与字号 ({src_s.font_family} / {src_s.math_fontset})")

    if opts.sync_palette:
        dst_s.palette = list(src_s.palette)
        dst_s.colormap = src_s.colormap
        summary.append(f"配色板 ({len(src_s.palette)} 色) & 色带 ({src_s.colormap})")

    if opts.sync_markers_and_lines:
        dst_s.line_styles = list(src_s.line_styles)
        dst_s.markers = list(src_s.markers)
        dst_s.use_markers_cycle = src_s.use_markers_cycle
        dst_s.line_width = src_s.line_width
        dst_s.marker_size = src_s.marker_size
        summary.append("线型与 Marker 周期（仅作用于折线/散点类，保留目标原图型）")

    if opts.sync_axes_chrome:
        dst_s.axes_facecolor = src_s.axes_facecolor
        dst_s.figure_facecolor = src_s.figure_facecolor
        dst_s.grid = src_s.grid
        dst_s.grid_linestyle = src_s.grid_linestyle
        dst_s.grid_linewidth = src_s.grid_linewidth
        dst_s.grid_alpha = src_s.grid_alpha
        dst_s.grid_color = src_s.grid_color
        dst_s.spine_top = src_s.spine_top
        dst_s.spine_right = src_s.spine_right
        dst_s.spine_linewidth = src_s.spine_linewidth
        dst_s.spine_color = src_s.spine_color
        dst_s.tick_direction = src_s.tick_direction
        dst_s.tick_top = src_s.tick_top
        dst_s.tick_right = src_s.tick_right
        dst_s.minor_ticks = src_s.minor_ticks
        dst_s.legend_frameon = src_s.legend_frameon
        dst_s.legend_edgecolor = src_s.legend_edgecolor
        dst_s.legend_facecolor = src_s.legend_facecolor
        summary.append("边框/网格/刻度/图例样式")

    if opts.sync_figure_size:
        updated.layout.width_inches = source.layout.width_inches
        updated.layout.height_inches = source.layout.height_inches
        summary.append(f"画布尺寸 ({source.layout.width_inches}×{source.layout.height_inches} in)")

    semantic_map = extract_semantic_series_styles(source)
    dst_s.series_style_map = semantic_map

    matched_labels: List[str] = []
    for ax in updated.axes:
        for idx, s in enumerate(ax.series):
            if opts.match_series_by_label and _norm_label(s.label) in semantic_map:
                matched_labels.append(s.label)
            _apply_style_to_series(s, idx, src_s, semantic_map, opts)

    if matched_labels:
        summary.append(f"同名系列语义对齐 ({', '.join(dict.fromkeys(matched_labels))})")

    updated.touch()
    return updated, summary
