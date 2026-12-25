"""Structured in-place patch engine for CLI & MCP AI Agents with helpful field validation."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Union

from .schema import AnnotationSpec, InsetSpec, PlotSpec, ReferenceLineSpec, SeriesSpec
from .style_sync import StyleSyncOptions, sync_style
from .themes import FIGURE_SIZE_PRESETS, PALETTES, get_theme_profile

_PATH_TOKEN_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)|\[(\d+)\]")

# Friendly aliases so minor Agent naming variations auto-heal cleanly
_KEY_ALIASES = {
    "line_style": "linestyle",
    "line_width": "linewidth",
    "marker_size": "markersize",
    "font_size": "fontsize",
    "x_label": "xlabel",
    "y_label": "ylabel",
    "x_lim": "xlim",
    "y_lim": "ylim",
}


def _set_by_path(data: Any, dotted_path: str, value: Any) -> None:
    tokens: List[Union[str, int]] = []
    for match in _PATH_TOKEN_RE.finditer(dotted_path):
        key, idx = match.groups()
        tokens.append(key if key is not None else int(idx))
    if not tokens:
        raise ValueError(f"Invalid patch path: {dotted_path!r}")

    cur = data
    for tok in tokens[:-1]:
        if isinstance(tok, str) and isinstance(cur, dict) and tok not in cur and tok in _KEY_ALIASES:
            tok = _KEY_ALIASES[tok]
        cur = cur[tok]
    last = tokens[-1]
    if isinstance(last, str) and isinstance(cur, dict) and last not in cur and last in _KEY_ALIASES:
        last = _KEY_ALIASES[last]
    cur[last] = value


def apply_patch(
    spec: PlotSpec,
    set_fields: Optional[Dict[str, Any]] = None,
    operations: Optional[List[Dict[str, Any]]] = None,
) -> PlotSpec:
    """Apply dot-path updates and semantic operations to a PlotSpec cleanly."""
    raw = spec.model_dump(mode="python")

    if set_fields:
        for path, val in set_fields.items():
            _set_by_path(raw, path, val)

    updated = PlotSpec.model_validate(raw)

    for op in operations or []:
        kind = op.get("op", "")
        ax_idx = int(op.get("ax", 0))

        if kind == "set":
            raw_cur = updated.model_dump(mode="python")
            _set_by_path(raw_cur, op["path"], op["value"])
            updated = PlotSpec.model_validate(raw_cur)

        elif kind == "set_theme":
            updated.style = get_theme_profile(
                op["theme"],
                keep_times_font=bool(op.get("keep_times_font", True)),
            )

        elif kind == "set_palette":
            pal = op["palette"]
            if isinstance(pal, str) and pal in PALETTES:
                pal_colors = list(PALETTES[pal][1])
            elif isinstance(pal, list):
                pal_colors = [str(c) for c in pal]
            else:
                raise ValueError(f"Unknown palette {pal!r}. Available: {', '.join(PALETTES)}")
            updated.style.palette = pal_colors
            if op.get("recolor_series", True):
                for ax in updated.axes:
                    for idx, s in enumerate(ax.series):
                        if s.type not in {"heatmap", "annotated_heatmap", "contour", "contourf", "surface3d"}:
                            s.style.color = pal_colors[idx % len(pal_colors)]

        elif kind == "set_size_preset":
            preset = FIGURE_SIZE_PRESETS[op["preset"]]
            updated.layout.width_inches = preset.width
            updated.layout.height_inches = preset.height

        elif kind == "add_series":
            updated.axes[ax_idx].series.append(SeriesSpec.model_validate(op["series"]))

        elif kind == "update_series":
            s_idx = int(op.get("series_index", 0))
            raw_cur = updated.model_dump(mode="python")
            target_s = raw_cur["axes"][ax_idx]["series"][s_idx]
            for k, v in op.get("fields", {}).items():
                if k == "style" and isinstance(v, dict):
                    fixed = {_KEY_ALIASES.get(sk, sk): sv for sk, sv in v.items()}
                    target_s.setdefault("style", {}).update(fixed)
                else:
                    target_s[_KEY_ALIASES.get(k, k)] = v
            updated = PlotSpec.model_validate(raw_cur)

        elif kind == "remove_series":
            updated.axes[ax_idx].series.pop(int(op.get("series_index", -1)))

        elif kind == "add_inset":
            updated.axes[ax_idx].insets.append(InsetSpec.model_validate(op.get("inset", {})))

        elif kind == "add_annotation":
            updated.axes[ax_idx].annotations.append(AnnotationSpec.model_validate(op["annotation"]))

        elif kind == "add_refline":
            updated.axes[ax_idx].reference_lines.append(ReferenceLineSpec.model_validate(op["refline"]))

        elif kind == "sync_style_from":
            src_spec = PlotSpec.load(op["source"])
            opts = StyleSyncOptions(
                sync_typography=op.get("sync_typography", True),
                sync_palette=op.get("sync_palette", True),
                sync_markers_and_lines=op.get("sync_markers_and_lines", True),
                match_series_by_label=op.get("match_series_by_label", True),
                sync_axes_chrome=op.get("sync_axes_chrome", True),
                sync_figure_size=op.get("sync_figure_size", False),
            )
            updated, _ = sync_style(src_spec, updated, opts)

        else:
            raise ValueError(
                f"Unknown patch op {kind!r}. Supported: set, set_theme, set_palette, set_size_preset, "
                "add_series, update_series, remove_series, add_inset, add_annotation, add_refline, sync_style_from"
            )

    updated.touch()
    return updated
