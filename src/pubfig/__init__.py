"""PubFig: Agent-native publication-grade scientific plotting studio for Matplotlib."""

from __future__ import annotations

__version__ = "0.1.0"

from .auditor import compare_integrity, compute_data_snapshot, run_full_audit
from .data_loader import inspect_data_file, load_data_source, load_file_dataset, save_arrays_bundle
from .patching import apply_patch
from .recommender import build_spec_from_recommendation, recommend_for_data
from .renderer import export_figure, render_spec
from .schema import (
    AnnotationSpec,
    AxesSpec,
    DataSourceSpec,
    ExportSpec,
    FigureMeta,
    InsetSpec,
    LayoutSpec,
    LegendSpec,
    PlotSpec,
    ReferenceLineSpec,
    SeriesSpec,
    SeriesStyleOverride,
    StyleProfile,
)
from .style_sync import StyleSyncOptions, sync_style

__all__ = [
    "__version__",
    "AnnotationSpec",
    "AxesSpec",
    "DataSourceSpec",
    "ExportSpec",
    "FigureMeta",
    "InsetSpec",
    "LayoutSpec",
    "LegendSpec",
    "PlotSpec",
    "ReferenceLineSpec",
    "SeriesSpec",
    "SeriesStyleOverride",
    "StyleProfile",
    "StyleSyncOptions",
    "apply_patch",
    "build_spec_from_recommendation",
    "compare_integrity",
    "compute_data_snapshot",
    "export_figure",
    "inspect_data_file",
    "load_data_source",
    "load_file_dataset",
    "recommend_for_data",
    "render_spec",
    "run_full_audit",
    "save_arrays_bundle",
    "sync_style",
]
