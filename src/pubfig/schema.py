"""Declarative PlotSpec schema with strict data/geometry/style separation and integrity locks."""

from __future__ import annotations

import json
import os
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple, Union

from pydantic import BaseModel, Field


def ensure_plot_json_path(raw: Union[str, Path]) -> Path:
    """Ensure a PlotSpec target path ends with `.plot.json` without ever touching parent directory names.

    Examples:
        D:/exp.v1/fig_new      -> D:/exp.v1/fig_new.plot.json
        D:/exp.v1/fig_1.2      -> D:/exp.v1/fig_1.2.plot.json
        D:/exp.v1/fig.json     -> D:/exp.v1/fig.plot.json
        D:/exp.v1/fig.plot.json -> D:/exp.v1/fig.plot.json
    """
    p = Path(raw)
    name = p.name
    lower = name.lower()
    if not lower.endswith(".plot.json"):
        if lower.endswith(".json"):
            name = name[:-5] + ".plot.json"
        else:
            name = name + ".plot.json"
    return (p.parent / name).resolve()

ChartType = Literal[
    "line",
    "step",
    "stem",
    "area",
    "scatter",
    "bar",
    "barh",
    "stacked_bar",
    "lollipop",
    "box",
    "violin",
    "hist",
    "kde",
    "cdf",
    "heatmap",
    "annotated_heatmap",
    "contour",
    "contourf",
    "quiver",
    "radar",
    "polar",
    "surface3d",
]

ProjectionType = Literal["rectilinear", "polar", "3d"]


class FigureMeta(BaseModel):
    """Metadata, provenance notes, and paper section context."""

    title: str = "Untitled Figure"
    description: str = ""
    paper_section: str = ""
    experiment_note: str = ""
    created_at: str = Field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    updated_at: str = Field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    tags: List[str] = Field(default_factory=list)


class DataSourceSpec(BaseModel):
    """Reference to an external file (read-only, cached in memory) or inline columnar/matrix data."""

    kind: Literal["inline", "file"] = "inline"
    path: Optional[str] = None
    sheet: Optional[Union[str, int]] = 0
    key: Optional[str] = None  # Optional sub-key for HDF5/MAT/NPZ/JSON
    sha256: Optional[str] = None  # Recorded data fingerprint for tamper/drift detection
    columns: Dict[str, List[Any]] = Field(default_factory=dict)
    matrices: Dict[str, List[List[float]]] = Field(default_factory=dict)


class SeriesStyleOverride(BaseModel):
    """Per-series visual overrides; strictly orthogonal to data and chart geometry."""

    color: Optional[str] = None
    linestyle: Optional[str] = None
    linewidth: Optional[float] = None
    marker: Optional[str] = None
    markersize: Optional[float] = None
    markerfacecolor: Optional[str] = None
    markeredgecolor: Optional[str] = None
    markeredgewidth: Optional[float] = None
    markevery: Optional[int] = None
    alpha: Optional[float] = None
    hatch: Optional[str] = None
    edgecolor: Optional[str] = None
    cmap: Optional[str] = None
    zorder: Optional[int] = None


class SeriesSpec(BaseModel):
    """A single plotted data series inside an Axes."""

    id: str = "s1"
    label: str = ""
    type: ChartType = "line"
    data_source: str = "default"
    x: Optional[str] = None
    y: Optional[str] = None
    y_columns: List[str] = Field(default_factory=list)  # For box/violin/radar/stacked_area
    yerr: Optional[str] = None
    y_lower: Optional[str] = None
    y_upper: Optional[str] = None
    z: Optional[str] = None  # Matrix key or Z column for heatmap/contour/surface3d
    u: Optional[str] = None  # Quiver U component matrix/column
    v: Optional[str] = None  # Quiver V component matrix/column
    size_col: Optional[str] = None  # Bubble size column
    color_col: Optional[str] = None  # Continuous color column
    group_by: Optional[str] = None  # Long-form grouping column
    aggregate: Optional[Literal["mean", "median"]] = None  # Explicit aggregation over repeated X
    error_mode: Optional[Literal["std", "sem", "ci95"]] = None  # Explicit error band when aggregating
    yaxis: Literal["left", "right"] = "left"
    bar_width: float = 0.78
    bar_group_index: Optional[int] = None
    bar_group_count: Optional[int] = None
    stack_base: Optional[str] = None
    show_values: bool = False
    value_fmt: str = "{:.2f}"
    bins: int = 20
    density: bool = False
    show_kde: bool = False
    band_alpha: float = 0.2
    capsize: float = 3.0
    show_strip: bool = False
    show_colorbar: bool = True
    colorbar_label: str = ""
    contour_levels: int = 10
    contour_labels: bool = False
    annotate_cells: bool = False
    cell_fmt: str = "{:.2f}"
    show_regression: bool = False
    show_ci_band: bool = False
    radar_categories: List[str] = Field(default_factory=list)
    fill_alpha: float = 0.2
    style: SeriesStyleOverride = Field(default_factory=SeriesStyleOverride)


