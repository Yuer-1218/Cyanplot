"""Cyanplot — Agent-Native Scientific Plotting Studio for Matplotlib (Windows / macOS / Linux)."""

from pubfig import __version__
from pubfig.auditor import compare_integrity, lock_spec_fingerprints, run_full_audit
from pubfig.bilingual import detect_spec_language, switch_spec_language
from pubfig.codegen import generate_standalone_python, save_standalone_python
from pubfig.gallery import BUILTIN_GALLERY, build_sample, list_gallery
from pubfig.renderer import export_figure, render_spec
from pubfig.schema import PlotSpec

__all__ = [
    "__version__",
    "BUILTIN_GALLERY",
    "PlotSpec",
    "build_sample",
    "compare_integrity",
    "detect_spec_language",
    "export_figure",
    "generate_standalone_python",
    "list_gallery",
    "lock_spec_fingerprints",
    "render_spec",
    "run_full_audit",
    "save_standalone_python",
    "switch_spec_language",
]
