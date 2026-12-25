"""Data-to-Viz profiler and chart recommender: Recommended vs Feasible vs Excluded."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple, Union

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from .auditor import lock_spec_fingerprints
from .data_loader import LoadedDataset, load_file_dataset
from .schema import (
    AxesSpec,
    DataSourceSpec,
    FigureMeta,
    InsetSpec,
    LayoutSpec,
    LegendSpec,
    PlotSpec,
    SeriesSpec,
)
from .themes import get_theme_profile


class ChartSuggestion(BaseModel):
    chart_id: str
    title: str
    category: str
    tier: Literal["recommended", "feasible"]
    score: float
    reason: str
    mapping: Dict[str, Any] = Field(default_factory=dict)


class DataProfileSummary(BaseModel):
    source: Optional[str] = None
    sha256: str = ""
    nrows: int = 0
    ncols: int = 0
    numeric_cols: List[str] = Field(default_factory=list)
    categorical_cols: List[str] = Field(default_factory=list)
    x_candidate: Optional[str] = None
    y_candidates: List[str] = Field(default_factory=list)
    error_pairs: Dict[str, str] = Field(default_factory=dict)
    group_col: Optional[str] = None
    matrices: List[str] = Field(default_factory=list)
    has_scale_disparity: bool = False
    has_regular_xyz_grid: bool = False


class RecommendationReport(BaseModel):
    profile: DataProfileSummary
    recommended: List[ChartSuggestion] = Field(default_factory=list)
    feasible: List[ChartSuggestion] = Field(default_factory=list)
    excluded: Dict[str, str] = Field(default_factory=dict)


_ERR_PATTERNS = ("_std", "_err", "_se", "_sem", "_ci", "_sigma", "_lo", "_hi", "_lower", "_upper", "std_", "err_")
_X_HINTS_MULTI = ("snr", "epoch", "step", "iter", "time", "freq", "lambda", "alpha", "rate", "depth", "dist", "power", "sigma", "delta", "dc")
_X_HINTS_EXACT = {"t", "x", "n", "k", "f", "r", "z", "p", "dc"}


def _is_monotonic(series: pd.Series) -> bool:
    clean = series.dropna()
    if len(clean) < 3:
        return False
    return bool(clean.is_monotonic_increasing or clean.is_monotonic_decreasing)


def _match_error_cols(numeric_cols: List[str]) -> Tuple[List[str], Dict[str, str]]:
    err_cols = set()
    pairs: Dict[str, str] = {}
    lower_map = {c.lower(): c for c in numeric_cols}
    for col in numeric_cols:
        lc = col.lower()
        for pat in _ERR_PATTERNS:
            if lc.endswith(pat):
                base = lc[: -len(pat)]
                if base in lower_map:
                    if pat not in {"_lo", "_hi", "_lower", "_upper"}:
                        pairs[lower_map[base]] = col
                    else:
                        pairs.setdefault(lower_map[base], col)
                    err_cols.add(col)
                    break
            elif lc.startswith(pat):
                base = lc[len(pat) :]
                if base in lower_map:
                    pairs[lower_map[base]] = col
                    err_cols.add(col)
                    break
    non_err = [c for c in numeric_cols if c not in err_cols]
    return non_err, pairs


def _detect_xyz_grid(df: pd.DataFrame, numeric_cols: List[str]) -> Optional[Tuple[str, str, str]]:
    if len(numeric_cols) < 3 or len(df) < 9:
        return None
    x_col, y_col, z_col = numeric_cols[0], numeric_cols[1], numeric_cols[2]
    nx = df[x_col].nunique(dropna=True)
    ny = df[y_col].nunique(dropna=True)
    if nx >= 3 and ny >= 3 and abs(nx * ny - len(df)) <= max(2, int(0.05 * len(df))):
        return (x_col, y_col, z_col)
    return None


def profile_dataset(ds: LoadedDataset) -> DataProfileSummary:
    df = ds.df
    numeric_cols: List[str] = []
    categorical_cols: List[str] = []
    for col in df.columns:
        if pd.api.types.is_numeric_dtype(df[col]):
            numeric_cols.append(str(col))
        else:
            categorical_cols.append(str(col))

    non_err_num, error_pairs = _match_error_cols(numeric_cols)
    x_candidate: Optional[str] = None
    # Prefer strictly monotonic columns matching explicit X-axis hints first
    for col in non_err_num:
        lc = col.lower()
        is_hint = (lc in _X_HINTS_EXACT) or any(h in lc for h in _X_HINTS_MULTI)
        if is_hint and _is_monotonic(df[col]) and df[col].nunique() >= 3:
            x_candidate = col
            break
    if x_candidate is None:
        for col in non_err_num:
            if _is_monotonic(df[col]) and df[col].nunique() >= 4:
                x_candidate = col
                break
    if x_candidate is None:
        for col in non_err_num:
            lc = col.lower()
            if ((lc in _X_HINTS_EXACT) or any(h in lc for h in _X_HINTS_MULTI)) and df[col].nunique() >= 3:
                x_candidate = col
                break
    if x_candidate is None and len(non_err_num) >= 2:
        x_candidate = non_err_num[0]

    y_candidates = [c for c in non_err_num if c != x_candidate]
    group_col: Optional[str] = None
    for col in categorical_cols:
        nu = df[col].nunique(dropna=True)
        if 2 <= nu <= 12:
            group_col = col
            break

    has_scale_disparity = False
    if len(y_candidates) == 2 and len(df):
        r0 = float(np.nanmax(np.abs(df[y_candidates[0]].to_numpy(dtype=float))))
        r1 = float(np.nanmax(np.abs(df[y_candidates[1]].to_numpy(dtype=float))))
        if r0 > 0 and r1 > 0 and (max(r0, r1) / max(min(r0, r1), 1e-12)) >= 6.0:
            has_scale_disparity = True

    xyz_grid = _detect_xyz_grid(df, non_err_num)

    return DataProfileSummary(
        source=ds.source_path,
        sha256=ds.sha256,
        nrows=int(len(df)),
        ncols=int(len(df.columns)),
        numeric_cols=numeric_cols,
        categorical_cols=categorical_cols,
        x_candidate=x_candidate,
        y_candidates=y_candidates,
        error_pairs=error_pairs,
        group_col=group_col,
        matrices=list(ds.matrices.keys()),
        has_scale_disparity=has_scale_disparity,
        has_regular_xyz_grid=xyz_grid is not None,
    )


def recommend_for_data(data: Union[str, Path, LoadedDataset]) -> RecommendationReport:
    """Analyze dataset and return Recommended vs Feasible chart types with Data-to-Viz rationales."""
    ds = data if isinstance(data, LoadedDataset) else load_file_dataset(data)
    prof = profile_dataset(ds)
    df = ds.df

    recommended: List[ChartSuggestion] = []
    feasible: List[ChartSuggestion] = []
    excluded: Dict[str, str] = {}

    def add_opt(chart_id: str, title: str, cat: str, is_rec: bool, score: float, reason: str, mapping: Dict[str, Any]) -> None:
        item = ChartSuggestion(
            chart_id=chart_id,
            title=title,
            category=cat,
            tier="recommended" if is_rec else "feasible",
            score=score,
            reason=reason,
            mapping=mapping,
        )
        (recommended if is_rec else feasible).append(item)

    # 1. 2D Matrices / regular XYZ grids
    if prof.matrices or prof.has_regular_xyz_grid:
        mat_key = prof.matrices[0] if prof.matrices else None
        xyz = _detect_xyz_grid(df, [c for c in prof.numeric_cols if c not in prof.error_pairs.values()])
        mapping = {"matrix": mat_key} if mat_key else {"x": xyz[0], "y": xyz[1], "z": xyz[2]}
        add_opt("heatmap", "2D 热力图 + Colorbar", "二维场与矩阵", True, 0.96, "检测到二维矩阵/规则网格数据，适合热力图展现二维场强。", mapping)
        add_opt("contourf", "填充等高线图 (Contourf)", "二维场与矩阵", True, 0.90, "二维连续场适合填充等高线及阈值标线。", mapping)
        add_opt("surface3d", "3D 响应曲面图 (3D Surface)", "二维场与矩阵", False, 0.72, "二维规则矩阵也支持三维曲面 + 底部投影展示。", mapping)
    else:
        excluded["heatmap / contour / surface3d"] = "未检测到二维矩阵或规则 (X, Y, Z) 网格数据。"

    # 2. Evolution & Relational (Numeric X + Y)
    if prof.x_candidate and prof.y_candidates:
        x_col = prof.x_candidate
        ys = prof.y_candidates[:6]
        x_is_mono = _is_monotonic(df[x_col])
        x_nu = int(df[x_col].nunique(dropna=True))

        if prof.error_pairs:
            add_opt(
                "line_band",
                "折线 + 置信阴影误差带",
                "趋势与演化",
                True,
                0.95,
                f"检测到配对误差列 {prof.error_pairs}，适合均值曲线 + 误差带展示稳定性。",
                {"x": x_col, "ys": ys, "error_pairs": prof.error_pairs},
            )

        add_opt(
            "line",
            "多曲线折线对比图 (Line)",
            "趋势与演化",
            x_is_mono or bool(prof.group_col),
            0.92 if (x_is_mono and not prof.error_pairs) else 0.72,
            f"列 '{x_col}' 为有序自变量，包含 {len(ys)} 组响应指标，适合 IEEE/Nature 多曲线性能对比。",
            {"x": x_col, "ys": ys, "group_by": prof.group_col if len(ys) == 1 else None},
        )

        if len(df) >= 12 and x_is_mono:
            add_opt(
                "line_inset",
                "折线 + 可拖拽局部放大图 (Inset)",
                "趋势与演化",
                len(ys) >= 2 and len(df) >= 15,
                0.85,
                "曲线局部接近时，叠加局部放大子图最便于审稿人看清高 SNR/局部增益。",
                {"x": x_col, "ys": ys, "error_pairs": prof.error_pairs},
            )

        if len(prof.y_candidates) == 2:
            add_opt(
                "dual_y",
                "双 Y 轴权衡图 (Dual-Y)",
                "趋势与演化",
                prof.has_scale_disparity,
                0.91 if prof.has_scale_disparity else 0.68,
                (
                    f"'{ys[0]}' 与 '{ys[1]}' 量级差异显著，强烈推荐双 Y 轴权衡展示。"
                    if prof.has_scale_disparity
                    else "包含两个数值指标，可使用双 Y 轴同框对比趋势。"
                ),
                {"x": x_col, "y_left": ys[0], "y_right": ys[1]},
            )

        scatter_rec = (not x_is_mono) or (len(ys) == 1 and x_nu >= 18)
        add_opt(
            "scatter",
            "散点图 + 回归趋势线 (Scatter)",
            "相关性与多维",
            scatter_rec,
            0.88 if scatter_rec else 0.70,
            "揭示两个连续变量间的相关性、离群点及回归趋势。",
            {"x": x_col, "ys": ys[:3], "group_by": prof.group_col},
        )

        if len(ys) >= 2:
            add_opt(
                "multi_subplot",
                f"多子图共享轴排版 ({min(len(ys), 4)} 子图 + (a)(b))",
                "复合多子图",
                len(ys) >= 3,
                0.84 if len(ys) >= 3 else 0.66,
                f"多达 {len(ys)} 个指标，拆分为带 (a)(b) 标号的共享轴子图更清爽。",
                {"x": x_col, "ys": ys[:4]},
            )
    elif not prof.matrices:
        excluded["line / dual_y / scatter"] = "需要至少 2 个数值列（自变量 X 与因变量 Y）。"

    # 3. Categorical comparison (Bar / Lollipop / Radar)
    if prof.categorical_cols and prof.numeric_cols:
        cat = prof.categorical_cols[0]
        nu_cat = int(df[cat].nunique(dropna=True))
        ys_bar = [c for c in prof.numeric_cols if c not in prof.error_pairs.values()][:5]
        if nu_cat <= 15 and ys_bar:
            is_bar_rec = (nu_cat <= 10) and (len(df) <= 30 or prof.group_col is not None)
            add_opt(
                "grouped_bar",
                "分组柱状图 + 误差棒 (Grouped Bar)",
                "对比与排名",
                is_bar_rec,
                0.93 if is_bar_rec else 0.74,
                f"离散类别 '{cat}' ({nu_cat} 项) 对应数值指标 {ys_bar[:3]}，适合分组柱状/消融对比。",
                {"x": cat, "ys": ys_bar, "error_pairs": prof.error_pairs},
            )
            add_opt("barh", "水平排序柱状图 (Horizontal Bar)", "对比与排名", False, 0.70, "类别名较长或做排名展示时水平柱图更清晰。", {"x": cat, "ys": ys_bar[:2]})
            add_opt("lollipop", "棒棒糖排名图 (Lollipop)", "对比与排名", False, 0.67, "比传统柱图更轻盈，适合呈现消融幅度或特征重要性排名。", {"x": cat, "y": ys_bar[0]})
            if 3 <= nu_cat <= 8 and len(ys_bar) <= 4:
                add_opt("radar", "多维雷达图 (Radar Chart)", "对比与排名", False, 0.65, f"{nu_cat} 个评测维度适合雷达图全面展示各方法综合能力。", {"x": cat, "ys": ys_bar})
    elif prof.x_candidate and prof.y_candidates and int(df[prof.x_candidate].nunique()) <= 10:
        add_opt(
            "grouped_bar",
            "分组柱状图 (Grouped Bar)",
            "对比与排名",
            False,
            0.70,
            f"自变量 '{prof.x_candidate}' 仅 {df[prof.x_candidate].nunique()} 个离散点，也可转为分组柱状图。",
            {"x": prof.x_candidate, "ys": prof.y_candidates[:4], "error_pairs": prof.error_pairs},
        )
    else:
        excluded["grouped_bar / lollipop / radar"] = "无合适的低基数离散类别列（≤15 类）。"

    # 4. Distributions (Box / Violin / CDF / Hist+KDE / Correlation Matrix)
    dist_cols = [c for c in prof.numeric_cols if c not in prof.error_pairs.values()]
    if prof.x_candidate in dist_cols and len(dist_cols) > 1 and _is_monotonic(df[prof.x_candidate]):
        dist_cols = [c for c in dist_cols if c != prof.x_candidate]

    if dist_cols and len(df) >= 8:
        is_dist_rec = (len(df) >= 25 and (prof.x_candidate is None or not _is_monotonic(df[prof.x_candidate]))) or (
            prof.group_col is not None and len(df) >= 20
        )
        add_opt("box", "箱线图 + 散点叠加 (Box + Strip)", "分布与统计", is_dist_rec, 0.89 if is_dist_rec else 0.72, f"样本量 {len(df)} 条，可直观展示中位数、四分位距与离群点。", {"y_columns": dist_cols[:6]})
        add_opt("cdf", "经验累积分布 (ECDF)", "分布与统计", len(df) >= 30, 0.85 if len(df) >= 30 else 0.68, "通信/系统评测经典图型，便于读取 90%/95% 分位性能。", {"y_columns": dist_cols[:5]})
        add_opt("violin", "小提琴图 (Violin Plot)", "分布与统计", False, 0.67, "可看清完整核密度形态（如多峰或偏态分布）。", {"y_columns": dist_cols[:6]})
        add_opt("hist", "直方图 + KDE 密度曲线", "分布与统计", False, 0.65, "查看数值指标的频数分布与平滑核密度估计。", {"y_columns": dist_cols[:3]})
        if len(dist_cols) >= 3 and len(df) >= 12:
            add_opt("corr_heatmap", "相关系数矩阵热力图", "相关性与多维", False, 0.66, f"包含 {len(dist_cols)} 个数值变量，可计算 Pearson 相关矩阵并用带数字热力图呈现。", {"y_columns": dist_cols[:8]})
    elif not prof.matrices:
        excluded["box / violin / cdf / hist"] = "有效样本行数不足（< 8 行），不适合统计分布图。"

    recommended.sort(key=lambda s: s.score, reverse=True)
    feasible.sort(key=lambda s: s.score, reverse=True)
    if not recommended and feasible:
        top = feasible.pop(0)
        top.tier = "recommended"
        recommended.append(top)

    return RecommendationReport(profile=prof, recommended=recommended, feasible=feasible, excluded=excluded)


def build_spec_from_recommendation(
    data_path: Union[str, Path],
    chart_id: Optional[str] = None,
    theme: str = "ieee_times",
    title: Optional[str] = None,
) -> PlotSpec:
    """Build a ready-to-render PlotSpec with locked SHA-256 data fingerprint."""
    p = Path(data_path)
    ds = load_file_dataset(p)
    report = recommend_for_data(ds)
    all_opts = report.recommended + report.feasible

    chosen: Optional[ChartSuggestion] = None
    if chart_id and chart_id != "auto":
        for opt in all_opts:
            if opt.chart_id == chart_id:
                chosen = opt
                break
    if chosen is None:
        if not all_opts:
            raise ValueError(f"Could not infer any plottable chart from {p}")
        chosen = all_opts[0]

    style = get_theme_profile(theme)
    ds_spec = DataSourceSpec(kind="file", path=str(p.resolve()), sha256=ds.sha256)
    cid = chosen.chart_id
    mp = chosen.mapping
    layout = LayoutSpec(width_inches=3.5, height_inches=2.65)
    axes_list: List[AxesSpec] = []
    extra_sources: Dict[str, DataSourceSpec] = {"default": ds_spec}

    if cid in {"line", "line_band", "line_inset", "scatter"}:
        x_col = mp["x"]
        ys: List[str] = mp["ys"]
        err_pairs: Dict[str, str] = mp.get("error_pairs", {})
        stype = "scatter" if cid == "scatter" else "line"
        series = [
            SeriesSpec(
                id=f"s{i + 1}",
                label=y_col,
                type=stype,
                x=x_col,
                y=y_col,
                yerr=err_pairs.get(y_col),
                group_by=mp.get("group_by") if len(ys) == 1 else None,
                show_regression=(cid == "scatter" and len(ys) <= 2),
            )
            for i, y_col in enumerate(ys)
        ]
        insets: List[InsetSpec] = []
        if cid == "line_inset" and x_col in ds.df.columns:
            xv = pd.to_numeric(ds.df[x_col], errors="coerce").dropna().to_numpy()
            if len(xv) >= 4:
                insets.append(
                    InsetSpec(
                        id="inset1",
                        enabled=True,
                        bounds=(0.50, 0.16, 0.44, 0.38),
                        xlim=(float(np.percentile(xv, 55)), float(np.percentile(xv, 85))),
                    )
                )
        axes_list.append(
            AxesSpec(
                id="ax1",
                xlabel=x_col,
                ylabel=ys[0] if len(ys) == 1 else "Value",
                series=series,
                insets=insets,
                legend=LegendSpec(visible=len(series) > 1 or bool(mp.get("group_by"))),
            )
        )

    elif cid == "dual_y":
        x_col, yl, yr = mp["x"], mp["y_left"], mp["y_right"]
        axes_list.append(
            AxesSpec(
                id="ax1",
                xlabel=x_col,
                ylabel=yl,
                ylabel_right=yr,
                series=[
                    SeriesSpec(id="s1", label=yl, type="line", x=x_col, y=yl, yaxis="left"),
                    SeriesSpec(id="s2", label=yr, type="line", x=x_col, y=yr, yaxis="right"),
                ],
                legend=LegendSpec(visible=True, loc="upper left"),
            )
        )

    elif cid == "multi_subplot":
        x_col, ys = mp["x"], mp["ys"]
        ncols = 2 if len(ys) >= 2 else 1
        nrows = int(np.ceil(len(ys) / ncols))
        layout = LayoutSpec(nrows=nrows, ncols=ncols, sharex=True, width_inches=7.16 if ncols == 2 else 3.5, height_inches=2.45 * nrows, auto_panel_labels=True)
        for i, y_col in enumerate(ys):
            r, c = divmod(i, ncols)
            axes_list.append(
                AxesSpec(
                    id=f"ax{i + 1}",
                    row=r,
                    col=c,
                    panel_label=f"({chr(97 + i)})",
                    xlabel=x_col if r == nrows - 1 else "",
                    ylabel=y_col,
                    series=[SeriesSpec(id=f"s{i + 1}", label=y_col, type="line", x=x_col, y=y_col)],
                    legend=LegendSpec(visible=False),
                )
            )

    elif cid in {"grouped_bar", "barh"}:
        x_col, ys = mp["x"], mp["ys"]
        err_pairs = mp.get("error_pairs", {})
        stype = "barh" if cid == "barh" else "bar"
        ng = len(ys)
        series = [
            SeriesSpec(
                id=f"s{i + 1}",
                label=y_col,
                type=stype,
                x=x_col,
                y=y_col,
                yerr=err_pairs.get(y_col),
                bar_group_index=i if ng > 1 else None,
                bar_group_count=ng if ng > 1 else None,
                show_values=(ng <= 3 and len(ds.df) <= 8),
            )
            for i, y_col in enumerate(ys)
        ]
        axes_list.append(
            AxesSpec(
                id="ax1",
                xlabel=x_col if stype == "bar" else ys[0],
                ylabel=(ys[0] if len(ys) == 1 else "Value") if stype == "bar" else x_col,
                series=series,
                legend=LegendSpec(visible=len(series) > 1),
            )
        )

    elif cid == "lollipop":
        x_col, y_col = mp["x"], mp["y"]
        axes_list.append(
            AxesSpec(
                id="ax1",
                xlabel=y_col,
                ylabel=x_col,
                series=[SeriesSpec(id="s1", label=y_col, type="lollipop", x=x_col, y=y_col)],
                legend=LegendSpec(visible=False),
            )
        )

    elif cid == "radar":
        layout = LayoutSpec(width_inches=4.0, height_inches=4.0)
        x_col, ys = mp["x"], mp["ys"]
        cats = [str(v) for v in ds.df[x_col].tolist()]
        axes_list.append(
            AxesSpec(
                id="ax1",
                projection="polar",
                series=[SeriesSpec(id=f"s{i + 1}", label=y_col, type="radar", x=x_col, y=y_col, radar_categories=cats) for i, y_col in enumerate(ys)],
                legend=LegendSpec(visible=True, loc="upper right", bbox_to_anchor=(1.22, 1.08)),
            )
        )

    elif cid in {"box", "violin"}:
        axes_list.append(
            AxesSpec(
                id="ax1",
                ylabel="Value",
                series=[SeriesSpec(id="s1", label="Distribution", type=cid, y_columns=mp["y_columns"], show_strip=(cid == "box"))],
                legend=LegendSpec(visible=False),
            )
        )

    elif cid in {"cdf", "hist"}:
        y_cols = mp["y_columns"]
        axes_list.append(
            AxesSpec(
                id="ax1",
                xlabel=y_cols[0] if len(y_cols) == 1 else "Metric",
                ylabel="Empirical CDF" if cid == "cdf" else "Density",
                series=[SeriesSpec(id=f"s{i + 1}", label=col, type=cid, y=col, density=(cid == "hist"), show_kde=(cid == "hist")) for i, col in enumerate(y_cols)],
                legend=LegendSpec(visible=len(y_cols) > 1),
            )
        )

    elif cid == "corr_heatmap":
        layout = LayoutSpec(width_inches=4.4, height_inches=3.9)
        y_cols = mp["y_columns"]
        corr = ds.df[y_cols].corr().fillna(0.0).to_numpy(dtype=float)
        extra_sources["corr_inline"] = DataSourceSpec(
            kind="inline",
            columns={"labels": y_cols},
            matrices={"corr": corr.tolist()},
        )
        axes_list.append(
            AxesSpec(
                id="ax1",
                title="Correlation Matrix",
                xticklabels=y_cols,
                yticklabels=y_cols,
                grid=False,
                series=[
                    SeriesSpec(
                        id="s1",
                        label="Pearson r",
                        type="annotated_heatmap",
                        data_source="corr_inline",
                        z="corr",
                        annotate_cells=True,
                        cell_fmt="{:.2f}",
                        show_colorbar=True,
                        colorbar_label="Pearson r",
                    )
                ],
                legend=LegendSpec(visible=False),
            )
        )

    elif cid in {"heatmap", "contourf", "surface3d"}:
        layout = LayoutSpec(width_inches=4.4, height_inches=3.8)
        proj = "3d" if cid == "surface3d" else "rectilinear"
        if mp.get("matrix"):
            s = SeriesSpec(id="s1", label=mp["matrix"], type=cid, z=mp["matrix"], show_colorbar=True, colorbar_label=mp["matrix"])
            xl, yl = "Column Index", "Row Index"
        else:
            s = SeriesSpec(id="s1", label=mp["z"], type=cid, x=mp["x"], y=mp["y"], z=mp["z"], show_colorbar=True, colorbar_label=mp["z"])
            xl, yl = mp["x"], mp["y"]
        axes_list.append(AxesSpec(id="ax1", projection=proj, xlabel=xl, ylabel=yl, zlabel=mp.get("z") or "Z", grid=(cid == "surface3d"), series=[s], legend=LegendSpec(visible=False)))

    spec = PlotSpec(
        meta=FigureMeta(title=title or f"{p.stem} ({chosen.title})", description=f"Generated from {p.name} ({cid})."),
        style=style,
        layout=layout,
        data_sources=extra_sources,
        axes=axes_list,
    )
    return lock_spec_fingerprints(spec, base_dir=p.parent)