class ReferenceLineSpec(BaseModel):
    """Horizontal or vertical reference / threshold line."""

    orientation: Literal["h", "v"] = "h"
    value: float = 0.0
    label: str = ""
    color: str = "#555555"
    linestyle: str = "--"
    linewidth: float = 1.0
    alpha: float = 0.85


class AnnotationSpec(BaseModel):
    """Draggable text or arrow annotation in data or axes-fraction coordinates."""

    id: str = "ann1"
    text: str = "Note"
    xy: Tuple[float, float] = (0.5, 0.5)
    xytext: Optional[Tuple[float, float]] = None
    coords: Literal["data", "axes"] = "axes"
    fontsize: Optional[float] = None
    color: Optional[str] = None
    arrow: bool = False
    box: bool = False


class LegendSpec(BaseModel):
    """Legend placement & appearance; supports direct dragging via bbox_to_anchor."""

    visible: bool = True
    loc: str = "best"
    bbox_to_anchor: Optional[Tuple[float, float]] = None
    ncol: int = 1
    frameon: Optional[bool] = None
    framealpha: float = 0.92
    fontsize: Optional[float] = None
    title: str = ""


class InsetSpec(BaseModel):
    """Zoomed inset axes with draggable position box and zoom connectors."""

    id: str = "inset1"
    enabled: bool = True
    bounds: Tuple[float, float, float, float] = (0.52, 0.14, 0.42, 0.38)
    xlim: Optional[Tuple[float, float]] = None
    ylim: Optional[Tuple[float, float]] = None
    show_connectors: bool = True
    connector_color: str = "#555555"
    connector_alpha: float = 0.78
    border_color: str = "#333333"
    border_linewidth: float = 0.9
    grid: bool = True
    tick_fontsize: Optional[float] = None


class AxesSpec(BaseModel):
    """One subplot panel inside the figure GridSpec."""

    id: str = "ax1"
    row: int = 0
    col: int = 0
    rowspan: int = 1
    colspan: int = 1
    projection: ProjectionType = "rectilinear"
    title: str = ""
    title_pos: Optional[Tuple[float, float]] = None  # Custom (x, y) in axes fraction
    panel_label: str = ""  # e.g. "(a)"
    panel_label_pos: Tuple[float, float] = (-0.14, 1.06)
    xlabel: str = ""
    xlabel_pos: Optional[Tuple[float, float]] = None  # Custom (x, y) in axes fraction
    ylabel: str = ""
    ylabel_pos: Optional[Tuple[float, float]] = None  # Custom (x, y) in axes fraction
    zlabel: str = ""
    ylabel_right: str = ""
    ylabel_right_pos: Optional[Tuple[float, float]] = None  # Custom (x, y) in axes fraction
    manual_rect: Optional[Tuple[float, float, float, float]] = None  # Custom [left, bottom, width, height] in figure fraction
    xlim: Optional[Tuple[float, float]] = None
    ylim: Optional[Tuple[float, float]] = None
    zlim: Optional[Tuple[float, float]] = None
    ylim_right: Optional[Tuple[float, float]] = None
    xscale: Literal["linear", "log"] = "linear"
    yscale: Literal["linear", "log"] = "linear"
    yscale_right: Literal["linear", "log"] = "linear"
    invert_y: bool = False
    aspect: Optional[str] = None
    xticks: Optional[List[float]] = None
    xticklabels: Optional[List[str]] = None
    yticks: Optional[List[float]] = None
    yticklabels: Optional[List[str]] = None
    xtick_rotation: float = 0.0
    elev: float = 26.0  # For 3D view
    azim: float = -55.0  # For 3D view
    grid: Optional[bool] = None
    minor_ticks: Optional[bool] = None
    legend: LegendSpec = Field(default_factory=LegendSpec)
    series: List[SeriesSpec] = Field(default_factory=list)
    reference_lines: List[ReferenceLineSpec] = Field(default_factory=list)
    insets: List[InsetSpec] = Field(default_factory=list)
    annotations: List[AnnotationSpec] = Field(default_factory=list)


