"""Dual-track Matplotlib renderer covering all 21 scientific chart archetypes + direct GUI manipulation handles."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple, Union

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.gridspec import GridSpec
from matplotlib.legend import Legend
from scipy.stats import gaussian_kde

from .data_loader import LoadedDataset, load_data_source
from .schema import AxesSpec, InsetSpec, PlotSpec, SeriesSpec, StyleProfile


_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
_CJK_FONT_NAMES = {
    "SimSun",
    "Microsoft YaHei",
    "SimHei",
    "KaiTi",
    "FangSong",
    "STSong",
    "Songti SC",
    "PingFang SC",
    "Heiti SC",
    "Kaiti SC",
    "Hiragino Sans GB",
    "Noto Serif CJK SC",
    "Noto Sans CJK SC",
    "Source Han Serif SC",
    "Source Han Sans SC",
    "WenQuanYi Micro Hei",
    "WenQuanYi Zen Hei",
    "AR PL UMing CN",
}
_CROSS_PLATFORM_CJK_FALLBACKS = (
    "SimSun",
    "Songti SC",
    "STSong",
    "Noto Serif CJK SC",
    "Source Han Serif SC",
    "Microsoft YaHei",
    "PingFang SC",
    "Hiragino Sans GB",
    "Noto Sans CJK SC",
    "WenQuanYi Micro Hei",
    "WenQuanYi Zen Hei",
    "AR PL UMing CN",
)
_INSTALLED_FONTS_CACHE: Optional[set] = None


def _installed_font_names() -> set:
    global _INSTALLED_FONTS_CACHE
    if _INSTALLED_FONTS_CACHE is None:
        try:
            from matplotlib import font_manager

            _INSTALLED_FONTS_CACHE = {f.name for f in font_manager.fontManager.ttflist}
        except Exception:
            _INSTALLED_FONTS_CACHE = set()
    return _INSTALLED_FONTS_CACHE


def _resolve_cjk_font(preferred: Optional[str]) -> Optional[str]:
    """Return an installed CJK font across Windows, macOS, and Linux (graceful fallback if none installed)."""
    installed = _installed_font_names()
    if not installed:
        return preferred or "SimSun"
    candidates = ([preferred] if preferred else []) + list(_CROSS_PLATFORM_CJK_FALLBACKS)
    for name in candidates:
        if name and name in installed:
            return name
    return None


def _text_font_family(text: str, style: StyleProfile) -> Optional[str]:
    """Use an installed CJK font on mixed CJK + $mathtext$ strings across Win/macOS/Linux so mathtext never draws boxes."""
    if text and "$" in text and _CJK_RE.search(text):
        pref = style.font_family if style.font_family in _CJK_FONT_NAMES else (style.cjk_fallback or "SimSun")
        return _resolve_cjk_font(pref)
    return None


@dataclass
class RenderHandles:
    """Maps rendered Matplotlib artists back to PlotSpec indices for 60 FPS blit dragging & zero-rebuild fast updates."""

    axes_map: Dict[int, Axes] = field(default_factory=dict)
    right_axes_map: Dict[int, Axes] = field(default_factory=dict)
    legend_map: Dict[int, Legend] = field(default_factory=dict)
    global_legend: Optional[Legend] = None
    suptitle_artist: Optional[Any] = None
    panel_label_map: Dict[int, Any] = field(default_factory=dict)
    inset_map: Dict[Tuple[int, int], Axes] = field(default_factory=dict)
    annotation_map: Dict[Tuple[int, int], Any] = field(default_factory=dict)
    refline_map: Dict[Tuple[int, int], Any] = field(default_factory=dict)
    artist_to_refline: Dict[Any, Tuple[int, int]] = field(default_factory=dict)
    artist_to_series: Dict[Any, Tuple[int, int]] = field(default_factory=dict)
    series_artists: Dict[Tuple[int, int], List[Any]] = field(default_factory=dict)
    series_bands: Dict[Tuple[int, int], List[Any]] = field(default_factory=dict)
    inset_series_artists: Dict[Tuple[int, int], List[Any]] = field(default_factory=dict)
    inset_series_bands: Dict[Tuple[int, int], List[Any]] = field(default_factory=dict)
    axes_to_index: Dict[Axes, int] = field(default_factory=dict)


def build_rc_params(style: StyleProfile, use_tex: bool = False, latex_preamble: str = "") -> Dict[str, Any]:
    """Build rcParams for either fast Times/STIX interactive mode or publication usetex mode (Win/macOS/Linux)."""
    installed = _installed_font_names()
    font_chain: List[str] = []

    def _add_if_avail(name: Optional[str], force: bool = False) -> None:
        if not name or name in font_chain:
            return
        if force or not installed or name in installed:
            font_chain.append(name)

    _add_if_avail(style.font_family)
    _add_if_avail(_resolve_cjk_font(style.cjk_fallback))
    for fallback in (
        "Times New Roman",
        "Liberation Serif",
        "Nimbus Roman",
        "STIXGeneral",
        "DejaVu Serif",
        "DejaVu Sans",
    ):
        _add_if_avail(fallback)
    if not font_chain:
        font_chain.append("DejaVu Sans")

    # Avoid U+2212 missing-glyph warnings when pure CJK font (SimHei/KaiTi) is paired with dejavusans mathtext
    eff_math = "stix" if (style.font_family in _CJK_FONT_NAMES and style.math_fontset == "dejavusans") else style.math_fontset

    rc: Dict[str, Any] = {
        "font.family": font_chain,
        "font.serif": font_chain,
        "font.sans-serif": font_chain,
        "mathtext.fontset": eff_math,
        "font.size": style.base_fontsize,
        "axes.titlesize": style.title_fontsize,
        "axes.labelsize": style.label_fontsize,
        "xtick.labelsize": style.tick_fontsize,
        "ytick.labelsize": style.tick_fontsize,
        "legend.fontsize": style.legend_fontsize,
        "axes.facecolor": style.axes_facecolor,
        "figure.facecolor": style.figure_facecolor,
        "savefig.facecolor": style.figure_facecolor,
        "axes.edgecolor": style.spine_color,
        "axes.linewidth": style.spine_linewidth,
        "axes.unicode_minus": False,
        "xtick.direction": style.tick_direction,
        "ytick.direction": style.tick_direction,
        "xtick.top": style.tick_top,
        "ytick.right": style.tick_right,
        "xtick.minor.visible": style.minor_ticks,
        "ytick.minor.visible": style.minor_ticks,
        "lines.linewidth": style.line_width,
        "lines.markersize": style.marker_size,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "path.simplify": True,
        "text.usetex": bool(use_tex),
    }
    if use_tex:
        preamble = latex_preamble or r"\usepackage{amsmath,amssymb,bm}"
        if "times" in style.font_family.lower() and "newtx" not in preamble and "mathptmx" not in preamble:
            preamble = r"\usepackage{mathptmx}" + "\n" + preamble
        rc["text.latex.preamble"] = preamble
        rc["font.family"] = "serif"
    return rc


def _resolve_series_visuals(series: SeriesSpec, idx: int, style: StyleProfile) -> Dict[str, Any]:
    palette = style.palette or ["#0C5DA5"]
    linestyles = style.line_styles or ["-"]
    markers = style.markers or ["o"]

    color = series.style.color or palette[idx % len(palette)]
    linestyle = series.style.linestyle if series.style.linestyle is not None else linestyles[idx % len(linestyles)]
    linewidth = series.style.linewidth if series.style.linewidth is not None else style.line_width
    marker = series.style.marker
    if marker is None and style.use_markers_cycle and series.type in {"line", "scatter", "radar", "polar"}:
        marker = markers[idx % len(markers)]
    markersize = series.style.markersize if series.style.markersize is not None else style.marker_size
    alpha = (
        series.style.alpha
        if series.style.alpha is not None
        else (0.88 if series.type in {"bar", "barh", "stacked_bar", "hist"} else 1.0)
    )
    cmap = series.style.cmap or style.colormap

    return {
        "color": color,
        "linestyle": linestyle,
        "linewidth": linewidth,
        "marker": marker,
        "markersize": markersize,
        "alpha": alpha,
        "cmap": cmap,
        "hatch": series.style.hatch,
        "edgecolor": series.style.edgecolor,
        "markevery": series.style.markevery,
        "markerfacecolor": series.style.markerfacecolor,
        "markeredgecolor": series.style.markeredgecolor,
        "markeredgewidth": series.style.markeredgewidth,
        "zorder": series.style.zorder,
    }


def _apply_axes_chrome(ax: Axes, ax_spec: AxesSpec, style: StyleProfile, is_right: bool = False) -> None:
    if ax_spec.projection in {"polar", "3d"}:
        ax.set_facecolor(style.axes_facecolor)
        if ax_spec.projection == "polar":
            ax.grid(True, linestyle=style.grid_linestyle, linewidth=style.grid_linewidth, alpha=0.5, color=style.grid_color)
        return

    ax.set_facecolor(style.axes_facecolor)
    if not is_right:
        ax.spines["top"].set_visible(style.spine_top)
        ax.spines["right"].set_visible(style.spine_right)
        ax.spines["left"].set_visible(style.spine_linewidth > 0)
        ax.spines["bottom"].set_visible(style.spine_linewidth > 0)
        for sp in ax.spines.values():
            sp.set_linewidth(style.spine_linewidth)
            sp.set_color(style.spine_color)

        use_grid = style.grid if ax_spec.grid is None else ax_spec.grid
        if use_grid:
            ax.grid(True, which="major", linestyle=style.grid_linestyle, linewidth=style.grid_linewidth, alpha=style.grid_alpha, color=style.grid_color)
            ax.set_axisbelow(True)
        else:
            ax.grid(False)

        use_minor = style.minor_ticks if ax_spec.minor_ticks is None else ax_spec.minor_ticks
        if use_minor:
            ax.minorticks_on()
        else:
            ax.minorticks_off()
        ax.tick_params(
            axis="both",
            which="both",
            direction=style.tick_direction,
            top=style.tick_top,
            right=style.tick_right if not ax_spec.ylabel_right else False,
        )
    else:
        ax.spines["top"].set_visible(style.spine_top)
        ax.spines["right"].set_visible(True)
        ax.spines["right"].set_linewidth(max(style.spine_linewidth, 0.8))
        ax.spines["right"].set_color(style.spine_color)
        ax.grid(False)
        ax.tick_params(axis="y", direction=style.tick_direction)


def _extract_grid(df: pd.DataFrame, x_col: str, y_col: str, z_col: str) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    piv = df.pivot_table(index=y_col, columns=x_col, values=z_col, aggfunc="mean")
    return piv.columns.to_numpy(dtype=float), piv.index.to_numpy(dtype=float), piv.to_numpy(dtype=float)


def _aggregate_xy(df: pd.DataFrame, x_col: str, y_col: str, agg: str, err_mode: Optional[str]) -> Tuple[np.ndarray, np.ndarray, Optional[np.ndarray]]:
    grp = df.groupby(x_col, sort=True)[y_col]
    xs = grp.mean().index.to_numpy()
    ys = (grp.median() if agg == "median" else grp.mean()).to_numpy(dtype=float)
    err = None
    if err_mode == "std":
        err = grp.std().fillna(0.0).to_numpy(dtype=float)
    elif err_mode == "sem":
        err = grp.sem().fillna(0.0).to_numpy(dtype=float)
    elif err_mode == "ci95":
        err = (1.96 * grp.sem().fillna(0.0)).to_numpy(dtype=float)
    return xs, ys, err


def _plot_regression_with_ci(ax: Axes, xv: np.ndarray, yv: np.ndarray, color: str, show_ci: bool, zorder: int) -> None:
    mask = np.isfinite(xv) & np.isfinite(yv)
    if mask.sum() < 3:
        return
    xm, ym = xv[mask], yv[mask]
    coef = np.polyfit(xm, ym, 1)
    x_line = np.linspace(float(np.min(xm)), float(np.max(xm)), 80)
    y_line = np.polyval(coef, x_line)
    ax.plot(x_line, y_line, color=color, linestyle="--", linewidth=1.35, alpha=0.92, zorder=zorder + 1)
    if show_ci and len(xm) >= 5:
        resid = ym - np.polyval(coef, xm)
        s_err = np.sqrt(np.sum(resid**2) / max(1, len(xm) - 2))
        x_mean = float(np.mean(xm))
        sxx = float(np.sum((xm - x_mean) ** 2)) + 1e-12
        ci = 1.96 * s_err * np.sqrt(1.0 / len(xm) + (x_line - x_mean) ** 2 / sxx)
        ax.fill_between(x_line, y_line - ci, y_line + ci, color=color, alpha=0.14, linewidth=0, zorder=max(1, zorder - 1))


def _plot_series_into_axes(
    ax: Axes,
    series: SeriesSpec,
    s_idx: int,
    ax_idx: int,
    ds: LoadedDataset,
    style: StyleProfile,
    handles: RenderHandles,
    is_inset: bool = False,
) -> None:
    vis = _resolve_series_visuals(series, s_idx, style)
    df = ds.df
    stype = series.type
    label = series.label or series.y or series.z or f"Series {s_idx + 1}"
    zorder = vis["zorder"] if vis["zorder"] is not None else (3 + s_idx)

    def _register(artist: Any) -> None:
        if artist is None:
            return
        if is_inset:
            handles.inset_series_artists.setdefault((ax_idx, s_idx), []).append(artist)
            return
        try:
            artist.set_picker(5)
        except Exception:
            pass
        handles.artist_to_series[artist] = (ax_idx, s_idx)
        handles.series_artists.setdefault((ax_idx, s_idx), []).append(artist)

    def _register_band(band: Any) -> None:
        if band is None:
            return
        if is_inset:
            handles.inset_series_bands.setdefault((ax_idx, s_idx), []).append(band)
        else:
            handles.series_bands.setdefault((ax_idx, s_idx), []).append(band)

    # 1. Line / Step / Stem / Area
    if stype == "line":
        if series.group_by and series.group_by in df.columns and series.x and series.y:
            for g_i, (g_name, grp) in enumerate(df.groupby(series.group_by, sort=False)):
                g_vis = _resolve_series_visuals(series, s_idx + g_i, style)
                if series.aggregate:
                    xv, yv, err = _aggregate_xy(grp, series.x, series.y, series.aggregate, series.error_mode)
                else:
                    xv = grp[series.x].to_numpy()
                    yv = grp[series.y].to_numpy(dtype=float)
                    err = None
                lines = ax.plot(
                    xv, yv, label=None if is_inset else str(g_name),
                    color=g_vis["color"], linestyle=g_vis["linestyle"], linewidth=g_vis["linewidth"],
                    marker=g_vis["marker"], markersize=g_vis["markersize"], markevery=g_vis["markevery"],
                    alpha=g_vis["alpha"], zorder=zorder,
                )
                if lines:
                    _register(lines[0])
                if err is not None:
                    ax.fill_between(xv, yv - err, yv + err, color=g_vis["color"], alpha=series.band_alpha, linewidth=0, zorder=max(1, zorder - 1))
            return

        if not series.y or series.y not in df.columns:
            return
        if series.aggregate and series.x and series.x in df.columns:
            xv, yv, agg_err = _aggregate_xy(df, series.x, series.y, series.aggregate, series.error_mode)
        else:
            yv = pd.to_numeric(df[series.y], errors="coerce").to_numpy(dtype=float)
            xv = df[series.x].to_numpy() if (series.x and series.x in df.columns) else np.arange(len(yv))
            agg_err = None

        mk_kwargs: Dict[str, Any] = {}
        if vis["marker"]:
            mk_kwargs["marker"] = vis["marker"]
            mk_kwargs["markersize"] = vis["markersize"] * (0.85 if is_inset else 1.0)
            if vis["markevery"]:
                mk_kwargs["markevery"] = vis["markevery"]
            if vis["markerfacecolor"]:
                mk_kwargs["markerfacecolor"] = vis["markerfacecolor"]
            if vis["markeredgecolor"]:
                mk_kwargs["markeredgecolor"] = vis["markeredgecolor"]
            if vis["markeredgewidth"] is not None:
                mk_kwargs["markeredgewidth"] = vis["markeredgewidth"]

        lines = ax.plot(
            xv, yv, label=None if is_inset else label,
            color=vis["color"], linestyle=vis["linestyle"],
            linewidth=vis["linewidth"] * (0.9 if is_inset else 1.0),
            alpha=vis["alpha"], zorder=zorder, **mk_kwargs,
        )
        if lines:
            _register(lines[0])

        if agg_err is not None:
            _register_band(ax.fill_between(xv, yv - agg_err, yv + agg_err, color=vis["color"], alpha=series.band_alpha, linewidth=0, zorder=max(1, zorder - 1)))
        elif series.y_lower and series.y_upper and series.y_lower in df.columns and series.y_upper in df.columns:
            lo = pd.to_numeric(df[series.y_lower], errors="coerce").to_numpy(dtype=float)
            hi = pd.to_numeric(df[series.y_upper], errors="coerce").to_numpy(dtype=float)
            _register_band(ax.fill_between(xv, lo, hi, color=vis["color"], alpha=series.band_alpha, linewidth=0, zorder=max(1, zorder - 1)))
        elif series.yerr and series.yerr in df.columns:
            err = pd.to_numeric(df[series.yerr], errors="coerce").to_numpy(dtype=float)
            _register_band(ax.fill_between(xv, yv - err, yv + err, color=vis["color"], alpha=series.band_alpha, linewidth=0, zorder=max(1, zorder - 1)))

    elif stype == "step":
        if not series.y or series.y not in df.columns:
            return
        yv = pd.to_numeric(df[series.y], errors="coerce").to_numpy(dtype=float)
        xv = df[series.x].to_numpy() if (series.x and series.x in df.columns) else np.arange(len(yv))
        lines = ax.step(xv, yv, where="mid", label=None if is_inset else label, color=vis["color"], linestyle=vis["linestyle"], linewidth=vis["linewidth"], alpha=vis["alpha"], zorder=zorder)
        if lines:
            _register(lines[0])

    elif stype == "stem":
        if not series.y or series.y not in df.columns:
            return
        yv = pd.to_numeric(df[series.y], errors="coerce").to_numpy(dtype=float)
        xv = df[series.x].to_numpy() if (series.x and series.x in df.columns) else np.arange(len(yv))
        markerline, stemlines, baseline = ax.stem(xv, yv, label=None if is_inset else label)
        plt.setp(markerline, color=vis["color"], markersize=vis["markersize"])
        plt.setp(stemlines, color=vis["color"], linewidth=vis["linewidth"])
        plt.setp(baseline, visible=False)
        _register(markerline)

    elif stype == "area":
        cols = [c for c in series.y_columns if c in df.columns]
        if not cols and series.y and series.y in df.columns:
            cols = [series.y]
        if not cols:
            return
        xv = df[series.x].to_numpy() if (series.x and series.x in df.columns) else np.arange(len(df))
        ys = [pd.to_numeric(df[c], errors="coerce").fillna(0.0).to_numpy(dtype=float) for c in cols]
        pal = style.palette or ["#0C5DA5"]
        colors = [pal[i % len(pal)] for i in range(len(cols))]
        polys = ax.stackplot(xv, *ys, labels=None if is_inset else cols, colors=colors, alpha=series.fill_alpha, edgecolor="#FFFFFF", linewidth=0.5, zorder=zorder)
        if polys:
            _register(polys[0])

    # 2. Scatter & Bubble
    elif stype == "scatter":
        if series.group_by and series.group_by in df.columns and series.x and series.y:
            for g_i, (g_name, grp) in enumerate(df.groupby(series.group_by, sort=False)):
                g_vis = _resolve_series_visuals(series, s_idx + g_i, style)
                xv = pd.to_numeric(grp[series.x], errors="coerce").to_numpy(dtype=float)
                yv = pd.to_numeric(grp[series.y], errors="coerce").to_numpy(dtype=float)
                sc = ax.scatter(xv, yv, label=None if is_inset else str(g_name), color=g_vis["color"], marker=g_vis["marker"] or "o", s=max(14.0, g_vis["markersize"] ** 2 * 1.4), alpha=min(0.88, g_vis["alpha"]), edgecolors="white", linewidths=0.45, zorder=zorder)
                _register(sc)
                if series.show_regression:
                    _plot_regression_with_ci(ax, xv, yv, g_vis["color"], series.show_ci_band, zorder)
            return

        if not series.x or not series.y or series.x not in df.columns or series.y not in df.columns:
            return
        xv = pd.to_numeric(df[series.x], errors="coerce").to_numpy(dtype=float)
        yv = pd.to_numeric(df[series.y], errors="coerce").to_numpy(dtype=float)
        sizes = (
            np.clip(pd.to_numeric(df[series.size_col], errors="coerce").fillna(30).to_numpy(dtype=float), 14, 320)
            if (series.size_col and series.size_col in df.columns)
            else max(14.0, vis["markersize"] ** 2 * 1.5)
        )
        skw: Dict[str, Any] = {"label": None if is_inset else label, "marker": vis["marker"] or "o", "s": sizes, "alpha": min(0.86, vis["alpha"]), "edgecolors": "white", "linewidths": 0.45, "zorder": zorder}
        if series.color_col and series.color_col in df.columns:
            skw["c"] = pd.to_numeric(df[series.color_col], errors="coerce").to_numpy(dtype=float)
            skw["cmap"] = vis["cmap"]
        else:
            skw["color"] = vis["color"]
        sc = ax.scatter(xv, yv, **skw)
        _register(sc)
        if series.color_col and series.color_col in df.columns and series.show_colorbar and not is_inset:
            cbar = ax.figure.colorbar(sc, ax=ax, pad=0.025, fraction=0.046)
            cbar.ax.tick_params(labelsize=style.tick_fontsize)
            if series.colorbar_label or series.color_col:
                cbar.set_label(series.colorbar_label or series.color_col, fontsize=style.label_fontsize)
        if series.show_regression:
            _plot_regression_with_ci(ax, xv, yv, vis["color"], series.show_ci_band, zorder)

    # 3. Bar / Barh / Stacked Bar / Lollipop
    elif stype in {"bar", "barh"}:
        if not series.y or series.y not in df.columns:
            return
        y_ser = pd.to_numeric(df[series.y], errors="coerce")
        valid_mask = y_ser.notna()
        yv = y_ser[valid_mask].to_numpy(dtype=float)
        if len(yv) == 0:
            return
        n = len(yv)
        positions = np.arange(n, dtype=float)
        x_labels = [str(v) for v in df.loc[valid_mask, series.x].tolist()] if (series.x and series.x in df.columns) else [str(i) for i in range(n)]
        if series.bar_group_count and series.bar_group_count > 1 and series.bar_group_index is not None:
            w = series.bar_width / series.bar_group_count
            pos = positions + (series.bar_group_index - (series.bar_group_count - 1) / 2.0) * w
        else:
            w = series.bar_width * 0.72
            pos = positions
        yerr = pd.to_numeric(df.loc[valid_mask, series.yerr], errors="coerce").to_numpy(dtype=float) if (series.yerr and series.yerr in df.columns) else None
        ec = vis["edgecolor"] or "#222222"
        if stype == "bar":
            bars = ax.bar(pos, yv, width=w, label=None if is_inset else label, color=vis["color"], alpha=vis["alpha"], edgecolor=ec, linewidth=0.6, hatch=vis["hatch"], yerr=yerr, capsize=series.capsize if yerr is not None else 0, error_kw={"elinewidth": 0.9, "ecolor": "#333333"}, zorder=zorder)
            ax.set_xticks(positions)
            ax.set_xticklabels(x_labels)
            if series.show_values and not is_inset:
                for b_idx, rect in enumerate(bars):
                    h = rect.get_height()
                    ep = float(yerr[b_idx]) if yerr is not None else 0.0
                    ax.annotate(series.value_fmt.format(h), xy=(rect.get_x() + rect.get_width() / 2.0, h + ep), xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=max(6.5, style.tick_fontsize - 0.8))
        else:
            bars = ax.barh(pos, yv, height=w, label=None if is_inset else label, color=vis["color"], alpha=vis["alpha"], edgecolor=ec, linewidth=0.6, hatch=vis["hatch"], xerr=yerr, capsize=series.capsize if yerr is not None else 0, error_kw={"elinewidth": 0.9, "ecolor": "#333333"}, zorder=zorder)
            ax.set_yticks(positions)
            ax.set_yticklabels(x_labels)
        _register(bars)

    elif stype == "stacked_bar":
        cols = [c for c in series.y_columns if c in df.columns]
        if not cols:
            return
        n = len(df)
        positions = np.arange(n, dtype=float)
        x_labels = [str(v) for v in df[series.x].tolist()] if (series.x and series.x in df.columns) else [str(i) for i in range(n)]
        bottom = np.zeros(n, dtype=float)
        pal = style.palette or ["#0C5DA5"]
        for i, col in enumerate(cols):
            vals = pd.to_numeric(df[col], errors="coerce").fillna(0.0).to_numpy(dtype=float)
            bars = ax.bar(positions, vals, bottom=bottom, width=0.58, label=None if is_inset else col, color=pal[i % len(pal)], alpha=0.88, edgecolor="#222222", linewidth=0.55, zorder=zorder)
            if i == 0:
                _register(bars)
            bottom += vals
        ax.set_xticks(positions)
        ax.set_xticklabels(x_labels)

    elif stype == "lollipop":
        if not series.y or series.y not in df.columns:
            return
        yv = pd.to_numeric(df[series.y], errors="coerce").to_numpy(dtype=float)
        labels_x = [str(v) for v in df[series.x].tolist()] if (series.x and series.x in df.columns) else [str(i) for i in range(len(yv))]
        pos = np.arange(len(yv), dtype=float)
        ax.hlines(y=pos, xmin=0.0, xmax=yv, color=vis["color"], linewidth=max(1.5, vis["linewidth"]), alpha=0.85, zorder=zorder)
        sc = ax.scatter(yv, pos, color=vis["color"], s=max(36.0, vis["markersize"] ** 2 * 2.2), zorder=zorder + 1, label=None if is_inset else label)
        _register(sc)
        ax.set_yticks(pos)
        ax.set_yticklabels(labels_x)
        if series.show_values and not is_inset:
            for p_i, val in zip(pos, yv):
                ax.annotate(series.value_fmt.format(val), xy=(val, p_i), xytext=(6, 0), textcoords="offset points", va="center", ha="left", fontsize=max(6.8, style.tick_fontsize - 0.4))

    # 4. Distribution: Box / Violin / Hist(+KDE) / KDE / CDF
    elif stype == "box":
        cols = [c for c in series.y_columns if c in df.columns] or ([series.y] if (series.y and series.y in df.columns) else [])
        if not cols:
            return
        arrays = [pd.to_numeric(df[c], errors="coerce").dropna().to_numpy() for c in cols]
        bp = ax.boxplot(arrays, tick_labels=cols, patch_artist=True, widths=0.52, medianprops={"color": "#111111", "linewidth": 1.4}, whiskerprops={"color": "#333333", "linewidth": 1.0}, capprops={"color": "#333333", "linewidth": 1.0}, flierprops={"marker": "o", "markersize": 3.5, "alpha": 0.55})
        pal = style.palette or ["#0C5DA5"]
        for i, patch in enumerate(bp["boxes"]):
            patch.set_facecolor(pal[i % len(pal)])
            patch.set_alpha(0.72)
            patch.set_edgecolor("#222222")
            patch.set_linewidth(0.85)
            _register(patch)
        if series.show_strip:
            rng = np.random.default_rng(42)
            for i, arr in enumerate(arrays):
                ax.scatter(np.full(len(arr), i + 1.0) + rng.uniform(-0.14, 0.14, size=len(arr)), arr, color="#222222", s=10, alpha=0.45, zorder=zorder + 2, edgecolors="none")
        ax.set_xticks(np.arange(1, len(cols) + 1))
        ax.set_xticklabels(cols)
        ax.set_xlim(0.45, len(cols) + 0.55)

    elif stype == "violin":
        cols = [c for c in series.y_columns if c in df.columns] or ([series.y] if (series.y and series.y in df.columns) else [])
        if not cols:
            return
        arrays = [pd.to_numeric(df[c], errors="coerce").dropna().to_numpy() for c in cols]
        vp = ax.violinplot(arrays, showmeans=False, showmedians=True, widths=0.68)
        pal = style.palette or ["#0C5DA5"]
        for i, body in enumerate(vp["bodies"]):
            body.set_facecolor(pal[i % len(pal)])
            body.set_edgecolor("#222222")
            body.set_alpha(0.68)
            _register(body)
        if "cmedians" in vp:
            vp["cmedians"].set_color("#111111")
            vp["cmedians"].set_linewidth(1.5)
        if series.show_strip:
            rng = np.random.default_rng(42)
            for i, arr in enumerate(arrays):
                ax.scatter(np.full(len(arr), i + 1.0) + rng.uniform(-0.11, 0.11, size=len(arr)), arr, color="#1F2937", s=8, alpha=0.42, zorder=zorder + 2, edgecolors="none")
        ax.set_xticks(np.arange(1, len(cols) + 1))
        ax.set_xticklabels(cols)
        ax.set_xlim(0.45, len(cols) + 0.55)

    elif stype in {"hist", "kde"}:
        if not series.y or series.y not in df.columns:
            return
        vals = pd.to_numeric(df[series.y], errors="coerce").dropna().to_numpy()
        if len(vals) < 2:
            return
        if stype == "hist":
            _, _, patches = ax.hist(vals, bins=series.bins, density=series.density or series.show_kde, label=None if is_inset else label, color=vis["color"], alpha=min(0.55, vis["alpha"]), edgecolor="#222222", linewidth=0.55, zorder=zorder)
            if patches:
                _register(patches[0])
        if stype == "kde" or series.show_kde:
            try:
                kde = gaussian_kde(vals)
                xs = np.linspace(float(np.min(vals)), float(np.max(vals)), 180)
                lines = ax.plot(xs, kde(xs), color=vis["color"], linewidth=max(1.5, vis["linewidth"]), label=None if (is_inset or stype == "hist") else label, zorder=zorder + 1)
                if stype == "kde" and lines:
                    ax.fill_between(xs, 0, kde(xs), color=vis["color"], alpha=0.22)
                    _register(lines[0])
            except Exception:
                pass

    elif stype == "cdf":
        if not series.y or series.y not in df.columns:
            return
        vals = np.sort(pd.to_numeric(df[series.y], errors="coerce").dropna().to_numpy())
        if len(vals) == 0:
            return
        cdf = np.arange(1, len(vals) + 1) / float(len(vals))
        mk_kwargs = {}
        if vis["marker"]:
            mk_kwargs["marker"] = vis["marker"]
            mk_kwargs["markersize"] = vis["markersize"]
            mk_kwargs["markevery"] = vis["markevery"] or max(1, len(vals) // 12)
        lines = ax.plot(vals, cdf, label=None if is_inset else label, color=vis["color"], linestyle=vis["linestyle"], linewidth=vis["linewidth"], alpha=vis["alpha"], zorder=zorder, **mk_kwargs)
        if lines:
            _register(lines[0])

    # 5. Radar / Polar
    elif stype in {"radar", "polar"}:
        if not series.y or series.y not in df.columns:
            return
        vals = pd.to_numeric(df[series.y], errors="coerce").fillna(0.0).to_numpy(dtype=float)
        if stype == "radar":
            cats = series.radar_categories or ([str(v) for v in df[series.x].tolist()] if (series.x and series.x in df.columns) else [f"M{i+1}" for i in range(len(vals))])
            n = len(vals)
            angles = np.linspace(0, 2 * np.pi, n, endpoint=False).tolist()
            angles_c = angles + angles[:1]
            vals_c = vals.tolist() + vals[:1].tolist()
            lines = ax.plot(angles_c, vals_c, label=label, color=vis["color"], linestyle=vis["linestyle"], linewidth=vis["linewidth"], marker=vis["marker"], markersize=vis["markersize"], zorder=zorder)
            ax.fill(angles_c, vals_c, color=vis["color"], alpha=series.fill_alpha, zorder=max(1, zorder - 1))
            ax.set_xticks(angles)
            ax.set_xticklabels(cats, fontsize=style.tick_fontsize)
            if lines:
                _register(lines[0])
        else:
            theta = pd.to_numeric(df[series.x], errors="coerce").to_numpy(dtype=float) if (series.x and series.x in df.columns) else np.linspace(0, 2 * np.pi, len(vals))
            lines = ax.plot(theta, vals, label=label, color=vis["color"], linestyle=vis["linestyle"], linewidth=vis["linewidth"], zorder=zorder)
            if lines:
                _register(lines[0])

    # 6. Fields, Matrices & 3D: Heatmap / Annotated Heatmap / Contour / Contourf / Quiver / Surface3D
    elif stype in {"heatmap", "annotated_heatmap", "contour", "contourf", "surface3d"}:
        xs: Optional[np.ndarray] = None
        ys: Optional[np.ndarray] = None
        Z: Optional[np.ndarray] = None
        if series.z and series.z in ds.matrices:
            Z = np.asarray(ds.matrices[series.z], dtype=float)
            if series.x and series.x in df.columns:
                xs = pd.to_numeric(df[series.x], errors="coerce").dropna().to_numpy()
            if series.y and series.y in df.columns:
                ys = pd.to_numeric(df[series.y], errors="coerce").dropna().to_numpy()
        elif series.x and series.y and series.z and all(c in df.columns for c in (series.x, series.y, series.z)):
            xs, ys, Z = _extract_grid(df, series.x, series.y, series.z)
        if Z is None:
            return

        if stype in {"heatmap", "annotated_heatmap"}:
            extent = None
            if stype == "heatmap" and xs is not None and ys is not None and len(xs) >= 2 and len(ys) >= 2:
                extent = [float(xs[0]), float(xs[-1]), float(ys[0]), float(ys[-1])]
            im = ax.imshow(
                Z,
                origin="upper" if stype == "annotated_heatmap" else "lower",
                aspect="equal" if stype == "annotated_heatmap" else "auto",
                cmap=vis["cmap"],
                extent=extent,
                interpolation="nearest" if stype == "annotated_heatmap" else "bilinear",
                vmin=-1.0 if (stype == "annotated_heatmap" and np.nanmin(Z) >= -1.01 and np.nanmax(Z) <= 1.01 and np.nanmin(Z) < 0) else None,
                vmax=1.0 if (stype == "annotated_heatmap" and np.nanmin(Z) >= -1.01 and np.nanmax(Z) <= 1.01 and np.nanmin(Z) < 0) else None,
                zorder=1,
            )
            _register(im)
            if stype == "annotated_heatmap":
                ax.set_xticks(np.arange(Z.shape[1]))
                ax.set_yticks(np.arange(Z.shape[0]))
            if (series.annotate_cells or stype == "annotated_heatmap") and Z.size <= 144 and not is_inset:
                norm = im.norm
                cmap_obj = im.cmap
                for r in range(Z.shape[0]):
                    for c in range(Z.shape[1]):
                        val = Z[r, c]
                        rgba = cmap_obj(norm(val))
                        lum = 0.299 * rgba[0] + 0.587 * rgba[1] + 0.114 * rgba[2]
                        txt_col = "#111111" if lum > 0.58 else "#FFFFFF"
                        ax.text(c, r, series.cell_fmt.format(val), ha="center", va="center", color=txt_col, fontsize=max(6.5, style.tick_fontsize - 0.5))
            if series.show_colorbar and not is_inset:
                cbar = ax.figure.colorbar(im, ax=ax, pad=0.025, fraction=0.048)
                cbar.ax.tick_params(labelsize=style.tick_fontsize)
                if series.colorbar_label:
                    cbar.set_label(series.colorbar_label, fontsize=style.label_fontsize)

        elif stype == "contourf":
            X = xs if (xs is not None and len(xs) == Z.shape[1]) else np.arange(Z.shape[1])
            Y = ys if (ys is not None and len(ys) == Z.shape[0]) else np.arange(Z.shape[0])
            cf = ax.contourf(X, Y, Z, levels=series.contour_levels, cmap=vis["cmap"], zorder=1)
            _register(cf)
            if series.show_colorbar and not is_inset:
                cbar = ax.figure.colorbar(cf, ax=ax, pad=0.025, fraction=0.048)
                cbar.ax.tick_params(labelsize=style.tick_fontsize)
                if series.colorbar_label:
                    cbar.set_label(series.colorbar_label, fontsize=style.label_fontsize)

        elif stype == "contour":
            X = xs if (xs is not None and len(xs) == Z.shape[1]) else np.arange(Z.shape[1])
            Y = ys if (ys is not None and len(ys) == Z.shape[0]) else np.arange(Z.shape[0])
            cs = ax.contour(X, Y, Z, levels=series.contour_levels, colors=series.style.color or "#111111", linewidths=series.style.linewidth or 0.85, alpha=vis["alpha"], zorder=zorder)
            if series.contour_labels and not is_inset:
                ax.clabel(cs, inline=True, fontsize=max(6.5, style.tick_fontsize - 1.0), fmt="%.2g")
            _register(cs)

        elif stype == "surface3d":
            X = xs if (xs is not None and len(xs) == Z.shape[1]) else np.arange(Z.shape[1], dtype=float)
            Y = ys if (ys is not None and len(ys) == Z.shape[0]) else np.arange(Z.shape[0], dtype=float)
            XX, YY = np.meshgrid(X, Y)
            surf = ax.plot_surface(XX, YY, Z, cmap=vis["cmap"], edgecolor="none", antialiased=True, alpha=0.92)  # type: ignore[attr-defined]
            z_off = float(np.nanmin(Z)) - 0.15 * max(1e-6, float(np.nanmax(Z) - np.nanmin(Z)))
            ax.contourf(XX, YY, Z, zdir="z", offset=z_off, cmap=vis["cmap"], alpha=0.45, levels=10)
            ax.set_zlim(z_off, float(np.nanmax(Z)) * 1.05)  # type: ignore[attr-defined]
            _register(surf)
            if series.show_colorbar and not is_inset:
                cbar = ax.figure.colorbar(surf, ax=ax, pad=0.08, shrink=0.65, aspect=14)
                cbar.ax.tick_params(labelsize=style.tick_fontsize)
                if series.colorbar_label:
                    cbar.set_label(series.colorbar_label, fontsize=style.label_fontsize)

    elif stype == "quiver":
        if series.u and series.v and series.u in ds.matrices and series.v in ds.matrices:
            U = np.asarray(ds.matrices[series.u], dtype=float)
            V = np.asarray(ds.matrices[series.v], dtype=float)
            xs = pd.to_numeric(df[series.x], errors="coerce").dropna().to_numpy() if (series.x and series.x in df.columns) else np.arange(U.shape[1], dtype=float)
            ys = pd.to_numeric(df[series.y], errors="coerce").dropna().to_numpy() if (series.y and series.y in df.columns) else np.arange(U.shape[0], dtype=float)
            X, Y = np.meshgrid(xs, ys)
            q = ax.quiver(X, Y, U, V, color=series.style.color or "#FFFFFF", alpha=vis["alpha"], zorder=zorder)
            _register(q)


def _render_inset(
    parent_ax: Axes,
    ax_spec: AxesSpec,
    ax_idx: int,
    inset_spec: InsetSpec,
    inset_idx: int,
    datasets: Dict[str, LoadedDataset],
    style: StyleProfile,
    handles: RenderHandles,
) -> None:
    if not inset_spec.enabled or ax_spec.projection != "rectilinear":
        return
    axins = parent_ax.inset_axes(list(inset_spec.bounds))
    axins.set_facecolor(style.axes_facecolor)
    for s_idx, s in enumerate(ax_spec.series):
        if s.yaxis == "right" or s.type in {"heatmap", "annotated_heatmap", "contour", "contourf", "box", "violin", "surface3d", "radar", "polar"}:
            continue
        ds = datasets.get(s.data_source, LoadedDataset())
        _plot_series_into_axes(axins, s, s_idx, ax_idx, ds, style, handles, is_inset=True)

    if inset_spec.xlim:
        axins.set_xlim(inset_spec.xlim)
    if inset_spec.ylim:
        axins.set_ylim(inset_spec.ylim)
    axins.set_xscale(ax_spec.xscale)
    axins.set_yscale(ax_spec.yscale)

    tfs = inset_spec.tick_fontsize or max(6.0, style.tick_fontsize - 1.2)
    axins.tick_params(labelsize=tfs, direction=style.tick_direction)
    for sp in axins.spines.values():
        sp.set_edgecolor(inset_spec.border_color)
        sp.set_linewidth(inset_spec.border_linewidth)
    if inset_spec.grid:
        axins.grid(True, linestyle=style.grid_linestyle, linewidth=0.45, alpha=0.4, color=style.grid_color)
    else:
        axins.grid(False)
    if inset_spec.show_connectors:
        try:
            parent_ax.indicate_inset_zoom(axins, edgecolor=inset_spec.connector_color, alpha=inset_spec.connector_alpha, linewidth=0.85)
        except Exception:
            pass
    handles.inset_map[(ax_idx, inset_idx)] = axins


def render_spec(
    spec: PlotSpec,
    fig: Optional[Figure] = None,
    base_dir: Optional[Path] = None,
    use_tex: bool = False,
    dpi: Optional[int] = None,
) -> Tuple[Figure, RenderHandles]:
    """Render a PlotSpec onto a new or existing Matplotlib Figure."""
    datasets: Dict[str, LoadedDataset] = {}
    for key, src in spec.data_sources.items():
        datasets[key] = load_data_source(src, base_dir=base_dir)

    rc = build_rc_params(spec.style, use_tex=use_tex, latex_preamble=spec.export.latex_preamble)
    handles = RenderHandles()
    target_dpi = dpi or spec.export.preview_dpi

    has_3d = any(ax.projection == "3d" for ax in spec.axes)
    has_manual_rect = any(ax.manual_rect is not None for ax in spec.axes)
    use_cl = spec.layout.constrained_layout and not has_3d and not has_manual_rect

    with matplotlib.rc_context(rc):
        if fig is None:
            fig = Figure(figsize=(spec.layout.width_inches, spec.layout.height_inches), dpi=target_dpi, layout="constrained" if use_cl else None)
        else:
            fig.clear()
            fig.set_size_inches(spec.layout.width_inches, spec.layout.height_inches, forward=False)
            fig.set_dpi(target_dpi)
            fig.set_layout_engine("constrained" if use_cl else None)

        fig.patch.set_facecolor(spec.style.figure_facecolor)

        gs_kwargs: Dict[str, Any] = {}
        if spec.layout.width_ratios:
            gs_kwargs["width_ratios"] = spec.layout.width_ratios
        if spec.layout.height_ratios:
            gs_kwargs["height_ratios"] = spec.layout.height_ratios
        if not use_cl:
            if spec.layout.wspace is not None:
                gs_kwargs["wspace"] = spec.layout.wspace
            if spec.layout.hspace is not None:
                gs_kwargs["hspace"] = spec.layout.hspace
        gs = GridSpec(spec.layout.nrows, spec.layout.ncols, figure=fig, **gs_kwargs)

        first_rect_ax: Optional[Axes] = None
        global_handles: List[Any] = []
        global_labels: List[str] = []

        for ax_idx, ax_spec in enumerate(spec.axes):
            r0, r1 = ax_spec.row, min(spec.layout.nrows, ax_spec.row + ax_spec.rowspan)
            c0, c1 = ax_spec.col, min(spec.layout.ncols, ax_spec.col + ax_spec.colspan)
            sub_kwargs: Dict[str, Any] = {}
            if ax_spec.projection != "rectilinear":
                sub_kwargs["projection"] = ax_spec.projection
            elif first_rect_ax is not None:
                if spec.layout.sharex:
                    sub_kwargs["sharex"] = first_rect_ax
                if spec.layout.sharey:
                    sub_kwargs["sharey"] = first_rect_ax

            if ax_spec.manual_rect is not None:
                ax = fig.add_axes(list(ax_spec.manual_rect), **sub_kwargs)
            else:
                ax = fig.add_subplot(gs[r0:r1, c0:c1], **sub_kwargs)
            if ax_spec.projection == "rectilinear" and first_rect_ax is None:
                first_rect_ax = ax

            handles.axes_map[ax_idx] = ax
            handles.axes_to_index[ax] = ax_idx
            _apply_axes_chrome(ax, ax_spec, spec.style, is_right=False)

            has_right = ax_spec.projection == "rectilinear" and any(s.yaxis == "right" for s in ax_spec.series)
            ax_right: Optional[Axes] = None
            if has_right:
                ax_right = ax.twinx()
                handles.right_axes_map[ax_idx] = ax_right
                _apply_axes_chrome(ax_right, ax_spec, spec.style, is_right=True)

            for s_idx, s in enumerate(ax_spec.series):
                ds = datasets.get(s.data_source, LoadedDataset())
                target_ax = ax_right if (s.yaxis == "right" and ax_right is not None) else ax
                _plot_series_into_axes(target_ax, s, s_idx, ax_idx, ds, spec.style, handles, is_inset=False)

            if ax_spec.projection == "rectilinear":
                for rl_idx, rl in enumerate(ax_spec.reference_lines):
                    fn = ax.axhline if rl.orientation == "h" else ax.axvline
                    rl_line = fn(rl.value, color=rl.color, linestyle=rl.linestyle, linewidth=rl.linewidth, alpha=rl.alpha, label=rl.label or None, zorder=2)
                    try:
                        rl_line.set_picker(5)
                    except Exception:
                        pass
                    handles.refline_map[(ax_idx, rl_idx)] = rl_line
                    handles.artist_to_refline[rl_line] = (ax_idx, rl_idx)

                if ax_spec.xscale != "linear":
                    ax.set_xscale(ax_spec.xscale)
                if ax_spec.yscale != "linear":
                    ax.set_yscale(ax_spec.yscale)
                if ax_spec.xlim:
                    ax.set_xlim(ax_spec.xlim)
                if ax_spec.ylim:
                    ax.set_ylim(ax_spec.ylim)
                if ax_spec.invert_y:
                    ax.invert_yaxis()
                if ax_spec.aspect:
                    ax.set_aspect(ax_spec.aspect)
            elif ax_spec.projection == "polar":
                if ax_spec.ylim:
                    ax.set_ylim(ax_spec.ylim)
            elif ax_spec.projection == "3d":
                ax.view_init(elev=ax_spec.elev, azim=ax_spec.azim)  # type: ignore[attr-defined]
                if ax_spec.zlabel:
                    z_kw: Dict[str, Any] = {"fontsize": spec.style.label_fontsize}
                    z_ff = _text_font_family(ax_spec.zlabel, spec.style)
                    if z_ff:
                        z_kw["fontfamily"] = z_ff
                    ax.set_zlabel(ax_spec.zlabel, **z_kw)  # type: ignore[attr-defined]
                if ax_spec.zlim:
                    ax.set_zlim(ax_spec.zlim)  # type: ignore[attr-defined]

            if ax_spec.title:
                t_kw: Dict[str, Any] = {"fontsize": spec.style.title_fontsize, "pad": 10 if ax_spec.projection == "polar" else 5}
                t_ff = _text_font_family(ax_spec.title, spec.style)
                if t_ff:
                    t_kw["fontfamily"] = t_ff
                if ax_spec.title_pos is not None:
                    t_kw["pad"] = 0
                ax.set_title(ax_spec.title, **t_kw)
                if ax_spec.title_pos is not None:
                    ax._autotitlepos = False  # type: ignore[attr-defined]
                    ax.title.set_transform(ax.transAxes)
                    ax.title.set_position(ax_spec.title_pos)
            if ax_spec.xlabel and ax_spec.projection != "polar":
                x_kw: Dict[str, Any] = {"fontsize": spec.style.label_fontsize}
                x_ff = _text_font_family(ax_spec.xlabel, spec.style)
                if x_ff:
                    x_kw["fontfamily"] = x_ff
                ax.set_xlabel(ax_spec.xlabel, **x_kw)
                if ax_spec.xlabel_pos is not None:
                    ax.xaxis.set_label_coords(ax_spec.xlabel_pos[0], ax_spec.xlabel_pos[1])
            if ax_spec.ylabel and ax_spec.projection != "polar":
                y_kw: Dict[str, Any] = {"fontsize": spec.style.label_fontsize}
                y_ff = _text_font_family(ax_spec.ylabel, spec.style)
                if y_ff:
                    y_kw["fontfamily"] = y_ff
                ax.set_ylabel(ax_spec.ylabel, **y_kw)
                if ax_spec.ylabel_pos is not None:
                    ax.yaxis.set_label_coords(ax_spec.ylabel_pos[0], ax_spec.ylabel_pos[1])

            if ax_spec.xticks is not None:
                ax.set_xticks(ax_spec.xticks)
            if ax_spec.xticklabels is not None:
                if ax_spec.xticks is None and ax_spec.projection == "rectilinear":
                    ax.set_xticks(np.arange(len(ax_spec.xticklabels)))
                ax.set_xticklabels(ax_spec.xticklabels)
            if ax_spec.yticks is not None and ax_spec.projection == "rectilinear":
                ax.set_yticks(ax_spec.yticks)
            if ax_spec.yticklabels is not None and ax_spec.projection == "rectilinear":
                if ax_spec.yticks is None:
                    ax.set_yticks(np.arange(len(ax_spec.yticklabels)))
                ax.set_yticklabels(ax_spec.yticklabels)
            if ax_spec.xtick_rotation and ax_spec.projection == "rectilinear":
                for tick in ax.get_xticklabels():
                    tick.set_rotation(ax_spec.xtick_rotation)
                    tick.set_ha("right")

            if ax_right is not None:
                ax_right.set_yscale(ax_spec.yscale_right)
                if ax_spec.ylim_right:
                    ax_right.set_ylim(ax_spec.ylim_right)
                if ax_spec.ylabel_right:
                    yr_kw: Dict[str, Any] = {"fontsize": spec.style.label_fontsize}
                    yr_ff = _text_font_family(ax_spec.ylabel_right, spec.style)
                    if yr_ff:
                        yr_kw["fontfamily"] = yr_ff
                    ax_right.set_ylabel(ax_spec.ylabel_right, **yr_kw)
                    if ax_spec.ylabel_right_pos is not None:
                        ax_right.yaxis.set_label_coords(ax_spec.ylabel_right_pos[0], ax_spec.ylabel_right_pos[1])
                right_series = [s for s in ax_spec.series if s.yaxis == "right"]
                if len(right_series) == 1:
                    r_idx = ax_spec.series.index(right_series[0])
                    r_col = _resolve_series_visuals(right_series[0], r_idx, spec.style)["color"]
                    ax_right.yaxis.label.set_color(r_col)
                    ax_right.tick_params(axis="y", colors=r_col)

            panel_lbl = ax_spec.panel_label
            if not panel_lbl and spec.layout.auto_panel_labels and len(spec.axes) > 1:
                panel_lbl = f"({chr(97 + ax_idx)})"
            if panel_lbl and ax_spec.projection == "rectilinear":
                pt = ax.text(
                    ax_spec.panel_label_pos[0], ax_spec.panel_label_pos[1], panel_lbl,
                    transform=ax.transAxes, fontsize=spec.style.panel_label_fontsize,
                    fontweight="bold" if spec.style.panel_label_bold else "normal",
                    va="bottom", ha="left",
                )
                handles.panel_label_map[ax_idx] = pt

            h_l, l_l = ax.get_legend_handles_labels()
            h_r, l_r = ax_right.get_legend_handles_labels() if ax_right is not None else ([], [])
            all_h, all_l = h_l + h_r, l_l + l_r
            for hh, ll in zip(all_h, all_l):
                if ll not in global_labels:
                    global_handles.append(hh)
                    global_labels.append(ll)

            if ax_spec.legend.visible and all_l and not spec.layout.global_legend:
                frameon = spec.style.legend_frameon if ax_spec.legend.frameon is None else ax_spec.legend.frameon
                leg_kw: Dict[str, Any] = {
                    "loc": ax_spec.legend.loc,
                    "ncol": ax_spec.legend.ncol,
                    "frameon": frameon,
                    "framealpha": ax_spec.legend.framealpha,
                    "fontsize": ax_spec.legend.fontsize or spec.style.legend_fontsize,
                    "edgecolor": spec.style.legend_edgecolor,
                    "facecolor": spec.style.legend_facecolor,
                }
                if ax_spec.legend.title:
                    leg_kw["title"] = ax_spec.legend.title
                if ax_spec.legend.bbox_to_anchor is not None:
                    leg_kw["bbox_to_anchor"] = ax_spec.legend.bbox_to_anchor
                leg = ax.legend(all_h, all_l, **leg_kw)
                for txt in leg.get_texts():
                    l_ff = _text_font_family(txt.get_text(), spec.style)
                    if l_ff:
                        txt.set_fontfamily(l_ff)
                leg.set_zorder(20)
                handles.legend_map[ax_idx] = leg

            for ins_idx, ins_spec in enumerate(ax_spec.insets):
                _render_inset(ax, ax_spec, ax_idx, ins_spec, ins_idx, datasets, spec.style, handles)

            if ax_spec.projection == "rectilinear":
                for ann_idx, ann in enumerate(ax_spec.annotations):
                    xycoords = "data" if ann.coords == "data" else "axes fraction"
                    bbox_cfg = {"boxstyle": "round,pad=0.25", "facecolor": "#FFFFFF", "edgecolor": "#888888", "alpha": 0.9} if ann.box else None
                    arrow_cfg = {"arrowstyle": "->", "color": ann.color or "#222222", "lw": 1.0} if (ann.arrow and ann.xytext is not None) else None
                    ann_kw: Dict[str, Any] = {
                        "xy": ann.xy,
                        "xytext": ann.xytext or ann.xy,
                        "xycoords": xycoords,
                        "textcoords": xycoords,
                        "fontsize": ann.fontsize or spec.style.legend_fontsize,
                        "color": ann.color or "#111111",
                        "bbox": bbox_cfg,
                        "arrowprops": arrow_cfg,
                        "zorder": 25,
                    }
                    a_ff = _text_font_family(ann.text, spec.style)
                    if a_ff:
                        ann_kw["fontfamily"] = a_ff
                    ann_artist = ax.annotate(ann.text, **ann_kw)
                    handles.annotation_map[(ax_idx, ann_idx)] = ann_artist

        if spec.layout.global_legend and global_handles:
            gl_kw: Dict[str, Any] = {
                "ncol": min(spec.layout.global_legend_ncol, len(global_labels)),
                "frameon": spec.style.legend_frameon,
                "fontsize": spec.style.legend_fontsize,
            }
            if spec.layout.global_legend_anchor is not None:
                gl_kw["loc"] = "lower left"
                gl_kw["bbox_to_anchor"] = spec.layout.global_legend_anchor
                gl_kw["bbox_transform"] = fig.transFigure
            else:
                gl_kw["loc"] = "outside upper center" if (spec.layout.global_legend_loc == "top" and use_cl) else (
                    "upper center" if spec.layout.global_legend_loc == "top" else ("outside lower center" if use_cl else "lower center")
                )
            handles.global_legend = fig.legend(global_handles, global_labels, **gl_kw)
            for txt in handles.global_legend.get_texts():
                g_ff = _text_font_family(txt.get_text(), spec.style)
                if g_ff:
                    txt.set_fontfamily(g_ff)

        if spec.layout.suptitle:
            sup_kw: Dict[str, Any] = {"fontsize": spec.style.title_fontsize + 0.5}
            sup_ff = _text_font_family(spec.layout.suptitle, spec.style)
            if sup_ff:
                sup_kw["fontfamily"] = sup_ff
            if spec.layout.suptitle_pos is not None:
                sup_kw["x"] = spec.layout.suptitle_pos[0]
                sup_kw["y"] = spec.layout.suptitle_pos[1]
                sup_kw["in_layout"] = False
            handles.suptitle_artist = fig.suptitle(spec.layout.suptitle, **sup_kw)

    return fig, handles


def apply_inplace_update(fig: Figure, handles: RenderHandles, spec: PlotSpec, scope: str = "all") -> bool:
    """Ultra-fast in-place Matplotlib Artist updater (ZERO fig.clear(), ZERO constrained_layout rebuild!).

    Returns True if applied cleanly in-place, or False if a full structural rebuild is required.
    """
    from matplotlib.container import BarContainer
    from matplotlib.lines import Line2D
    from matplotlib.collections import PathCollection

    if len(handles.axes_map) != len(spec.axes):
        return False

    # Freeze layout engine during interactive in-place mutation so draw() skips the ~240ms Kiwisolver pass!
    try:
        fig.set_layout_engine(None)
    except Exception:
        pass

    st = spec.style
    fig.patch.set_facecolor(st.figure_facecolor)

    # 1. Series-level visual updates (color, linestyle, linewidth, marker, markersize, markevery, alpha, label)
    if scope in {"series", "style", "all"}:
        for ax_idx, ax_spec in enumerate(spec.axes):
            for s_idx, s in enumerate(ax_spec.series):
                vis = _resolve_series_visuals(s, s_idx, st)
                artists = handles.series_artists.get((ax_idx, s_idx), [])
                inset_arts = handles.inset_series_artists.get((ax_idx, s_idx), [])
                for art in artists + inset_arts:
                    is_in = art in inset_arts
                    if isinstance(art, Line2D):
                        art.set_color(vis["color"])
                        art.set_linestyle(vis["linestyle"] if vis["linestyle"] != "None" else "None")
                        art.set_linewidth(vis["linewidth"] * (0.9 if is_in else 1.0))
                        art.set_marker(vis["marker"] or "")
                        art.set_markersize(vis["markersize"] * (0.85 if is_in else 1.0))
                        art.set_markevery(vis["markevery"])
                        art.set_alpha(vis["alpha"])
                        if not is_in:
                            art.set_label(s.label or s.y or s.id)
                    elif isinstance(art, PathCollection):
                        if not s.color_col:
                            art.set_facecolor(vis["color"])
                        art.set_alpha(min(0.88, vis["alpha"]))
                        if not is_in:
                            art.set_label(s.label or s.y or s.id)
                    elif isinstance(art, BarContainer):
                        for rect in art:
                            rect.set_facecolor(vis["color"])
                            rect.set_alpha(vis["alpha"])
                        if not is_in:
                            art.set_label(s.label or s.y or s.id)
                for band in handles.series_bands.get((ax_idx, s_idx), []) + handles.inset_series_bands.get((ax_idx, s_idx), []):
                    try:
                        band.set_facecolor(vis["color"])
                        band.set_alpha(s.band_alpha)
                    except Exception:
                        pass

    # 2. Axes typography, chrome, labels, scales, limits, and legend updates
    if scope in {"style", "axes", "series", "all"}:
        for ax_idx, ax_spec in enumerate(spec.axes):
            ax = handles.axes_map.get(ax_idx)
            if ax is None:
                return False
            ax.set_facecolor(st.axes_facecolor)

            if scope in {"style", "all"}:
                ax.title.set_fontsize(st.title_fontsize)
                ax.xaxis.label.set_fontsize(st.label_fontsize)
                ax.yaxis.label.set_fontsize(st.label_fontsize)
                ax.tick_params(
                    axis="both",
                    which="both",
                    labelsize=st.tick_fontsize,
                    direction=st.tick_direction,
                    top=st.tick_top if ax_spec.projection == "rectilinear" else False,
                    right=(st.tick_right and not ax_spec.ylabel_right) if ax_spec.projection == "rectilinear" else False,
                )
                if ax_spec.projection == "rectilinear":
                    ax.spines["top"].set_visible(st.spine_top)
                    ax.spines["right"].set_visible(st.spine_right)
                    for sp in ax.spines.values():
                        sp.set_linewidth(st.spine_linewidth)
                        sp.set_color(st.spine_color)
                    use_grid = st.grid if ax_spec.grid is None else ax_spec.grid
                    if use_grid:
                        ax.grid(True, which="major", linestyle=st.grid_linestyle, linewidth=st.grid_linewidth, alpha=st.grid_alpha, color=st.grid_color)
                    else:
                        ax.grid(False)
                    use_minor = st.minor_ticks if ax_spec.minor_ticks is None else ax_spec.minor_ticks
                    if use_minor:
                        ax.minorticks_on()
                    else:
                        ax.minorticks_off()
                pt = handles.panel_label_map.get(ax_idx)
                if pt is not None:
                    pt.set_fontsize(st.panel_label_fontsize)
                ax_r = handles.right_axes_map.get(ax_idx)
                if ax_r is not None:
                    ax_r.yaxis.label.set_fontsize(st.label_fontsize)
                    ax_r.tick_params(axis="y", labelsize=st.tick_fontsize, direction=st.tick_direction)

            if scope in {"axes", "all"}:
                if ax_spec.manual_rect is not None:
                    ax.set_position(list(ax_spec.manual_rect))
                    ax_r_pos = handles.right_axes_map.get(ax_idx)
                    if ax_r_pos is not None:
                        ax_r_pos.set_position(list(ax_spec.manual_rect))
                fallback_chain = [st.font_family, st.cjk_fallback or "SimSun", "Times New Roman", "STIXGeneral", "DejaVu Sans"]
                t_ff = _text_font_family(ax_spec.title, st)
                t_kw_u: Dict[str, Any] = {"fontsize": st.title_fontsize, "fontfamily": t_ff or fallback_chain}
                if ax_spec.title_pos is not None:
                    t_kw_u["pad"] = 0
                else:
                    t_kw_u["pad"] = 10 if ax_spec.projection == "polar" else 5
                ax.set_title(ax_spec.title, **t_kw_u)
                if ax_spec.title_pos is not None:
                    ax._autotitlepos = False  # type: ignore[attr-defined]
                    ax.title.set_transform(ax.transAxes)
                    ax.title.set_position(ax_spec.title_pos)
                if ax_spec.projection != "polar":
                    x_ff = _text_font_family(ax_spec.xlabel, st)
                    y_ff = _text_font_family(ax_spec.ylabel, st)
                    ax.set_xlabel(ax_spec.xlabel, fontsize=st.label_fontsize, fontfamily=x_ff or fallback_chain)
                    if ax_spec.xlabel_pos is not None:
                        ax.xaxis.set_label_coords(ax_spec.xlabel_pos[0], ax_spec.xlabel_pos[1])
                    ax.set_ylabel(ax_spec.ylabel, fontsize=st.label_fontsize, fontfamily=y_ff or fallback_chain)
                    if ax_spec.ylabel_pos is not None:
                        ax.yaxis.set_label_coords(ax_spec.ylabel_pos[0], ax_spec.ylabel_pos[1])
                pt = handles.panel_label_map.get(ax_idx)
                if pt is not None:
                    pt.set_text(ax_spec.panel_label)
                    pt.set_position(ax_spec.panel_label_pos)
                elif ax_spec.panel_label:
                    return False
                if ax_spec.projection == "rectilinear":
                    if ax.get_xscale() != ax_spec.xscale:
                        ax.set_xscale(ax_spec.xscale)
                    if ax.get_yscale() != ax_spec.yscale:
                        ax.set_yscale(ax_spec.yscale)
                    if ax_spec.xlim:
                        ax.set_xlim(ax_spec.xlim)
                    else:
                        ax.autoscale(enable=True, axis="x")
                    if ax_spec.ylim:
                        ax.set_ylim(ax_spec.ylim)
                    else:
                        ax.autoscale(enable=True, axis="y")
                ax_r = handles.right_axes_map.get(ax_idx)
                if ax_r is not None and ax_spec.ylabel_right:
                    yr_ff = _text_font_family(ax_spec.ylabel_right, st)
                    ax_r.set_ylabel(ax_spec.ylabel_right, fontsize=st.label_fontsize, fontfamily=yr_ff or fallback_chain)
                    if ax_spec.ylabel_right_pos is not None:
                        ax_r.yaxis.set_label_coords(ax_spec.ylabel_right_pos[0], ax_spec.ylabel_right_pos[1])

            # Update per-axes legend frame/fontsize/visibility cleanly
            leg = handles.legend_map.get(ax_idx)
            if leg is not None and not spec.layout.global_legend:
                leg.set_visible(ax_spec.legend.visible)
                frameon = st.legend_frameon if ax_spec.legend.frameon is None else ax_spec.legend.frameon
                leg.set_frame_on(frameon)
                for txt in leg.get_texts():
                    txt.set_fontsize(ax_spec.legend.fontsize or st.legend_fontsize)

        if handles.suptitle_artist is not None:
            if not spec.layout.suptitle:
                return False
            handles.suptitle_artist.set_text(spec.layout.suptitle)
            handles.suptitle_artist.set_fontsize(st.title_fontsize + 0.5)
            sup_ff = _text_font_family(spec.layout.suptitle, st)
            handles.suptitle_artist.set_fontfamily(
                sup_ff or [st.font_family, st.cjk_fallback or "SimSun", "Times New Roman", "STIXGeneral", "DejaVu Sans"]
            )
            if spec.layout.suptitle_pos is not None:
                handles.suptitle_artist.set_position(spec.layout.suptitle_pos)
        elif spec.layout.suptitle:
            return False

        # Update global legend colors/fonts/position cleanly
        if handles.global_legend is not None:
            handles.global_legend.set_visible(spec.layout.global_legend)
            handles.global_legend.set_frame_on(st.legend_frameon)
            if spec.layout.global_legend_anchor is not None:
                handles.global_legend.set_bbox_to_anchor(spec.layout.global_legend_anchor, transform=fig.transFigure)
                handles.global_legend._loc = 3
            for txt in handles.global_legend.get_texts():
                txt.set_fontsize(st.legend_fontsize)
            # Sync global legend line swatches with updated series colors/styles
            if scope in {"series", "style", "all"}:
                lbl_to_vis = {}
                for ax_spec in spec.axes:
                    for s_idx, s in enumerate(ax_spec.series):
                        if s.label and s.label not in lbl_to_vis:
                            lbl_to_vis[s.label] = _resolve_series_visuals(s, s_idx, st)
                leg_handles = getattr(handles.global_legend, "legend_handles", [])
                for lh, lt in zip(leg_handles, handles.global_legend.get_texts()):
                    vis = lbl_to_vis.get(lt.get_text())
                    if vis and isinstance(lh, Line2D):
                        lh.set_color(vis["color"])
                        lh.set_linestyle(vis["linestyle"] if vis["linestyle"] != "None" else "None")
                        lh.set_linewidth(vis["linewidth"])
                        lh.set_marker(vis["marker"] or "")
                        lh.set_markersize(vis["markersize"])

    return True


def export_figure(
    spec: PlotSpec,
    output_paths: Union[str, Path, List[Union[str, Path]]],
    base_dir: Optional[Path] = None,
    dpi: Optional[int] = None,
    use_tex: Optional[bool] = None,
) -> List[Path]:
    """Export a PlotSpec to PDF/EPS/SVG/PNG files."""
    paths = [Path(output_paths)] if isinstance(output_paths, (str, Path)) else [Path(p) for p in output_paths]
    eff_tex = spec.export.usetex_on_export if use_tex is None else use_tex
    eff_dpi = dpi or spec.export.export_dpi

    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig, _ = render_spec(spec, base_dir=base_dir, use_tex=eff_tex, dpi=eff_dpi)
    FigureCanvasAgg(fig)

    saved: List[Path] = []
    for p in paths:
        p.parent.mkdir(parents=True, exist_ok=True)
        save_kwargs: Dict[str, Any] = {"dpi": eff_dpi, "transparent": spec.export.transparent}
        if spec.export.bbox_tight:
            save_kwargs["bbox_inches"] = "tight"
            save_kwargs["pad_inches"] = spec.export.pad_inches
        fig.savefig(p, **save_kwargs)
        saved.append(p)
    plt.close(fig)
    return saved
