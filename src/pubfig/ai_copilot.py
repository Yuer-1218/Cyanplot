"""Built-in Live AI Copilot for PubFig Studio: instant offline semantic parser + Codex/Claude/OpenAI backends."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .bilingual import switch_spec_language
from .host_bridge import HostContext, enqueue_gui_request
from .patching import apply_patch
from .schema import AnnotationSpec, InsetSpec, PlotSpec, ReferenceLineSpec
from .themes import FIGURE_SIZE_PRESETS, FONT_PRESETS, PALETTES, THEME_DESCRIPTIONS, get_theme_profile


@dataclass
class AIEditResult:
    """Result returned by local, host-linked, or external AI editing backend."""

    ok: bool
    spec: Optional[PlotSpec] = None
    summary: str = ""
    backend_used: str = "local"
    changes: List[str] = field(default_factory=list)
    error: str = ""
    queued_request_id: Optional[str] = None
    applied_on_disk: bool = False


def detect_available_backends(host: Optional[HostContext] = None) -> List[Tuple[str, str]]:
    """Return compact, zero-truncation list of (mode_id, display_label) tailored to the active calling Host Agent."""
    host_short = {
        "codex": "Codex",
        "claude": "Claude",
        "antigravity": "Antigravity",
        "cursor": "Cursor",
        "dsh": "DSH",
    }.get(host.agent if host else "", None)
    out: List[Tuple[str, str]] = []
    if host_short:
        out.append(("smart_host", "⚡ 智能联动"))
        out.append(("host_direct", f"🔗 全程 {host_short}"))
    else:
        out.append(("smart_host", "⚡ 智能路由"))
    if shutil.which("codex"):
        out.append(("codex", "Codex CLI"))
    if shutil.which("claude"):
        out.append(("claude", "Claude CLI"))
    if os.environ.get("PUBFIG_AI_API_KEY"):
        out.append(("api", "PubFig API"))
    elif os.environ.get("OPENAI_API_KEY"):
        out.append(("api", "OpenAI API"))
    elif os.environ.get("DEEPSEEK_API_KEY"):
        out.append(("api", "DeepSeek API"))
    else:
        out.append(("api", "OpenAI 兼容 API"))
    out.append(("local", "仅本地极速"))
    return out


# ---------------------------------------------------------------------------
# Tier 1: Ultra-Fast Local Natural Language Semantic Engine (< 20 ms offline)
# ---------------------------------------------------------------------------

_COLOR_ALIASES: Dict[str, str] = {
    "红": "#D62728",
    "红色": "#D62728",
    "深红": "#B91C1C",
    "red": "#D62728",
    "蓝": "#0C5DA5",
    "蓝色": "#0C5DA5",
    "深蓝": "#1E3A8A",
    "blue": "#0C5DA5",
    "绿": "#00B945",
    "绿色": "#00B945",
    "green": "#00B945",
    "橙": "#FF9500",
    "橙色": "#FF9500",
    "橘": "#FF9500",
    "orange": "#FF9500",
    "紫": "#845B97",
    "紫色": "#845B97",
    "purple": "#845B97",
    "黑": "#111111",
    "黑色": "#111111",
    "black": "#111111",
    "灰": "#64748B",
    "灰色": "#64748B",
    "gray": "#64748B",
    "grey": "#64748B",
    "青": "#008080",
    "青色": "#008080",
    "teal": "#008080",
    "cyan": "#0891B2",
    "金": "#D97706",
    "金色": "#D97706",
    "gold": "#D97706",
    "粉": "#DB2777",
    "粉色": "#DB2777",
    "pink": "#DB2777",
}

_THEME_SYNONYMS: List[Tuple[str, str]] = [
    ("ieee_times", "ieee_times"),
    ("ieee", "ieee_times"),
    ("nature_npg", "nature_npg"),
    ("nature", "nature_npg"),
    ("npg", "nature_npg"),
    ("science_aaas", "science_aaas"),
    ("science_tol", "science_tol"),
    ("scienceplots", "science_tol"),
    ("science", "science_aaas"),
    ("lancet", "lancet_cell"),
    ("cell", "lancet_cell"),
    ("中文", "chinese_journal"),
    ("origin", "origin_classic"),
    ("whitegrid", "seaborn_whitegrid"),
    ("darkgrid", "seaborn_darkgrid"),
    ("ticks", "seaborn_ticks"),
    ("seaborn", "seaborn_whitegrid"),
    ("plotly", "plotly_modern"),
    ("ggplot", "ggplot2_classic"),
    ("ppt", "presentation_bold"),
    ("汇报", "presentation_bold"),
    ("presentation", "presentation_bold"),
]

_PALETTE_SYNONYMS: List[Tuple[str, str]] = [
    ("色盲", "okabe_ito"),
    ("okabe", "okabe_ito"),
    ("tol", "paul_tol_bright"),
    ("paul", "paul_tol_bright"),
    ("npg", "nature_npg"),
    ("nature配色", "nature_npg"),
    ("nature 色板", "nature_npg"),
    ("ieee配色", "ieee_classic"),
    ("ieee 色板", "ieee_classic"),
    ("science配色", "aaas_science"),
    ("aaas", "aaas_science"),
    ("lancet", "lancet"),
    ("origin", "origin_classic"),
    ("plotly", "plotly_default"),
    ("seaborn", "seaborn_deep"),
]

_CN_NUM: Dict[str, float] = {
    "半": 0.5,
    "一": 1.0,
    "二": 2.0,
    "两": 2.0,
    "三": 3.0,
    "四": 4.0,
    "五": 5.0,
    "六": 6.0,
    "七": 7.0,
    "八": 8.0,
    "九": 9.0,
}


def _parse_cn_float(tok: Optional[str], default: float = 1.0) -> float:
    if not tok:
        return default
    t = tok.strip()
    if t in _CN_NUM:
        return _CN_NUM[t]
    try:
        return float(t)
    except ValueError:
        return default


def _parse_cn_int(tok: Optional[str], default: int = 1) -> int:
    return max(1, int(round(_parse_cn_float(tok, float(default)))))


def _extract_quoted_or_tail(clause: str, patterns: List[str]) -> Optional[str]:
    for pat in patterns:
        m = re.search(pat, clause, flags=re.IGNORECASE)
        if m:
            val = m.group(1).strip().strip("`'\"“”‘’")
            if val:
                return val
    return None


def _detect_color(clause: str) -> Optional[str]:
    hm = re.search(r"#[0-9A-Fa-f]{6}\b", clause)
    if hm:
        return hm.group(0).upper()
    low = clause.lower()
    # Longer aliases first so "深蓝" matches before "蓝"
    for k in sorted(_COLOR_ALIASES.keys(), key=len, reverse=True):
        if k.isascii():
            if re.search(rf"\b{re.escape(k)}\b", low):
                return _COLOR_ALIASES[k]
        elif k in clause:
            return _COLOR_ALIASES[k]
    return None


def _resolve_target_axes(spec: PlotSpec, clause: str, active_ax: int) -> List[int]:
    if any(w in clause for w in ("所有子图", "全部子图", "每个子图", "all subplots", "all axes")):
        return list(range(len(spec.axes)))
    m_panel = re.search(r"\(([a-f])\)", clause, flags=re.IGNORECASE)
    if m_panel:
        idx = ord(m_panel.group(1).lower()) - ord("a")
        if 0 <= idx < len(spec.axes):
            return [idx]
    m_sub = re.search(r"(?:第\s*([1-9一二三四五六])|子图\s*([1-9])|ax(?:es)?\s*([1-9]))", clause, flags=re.IGNORECASE)
    if m_sub:
        tok = m_sub.group(1) or m_sub.group(2) or m_sub.group(3)
        n = _parse_cn_int(tok, 1)
        if 1 <= n <= len(spec.axes):
            return [n - 1]
    if 0 <= active_ax < len(spec.axes):
        return [active_ax]
    return [0] if spec.axes else []


def _resolve_target_series(
    spec: PlotSpec, clause: str, ax_indices: List[int], active_ax: int, active_series: int
) -> List[Tuple[int, int]]:
    low = clause.lower()
    if any(w in clause for w in ("所有曲线", "全部曲线", "所有系列", "all series", "all lines", "all curves")):
        return [(ai, si) for ai in ax_indices for si in range(len(spec.axes[ai].series))]

    # Match by series label across targeted axes (or all axes if label matches)
    label_hits: List[Tuple[int, int]] = []
    for ai, ax in enumerate(spec.axes):
        for si, s in enumerate(ax.series):
            lbl = (s.label or "").strip()
            if lbl and len(lbl) >= 2 and lbl.lower() in low:
                label_hits.append((ai, si))
    if label_hits:
        return label_hits

    # Match by ordinal: 第1条 / 第一条 / series 2
    m_ord = re.search(r"(?:第\s*([1-9一二三四五六七八九])\s*(?:条|个|组)|series\s*([1-9]))", clause, flags=re.IGNORECASE)
    if m_ord:
        tok = m_ord.group(1) or m_ord.group(2)
        n = _parse_cn_int(tok, 1)
        out = []
        for ai in ax_indices:
            if 0 <= n - 1 < len(spec.axes[ai].series):
                out.append((ai, n - 1))
        if out:
            return out

    # Fallback to currently active series
    if 0 <= active_ax < len(spec.axes) and 0 <= active_series < len(spec.axes[active_ax].series):
        return [(active_ax, active_series)]
    if ax_indices and spec.axes[ax_indices[0]].series:
        return [(ax_indices[0], 0)]
    return []


def try_local_ai_edit(
    spec: PlotSpec,
    prompt: str,
    active_ax: int = 0,
    active_series: int = 0,
) -> Optional[AIEditResult]:
    """Parse common scientific plotting commands locally in < 20 ms without external network calls.

    Returns None when the instruction is too open-ended or unrecognized so Auto mode can escalate to an LLM.
    """
    text = (prompt or "").strip()
    if not text:
        return None

    updated = spec.model_copy(deep=True)
    changes: List[str] = []

    # Split compound prompts cleanly while keeping quoted phrases intact
    clauses = [
        c.strip()
        for c in re.split(
            r"[;；\n]+|(?:，|,)\s*(?=把|将|再|并|同时|然后|换|改|调|加|去|隐|显|开|关|切|移|突出|所有|全部|每个|字号|字体|标题|图例|网格|边框|参考线|注释|标注|尺寸|X|Y|x|y)",
            text,
        )
        if c.strip()
    ]
    if not clauses:
        clauses = [text]

    for clause in clauses:
        low = clause.lower()
        ax_indices = _resolve_target_axes(updated, clause, active_ax)

        # 1. Theme switch
        if any(k in low for k in ("主题", "风格", "样式", "theme", "style")) or any(
            kw in low for kw in ("ieee", "nature", "science", "seaborn", "plotly", "origin", "ggplot", "lancet", "中文期刊")
        ):
            # Avoid false match on "图例风格" / "线型样式"
            if not any(w in clause for w in ("线型", "配色", "色板", "palette", "参考线")):
                for kw, theme_key in _THEME_SYNONYMS:
                    if kw in low and theme_key in THEME_DESCRIPTIONS:
                        keep_times = not any(w in low for w in ("无衬线", "sans", "arial", "不用times"))
                        updated.style = get_theme_profile(theme_key, keep_times_font=keep_times)
                        changes.append(f"切换主题为 {theme_key}")
                        break

        # 2. Palette switch
        if any(k in low for k in ("配色", "色板", "palette", "色盲")):
            for kw, pal_key in _PALETTE_SYNONYMS:
                if kw in low and pal_key in PALETTES:
                    pal = list(PALETTES[pal_key][1])
                    updated.style.palette = pal
                    for ax in updated.axes:
                        for si, s in enumerate(ax.series):
                            if s.type not in {"heatmap", "annotated_heatmap", "contour", "contourf", "surface3d"}:
                                s.style.color = pal[si % len(pal)]
                    changes.append(f"切换色板为 {PALETTES[pal_key][0]}")
                    break

        # 3. Journal Figure Size Presets / explicit width x height
        if any(k in low for k in ("单栏", "双栏", "尺寸", "宽度", "高度", "size", "column", "ppt", "16:9")):
            m_wh = re.search(r"(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+(?:\.\d+)?)", low)
            if m_wh:
                updated.layout.width_inches = max(1.5, min(16.0, float(m_wh.group(1))))
                updated.layout.height_inches = max(1.2, min(14.0, float(m_wh.group(2))))
                changes.append(f"画布尺寸改为 {updated.layout.width_inches}×{updated.layout.height_inches} in")
            elif "双栏" in clause or "double" in low:
                preset_key = "nature_double" if "nature" in low else "ieee_double"
                pr = FIGURE_SIZE_PRESETS[preset_key]
                updated.layout.width_inches, updated.layout.height_inches = pr.width, pr.height
                changes.append(f"尺寸预设: {pr.label}")
            elif "单栏" in clause or "single" in low:
                preset_key = "nature_single" if "nature" in low else "ieee_single"
                pr = FIGURE_SIZE_PRESETS[preset_key]
                updated.layout.width_inches, updated.layout.height_inches = pr.width, pr.height
                changes.append(f"尺寸预设: {pr.label}")
            elif "ppt" in low or "16:9" in low or "汇报" in clause:
                pr = FIGURE_SIZE_PRESETS["presentation"]
                updated.layout.width_inches, updated.layout.height_inches = pr.width, pr.height
                changes.append(f"尺寸预设: {pr.label}")
            elif "正方形" in clause or "square" in low:
                pr = FIGURE_SIZE_PRESETS["square"]
                updated.layout.width_inches, updated.layout.height_inches = pr.width, pr.height
                changes.append(f"尺寸预设: {pr.label}")

        # 4. Typography & Font Sizes — check RELATIVE delta ("所有的字体都放大1号", "字号缩小0.5", "font +1") FIRST!
        if any(k in low for k in ("字号", "字体", "font")):
            rel_delta: Optional[float] = None
            m_rel_cn = re.search(
                r"(放大|加大|增大|调大|增加|大|larger|bigger|increase)\s*(?:了|个|约|by)?\s*([0-9]+(?:\.[0-9]+)?|[半一二两三四五])\s*(?:号|pt|点)?",
                clause,
                flags=re.IGNORECASE,
            )
            m_rel_dn = re.search(
                r"(缩小|减小|调小|减少|小|smaller|decrease)\s*(?:了|个|约|by)?\s*([0-9]+(?:\.[0-9]+)?|[半一二两三四五])\s*(?:号|pt|点)?",
                clause,
                flags=re.IGNORECASE,
            )
            m_signed = re.search(r"([+-]\s*\d+(?:\.\d+)?)\s*(?:号|pt)?", clause, flags=re.IGNORECASE)

            if m_signed:
                rel_delta = float(m_signed.group(1).replace(" ", ""))
            elif m_rel_cn:
                rel_delta = _parse_cn_float(m_rel_cn.group(2), 1.0)
            elif m_rel_dn:
                rel_delta = -_parse_cn_float(m_rel_dn.group(2), 1.0)
            elif any(w in clause for w in ("大一点", "加大", "放大", "增大", "调大", "太小", "偏小", "larger", "bigger")):
                rel_delta = 1.0
            elif any(w in clause for w in ("小一点", "缩小", "减小", "变小", "调小", "太大", "偏大", "smaller")):
                rel_delta = -1.0

            if rel_delta is not None and rel_delta != 0.0:
                if "标题" in clause and not any(w in clause for w in ("所有", "全部", "全局", "统一")):
                    updated.style.title_fontsize = max(6.0, round(updated.style.title_fontsize + rel_delta, 2))
                    changes.append(f"标题字号 {rel_delta:+g} pt")
                elif "刻度" in clause and not any(w in clause for w in ("所有", "全部", "全局", "统一")):
                    updated.style.tick_fontsize = max(5.0, round(updated.style.tick_fontsize + rel_delta, 2))
                    changes.append(f"刻度字号 {rel_delta:+g} pt")
                elif "图例" in clause and not any(w in clause for w in ("所有", "全部", "全局", "统一")):
                    updated.style.legend_fontsize = max(5.0, round(updated.style.legend_fontsize + rel_delta, 2))
                    changes.append(f"图例字号 {rel_delta:+g} pt")
                else:
                    updated.style.base_fontsize = max(5.0, round(updated.style.base_fontsize + rel_delta, 2))
                    updated.style.label_fontsize = max(5.0, round(updated.style.label_fontsize + rel_delta, 2))
                    updated.style.title_fontsize = max(6.0, round(updated.style.title_fontsize + rel_delta, 2))
                    updated.style.tick_fontsize = max(5.0, round(updated.style.tick_fontsize + rel_delta, 2))
                    updated.style.legend_fontsize = max(5.0, round(updated.style.legend_fontsize + rel_delta, 2))
                    updated.style.panel_label_fontsize = max(6.0, round(updated.style.panel_label_fontsize + rel_delta, 2))
                    changes.append(f"全部字体 {rel_delta:+g} pt")
            else:
                m_fs_target = re.search(
                    r"(标题|刻度|图例|轴标|标号|字体|字号|font\s*size)\s*(?:改为|改成|设为|调为|调到|变成|为|=|:|\s)?\s*(\d+(?:\.\d+)?)\s*(?:号|pt)?",
                    clause,
                    flags=re.IGNORECASE,
                )
                if m_fs_target:
                    kind_tok = m_fs_target.group(1).lower()
                    val = max(5.0, min(26.0, float(m_fs_target.group(2))))
                    if "标题" in kind_tok:
                        updated.style.title_fontsize = val
                        changes.append(f"标题字号 → {val:g} pt")
                    elif "刻度" in kind_tok:
                        updated.style.tick_fontsize = val
                        changes.append(f"刻度字号 → {val:g} pt")
                    elif "图例" in kind_tok:
                        updated.style.legend_fontsize = val
                        changes.append(f"图例字号 → {val:g} pt")
                    elif "标号" in kind_tok:
                        updated.style.panel_label_fontsize = val
                        changes.append(f"子图标号字号 → {val:g} pt")
                    elif "轴标" in kind_tok:
                        updated.style.label_fontsize = val
                        updated.style.base_fontsize = val
                        changes.append(f"轴标字号 → {val:g} pt")
                    else:
                        updated.style.base_fontsize = val
                        updated.style.label_fontsize = val
                        updated.style.title_fontsize = round(val + 0.5, 2)
                        updated.style.tick_fontsize = max(5.5, round(val - 1.0, 2))
                        updated.style.legend_fontsize = max(5.5, round(val - 1.0, 2))
                        updated.style.panel_label_fontsize = round(val + 0.5, 2)
                        changes.append(f"全局字号基准 → {val:g} pt")

            for fname in (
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
            ):
                if fname.lower() in low:
                    if "中文" in clause and fname in {"SimSun", "Microsoft YaHei", "SimHei", "KaiTi", "FangSong", "STSong"}:
                        updated.style.cjk_fallback = fname
                        changes.append(f"中文字体 → {fname}")
                    else:
                        updated.style.font_family = fname
                        changes.append(f"主字体 → {fname}")
                    break
            cn_font_map = [
                ("华文宋体", "STSong"),
                ("微软雅黑", "Microsoft YaHei"),
                ("雅黑", "Microsoft YaHei"),
                ("仿宋", "FangSong"),
                ("宋体", "SimSun"),
                ("黑体", "SimHei"),
                ("楷体", "KaiTi"),
            ]
            for cn_kw, cn_fam in cn_font_map:
                if cn_kw in clause:
                    if any(w in clause for w in ("中文字体", "中文用", "汉字", "混排", "回退")):
                        updated.style.cjk_fallback = cn_fam
                        changes.append(f"中文字体 → {cn_kw} ({cn_fam})")
                    elif any(w in low for w in ("times", "arial")):
                        updated.style.cjk_fallback = cn_fam
                        changes.append(f"中文字体 → {cn_kw} ({cn_fam})")
                    else:
                        updated.style.cjk_fallback = cn_fam
                        updated.style.font_family = cn_fam
                        changes.append(f"字体 → {cn_kw} ({cn_fam})")
                    break

        # 4b. Instant cached bilingual EN <-> ZH switch
        if any(k in low for k in ("切回英文", "切换英文", "切换成英文", "改成英文", "英文版", "switch to english")):
            if "en" in updated.i18n_texts:
                updated, note, _ = switch_spec_language(updated, "en", use_ai=False)
                changes.append(note)
        elif any(k in low for k in ("切回中文", "切换中文", "切换成中文", "中文版", "switch to chinese")):
            if "zh" in updated.i18n_texts:
                updated, note, _ = switch_spec_language(updated, "zh", use_ai=False)
                changes.append(note)

        # 5. Suptitle / Title / XLabel / YLabel / Panel Labels
        if any(k in low for k in ("总标题", "大图标题", "suptitle")):
            val = _extract_quoted_or_tail(
                clause,
                [
                    r"(?:总标题|大图标题|suptitle)\s*(?:改为|改成|设为|为|:|=)\s*(.+)$",
                    r"['\"“]([^'\"”]+)['\"”]",
                ],
            )
            if val is not None:
                updated.layout.suptitle = "" if val in {"空", "无", "none", "clear"} else val
                changes.append(f"总标题 → {updated.layout.suptitle!r}")
        elif any(k in low for k in ("标题", "title")) and "字号" not in clause:
            if any(w in clause for w in ("去掉标题", "删除标题", "清空标题", "隐藏标题", "no title", "remove title")):
                for ai in ax_indices:
                    updated.axes[ai].title = ""
                changes.append("已清空子图标题")
            else:
                val = _extract_quoted_or_tail(
                    clause,
                    [
                        r"(?:子图)?(?:标题|title)\s*(?:改为|改成|设为|变成|为|:|=)\s*(.+)$",
                        r"['\"“]([^'\"”]+)['\"”]",
                    ],
                )
                if val:
                    for ai in ax_indices:
                        updated.axes[ai].title = val
                    changes.append(f"子图标题 → {val!r}")

        if any(k in low for k in ("x轴", "x 轴", "横轴", "xlabel")) and not any(k in low for k in ("范围", "对数", "log", "linear", "线性", "lim")):
            val = _extract_quoted_or_tail(
                clause,
                [
                    r"(?:x\s*轴(?:标签)?|横轴(?:标签)?|xlabel)\s*(?:改为|改成|设为|变成|为|:|=)\s*(.+)$",
                    r"['\"“]([^'\"”]+)['\"”]",
                ],
            )
            if val:
                for ai in ax_indices:
                    updated.axes[ai].xlabel = val
                changes.append(f"X 轴标签 → {val!r}")

        if any(k in low for k in ("y轴", "y 轴", "纵轴", "ylabel")) and not any(k in low for k in ("范围", "对数", "log", "linear", "线性", "lim", "参考线")):
            val = _extract_quoted_or_tail(
                clause,
                [
                    r"(?:y\s*轴(?:标签)?|纵轴(?:标签)?|ylabel)\s*(?:改为|改成|设为|变成|为|:|=)\s*(.+)$",
                    r"['\"“]([^'\"”]+)['\"”]",
                ],
            )
            if val:
                for ai in ax_indices:
                    updated.axes[ai].ylabel = val
                changes.append(f"Y 轴标签 → {val!r}")

        # 6. Log / Linear scales & Axis Limits
        if any(k in low for k in ("对数", "log")):
            if any(k in low for k in ("x轴", "x 轴", "横轴", "log x", "x log", "xscale")):
                for ai in ax_indices:
                    updated.axes[ai].xscale = "log"
                changes.append("X 轴设为对数刻度 (log)")
            else:
                for ai in ax_indices:
                    updated.axes[ai].yscale = "log"
                changes.append("Y 轴设为对数刻度 (log)")
        elif any(k in low for k in ("线性坐标", "线性刻度", "linear")):
            if any(k in low for k in ("x轴", "x 轴", "横轴", "linear x", "xscale")):
                for ai in ax_indices:
                    updated.axes[ai].xscale = "linear"
                changes.append("X 轴设为线性刻度")
            else:
                for ai in ax_indices:
                    updated.axes[ai].yscale = "linear"
                changes.append("Y 轴设为线性刻度")

        m_lim = re.search(
            r"(x|y|横|纵)\s*(?:轴)?\s*(?:范围|区间|lim)\s*(?:改为|改成|设为|为|:|=)?\s*[\[\(]?\s*(-?\d+(?:\.\d+)?)\s*(?:到|~|,|，|-|至|\s)\s*(-?\d+(?:\.\d+)?)\s*[\]\)]?",
            clause,
            flags=re.IGNORECASE,
        )
        if m_lim:
            axis_k = m_lim.group(1).lower()
            lo_v, hi_v = float(m_lim.group(2)), float(m_lim.group(3))
            if hi_v > lo_v:
                for ai in ax_indices:
                    if axis_k in {"x", "横"}:
                        updated.axes[ai].xlim = (lo_v, hi_v)
                    else:
                        updated.axes[ai].ylim = (lo_v, hi_v)
                changes.append(f"{'X' if axis_k in {'x', '横'} else 'Y'} 轴范围 → [{lo_v:g}, {hi_v:g}]")

        # 7. Grid / Spines / Ticks
        if any(k in low for k in ("网格", "grid")):
            off = any(w in low for w in ("关", "去", "隐", "无", "off", "hide", "remove", "no "))
            updated.style.grid = not off
            for ai in ax_indices:
                updated.axes[ai].grid = not off
            changes.append("关闭网格" if off else "开启主网格")

        if any(k in low for k in ("边框", "spine", "框线")) and "图例" not in clause:
            if any(w in low for w in ("去", "隐藏", "无", "开放", "nature", "off", "remove")):
                updated.style.spine_top = False
                updated.style.spine_right = False
                updated.style.tick_top = False
                updated.style.tick_right = False
                changes.append("去掉上方和右侧边框 (Nature 开放框)")
            else:
                updated.style.spine_top = True
                updated.style.spine_right = True
                updated.style.tick_top = True
                updated.style.tick_right = True
                changes.append("启用完整四边框 (IEEE 封闭框)")

        if "次刻度" in clause or "minor" in low:
            off = any(w in low for w in ("关", "去", "隐", "off", "no"))
            updated.style.minor_ticks = not off
            changes.append("关闭次刻度" if off else "开启次刻度")
        if "刻度朝外" in clause or "ticks out" in low:
            updated.style.tick_direction = "out"
            changes.append("刻度方向 → 朝外 (out)")
        elif "刻度朝内" in clause or "ticks in" in low:
            updated.style.tick_direction = "in"
            changes.append("刻度方向 → 朝内 (in)")

        # 8. Legend Controls
        if any(k in low for k in ("图例", "legend")) and "字号" not in clause:
            if any(w in low for w in ("总图例", "共享图例", "global legend")):
                off = any(w in low for w in ("关", "去", "取消", "off"))
                updated.layout.global_legend = not off
                if "底" in clause or "下" in clause or "bottom" in low:
                    updated.layout.global_legend_loc = "bottom"
                elif "顶" in clause or "上" in clause or "top" in low:
                    updated.layout.global_legend_loc = "top"
                changes.append("关闭全局总图例" if off else f"开启全局总图例 ({updated.layout.global_legend_loc})")
            elif any(w in low for w in ("隐藏", "去掉图例", "关闭图例", "hide legend", "no legend")):
                for ai in ax_indices:
                    updated.axes[ai].legend.visible = False
                changes.append("隐藏图例")
            elif any(w in low for w in ("去掉图例框", "图例无边框", "去掉图例边框", "frameon=false")):
                updated.style.legend_frameon = False
                for ai in ax_indices:
                    updated.axes[ai].legend.frameon = False
                changes.append("去掉图例边框")
            else:
                loc_map = [
                    (("右上", "upper right"), "upper right"),
                    (("左上", "upper left"), "upper left"),
                    (("左下", "lower left"), "lower left"),
                    (("右下", "lower right"), "lower right"),
                    (("顶部居中", "上中", "upper center"), "upper center"),
                    (("底部居中", "下中", "lower center"), "lower center"),
                    (("自动", "best"), "best"),
                ]
                for keys, loc_val in loc_map:
                    if any(k in low for k in keys):
                        for ai in ax_indices:
                            updated.axes[ai].legend.visible = True
                            updated.axes[ai].legend.loc = loc_val
                            updated.axes[ai].legend.bbox_to_anchor = None
                        changes.append(f"图例位置 → {loc_val}")
                        break
                m_nc = re.search(r"([1-6一二两三四五六])\s*列|ncol\s*=?\s*([1-6])", clause, flags=re.IGNORECASE)
                if m_nc:
                    tok = m_nc.group(1) or m_nc.group(2)
                    nc = _parse_cn_int(tok, 1)
                    for ai in ax_indices:
                        updated.axes[ai].legend.ncol = nc
                    updated.layout.global_legend_ncol = nc
                    changes.append(f"图例列数 → {nc}")
                elif any(w in low for w in ("显示图例", "show legend")):
                    for ai in ax_indices:
                        updated.axes[ai].legend.visible = True
                    changes.append("显示图例")

        # 9. Reference Line Add / Clear
        if any(k in low for k in ("参考线", "阈值线", "基线", "axhline", "axvline", "refline")):
            if any(w in low for w in ("清除", "删除", "去掉", "remove", "clear")):
                for ai in ax_indices:
                    updated.axes[ai].reference_lines.clear()
                changes.append("已清除参考线")
            else:
                m_val = re.search(r"(x|y)?\s*=\s*(-?\d+(?:\.\d+)?)|(-?\d+(?:\.\d+)?)", clause, flags=re.IGNORECASE)
                if m_val:
                    axis_hint = (m_val.group(1) or "").lower()
                    val = float(m_val.group(2) or m_val.group(3))
                    orient = "v" if (axis_hint == "x" or "垂直" in clause or "竖" in clause or "axvline" in low) else "h"
                    col = _detect_color(clause) or "#D62728"
                    ls = ":" if "点线" in clause else ("-." if "点划" in clause else ("-" if "实线" in clause else "--"))
                    lbl = _extract_quoted_or_tail(clause, [r"['\"“]([^'\"”]+)['\"”]"]) or f"{'x' if orient == 'v' else 'y'}={val:g}"
                    for ai in ax_indices:
                        updated.axes[ai].reference_lines.append(
                            ReferenceLineSpec(orientation=orient, value=val, label=lbl, color=col, linestyle=ls, linewidth=1.15)
                        )
                    axis_sym = "x" if orient == "v" else "y"
                    changes.append(f"添加{'垂直' if orient == 'v' else '水平'}参考线 {axis_sym}={val:g}")

        # 10. Annotation Add / Clear
        if any(k in low for k in ("注释", "标注", "文字", "annotation", "annotate", "callout")) and "坐标轴" not in clause:
            if any(w in low for w in ("清除", "删除", "去掉", "remove", "clear")):
                for ai in ax_indices:
                    updated.axes[ai].annotations.clear()
                changes.append("已清除画布注释")
            else:
                ann_txt = _extract_quoted_or_tail(
                    clause,
                    [
                        r"['\"“]([^'\"”]+)['\"”]",
                        r"(?:注释|标注|文字|annotation|annotate)\s*(?:为|内容|:|=)?\s*([^\s,，;；(（]+)",
                    ],
                )
                if ann_txt:
                    m_xy = re.search(r"[\(（]\s*(-?\d+(?:\.\d+)?)\s*[,，]\s*(-?\d+(?:\.\d+)?)\s*[\)）]", clause)
                    if m_xy:
                        xy = (float(m_xy.group(1)), float(m_xy.group(2)))
                        coords = "axes" if (0.0 <= xy[0] <= 1.0 and 0.0 <= xy[1] <= 1.0) else "data"
                    else:
                        xy = (0.55, 0.78)
                        coords = "axes"
                    use_arrow = any(w in low for w in ("箭头", "指向", "arrow"))
                    use_box = any(w in low for w in ("框", "卡片", "box")) or True
                    col = _detect_color(clause)
                    for ai in ax_indices:
                        next_id = f"ann{len(updated.axes[ai].annotations) + 1}"
                        xytext = (min(0.88, xy[0] + 0.14), min(0.9, xy[1] + 0.12)) if (use_arrow and coords == "axes") else None
                        updated.axes[ai].annotations.append(
                            AnnotationSpec(
                                id=next_id,
                                text=ann_txt,
                                xy=xy,
                                xytext=xytext,
                                coords=coords,  # type: ignore[arg-type]
                                color=col,
                                arrow=use_arrow,
                                box=use_box,
                            )
                        )
                    changes.append(f"添加注释 {ann_txt!r} (可画布直拖/双击编辑)")

        # 11. Inset toggle
        if any(k in low for k in ("放大图", "局部放大", "放大框", "inset")):
            off = any(w in low for w in ("关", "去", "隐", "删", "remove", "hide", "off"))
            for ai in ax_indices:
                if off:
                    for ins in updated.axes[ai].insets:
                        ins.enabled = False
                else:
                    if not updated.axes[ai].insets:
                        updated.axes[ai].insets.append(InsetSpec(id="inset1", enabled=True))
                    else:
                        updated.axes[ai].insets[0].enabled = True
            changes.append("关闭局部放大图" if off else "开启局部放大图 (画布可直拖位置)")

        # 12. Highlight / Style specific Series (color, linewidth, linestyle, marker, alpha)
        series_cue = any(
            k in low
            for k in (
                "曲线",
                "系列",
                "折线",
                "突出",
                "强调",
                "加粗",
                "变细",
                "线宽",
                "虚线",
                "实线",
                "点划线",
                "点线",
                "标点",
                "marker",
                "linewidth",
                "透明度",
                "半透明",
                "alpha",
                "highlight",
                "颜色",
                "改成红",
                "改成蓝",
                "改成绿",
                "改成橙",
                "改成紫",
                "改成黑",
            )
        )
        if series_cue and "参考线" not in clause and "注释" not in clause and "标注" not in clause:
            targets = _resolve_target_series(updated, clause, ax_indices, active_ax, active_series)
            if targets:
                col = _detect_color(clause)
                s_changed = False
                if any(w in low for w in ("突出", "强调", "highlight")):
                    target_set = set(targets)
                    for ai, si in targets:
                        s = updated.axes[ai].series[si]
                        s.style.linewidth = max(2.4, (s.style.linewidth or updated.style.line_width) + 0.8)
                        s.style.alpha = 1.0
                        s.style.zorder = 12
                        if col:
                            s.style.color = col
                    for ai in {a for a, _ in targets}:
                        for si, s in enumerate(updated.axes[ai].series):
                            if (ai, si) not in target_set:
                                s.style.alpha = min(s.style.alpha or 1.0, 0.72)
                    changes.append(f"突出显示 {len(targets)} 条目标曲线")
                    s_changed = True
                elif col:
                    for ai, si in targets:
                        updated.axes[ai].series[si].style.color = col
                    changes.append(f"目标系列颜色 → {col}")
                    s_changed = True

                m_lw = re.search(r"(?:线宽|linewidth|lw)\s*(?:改为|改成|设为|=|:|\s)?\s*(\d+(?:\.\d+)?)", low)
                if m_lw:
                    lw = max(0.3, min(6.0, float(m_lw.group(1))))
                    for ai, si in targets:
                        updated.axes[ai].series[si].style.linewidth = lw
                    changes.append(f"目标系列线宽 → {lw:g}")
                    s_changed = True
                elif "加粗" in clause or "粗一点" in clause:
                    for ai, si in targets:
                        cur = updated.axes[ai].series[si].style.linewidth or updated.style.line_width
                        updated.axes[ai].series[si].style.linewidth = min(6.0, round(cur + 0.7, 2))
                    changes.append("目标系列加粗")
                    s_changed = True
                elif "变细" in clause or "细一点" in clause:
                    for ai, si in targets:
                        cur = updated.axes[ai].series[si].style.linewidth or updated.style.line_width
                        updated.axes[ai].series[si].style.linewidth = max(0.4, round(cur - 0.4, 2))
                    changes.append("目标系列变细")
                    s_changed = True

                for ls_kw, ls_val in (("点划线", "-."), ("虚线", "--"), ("点线", ":"), ("实线", "-"), ("dashed", "--"), ("solid", "-"), ("dotted", ":")):
                    if ls_kw in low:
                        for ai, si in targets:
                            updated.axes[ai].series[si].style.linestyle = ls_val
                        changes.append(f"目标系列线型 → {ls_val}")
                        s_changed = True
                        break

                if any(w in low for w in ("去掉标点", "不要标点", "无标点", "no marker")):
                    for ai, si in targets:
                        updated.axes[ai].series[si].style.marker = ""
                    changes.append("隐藏目标系列标点")
                    s_changed = True
                else:
                    for mk_kw, mk_val in (("圆点", "o"), ("圆形", "o"), ("方块", "s"), ("方形", "s"), ("三角", "^"), ("菱形", "D"), ("星号", "*")):
                        if mk_kw in clause:
                            for ai, si in targets:
                                updated.axes[ai].series[si].style.marker = mk_val
                            changes.append(f"目标系列标点 → {mk_val}")
                            s_changed = True
                            break

                m_al = re.search(r"(?:透明度|alpha)\s*(?:改为|改成|设为|=|:|\s)?\s*(0?\.\d+|1(?:\.0)?)", low)
                if m_al:
                    al = max(0.05, min(1.0, float(m_al.group(1))))
                    for ai, si in targets:
                        updated.axes[ai].series[si].style.alpha = al
                    changes.append(f"目标系列透明度 → {al:g}")
                    s_changed = True
                elif "半透明" in clause:
                    for ai, si in targets:
                        updated.axes[ai].series[si].style.alpha = 0.5
                    changes.append("目标系列设为半透明 (0.5)")
                    s_changed = True
                _ = s_changed

    if not changes:
        return None

    updated.touch()
    return AIEditResult(
        ok=True,
        spec=updated,
        summary="；".join(dict.fromkeys(changes)),
        backend_used="local",
        changes=list(dict.fromkeys(changes)),
    )


# ---------------------------------------------------------------------------
# Tier 2: Real Local CLI Agents (Codex CLI / Claude Code CLI) & OpenAI API
# ---------------------------------------------------------------------------

def _compact_spec_for_llm(spec: PlotSpec, active_ax: int = 0, active_series: int = 0) -> Dict[str, Any]:
    """Create a token-compact, data-safe summary of PlotSpec (omits large inline raw arrays!)."""
    d = spec.model_dump(mode="json")
    compact_ds: Dict[str, Any] = {}
    for k, ds in d.get("data_sources", {}).items():
        compact_ds[k] = {
            "kind": ds.get("kind"),
            "path": ds.get("path"),
            "columns": list((ds.get("columns") or {}).keys()),
            "matrices": list((ds.get("matrices") or {}).keys()),
        }
    d["data_sources"] = compact_ds
    d["_ui_selection"] = {"active_ax_index": active_ax, "active_series_index": active_series}
    return d


def _build_llm_prompt(spec: PlotSpec, instruction: str, active_ax: int, active_series: int) -> str:
    compact = _compact_spec_for_llm(spec, active_ax=active_ax, active_series=active_series)
    return (
        "You are PubFig Studio's embedded scientific plotting AI copilot.\n"
        "Translate the user's plotting edit request into a SINGLE valid JSON object matching this exact schema:\n"
        '{\n'
        '  "summary": "one short Chinese summary of edits made",\n'
        '  "set_fields": { "dotted.path": value },\n'
        '  "operations": [ {"op": "...", ...} ]\n'
        '}\n\n'
        "Rules:\n"
        "1. Output ONLY raw JSON (no markdown fences, no commentary).\n"
        "2. NEVER modify `data_sources` or invent/alter numerical data.\n"
        "3. Allowed operations: set, set_theme, set_palette, set_size_preset, update_series, add_inset, add_annotation, add_refline.\n"
        f"4. Available themes: {', '.join(THEME_DESCRIPTIONS.keys())}\n"
        f"5. Available palettes: {', '.join(PALETTES.keys())}\n"
        f"6. Available size presets: {', '.join(FIGURE_SIZE_PRESETS.keys())}\n"
        "7. When writing Chinese labels/titles/annotations with math symbols, ALWAYS keep Chinese characters OUTSIDE $...$ (e.g. '海面粗糙度 $\\sigma_h$ (m)'), never inside $...$.\n\n"
        f"Current PlotSpec:\n{json.dumps(compact, ensure_ascii=False)}\n\n"
        f"User instruction: {instruction}\n"
    )


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    txt = (raw_text or "").strip()
    if "```" in txt:
        m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", txt, flags=re.DOTALL | re.IGNORECASE)
        if m:
            txt = m.group(1).strip()
    start = txt.find("{")
    end = txt.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"AI 未返回合法 JSON 补丁：{txt[:240]}")
    return json.loads(txt[start : end + 1])


def _apply_safe_llm_patch(before: PlotSpec, payload: Dict[str, Any]) -> Tuple[PlotSpec, str]:
    set_fields = payload.get("set_fields") or {}
    operations = payload.get("operations") or []
    # Hard safety rail: strip any attempt to mutate data_sources!
    safe_fields = {k: v for k, v in set_fields.items() if not str(k).startswith("data_sources")}
    safe_ops = [
        op
        for op in operations
        if not (op.get("op") == "set" and str(op.get("path", "")).startswith("data_sources"))
    ]
    after = apply_patch(before, set_fields=safe_fields, operations=safe_ops)
    # Guarantee original data_sources are preserved verbatim
    after.data_sources = {k: v.model_copy(deep=True) for k, v in before.data_sources.items()}
    summary = str(payload.get("summary") or "AI 已应用样式与布局修改").strip()
    return after, summary


def _call_codex_cli(
    prompt_text: str,
    timeout_s: int = 75,
    cwd: Optional[str] = None,
    session_id: Optional[str] = None,
    resume_last: bool = False,
) -> str:
    exe = shutil.which("codex")
    if not exe:
        raise RuntimeError("未检测到本机 Codex CLI (`codex`)")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    tmp_out = Path(tempfile.gettempdir()) / f"pubfig_codex_last_{os.getpid()}.txt"
    run_cwd = cwd if (cwd and Path(cwd).exists()) else None
    try:
        # Deep session resume: continue the EXACT Codex thread that launched PubFig!
        if session_id or resume_last:
            cmd = [exe, "exec", "resume", "--skip-git-repo-check", "-o", str(tmp_out)]
            if session_id:
                cmd.append(session_id)
            else:
                cmd.append("--last")
            cmd.append("-")
            proc = subprocess.run(
                cmd,
                input=prompt_text,
                cwd=run_cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_s,
                creationflags=creationflags,
            )
            if proc.returncode == 0:
                if tmp_out.exists():
                    txt = tmp_out.read_text(encoding="utf-8", errors="replace").strip()
                    if txt:
                        return txt
                if proc.stdout.strip():
                    return proc.stdout

        # Clean read-only fallback when no prior resumable session exists in cwd
        cmd_fresh = [
            exe,
            "exec",
            "--skip-git-repo-check",
            "--ephemeral",
            "-s",
            "read-only",
            "--color",
            "never",
            "-o",
            str(tmp_out),
            "-",
        ]
        proc = subprocess.run(
            cmd_fresh,
            input=prompt_text,
            cwd=run_cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            creationflags=creationflags,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Codex CLI 返回非零退出码 ({proc.returncode}): {(proc.stderr or proc.stdout)[:300]}")
        if tmp_out.exists():
            txt = tmp_out.read_text(encoding="utf-8", errors="replace").strip()
            if txt:
                return txt
        return proc.stdout
    finally:
        try:
            if tmp_out.exists():
                tmp_out.unlink()
        except OSError:
            pass


def _call_claude_cli(
    prompt_text: str,
    timeout_s: int = 75,
    cwd: Optional[str] = None,
    session_id: Optional[str] = None,
    continue_last: bool = False,
) -> str:
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("未检测到本机 Claude Code CLI (`claude`)")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    run_cwd = cwd if (cwd and Path(cwd).exists()) else None
    if session_id or continue_last:
        cmd = [exe, "-p", "--tools", "", "--output-format", "text"]
        if session_id:
            cmd.extend(["--resume", session_id])
        else:
            cmd.append("--continue")
        proc = subprocess.run(
            cmd,
            input=prompt_text,
            cwd=run_cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            creationflags=creationflags,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout

    proc = subprocess.run(
        [exe, "-p", "--tools", "", "--output-format", "text"],
        input=prompt_text,
        cwd=run_cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
        creationflags=creationflags,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Claude Code CLI 返回非零退出码 ({proc.returncode}): {(proc.stderr or proc.stdout)[:300]}")
    return proc.stdout


def _resolve_api_provider_config() -> Tuple[str, str, str, str]:
    """Pair each provider's API_KEY strictly with its own BASE_URL and MODEL (never cross-wire DeepSeek key with OpenAI URL!)."""
    if os.environ.get("PUBFIG_AI_API_KEY"):
        key = os.environ["PUBFIG_AI_API_KEY"]
        base = (os.environ.get("PUBFIG_AI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        model = os.environ.get("PUBFIG_AI_MODEL") or "gpt-4o-mini"
        return ("PubFig API", key, base, model)
    if os.environ.get("OPENAI_API_KEY"):
        key = os.environ["OPENAI_API_KEY"]
        base = (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        model = os.environ.get("PUBFIG_AI_MODEL") or os.environ.get("OPENAI_MODEL") or "gpt-4o-mini"
        return ("OpenAI API", key, base, model)
    if os.environ.get("DEEPSEEK_API_KEY"):
        key = os.environ["DEEPSEEK_API_KEY"]
        base = (os.environ.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com/v1").rstrip("/")
        model = os.environ.get("DEEPSEEK_MODEL") or os.environ.get("PUBFIG_AI_MODEL") or "deepseek-chat"
        return ("DeepSeek API", key, base, model)
    raise RuntimeError("未设置环境变量 PUBFIG_AI_API_KEY / OPENAI_API_KEY / DEEPSEEK_API_KEY")


def _call_openai_compat_api(prompt_text: str, timeout_s: int = 45) -> Tuple[str, str]:
    provider_name, api_key, base_url, model = _resolve_api_provider_config()
    if base_url.endswith("/chat/completions"):
        endpoint = base_url
    elif base_url.endswith("/v1") or "/v1/" in base_url:
        endpoint = f"{base_url}/chat/completions"
    else:
        endpoint = f"{base_url}/v1/chat/completions"

    body = json.dumps(
        {
            "model": model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": "Output ONLY valid JSON matching the requested PubFig patch schema."},
                {"role": "user", "content": prompt_text},
            ],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data["choices"][0]["message"]["content"]), provider_name
    except urllib.error.URLError as exc:
        raise RuntimeError(f"{provider_name} 请求失败: {exc}") from exc


def run_ai_edit(
    spec: PlotSpec,
    instruction: str,
    backend: str = "smart_host",
    active_ax: int = 0,
    active_series: int = 0,
    host: Optional[HostContext] = None,
    spec_path: Optional[Path] = None,
) -> AIEditResult:
    """Execute a natural-language edit on PlotSpec using host-aware routing with automatic multi-backend fallback."""
    text = (instruction or "").strip()
    if not text:
        return AIEditResult(ok=False, error="请输入修改指令")

    active_host = host or HostContext()

    # 1. Try instant offline semantic engine first in 'local', 'auto', or 'smart_host' mode
    if backend in {"local", "auto", "smart_host"}:
        local_res = try_local_ai_edit(spec, text, active_ax=active_ax, active_series=active_series)
        if local_res is not None:
            if active_host.agent != "terminal":
                local_res.backend_used = f"极速本地 · 已同步{active_host.label}"
            return local_res
        if backend == "local":
            return AIEditResult(
                ok=False,
                backend_used="local",
                error="本地极速引擎暂未识别该复杂指令，请切换到「智能联动」或「全程宿主 AI」模式",
            )

    # 2. Interactive IDE host in explicit host_direct mode -> MCP Bridge queue
    if backend == "host_direct" and active_host.agent in {"antigravity", "cursor"}:
        req = enqueue_gui_request(
            instruction=text,
            spec_path=str(spec_path) if spec_path else None,
            host=active_host,
            active_ax=active_ax,
            active_series=active_series,
        )
        return AIEditResult(
            ok=True,
            spec=None,
            backend_used=f"{active_host.label} 联动桥",
            summary=f"已推送指令 #{req['id']} 给 {active_host.label}（MCP 可通过 pubfig_get_gui_requests 实时接单）",
            queued_request_id=req["id"],
        )

    # 3. Build ordered candidate chain ("谁调的优先用谁"，并在单后端 401/超时时自动降级回退)
    has_api = bool(
        os.environ.get("PUBFIG_AI_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or os.environ.get("DEEPSEEK_API_KEY")
    )
    has_codex = bool(shutil.which("codex"))
    has_claude = bool(shutil.which("claude"))

    candidates: List[Tuple[str, bool]] = []  # (backend_name, resume_host_session)
    if backend in {"codex", "claude", "api"}:
        candidates.append((backend, backend == active_host.agent))
    else:
        if active_host.agent == "codex" and has_codex:
            candidates.append(("codex", True))
        elif active_host.agent == "claude" and has_claude:
            candidates.append(("claude", True))
        if has_api:
            candidates.append(("api", False))
        if has_codex and all(c[0] != "codex" for c in candidates):
            candidates.append(("codex", active_host.agent == "codex"))
        if has_claude and all(c[0] != "claude" for c in candidates):
            candidates.append(("claude", active_host.agent == "claude"))

    if not candidates:
        return AIEditResult(
            ok=False,
            backend_used=backend,
            error="未检测到可用的 Codex / Claude CLI 或 API Key。",
        )

    prompt_text = _build_llm_prompt(spec, text, active_ax=active_ax, active_series=active_series)
    errors: List[str] = []
    for chosen, resume_host_session in candidates:
        try:
            if chosen == "codex":
                raw_out = _call_codex_cli(
                    prompt_text,
                    cwd=active_host.cwd or (str(spec_path.parent) if spec_path else None),
                    session_id=active_host.session_id if resume_host_session else None,
                    resume_last=resume_host_session and not active_host.session_id,
                )
                tag = "Codex 续接原对话" if resume_host_session else "Codex CLI"
            elif chosen == "claude":
                raw_out = _call_claude_cli(
                    prompt_text,
                    cwd=active_host.cwd or (str(spec_path.parent) if spec_path else None),
                    session_id=active_host.session_id if resume_host_session else None,
                    continue_last=resume_host_session and not active_host.session_id,
                )
                tag = "Claude 续接原对话" if resume_host_session else "Claude CLI"
            elif chosen == "api":
                raw_out, provider_name = _call_openai_compat_api(prompt_text)
                tag = provider_name
            else:
                continue

            payload = _extract_json_object(raw_out)
            patched, summary = _apply_safe_llm_patch(spec, payload)
            return AIEditResult(ok=True, spec=patched, summary=summary, backend_used=tag, changes=[summary])
        except Exception as exc:
            errors.append(f"{chosen}: {exc}")
            # Explicit single backend requested -> don't silently jump to another backend
            if backend in {"codex", "claude", "api"}:
                return AIEditResult(ok=False, backend_used=chosen, error=str(exc))

    return AIEditResult(ok=False, backend_used=candidates[-1][0], error="；".join(errors))