class LayoutSpec(BaseModel):
    """Multi-subplot GridSpec geometry and global legend/title."""

    nrows: int = 1
    ncols: int = 1
    width_ratios: Optional[List[float]] = None
    height_ratios: Optional[List[float]] = None
    sharex: bool = False
    sharey: bool = False
    width_inches: float = 3.5  # IEEE single-column default
    height_inches: float = 2.65
    wspace: Optional[float] = None
    hspace: Optional[float] = None
    constrained_layout: bool = True
    auto_panel_labels: bool = False
    suptitle: str = ""
    suptitle_pos: Optional[Tuple[float, float]] = None  # Custom (x, y) in figure fraction
    global_legend: bool = False
    global_legend_loc: Literal["top", "bottom"] = "top"
    global_legend_ncol: int = 4
    global_legend_anchor: Optional[Tuple[float, float]] = None  # Custom (x, y) in figure fraction


class StyleProfile(BaseModel):
    """Pure visual style layer — cleanly separated from data and chart geometry.

    Orthogonal style-sync transfers ONLY attributes from this model (plus
    semantic label->color/marker matching) without ever changing chart types.
    """

    theme: str = "ieee_times"
    font_family: str = "Times New Roman"
    cjk_fallback: str = "SimSun"
    math_fontset: Literal["stix", "cm", "dejavuserif", "dejavusans"] = "stix"
    base_fontsize: float = 9.0
    title_fontsize: float = 9.5
    label_fontsize: float = 9.0
    tick_fontsize: float = 8.0
    legend_fontsize: float = 8.0
    panel_label_fontsize: float = 9.5
    panel_label_bold: bool = True
    palette: List[str] = Field(
        default_factory=lambda: [
            "#0C5DA5",
            "#FF2C00",
            "#00B945",
            "#FF9500",
            "#845B97",
            "#474747",
            "#008080",
        ]
    )
    colormap: str = "viridis"
    line_styles: List[str] = Field(default_factory=lambda: ["-", "--", "-.", ":"])
    markers: List[str] = Field(default_factory=lambda: ["o", "s", "^", "D", "v", "P", "X"])
    use_markers_cycle: bool = True
    line_width: float = 1.5
    marker_size: float = 4.5
    axes_facecolor: str = "#FFFFFF"
    figure_facecolor: str = "#FFFFFF"
    grid: bool = True
    grid_linestyle: str = "--"
    grid_linewidth: float = 0.55
    grid_alpha: float = 0.45
    grid_color: str = "#B8B8B8"
    spine_top: bool = True
    spine_right: bool = True
    spine_linewidth: float = 0.85
    spine_color: str = "#1F1F1F"
    tick_direction: Literal["in", "out", "inout"] = "in"
    tick_top: bool = True
    tick_right: bool = True
    minor_ticks: bool = True
    legend_frameon: bool = True
    legend_edgecolor: str = "#CCCCCC"
    legend_facecolor: str = "#FFFFFF"
    series_style_map: Dict[str, Dict[str, Any]] = Field(default_factory=dict)


class ExportSpec(BaseModel):
    """Dual-track preview/export configuration."""

    preview_dpi: int = 110
    export_dpi: int = 600
    usetex_on_export: bool = False
    latex_preamble: str = r"\usepackage{amsmath,amssymb,bm}"
    transparent: bool = False
    bbox_tight: bool = True
    pad_inches: float = 0.04


class PlotSpec(BaseModel):
    """Top-level Single Source of Truth shared between PubFig GUI, CLI, and AI Agents."""

    schema_version: str = "1.0"
    meta: FigureMeta = Field(default_factory=FigureMeta)
    style: StyleProfile = Field(default_factory=StyleProfile)
    layout: LayoutSpec = Field(default_factory=LayoutSpec)
    data_sources: Dict[str, DataSourceSpec] = Field(default_factory=dict)
    axes: List[AxesSpec] = Field(default_factory=lambda: [AxesSpec()])
    export: ExportSpec = Field(default_factory=ExportSpec)
    text_lang: Literal["en", "zh"] = "en"
    i18n_texts: Dict[str, Dict[str, Any]] = Field(default_factory=dict)

    def touch(self) -> None:
        self.meta.updated_at = datetime.now().isoformat(timespec="seconds")

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.model_dump(mode="json"), indent=indent, ensure_ascii=False)

    def save(self, path: Union[str, Path]) -> Path:
        """Atomically write PlotSpec JSON via temp file + fsync + os.replace so readers never see partial JSON."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        self.touch()
        payload = self.to_json(indent=2)
        tmp_path = p.parent / f".{p.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            last_err: Optional[OSError] = None
            for attempt in range(6):
                try:
                    os.replace(tmp_path, p)
                    last_err = None
                    break
                except PermissionError as exc:
                    last_err = exc
                    time.sleep(0.025 * (attempt + 1))
            if last_err is not None:
                raise last_err
        except Exception:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
            raise
        return p

    @classmethod
    def load(cls, path: Union[str, Path]) -> "PlotSpec":
        p = Path(path)
        raw = json.loads(p.read_text(encoding="utf-8"))
        return cls.model_validate(raw)
