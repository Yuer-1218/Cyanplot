"""Comprehensive 6-Category x 21-Archetype Scientific Plot Gallery + User Personal Gallery.

Inspired by Python Graph Gallery (Data-to-Viz), Seaborn, Plotly Scientific Charts,
Matplotlib Official Gallery, and SciencePlots.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional

import numpy as np

from .schema import (
    AnnotationSpec,
    AxesSpec,
    DataSourceSpec,
    FigureMeta,
    InsetSpec,
    LayoutSpec,
    LegendSpec,
    PlotSpec,
    ReferenceLineSpec,
    SeriesSpec,
    SeriesStyleOverride,
)
from .themes import get_theme_profile

USER_GALLERY_DIR = Path.home() / ".pubfig" / "my_gallery"


@dataclass(frozen=True)
class SampleEntry:
    sample_id: str
    title: str
    category: str
    theme: str
    description: str
    builder: Callable[[], PlotSpec]
    is_user_sample: bool = False
    file_path: Optional[Path] = None


# ======================================================================
# 1. Evolution & Curves (4 archetypes)
# ======================================================================
def _s01_ieee_line_inset() -> PlotSpec:
    snr = np.linspace(0, 18, 19)
    proposed = 0.22 * np.exp(-0.48 * snr) + 1.2e-5
    mmse = 0.25 * np.exp(-0.36 * snr) + 8.0e-5
    zf = 0.28 * np.exp(-0.29 * snr) + 2.5e-4
    crlb = 0.17 * np.exp(-0.52 * snr) + 5.0e-6
    return PlotSpec(
        meta=FigureMeta(title="IEEE 折线 + 误差带 + 局部放大图 (Inset)", tags=["ieee", "line", "inset", "evolution"]),
        style=get_theme_profile("ieee_times"),
        layout=LayoutSpec(width_inches=3.6, height_inches=2.75),
        data_sources={
            "default": DataSourceSpec(
                kind="inline",
                columns={
                    "SNR": snr.tolist(),
                    "Proposed": proposed.tolist(),
                    "Proposed_lo": (proposed * 0.78).tolist(),
                    "Proposed_hi": (proposed * 1.25).tolist(),
                    "MMSE": mmse.tolist(),
                    "MMSE_lo": (mmse * 0.80).tolist(),
                    "MMSE_hi": (mmse * 1.22).tolist(),
                    "ZF": zf.tolist(),
                    "CRLB": crlb.tolist(),
                },
            )
        },
        axes=[
            AxesSpec(
                id="ax1",
                xlabel=r"$\mathrm{SNR}\ (\mathrm{dB})$",
                ylabel=r"Bit Error Rate ($\mathrm{BER}$)",
                yscale="log",
                xlim=(0.0, 18.0),
                ylim=(5e-6, 0.5),
                series=[
                    SeriesSpec(id="s1", label="Proposed", type="line", x="SNR", y="Proposed", y_lower="Proposed_lo", y_upper="Proposed_hi", style=SeriesStyleOverride(color="#D62728", linestyle="-", marker="o", markevery=2)),
                    SeriesSpec(id="s2", label="MMSE", type="line", x="SNR", y="MMSE", y_lower="MMSE_lo", y_upper="MMSE_hi", style=SeriesStyleOverride(color="#0C5DA5", linestyle="--", marker="s", markevery=2)),
                    SeriesSpec(id="s3", label="ZF Baseline", type="line", x="SNR", y="ZF", style=SeriesStyleOverride(color="#00B945", linestyle="-.", marker="^", markevery=2)),
                    SeriesSpec(id="s4", label="CRLB Bound", type="line", x="SNR", y="CRLB", style=SeriesStyleOverride(color="#222222", linestyle=":", marker="", linewidth=1.3)),
                ],
                legend=LegendSpec(visible=True, loc="lower left"),
                insets=[InsetSpec(id="inset1", enabled=True, bounds=(0.50, 0.52, 0.45, 0.41), xlim=(10.0, 16.0), ylim=(3e-5, 4e-3))],
                annotations=[AnnotationSpec(id="ann1", text=r"$2.8\ \mathrm{dB}$ gain", xy=(12.0, 6.8e-4), xytext=(6.2, 2.2e-4), coords="data", arrow=True, box=True)],
            )
        ],
    )


def _s02_ieee_dual_y() -> PlotSpec:
    p_tx = np.linspace(0, 30, 13)
    rate = 1.8 * np.log2(1 + 10 ** (p_tx / 15.0))
    outage = 0.65 * np.exp(-0.14 * p_tx) + 0.008
    return PlotSpec(
        meta=FigureMeta(title="IEEE 双 Y 轴权衡图 (Dual-Y)", tags=["ieee", "dual-y", "evolution"]),
        style=get_theme_profile("ieee_times"),
        layout=LayoutSpec(width_inches=3.6, height_inches=2.65),
        data_sources={"default": DataSourceSpec(kind="inline", columns={"Power_dBm": p_tx.tolist(), "Throughput": rate.tolist(), "Outage": outage.tolist()})},
        axes=[
            AxesSpec(
                id="ax1",
                xlabel=r"Transmit Power $P_t\ (\mathrm{dBm})$",
                ylabel=r"Spectral Efficiency $(\mathrm{bps/Hz})$",
                ylabel_right=r"Outage Probability $P_{\mathrm{out}}$",
                yscale_right="log",
                series=[
                    SeriesSpec(id="s1", label="Proposed (SE)", type="line", x="Power_dBm", y="Throughput", yaxis="left", style=SeriesStyleOverride(color="#0C5DA5", linestyle="-", marker="o")),
                    SeriesSpec(id="s2", label="Outage Prob.", type="line", x="Power_dBm", y="Outage", yaxis="right", style=SeriesStyleOverride(color="#D62728", linestyle="--", marker="s")),
                ],
                legend=LegendSpec(visible=True, loc="upper center"),
            )
        ],
    )


def _s03_step_stem() -> PlotSpec:
    t = np.arange(0, 16)
    imp = np.exp(-0.22 * t) * np.cos(0.75 * t)
    quant = np.round(imp * 4) / 4.0
    return PlotSpec(
        meta=FigureMeta(title="离散脉冲棒图 + 阶梯量化对比 (Stem & Step)", tags=["matplotlib", "stem", "step", "evolution"]),
        style=get_theme_profile("origin_classic"),
        layout=LayoutSpec(width_inches=4.2, height_inches=2.8),
        data_sources={"default": DataSourceSpec(kind="inline", columns={"Tap": t.tolist(), "Impulse": imp.tolist(), "Quantized": quant.tolist()})},
        axes=[
            AxesSpec(
                id="ax1",
                xlabel="Discrete Tap Index $k$",
                ylabel=r"Channel Amplitude $h[k]$",
                series=[
                    SeriesSpec(id="s1", label="True Impulse $h[k]$", type="stem", x="Tap", y="Impulse", style=SeriesStyleOverride(color="#377EB8")),
                    SeriesSpec(id="s2", label="2-bit Quantized", type="step", x="Tap", y="Quantized", style=SeriesStyleOverride(color="#E41A1C", linestyle="--", linewidth=1.4)),
                ],
                reference_lines=[ReferenceLineSpec(orientation="h", value=0.0, color="#666666", linestyle="-", linewidth=0.7)],
                legend=LegendSpec(visible=True, loc="upper right"),
            )
        ],
    )


def _s04_stacked_area() -> PlotSpec:
    t = np.linspace(0, 24, 25)
    compute = 18 + 6 * np.sin(t / 4.0) + 0.3 * t
    comm = 12 + 4 * np.cos(t / 3.5) + 0.15 * t
    sensing = 8 + 2.5 * np.sin(t / 2.8 + 1.0)
    return PlotSpec(
        meta=FigureMeta(title="堆叠面积图 (Stacked Area Breakdown)", tags=["seaborn", "area", "evolution"]),
        style=get_theme_profile("seaborn_whitegrid", keep_times_font=True),
        layout=LayoutSpec(width_inches=4.4, height_inches=2.9),
        data_sources={"default": DataSourceSpec(kind="inline", columns={"Hour": t.tolist(), "Compute": compute.tolist(), "Comm": comm.tolist(), "Sensing": sensing.tolist()})},
        axes=[
            AxesSpec(
                id="ax1",
                xlabel="Mission Time (h)",
                ylabel="Power Consumption (W)",
                xlim=(0.0, 24.0),
                series=[SeriesSpec(id="s1", label="Power", type="area", x="Hour", y_columns=["Compute", "Comm", "Sensing"], fill_alpha=0.75)],
                legend=LegendSpec(visible=True, loc="upper left", ncol=3),
            )
        ],
    )


# ======================================================================
# 2. Comparison & Ranking (4 archetypes)
# ======================================================================
def _s05_seaborn_grouped_bar() -> PlotSpec:
    return PlotSpec(
        meta=FigureMeta(title="Seaborn 分组柱状图 + 误差棒 + 数值标注", tags=["seaborn", "bar", "comparison"]),
        style=get_theme_profile("seaborn_whitegrid", keep_times_font=True),
        layout=LayoutSpec(width_inches=4.8, height_inches=3.1),
        data_sources={
            "default": DataSourceSpec(
                kind="inline",
                columns={
                    "Dataset": ["Urban-A", "Coastal-B", "DeepSea-C", "Mixed-D"],
                    "Proposed": [94.2, 91.8, 88.6, 92.5],
                    "Proposed_std": [0.9, 1.1, 1.3, 0.8],
                    "MMSE": [87.4, 84.5, 79.8, 85.1],
                    "MMSE_std": [1.4, 1.6, 1.9, 1.5],
                    "ZF Baseline": [81.0, 77.2, 72.4, 78.6],
                    "ZF_std": [1.8, 2.0, 2.2, 1.7],
                },
            )
        },
        axes=[
            AxesSpec(
                id="ax1",
                xlabel="Benchmark Scenario",
                ylabel="Estimation Accuracy (%)",
                ylim=(62.0, 103.0),
                series=[
                    SeriesSpec(id="s1", label="Proposed", type="bar", x="Dataset", y="Proposed", yerr="Proposed_std", bar_group_index=0, bar_group_count=3, show_values=True, value_fmt="{:.1f}"),
                    SeriesSpec(id="s2", label="MMSE", type="bar", x="Dataset", y="MMSE", yerr="MMSE_std", bar_group_index=1, bar_group_count=3, show_values=True, value_fmt="{:.1f}"),
                    SeriesSpec(id="s3", label="ZF Baseline", type="bar", x="Dataset", y="ZF Baseline", yerr="ZF_std", bar_group_index=2, bar_group_count=3, show_values=True, value_fmt="{:.1f}"),
                ],
                legend=LegendSpec(visible=True, loc="upper right", ncol=3),
                annotations=[AnnotationSpec(id="ann1", text="*** p < 0.001", xy=(0.0, 98.5), coords="data", fontsize=8.0)],
            )
        ],
    )


def _s06_lollipop_ranking() -> PlotSpec:
    return PlotSpec(
        meta=FigureMeta(title="棒棒糖消融排名图 (Lollipop Ranking)", tags=["nature", "lollipop", "comparison"]),
        style=get_theme_profile("nature_npg"),
        layout=LayoutSpec(width_inches=4.4, height_inches=3.0),
        data_sources={
            "default": DataSourceSpec(
                kind="inline",
                columns={
                    "Variant": ["Baseline (ZF)", "+ Pilot Opt", "+ Phase Track", "+ Joint Denoise", "Full Proposed"],
                    "Gain_dB": [0.0, 1.4, 2.3, 3.1, 4.2],
                },
            )
        },
        axes=[
            AxesSpec(
                id="ax1",
                title="Ablation Study: Cumulative SNR Gain",
                xlabel=r"Gain over Baseline ($\mathrm{dB}$)",
                xlim=(-0.2, 5.0),
                grid=True,
                series=[SeriesSpec(id="s1", label="SNR Gain", type="lollipop", x="Variant", y="Gain_dB", show_values=True, value_fmt="+{:.1f} dB")],
                legend=LegendSpec(visible=False),
            )
        ],
    )


def _s07_stacked_bar() -> PlotSpec:
    return PlotSpec(
        meta=FigureMeta(title="堆叠柱状图 (Stacked Latency Breakdown)", tags=["science", "stacked-bar", "comparison"]),
        style=get_theme_profile("science_aaas"),
        layout=LayoutSpec(width_inches=4.2, height_inches=2.9),
        data_sources={
            "default": DataSourceSpec(
                kind="inline",
                columns={
                    "Method": ["Proposed", "MMSE", "MUSIC", "3D-Grid"],
                    "Preproc": [1.8, 2.1, 2.4, 3.2],
                    "Solve": [4.5, 9.2, 16.5, 28.0],
                    "Post": [1.1, 1.4, 2.0, 2.8],
                },
            )
        },
        axes=[
            AxesSpec(
                id="ax1",
                ylabel="Runtime per Frame (ms)",
                series=[SeriesSpec(id="s1", label="Latency", type="stacked_bar", x="Method", y_columns=["Preproc", "Solve", "Post"])],
                legend=LegendSpec(visible=True, loc="upper left"),
            )
        ],
    )


def _s08_radar_polar() -> PlotSpec:
    return PlotSpec(
        meta=FigureMeta(title="Plotly 风格多维雷达评测图 (Radar Chart)", tags=["plotly", "radar", "polar", "comparison"]),
        style=get_theme_profile("plotly_modern", keep_times_font=True),
        layout=LayoutSpec(width_inches=4.2, height_inches=3.9),
        data_sources={
            "default": DataSourceSpec(
                kind="inline",
                columns={
                    "Metric": ["Accuracy", "Speed", "Robustness", "Memory", "Generalization", "SNR Margin"],
                    "Proposed": [0.94, 0.88, 0.91, 0.86, 0.90, 0.93],
                    "MMSE": [0.80, 0.82, 0.72, 0.89, 0.75, 0.76],
                    "DeepNet": [0.90, 0.65, 0.78, 0.58, 0.70, 0.84],
                },
            )
        },
        axes=[
            AxesSpec(
                id="ax1",
                projection="polar",
                title="Multi-Metric Comprehensive Evaluation",
                ylim=(0.0, 1.05),
                series=[
                    SeriesSpec(id="s1", label="Proposed", type="radar", x="Metric", y="Proposed", fill_alpha=0.22),
                    SeriesSpec(id="s2", label="MMSE", type="radar", x="Metric", y="MMSE", fill_alpha=0.16),
                    SeriesSpec(id="s3", label="DeepNet", type="radar", x="Metric", y="DeepNet", fill_alpha=0.14),
                ],
                legend=LegendSpec(visible=True, loc="upper right", bbox_to_anchor=(1.25, 1.10)),
            )
        ],
    )


# ======================================================================
# 3. Distribution & Statistics (4 archetypes)
# ======================================================================
def _s09_seaborn_box_strip() -> PlotSpec:
    rng = np.random.default_rng(123)
    return PlotSpec(
        meta=FigureMeta(title="Seaborn Darkgrid 箱线图 + 抖动散点 (Box + Strip)", tags=["seaborn", "box", "distribution"]),
        style=get_theme_profile("seaborn_darkgrid", keep_times_font=True),
        layout=LayoutSpec(width_inches=4.4, height_inches=3.1),
        data_sources={
            "default": DataSourceSpec(
                kind="inline",
                columns={
                    "Proposed": rng.normal(1.20, 0.28, 45).tolist(),
                    "MMSE": rng.normal(1.85, 0.42, 45).tolist(),
                    "MUSIC": rng.normal(2.15, 0.55, 45).tolist(),
                    "MLP-Net": rng.normal(1.52, 0.36, 45).tolist(),
                },
            )
        },
        axes=[
            AxesSpec(
                id="ax1",
                title="Depth Estimation Error Distribution",
                ylabel="RMSE (m)",
                series=[SeriesSpec(id="s1", label="RMSE", type="box", y_columns=["Proposed", "MMSE", "MUSIC", "MLP-Net"], show_strip=True)],
                legend=LegendSpec(visible=False),
            )
        ],
    )


def _s10_violin_raincloud() -> PlotSpec:
    rng = np.random.default_rng(77)
    return PlotSpec(
        meta=FigureMeta(title="小提琴 + 散点分布图 (Violin / Raincloud)", tags=["lancet", "violin", "distribution"]),
        style=get_theme_profile("lancet_cell"),
        layout=LayoutSpec(width_inches=4.6, height_inches=3.1),
        data_sources={
            "default": DataSourceSpec(
                kind="inline",
                columns={
                    "Proposed": np.concatenate([rng.normal(0.75, 0.16, 40), rng.normal(1.1, 0.12, 20)]).tolist(),
                    "MMSE": rng.normal(1.35, 0.32, 60).tolist(),
                    "CRLB-Opt": rng.normal(0.68, 0.14, 60).tolist(),
                },
            )
        },
        axes=[
            AxesSpec(
                id="ax1",
                title="Posterior Error Density Comparison",
                ylabel="Estimation Error (m)",
                series=[SeriesSpec(id="s1", label="Violin", type="violin", y_columns=["CRLB-Opt", "Proposed", "MMSE"], show_strip=True)],
                legend=LegendSpec(visible=False),
            )
        ],
    )


def _s11_science_cdf() -> PlotSpec:
    rng = np.random.default_rng(99)
    return PlotSpec(
        meta=FigureMeta(title="SciencePlots 经验累积分布 (ECDF) + 90% 阈值", tags=["science", "cdf", "distribution"]),
        style=get_theme_profile("science_tol"),
        layout=LayoutSpec(width_inches=3.6, height_inches=2.7),
        data_sources={
            "default": DataSourceSpec(
                kind="inline",
                columns={
                    "Proposed": np.abs(rng.normal(0.45, 0.22, 200)).tolist(),
                    "MMSE": np.abs(rng.normal(0.85, 0.35, 200)).tolist(),
                    "ZF Baseline": np.abs(rng.normal(1.25, 0.45, 200)).tolist(),
                },
            )
        },
        axes=[
            AxesSpec(
                id="ax1",
                xlabel="Localization Error (m)",
                ylabel="Empirical CDF",
                ylim=(0.0, 1.03),
                series=[
                    SeriesSpec(id="s1", label="Proposed", type="cdf", y="Proposed"),
                    SeriesSpec(id="s2", label="MMSE", type="cdf", y="MMSE"),
                    SeriesSpec(id="s3", label="ZF Baseline", type="cdf", y="ZF Baseline"),
                ],
                reference_lines=[ReferenceLineSpec(orientation="h", value=0.90, label="90th Percentile", color="#666666", linestyle=":")],
                legend=LegendSpec(visible=True, loc="lower right"),
            )
        ],
    )


def _s12_hist_kde() -> PlotSpec:
    rng = np.random.default_rng(314)
    return PlotSpec(
        meta=FigureMeta(title="直方图 + KDE 核密度叠加 (Hist + KDE)", tags=["seaborn", "hist", "kde", "distribution"]),
        style=get_theme_profile("seaborn_ticks"),
        layout=LayoutSpec(width_inches=4.2, height_inches=2.9),
        data_sources={
            "default": DataSourceSpec(
                kind="inline",
                columns={
                    "Proposed": rng.normal(0.02, 0.45, 300).tolist(),
                    "MMSE": rng.normal(0.55, 0.72, 300).tolist(),
                },
            )
        },
        axes=[
            AxesSpec(
                id="ax1",
                xlabel="Residual Error (m)",
                ylabel="Probability Density",
                series=[
                    SeriesSpec(id="s1", label="Proposed", type="hist", y="Proposed", bins=24, density=True, show_kde=True),
                    SeriesSpec(id="s2", label="MMSE", type="hist", y="MMSE", bins=24, density=True, show_kde=True),
                ],
                reference_lines=[ReferenceLineSpec(orientation="v", value=0.0, color="#222222", linestyle="--", linewidth=0.9)],
                legend=LegendSpec(visible=True, loc="upper right"),
            )
        ],
    )


# ======================================================================
# 4. Correlation & Relational (4 archetypes)
# ======================================================================
def _s13_plotly_scatter_reg() -> PlotSpec:
    rng = np.random.default_rng(2026)
    n = 36
    x1 = rng.uniform(5, 35, n)
    y1 = 0.82 * x1 + 4.5 + rng.normal(0, 2.2, n)
    x2 = rng.uniform(5, 35, n)
    y2 = 0.56 * x2 + 8.0 + rng.normal(0, 2.8, n)
    return PlotSpec(
        meta=FigureMeta(title="Plotly 多组散点 + 线性回归拟合 (Scatter + Fit)", tags=["plotly", "scatter", "correlation"]),
        style=get_theme_profile("plotly_modern", keep_times_font=True),
        layout=LayoutSpec(width_inches=4.4, height_inches=3.1),
        data_sources={
            "default": DataSourceSpec(
                kind="inline",
                columns={
                    "SNR_dB": np.concatenate([x1, x2]).tolist(),
                    "Capacity": np.concatenate([y1, y2]).tolist(),
                    "Method": ["Proposed"] * n + ["Baseline"] * n,
                },
            )
        },
        axes=[
            AxesSpec(
                id="ax1",
                title="Measured vs. Predicted Throughput",
                xlabel=r"Effective $\mathrm{SNR}\ (\mathrm{dB})$",
                ylabel=r"Achievable Rate $(\mathrm{Mbps})$",
                series=[SeriesSpec(id="s1", label="Group", type="scatter", x="SNR_dB", y="Capacity", group_by="Method", show_regression=True, show_ci_band=True)],
                legend=LegendSpec(visible=True, loc="upper left"),
            )
        ],
    )


def _s14_bubble_scatter() -> PlotSpec:
    rng = np.random.default_rng(11)
    n = 28
    flops = rng.uniform(0.5, 18.0, n)
    acc = 72 + 18 * (1 - np.exp(-0.22 * flops)) + rng.normal(0, 1.8, n)
    params = rng.uniform(25, 240, n)
    latency = 2.0 + 0.8 * flops + rng.normal(0, 0.9, n)
    return PlotSpec(
        meta=FigureMeta(title="气泡图：精度-算力-参数量-时延四维对比 (Bubble)", tags=["ggplot2", "bubble", "scatter", "correlation"]),
        style=get_theme_profile("ggplot2_classic", keep_times_font=True),
        layout=LayoutSpec(width_inches=4.6, height_inches=3.3),
        data_sources={"default": DataSourceSpec(kind="inline", columns={"FLOPs": flops.tolist(), "Acc": acc.tolist(), "Params": params.tolist(), "Latency": latency.tolist()})},
        axes=[
            AxesSpec(
                id="ax1",
                title="Pareto Frontier (Size = Params, Color = Latency)",
                xlabel="Computation (GFLOPs)",
                ylabel="Accuracy (%)",
                series=[SeriesSpec(id="s1", label="Models", type="scatter", x="FLOPs", y="Acc", size_col="Params", color_col="Latency", show_colorbar=True, colorbar_label="Latency (ms)")],
                legend=LegendSpec(visible=False),
            )
        ],
    )


def _s15_joint_marginal() -> PlotSpec:
    rng = np.random.default_rng(42)
    x = rng.normal(0, 1.0, 160)
    y = 0.72 * x + rng.normal(0, 0.65, 160)
    return PlotSpec(
        meta=FigureMeta(title="Seaborn 风格联合边缘分布图 (Jointplot)", tags=["seaborn", "jointplot", "correlation"]),
        style=get_theme_profile("seaborn_whitegrid", keep_times_font=True),
        layout=LayoutSpec(nrows=2, ncols=2, width_ratios=[4.0, 1.15], height_ratios=[1.15, 4.0], width_inches=4.6, height_inches=4.4, constrained_layout=True),
        data_sources={"default": DataSourceSpec(kind="inline", columns={"X": x.tolist(), "Y": y.tolist()})},
        axes=[
            AxesSpec(id="ax_top", row=0, col=0, grid=False, series=[SeriesSpec(id="s_top", label="X Dist", type="hist", y="X", bins=20, density=True, show_kde=True)], legend=LegendSpec(visible=False)),
            AxesSpec(id="ax_main", row=1, col=0, xlabel=r"Estimated Depth Error $\Delta z$ (m)", ylabel=r"Range Error $\Delta r$ (m)", series=[SeriesSpec(id="s_main", label="Samples", type="scatter", x="X", y="Y", show_regression=True)], legend=LegendSpec(visible=False)),
            AxesSpec(id="ax_right", row=1, col=1, grid=False, series=[SeriesSpec(id="s_right", label="Y Dist", type="hist", y="Y", bins=20, density=True, style=SeriesStyleOverride(color="#DD8452"))], legend=LegendSpec(visible=False)),
        ],
    )


def _s16_annotated_corr_matrix() -> PlotSpec:
    labels = ["SNR", "Depth", "Doppler", "Bandwidth", "RMSE"]
    mat = [
        [1.00, -0.32, 0.14, 0.45, -0.84],
        [-0.32, 1.00, -0.18, -0.10, 0.61],
        [0.14, -0.18, 1.00, 0.22, 0.29],
        [0.45, -0.10, 0.22, 1.00, -0.53],
        [-0.84, 0.61, 0.29, -0.53, 1.00],
    ]
    return PlotSpec(
        meta=FigureMeta(title="带数值标注相关系数 / 混淆矩阵热力图", tags=["seaborn", "heatmap", "correlation"]),
        style=get_theme_profile("nature_npg"),
        layout=LayoutSpec(width_inches=4.4, height_inches=3.9),
        data_sources={"default": DataSourceSpec(kind="inline", matrices={"corr": mat})},
        axes=[
            AxesSpec(
                id="ax1",
                title="Feature Correlation Matrix",
                xticklabels=labels,
                yticklabels=labels,
                xtick_rotation=25.0,
                grid=False,
                series=[SeriesSpec(id="s1", label="r", type="annotated_heatmap", z="corr", annotate_cells=True, cell_fmt="{:.2f}", show_colorbar=True, colorbar_label="Pearson r", style=SeriesStyleOverride(cmap="RdBu_r"))],
                legend=LegendSpec(visible=False),
            )
        ],
    )


# ======================================================================
# 5. Fields, Matrices & 3D (3 archetypes)
# ======================================================================
def _s17_plotly_heatmap_contour() -> PlotSpec:
    xs = np.linspace(-3.0, 3.0, 45)
    ys = np.linspace(-3.0, 3.0, 45)
    X, Y = np.meshgrid(xs, ys)
    Z = np.exp(-((X - 0.7) ** 2 + (Y - 0.5) ** 2) / 1.1) + 0.75 * np.exp(-((X + 1.1) ** 2 + (Y + 0.8) ** 2) / 1.4) - 0.25 * np.exp(-((X + 0.6) ** 2 + (Y - 1.2) ** 2) / 0.8)
    return PlotSpec(
        meta=FigureMeta(title="Plotly 2D 热力图 + 等高线标签叠加", tags=["plotly", "heatmap", "contour", "fields"]),
        style=get_theme_profile("plotly_modern", keep_times_font=True),
        layout=LayoutSpec(width_inches=4.4, height_inches=3.7),
        data_sources={"default": DataSourceSpec(kind="inline", columns={"x": xs.tolist(), "y": ys.tolist()}, matrices={"gain": Z.tolist()})},
        axes=[
            AxesSpec(
                id="ax1",
                title="2D Beampattern Response Surface",
                xlabel=r"Azimuth $\theta\ (\mathrm{rad})$",
                ylabel=r"Elevation $\phi\ (\mathrm{rad})$",
                grid=False,
                series=[
                    SeriesSpec(id="s1", label="Field", type="heatmap", x="x", y="y", z="gain", show_colorbar=True, colorbar_label="Normalized Gain", style=SeriesStyleOverride(cmap="plasma")),
                    SeriesSpec(id="s2", label="Contours", type="contour", x="x", y="y", z="gain", contour_levels=7, contour_labels=True, style=SeriesStyleOverride(color="#FFFFFF", linewidth=0.8, alpha=0.85)),
                ],
                legend=LegendSpec(visible=False),
            )
        ],
    )


def _s18_quiver_vector_field() -> PlotSpec:
    xs = np.linspace(-2.0, 2.0, 15)
    ys = np.linspace(-2.0, 2.0, 15)
    X, Y = np.meshgrid(xs, ys)
    U = -Y * np.exp(-0.25 * (X**2 + Y**2))
    V = X * np.exp(-0.25 * (X**2 + Y**2))
    M = np.hypot(U, V)
    return PlotSpec(
        meta=FigureMeta(title="二维物理场 / 梯度矢量场 (Quiver + Background)", tags=["matplotlib", "quiver", "fields"]),
        style=get_theme_profile("ieee_times"),
        layout=LayoutSpec(width_inches=4.3, height_inches=3.7),
        data_sources={"default": DataSourceSpec(kind="inline", columns={"x": xs.tolist(), "y": ys.tolist()}, matrices={"U": U.tolist(), "V": V.tolist(), "Mag": M.tolist()})},
        axes=[
            AxesSpec(
                id="ax1",
                title="Acoustic Velocity / Gradient Field",
                xlabel="Range $x$ (km)",
                ylabel="Cross-Range $y$ (km)",
                grid=False,
                series=[
                    SeriesSpec(id="s1", label="Magnitude", type="contourf", x="x", y="y", z="Mag", contour_levels=14, show_colorbar=True, colorbar_label=r"Field Magnitude $\|\mathbf{v}\|$", style=SeriesStyleOverride(cmap="viridis")),
                    SeriesSpec(id="s2", label="Vectors", type="quiver", x="x", y="y", u="U", v="V", style=SeriesStyleOverride(color="#FFFFFF", alpha=0.9)),
                ],
                legend=LegendSpec(visible=False),
            )
        ],
    )


def _s19_surface3d() -> PlotSpec:
    xs = np.linspace(-3.0, 3.0, 32)
    ys = np.linspace(-3.0, 3.0, 32)
    X, Y = np.meshgrid(xs, ys)
    Z = np.sinc(np.hypot(X, Y) / np.pi * 1.4) + 0.25 * np.exp(-((X - 1.2) ** 2 + (Y + 1.0) ** 2))
    return PlotSpec(
        meta=FigureMeta(title="3D 响应曲面 + 底部投影等高线 (3D Surface)", tags=["plotly", "3d", "surface", "fields"]),
        style=get_theme_profile("ieee_times"),
        layout=LayoutSpec(width_inches=4.8, height_inches=4.0),
        data_sources={"default": DataSourceSpec(kind="inline", columns={"x": xs.tolist(), "y": ys.tolist()}, matrices={"Z": Z.tolist()})},
        axes=[
            AxesSpec(
                id="ax1",
                projection="3d",
                title="Ambiguity Function 3D Surface",
                xlabel=r"Delay $\tau$",
                ylabel=r"Doppler $\nu$",
                zlabel="Amplitude",
                elev=28.0,
                azim=-52.0,
                series=[SeriesSpec(id="s1", label="Surface", type="surface3d", x="x", y="y", z="Z", show_colorbar=True, colorbar_label="Gain", style=SeriesStyleOverride(cmap="plasma"))],
                legend=LegendSpec(visible=False),
            )
        ],
    )


# ======================================================================
# 6. Multi-Panel Publication Layouts (2 archetypes)
# ======================================================================
def _s20_nature_multi_2x2() -> PlotSpec:
    x = np.linspace(1, 20, 20)
    rng = np.random.default_rng(7)
    return PlotSpec(
        meta=FigureMeta(title="Nature 2×2 多子图共享轴 + (a)-(d) + 总图例", tags=["nature", "subplots", "2x2", "multi-panel"]),
        style=get_theme_profile("nature_npg"),
        layout=LayoutSpec(nrows=2, ncols=2, sharex=True, width_inches=7.16, height_inches=4.6, auto_panel_labels=True, global_legend=True, global_legend_loc="top", global_legend_ncol=2),
        data_sources={
            "default": DataSourceSpec(
                kind="inline",
                columns={
                    "Epoch": x.tolist(),
                    "Acc_Prop": (0.45 + 0.50 * (1 - np.exp(-0.22 * x)) + rng.normal(0, 0.008, len(x))).tolist(),
                    "Acc_Base": (0.42 + 0.40 * (1 - np.exp(-0.17 * x)) + rng.normal(0, 0.008, len(x))).tolist(),
                    "Loss_Prop": (1.8 * np.exp(-0.20 * x) + 0.12).tolist(),
                    "Loss_Base": (2.0 * np.exp(-0.12 * x) + 0.25).tolist(),
                    "Lat_Prop": (12 + 0.9 * x + 0.02 * x**2).tolist(),
                    "Lat_Base": (15 + 1.4 * x + 0.05 * x**2).tolist(),
                    "F1_Prop": (0.95 - 0.35 * np.exp(-0.25 * x)).tolist(),
                    "F1_Base": (0.86 - 0.35 * np.exp(-0.16 * x)).tolist(),
                },
            )
        },
        axes=[
            AxesSpec(id="ax1", row=0, col=0, panel_label="(a)", ylabel="Accuracy", series=[SeriesSpec(id="s1", label="Proposed", type="line", x="Epoch", y="Acc_Prop", style=SeriesStyleOverride(markevery=3)), SeriesSpec(id="s2", label="Baseline", type="line", x="Epoch", y="Acc_Base", style=SeriesStyleOverride(markevery=3))]),
            AxesSpec(id="ax2", row=0, col=1, panel_label="(b)", ylabel="Training Loss", series=[SeriesSpec(id="s1", label="Proposed", type="line", x="Epoch", y="Loss_Prop", style=SeriesStyleOverride(markevery=3)), SeriesSpec(id="s2", label="Baseline", type="line", x="Epoch", y="Loss_Base", style=SeriesStyleOverride(markevery=3))]),
            AxesSpec(id="ax3", row=1, col=0, panel_label="(c)", xlabel="Epochs", ylabel="Latency (ms)", series=[SeriesSpec(id="s1", label="Proposed", type="line", x="Epoch", y="Lat_Prop", style=SeriesStyleOverride(markevery=3)), SeriesSpec(id="s2", label="Baseline", type="line", x="Epoch", y="Lat_Base", style=SeriesStyleOverride(markevery=3))]),
            AxesSpec(id="ax4", row=1, col=1, panel_label="(d)", xlabel="Epochs", ylabel="Macro-F1", series=[SeriesSpec(id="s1", label="Proposed", type="line", x="Epoch", y="F1_Prop", style=SeriesStyleOverride(markevery=3)), SeriesSpec(id="s2", label="Baseline", type="line", x="Epoch", y="F1_Base", style=SeriesStyleOverride(markevery=3))]),
        ],
    )


def _s21_asymmetric_gridspec() -> PlotSpec:
    snr = np.linspace(0, 20, 11)
    rng = np.random.default_rng(5)
    return PlotSpec(
        meta=FigureMeta(title="顶刊非对称 GridSpec 复合主图 (左大图 + 右双小图)", tags=["ieee", "gridspec", "asymmetric", "multi-panel"]),
        style=get_theme_profile("ieee_times"),
        layout=LayoutSpec(nrows=2, ncols=2, width_ratios=[1.45, 1.0], width_inches=7.16, height_inches=3.9, auto_panel_labels=True),
        data_sources={
            "line_data": DataSourceSpec(
                kind="inline",
                columns={
                    "SNR": snr.tolist(),
                    "Prop_RMSE": (4.5 * np.exp(-0.18 * snr) + 0.15).tolist(),
                    "MMSE_RMSE": (5.2 * np.exp(-0.13 * snr) + 0.42).tolist(),
                },
            ),
            "bar_data": DataSourceSpec(
                kind="inline",
                columns={
                    "Scenario": ["S1", "S2", "S3"],
                    "Bar_Prop": [95.1, 91.4, 89.2],
                    "Bar_MMSE": [86.2, 82.0, 78.5],
                },
            ),
            "cdf_data": DataSourceSpec(
                kind="inline",
                columns={
                    "Err_Prop": np.abs(rng.normal(0.35, 0.15, 80)).tolist(),
                    "Err_MMSE": np.abs(rng.normal(0.75, 0.25, 80)).tolist(),
                },
            ),
        },
        axes=[
            AxesSpec(
                id="ax_left",
                row=0,
                col=0,
                rowspan=2,
                panel_label="(a)",
                xlabel=r"$\mathrm{SNR}\ (\mathrm{dB})$",
                ylabel="Depth RMSE (m)",
                yscale="log",
                series=[
                    SeriesSpec(id="s1", label="Proposed", type="line", data_source="line_data", x="SNR", y="Prop_RMSE", style=SeriesStyleOverride(color="#D62728", linestyle="-", marker="o")),
                    SeriesSpec(id="s2", label="MMSE", type="line", data_source="line_data", x="SNR", y="MMSE_RMSE", style=SeriesStyleOverride(color="#0C5DA5", linestyle="--", marker="s")),
                ],
                legend=LegendSpec(visible=True, loc="upper right"),
            ),
            AxesSpec(
                id="ax_rt",
                row=0,
                col=1,
                panel_label="(b)",
                ylabel="Success (%)",
                ylim=(70.0, 102.0),
                series=[
                    SeriesSpec(id="s1", label="Proposed", type="bar", data_source="bar_data", x="Scenario", y="Bar_Prop", bar_group_index=0, bar_group_count=2, style=SeriesStyleOverride(color="#D62728")),
                    SeriesSpec(id="s2", label="MMSE", type="bar", data_source="bar_data", x="Scenario", y="Bar_MMSE", bar_group_index=1, bar_group_count=2, style=SeriesStyleOverride(color="#0C5DA5")),
                ],
                legend=LegendSpec(visible=False),
            ),
            AxesSpec(
                id="ax_rb",
                row=1,
                col=1,
                panel_label="(c)",
                xlabel="Error (m)",
                ylabel="CDF",
                series=[
                    SeriesSpec(id="s1", label="Proposed", type="cdf", data_source="cdf_data", y="Err_Prop", style=SeriesStyleOverride(color="#D62728", linestyle="-", marker="")),
                    SeriesSpec(id="s2", label="MMSE", type="cdf", data_source="cdf_data", y="Err_MMSE", style=SeriesStyleOverride(color="#0C5DA5", linestyle="--", marker="")),
                ],
                legend=LegendSpec(visible=False),
            ),
        ],
    )


BUILTIN_GALLERY: Dict[str, SampleEntry] = {
    "ieee_line_inset": SampleEntry("ieee_line_inset", "① IEEE 折线 + 误差带 + 局部放大图", "1. 趋势与演化", "ieee_times", "Times New Roman + STIX 公式 + 置信区间阴影 + 可拖拽 Inset", _s01_ieee_line_inset),
    "ieee_dual_y": SampleEntry("ieee_dual_y", "② IEEE 双 Y 轴权衡图 (Dual-Y)", "1. 趋势与演化", "ieee_times", "左右双色轴标、独立对数刻度与统一合并图例", _s02_ieee_dual_y),
    "origin_step_stem": SampleEntry("origin_step_stem", "③ 离散脉冲棒图 + 阶梯图 (Stem & Step)", "1. 趋势与演化", "origin_classic", "Origin 经典科研风格离散信道抽头与量化阶梯对比", _s03_step_stem),
    "seaborn_stacked_area": SampleEntry("seaborn_stacked_area", "④ 堆叠面积图 (Stacked Area)", "1. 趋势与演化", "seaborn_whitegrid", "时间维度下多模块功耗/资源占比演化分解", _s04_stacked_area),
    "seaborn_grouped_bar": SampleEntry("seaborn_grouped_bar", "⑤ Seaborn 分组柱状图 + 误差棒", "2. 对比与排名", "seaborn_whitegrid", "Whitegrid 网格 + 误差棒 + 柱顶数值与显著性标注", _s05_seaborn_grouped_bar),
    "nature_lollipop": SampleEntry("nature_lollipop", "⑥ Nature 棒棒糖消融排名图 (Lollipop)", "2. 对比与排名", "nature_npg", "清爽无冗余墨水的消融增益排名展示", _s06_lollipop_ranking),
    "science_stacked_bar": SampleEntry("science_stacked_bar", "⑦ Science 堆叠柱状图 (Stacked Bar)", "2. 对比与排名", "science_aaas", "展示各阶段运行耗时/复杂度结构组成", _s07_stacked_bar),
    "plotly_radar": SampleEntry("plotly_radar", "⑧ Plotly 多维雷达图 (Radar / Polar)", "2. 对比与排名", "plotly_modern", "极坐标多维度综合性能对比填充雷达图", _s08_radar_polar),
    "seaborn_box_strip": SampleEntry("seaborn_box_strip", "⑨ Seaborn Darkgrid 箱线 + 散点", "3. 分布与统计", "seaborn_darkgrid", "标志性灰蓝面板 + 白网格 + 箱线与抖动散点叠加", _s09_seaborn_box_strip),
    "lancet_violin": SampleEntry("lancet_violin", "⑩ Lancet 小提琴 + 原始点分布", "3. 分布与统计", "lancet_cell", "核密度形态 + 散点重叠展现非高斯/双峰误差分布", _s10_violin_raincloud),
    "science_cdf": SampleEntry("science_cdf", "⑪ SciencePlots ECDF + 90% 阈值线", "3. 分布与统计", "science_tol", "Paul Tol 色盲安全色板 + 经验累积分布 + 分位参考线", _s11_science_cdf),
    "seaborn_hist_kde": SampleEntry("seaborn_hist_kde", "⑫ 直方图 + KDE 核密度叠加", "3. 分布与统计", "seaborn_ticks", "半透明频数直方图叠加平滑核密度曲线", _s12_hist_kde),
    "plotly_scatter_reg": SampleEntry("plotly_scatter_reg", "⑬ Plotly 分组散点 + 拟合线 + 置信带", "4. 相关性与多维", "plotly_modern", "鲜明多组散点自动叠加最小二乘拟合线与 95% 置信区间", _s13_plotly_scatter_reg),
    "ggplot_bubble": SampleEntry("ggplot_bubble", "⑭ ggplot2 四维气泡图 (Pareto)", "4. 相关性与多维", "ggplot2_classic", "尺寸+颜色双编码呈现精度/算力/参数量/时延 Pareto 前沿", _s14_bubble_scatter),
    "seaborn_jointplot": SampleEntry("seaborn_jointplot", "⑮ Seaborn 联合边缘分布图 (Jointplot)", "4. 相关性与多维", "seaborn_whitegrid", "GridSpec 主散点拟合 + 顶部/右侧边缘直方与密度分布", _s15_joint_marginal),
    "nature_corr_matrix": SampleEntry("nature_corr_matrix", "⑯ 带数字标注相关/混淆矩阵热力图", "4. 相关性与多维", "nature_npg", "RdBu_r 发散色带 + 单元格自适应反色数字标注", _s16_annotated_corr_matrix),
    "plotly_heatmap_contour": SampleEntry("plotly_heatmap_contour", "⑰ Plotly 2D 热力图 + 等高线叠加", "5. 二维场与 3D", "plotly_modern", "Plasma 热力图叠加等高线标值与 Colorbar", _s17_plotly_heatmap_contour),
    "ieee_quiver_field": SampleEntry("ieee_quiver_field", "⑱ 二维物理矢量场 (Quiver + Contourf)", "5. 二维场与 3D", "ieee_times", "填充等高线背景叠加物理/梯度方向箭头场", _s18_quiver_vector_field),
    "plotly_surface3d": SampleEntry("plotly_surface3d", "⑲ 3D 响应曲面 + 底部投影等高线", "5. 二维场与 3D", "ieee_times", "三维模糊函数/响应曲面附带底部等高线投影与 Colorbar", _s19_surface3d),
    "nature_multi_2x2": SampleEntry("nature_multi_2x2", "⑳ Nature 2×2 共享轴多子图 + (a)-(d)", "6. 复合多子图", "nature_npg", "双栏 2×2 共享横轴、自动子图标号与顶部总图例", _s20_nature_multi_2x2),
    "ieee_asymmetric_grid": SampleEntry("ieee_asymmetric_grid", "㉑ IEEE 非对称 GridSpec 主图", "6. 复合多子图", "ieee_times", "左大折线 + 右侧柱状图与 CDF 复合版式（顶刊 Fig.1 范式）", _s21_asymmetric_gridspec),
}


def list_gallery(category: Optional[str] = None, query: Optional[str] = None) -> List[SampleEntry]:
    """List all built-in + user personal gallery templates with optional category/keyword filtering."""
    items: List[SampleEntry] = list(BUILTIN_GALLERY.values())

    if USER_GALLERY_DIR.exists():
        for p in sorted(USER_GALLERY_DIR.glob("*.plot.json")):
            sid = f"user:{p.name[:-len('.plot.json')]}"
            try:
                sp = PlotSpec.load(p)
                title = sp.meta.title or p.stem
                desc = sp.meta.description or f"个人样例模板 ({p.name})"
                theme = sp.style.theme
            except Exception:
                title, desc, theme = p.stem, "个人样例模板", "ieee_times"
            items.append(
                SampleEntry(
                    sample_id=sid,
                    title=f"★ {title}",
                    category="★ 我的个人样例库",
                    theme=theme,
                    description=desc,
                    builder=lambda path=p: PlotSpec.load(path),
                    is_user_sample=True,
                    file_path=p,
                )
            )

    if category and category != "全部":
        items = [x for x in items if x.category == category]
    if query:
        q = query.lower().strip()
        items = [
            x
            for x in items
            if q in x.sample_id.lower() or q in x.title.lower() or q in x.description.lower() or q in x.theme.lower()
        ]
    return items


def list_gallery_categories() -> List[str]:
    cats = ["全部"]
    for item in list_gallery():
        if item.category not in cats:
            cats.append(item.category)
    return cats


def build_sample(sample_id: str) -> PlotSpec:
    for item in list_gallery():
        if item.sample_id == sample_id:
            return item.builder()
    raise KeyError(f"Unknown sample {sample_id!r}. Run `pubfig gallery list` to see available IDs.")


def save_to_user_gallery(spec: PlotSpec, name: str, base_dir: Optional[Path] = None) -> Path:
    """Save the current PlotSpec into ~/.pubfig/my_gallery/ with rebased portable data paths."""
    from .data_loader import rebase_data_sources

    USER_GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_\-\u4e00-\u9fff]+", "_", name.strip()) or "my_template"
    dst = USER_GALLERY_DIR / f"{safe}.plot.json"
    copy_spec = rebase_data_sources(spec, base_dir, USER_GALLERY_DIR)
    copy_spec.meta.title = name.strip() or copy_spec.meta.title
    return copy_spec.save(dst)
