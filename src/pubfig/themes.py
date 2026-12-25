"""13 publication & popular visualization themes (IEEE Times New Roman default, Nature, Science, Lancet, Chinese, Origin, Seaborn, Plotly, ggplot2, PPT)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

from .schema import StyleProfile


@dataclass(frozen=True)
class FontPreset:
    key: str
    label: str
    font_family: str
    cjk_fallback: str
    math_fontset: str


FONT_PRESETS: Dict[str, FontPreset] = {
    "times_song": FontPreset("times_song", "Times + 宋体 (IEEE/学位论文)", "Times New Roman", "SimSun", "stix"),
    "times_yahei": FontPreset("times_yahei", "Times + 微软雅黑 (现代学术)", "Times New Roman", "Microsoft YaHei", "stix"),
    "arial_yahei": FontPreset("arial_yahei", "Arial + 微软雅黑 (Nature/无衬线)", "Arial", "Microsoft YaHei", "dejavusans"),
    "song_times": FontPreset("song_times", "宋体 + Times (中文期刊优先)", "SimSun", "SimSun", "stix"),
    "yahei_arial": FontPreset("yahei_arial", "微软雅黑 (汇报/PPT)", "Microsoft YaHei", "Microsoft YaHei", "dejavusans"),
    "kaiti_times": FontPreset("kaiti_times", "楷体 + Times (中文典雅)", "KaiTi", "KaiTi", "stix"),
    "simhei_arial": FontPreset("simhei_arial", "黑体 + Arial (粗体醒目)", "SimHei", "SimHei", "dejavusans"),
}

CJK_FONT_CHOICES: List[Tuple[str, str]] = [
    ("SimSun", "宋体 (SimSun)"),
    ("Microsoft YaHei", "微软雅黑 (Microsoft YaHei)"),
    ("SimHei", "黑体 (SimHei)"),
    ("KaiTi", "楷体 (KaiTi)"),
    ("FangSong", "仿宋 (FangSong)"),
    ("STSong", "华文宋体 (STSong)"),
]

LATIN_FONT_CHOICES: List[str] = [
    "Times New Roman",
    "Arial",
    "Cambria",
    "Calibri",
    "Georgia",
    "DejaVu Serif",
    "DejaVu Sans",
    "SimSun",
    "Microsoft YaHei",
    "SimHei",
    "KaiTi",
    "FangSong",
    "STSong",
]


@dataclass(frozen=True)
class FigureSizePreset:
    key: str
    label: str
    width: float
    height: float
    description: str


FIGURE_SIZE_PRESETS: Dict[str, FigureSizePreset] = {
    "ieee_single": FigureSizePreset("ieee_single", "IEEE 单栏 (3.5 × 2.65 in)", 3.5, 2.65, "IEEE Transactions 1-column"),
    "ieee_double": FigureSizePreset("ieee_double", "IEEE 双栏宽图 (7.16 × 2.85 in)", 7.16, 2.85, "IEEE Transactions 2-column"),
    "ieee_double_2x2": FigureSizePreset("ieee_double_2x2", "IEEE 双栏 2×2 (7.16 × 4.9 in)", 7.16, 4.9, "IEEE 2x2 multi-panel"),
    "nature_single": FigureSizePreset("nature_single", "Nature 单栏 (3.5 × 2.75 in)", 3.5, 2.75, "Nature 89 mm single-column"),
    "nature_double": FigureSizePreset("nature_double", "Nature 双栏 (7.2 × 4.7 in)", 7.2, 4.7, "Nature 183 mm full-width"),
    "square": FigureSizePreset("square", "正方形 (4.2 × 4.2 in)", 4.2, 4.2, "Heatmaps, radar, contours, correlation matrices"),
    "wide_stat": FigureSizePreset("wide_stat", "统计对比宽图 (5.2 × 3.2 in)", 5.2, 3.2, "Grouped bars, boxplots, rainclouds"),
    "presentation": FigureSizePreset("presentation", "PPT 汇报 (6.4 × 4.0 in)", 6.4, 4.0, "16:10 slide ratio"),
}


PALETTES: Dict[str, Tuple[str, List[str]]] = {
    "ieee_classic": (
        "IEEE 经典高对比",
        ["#0C5DA5", "#D62728", "#00B945", "#FF9500", "#845B97", "#474747", "#008080"],
    ),
    "nature_npg": (
        "Nature (NPG)",
        ["#E64B35", "#4DBBD5", "#00A087", "#3C5488", "#F39B7F", "#8491B4", "#91D1C2", "#7E6148"],
    ),
    "aaas_science": (
        "Science (AAAS)",
        ["#3B4992", "#EE0000", "#008B45", "#631879", "#008280", "#BB0021", "#5F559B", "#A20056"],
    ),
    "lancet": (
        "Lancet / Cell",
        ["#00468B", "#ED0000", "#42B540", "#0099B4", "#925E9F", "#FDAF91", "#AD002A"],
    ),
    "okabe_ito": (
        "Okabe-Ito 色盲友好",
        ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000"],
    ),
    "paul_tol_bright": (
        "SciencePlots / Paul Tol Bright",
        ["#4477AA", "#EE6677", "#228833", "#CCBB44", "#66CCEE", "#AA3377", "#BBBBBB"],
    ),
    "origin_classic": (
        "OriginPro 经典科研",
        ["#1F1F1F", "#E41A1C", "#377EB8", "#4DAF4A", "#984EA3", "#FF7F00", "#A65628"],
    ),
    "seaborn_deep": (
        "Seaborn Deep",
        ["#4C72B0", "#DD8452", "#55A868", "#C44E52", "#8172B3", "#937860", "#DA8BC3", "#8C8C8C"],
    ),
    "seaborn_colorblind": (
        "Seaborn Colorblind",
        ["#0173B2", "#DE8F05", "#029E73", "#D55E00", "#CC78BC", "#CA9161", "#FBAFE4", "#949494"],
    ),
    "plotly_default": (
        "Plotly 现代鲜明",
        ["#636EFA", "#EF553B", "#00CC96", "#AB63FA", "#FFA15A", "#19D3F3", "#FF6692", "#B6E880"],
    ),
}


THEME_DESCRIPTIONS: Dict[str, str] = {
    "ieee_times": "IEEE Transactions (默认：Times New Roman + STIX 公式，四边框内向刻度)",
    "nature_npg": "Nature / NPG 顶刊风格 (NPG 柔和色板，去上右边框，清爽无框图例)",
    "science_aaas": "Science / AAAS 风格 (深蓝+正红高对比，简洁外向刻度)",
    "lancet_cell": "Lancet / Cell 生物医学顶刊风格 (精致柔和线条与清晰色阶)",
    "science_tol": "SciencePlots / Paul Tol 色盲友好风格 (内向刻度 + 印刷安全色板)",
    "chinese_journal": "中文期刊标准 (Times New Roman 数字英文 + 宋体中文混排)",
    "origin_classic": "OriginPro 经典风格 (加粗黑框、内向主次刻度、经典黑红蓝绿曲线)",
    "seaborn_whitegrid": "Seaborn Whitegrid (干净白底 + 柔和浅灰网格 + Deep 色板)",
    "seaborn_darkgrid": "Seaborn Darkgrid (标志性 #EAEAF2 灰蓝面板 + 纯白网格)",
    "seaborn_ticks": "Seaborn Ticks (极简外向刻度 + Colorblind 色板)",
    "plotly_modern": "Plotly Modern (现代鲜明色板 + 浅蓝轻网格 + 去顶右脊线)",
    "ggplot2_classic": "ggplot2 Classic (#EBEBEB 灰底 + 纯白网格线 + 经典三原色)",
    "presentation_bold": "PPT / 学术汇报风格 (粗线条大字号高对比，大屏投影清晰)",
}


def get_theme_profile(name: str, keep_times_font: bool = False) -> StyleProfile:
    """Return a clean StyleProfile preset by theme name."""
    key = name.lower().strip()

    if key == "ieee_times":
        p = StyleProfile(
            theme="ieee_times",
            font_family="Times New Roman",
            cjk_fallback="SimSun",
            math_fontset="stix",
            base_fontsize=9.0,
            title_fontsize=9.5,
            label_fontsize=9.0,
            tick_fontsize=8.0,
            legend_fontsize=7.8,
            panel_label_fontsize=9.5,
            palette=list(PALETTES["ieee_classic"][1]),
            colormap="viridis",
            line_styles=["-", "--", "-.", ":"],
            markers=["o", "s", "^", "D", "v", "P", "X"],
            use_markers_cycle=True,
            line_width=1.45,
            marker_size=4.5,
            grid=True,
            grid_linestyle="--",
            grid_linewidth=0.55,
            grid_alpha=0.45,
            grid_color="#B8B8B8",
            spine_top=True,
            spine_right=True,
            spine_linewidth=0.85,
            tick_direction="in",
            tick_top=True,
            tick_right=True,
            minor_ticks=True,
            legend_frameon=True,
        )
    elif key == "nature_npg":
        p = StyleProfile(
            theme="nature_npg",
            font_family="Times New Roman",
            math_fontset="stix",
            base_fontsize=8.5,
            title_fontsize=9.5,
            label_fontsize=8.8,
            tick_fontsize=7.8,
            legend_fontsize=7.8,
            panel_label_fontsize=10.0,
            palette=list(PALETTES["nature_npg"][1]),
            colormap="mako",
            line_styles=["-", "--", "-.", ":"],
            markers=["o", "^", "s", "D", "v", "p"],
            use_markers_cycle=True,
            line_width=1.55,
            marker_size=4.5,
            grid=False,
            spine_top=False,
            spine_right=False,
            spine_linewidth=0.9,
            tick_direction="out",
            tick_top=False,
            tick_right=False,
            minor_ticks=False,
            legend_frameon=False,
            legend_edgecolor="none",
        )
    elif key == "science_aaas":
        p = StyleProfile(
            theme="science_aaas",
            font_family="Times New Roman",
            math_fontset="stix",
            base_fontsize=8.8,
            title_fontsize=9.5,
            label_fontsize=9.0,
            tick_fontsize=8.0,
            legend_fontsize=8.0,
            panel_label_fontsize=10.0,
            palette=list(PALETTES["aaas_science"][1]),
            colormap="cividis",
            line_width=1.55,
            marker_size=4.5,
            grid=True,
            grid_linestyle=":",
            grid_alpha=0.35,
            spine_top=False,
            spine_right=False,
            tick_direction="out",
            tick_top=False,
            tick_right=False,
            minor_ticks=False,
            legend_frameon=False,
        )
    elif key == "lancet_cell":
        p = StyleProfile(
            theme="lancet_cell",
            font_family="Times New Roman",
            math_fontset="stix",
            base_fontsize=9.0,
            title_fontsize=10.0,
            label_fontsize=9.2,
            tick_fontsize=8.2,
            legend_fontsize=8.0,
            panel_label_fontsize=10.5,
            palette=list(PALETTES["lancet"][1]),
            colormap="RdBu_r",
            line_width=1.65,
            marker_size=4.6,
            grid=True,
            grid_linestyle="-",
            grid_linewidth=0.5,
            grid_alpha=0.32,
            grid_color="#CBD5E1",
            spine_top=False,
            spine_right=False,
            tick_direction="out",
            tick_top=False,
            tick_right=False,
            minor_ticks=False,
            legend_frameon=False,
        )
    elif key == "science_tol":
        p = StyleProfile(
            theme="science_tol",
            font_family="Times New Roman",
            math_fontset="stix",
            palette=list(PALETTES["paul_tol_bright"][1]),
            colormap="cividis",
            line_width=1.5,
            marker_size=4.5,
            grid=True,
            grid_linestyle=":",
            grid_linewidth=0.6,
            grid_alpha=0.55,
            spine_top=True,
            spine_right=True,
            tick_direction="in",
            tick_top=True,
            tick_right=True,
            minor_ticks=True,
            legend_frameon=False,
        )
    elif key == "chinese_journal":
        p = StyleProfile(
            theme="chinese_journal",
            font_family="Times New Roman",
            cjk_fallback="SimSun",
            math_fontset="stix",
            base_fontsize=9.5,
            title_fontsize=10.5,
            label_fontsize=9.5,
            tick_fontsize=8.5,
            legend_fontsize=8.5,
            panel_label_fontsize=10.0,
            palette=list(PALETTES["ieee_classic"][1]),
            colormap="viridis",
            line_width=1.45,
            marker_size=4.5,
            grid=True,
            grid_linestyle="--",
            grid_alpha=0.4,
            spine_top=True,
            spine_right=True,
            spine_linewidth=0.9,
            tick_direction="in",
            tick_top=True,
            tick_right=True,
            minor_ticks=True,
            legend_frameon=True,
        )
    elif key == "origin_classic":
        p = StyleProfile(
            theme="origin_classic",
            font_family="Times New Roman",
            math_fontset="stix",
            base_fontsize=9.5,
            title_fontsize=10.5,
            label_fontsize=10.0,
            tick_fontsize=8.5,
            legend_fontsize=8.5,
            palette=list(PALETTES["origin_classic"][1]),
            colormap="jet",
            line_width=1.6,
            marker_size=5.0,
            grid=False,
            spine_top=True,
            spine_right=True,
            spine_linewidth=1.15,
            spine_color="#000000",
            tick_direction="in",
            tick_top=True,
            tick_right=True,
            minor_ticks=True,
            legend_frameon=True,
            legend_edgecolor="#000000",
        )
    elif key == "seaborn_whitegrid":
        p = StyleProfile(
            theme="seaborn_whitegrid",
            font_family="Times New Roman" if keep_times_font else "DejaVu Sans",
            math_fontset="stix" if keep_times_font else "dejavusans",
            base_fontsize=9.5,
            title_fontsize=10.5,
            label_fontsize=9.5,
            tick_fontsize=8.5,
            legend_fontsize=8.5,
            panel_label_fontsize=10.5,
            palette=list(PALETTES["seaborn_deep"][1]),
            colormap="rocket_r",
            use_markers_cycle=False,
            line_width=1.8,
            marker_size=5.0,
            grid=True,
            grid_linestyle="-",
            grid_linewidth=0.7,
            grid_alpha=0.8,
            grid_color="#E0E0E0",
            spine_top=False,
            spine_right=False,
            spine_linewidth=0.9,
            spine_color="#CCCCCC",
            tick_direction="out",
            tick_top=False,
            tick_right=False,
            minor_ticks=False,
            legend_frameon=True,
            legend_edgecolor="#DDDDDD",
        )
    elif key == "seaborn_darkgrid":
        p = StyleProfile(
            theme="seaborn_darkgrid",
            font_family="Times New Roman" if keep_times_font else "DejaVu Sans",
            math_fontset="stix" if keep_times_font else "dejavusans",
            base_fontsize=9.5,
            title_fontsize=10.5,
            label_fontsize=9.5,
            tick_fontsize=8.5,
            legend_fontsize=8.5,
            panel_label_fontsize=10.5,
            palette=list(PALETTES["seaborn_deep"][1]),
            colormap="mako",
            use_markers_cycle=False,
            line_width=1.85,
            marker_size=5.0,
            axes_facecolor="#EAEAF2",
            grid=True,
            grid_linestyle="-",
            grid_linewidth=0.9,
            grid_alpha=1.0,
            grid_color="#FFFFFF",
            spine_top=False,
            spine_right=False,
            spine_linewidth=0.0,
            spine_color="#EAEAF2",
            tick_direction="out",
            tick_top=False,
            tick_right=False,
            minor_ticks=False,
            legend_frameon=True,
            legend_edgecolor="#FFFFFF",
        )
    elif key == "seaborn_ticks":
        p = StyleProfile(
            theme="seaborn_ticks",
            font_family="Times New Roman",
            math_fontset="stix",
            base_fontsize=9.5,
            title_fontsize=10.5,
            label_fontsize=9.5,
            tick_fontsize=8.5,
            legend_fontsize=8.5,
            palette=list(PALETTES["seaborn_colorblind"][1]),
            colormap="viridis",
            line_width=1.7,
            marker_size=5.0,
            grid=False,
            spine_top=False,
            spine_right=False,
            spine_linewidth=1.0,
            spine_color="#262626",
            tick_direction="out",
            tick_top=False,
            tick_right=False,
            minor_ticks=False,
            legend_frameon=False,
        )
    elif key == "plotly_modern":
        p = StyleProfile(
            theme="plotly_modern",
            font_family="Times New Roman" if keep_times_font else "Arial",
            math_fontset="stix" if keep_times_font else "dejavusans",
            base_fontsize=9.5,
            title_fontsize=11.0,
            label_fontsize=9.5,
            tick_fontsize=8.5,
            legend_fontsize=8.5,
            panel_label_fontsize=10.5,
            palette=list(PALETTES["plotly_default"][1]),
            colormap="plasma",
            line_width=2.0,
            marker_size=5.2,
            grid=True,
            grid_linestyle="-",
            grid_linewidth=0.75,
            grid_alpha=0.9,
            grid_color="#EBF0F8",
            spine_top=False,
            spine_right=False,
            spine_linewidth=0.8,
            spine_color="#C8D4E3",
            tick_direction="out",
            tick_top=False,
            tick_right=False,
            minor_ticks=False,
            legend_frameon=False,
        )
    elif key == "ggplot2_classic":
        p = StyleProfile(
            theme="ggplot2_classic",
            font_family="Times New Roman" if keep_times_font else "DejaVu Sans",
            math_fontset="stix" if keep_times_font else "dejavusans",
            base_fontsize=9.5,
            title_fontsize=10.5,
            label_fontsize=9.5,
            tick_fontsize=8.5,
            legend_fontsize=8.5,
            palette=["#F8766D", "#00BA38", "#619CFF", "#C77CFF", "#00BFC4", "#B79F00"],
            colormap="viridis",
            use_markers_cycle=False,
            line_width=1.7,
            marker_size=4.8,
            axes_facecolor="#EBEBEB",
            grid=True,
            grid_linestyle="-",
            grid_linewidth=0.95,
            grid_alpha=1.0,
            grid_color="#FFFFFF",
            spine_top=False,
            spine_right=False,
            spine_linewidth=0.0,
            spine_color="#EBEBEB",
            tick_direction="out",
            tick_top=False,
            tick_right=False,
            minor_ticks=True,
            legend_frameon=True,
            legend_edgecolor="#FFFFFF",
            legend_facecolor="#F5F5F5",
        )
    elif key == "presentation_bold":
        p = StyleProfile(
            theme="presentation_bold",
            font_family="Times New Roman",
            math_fontset="stix",
            base_fontsize=12.0,
            title_fontsize=13.5,
            label_fontsize=12.0,
            tick_fontsize=10.5,
            legend_fontsize=10.5,
            panel_label_fontsize=13.0,
            palette=list(PALETTES["okabe_ito"][1]),
            colormap="turbo",
            line_width=2.4,
            marker_size=6.5,
            grid=True,
            grid_linestyle="--",
            grid_linewidth=0.8,
            grid_alpha=0.45,
            spine_top=False,
            spine_right=False,
            spine_linewidth=1.3,
            spine_color="#111111",
            tick_direction="out",
            tick_top=False,
            tick_right=False,
            minor_ticks=False,
            legend_frameon=True,
        )
    else:
        return get_theme_profile("ieee_times", keep_times_font=keep_times_font)

    if keep_times_font:
        p.font_family = "Times New Roman"
        p.math_fontset = "stix"
    return p


def list_themes() -> List[Tuple[str, str]]:
    return list(THEME_DESCRIPTIONS.items())
