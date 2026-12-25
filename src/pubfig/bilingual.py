"""Lossless bilingual (EN <-> ZH) figure text engine with $LaTeX$ math preservation and AI/offline translation."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Literal, Optional, Tuple

from .host_bridge import HostContext
from .schema import PlotSpec

LangCode = Literal["en", "zh"]

_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")
_MATH_SPLIT_RE = re.compile(r"(\$[^$]+\$)")

# Curated scientific / IEEE / signal processing / underwater acoustics bilingual glossary (longest match first)
_EN_TO_ZH: List[Tuple[str, str]] = [
    ("Seabed & Sea State", "海底与海况"),
    ("BELLHOP SSP Mismatch (MC)", "BELLHOP 声速剖面失配 (MC)"),
    ("SSP Mismatch", "声速剖面失配"),
    ("Horizontal INS Drift", "水平惯导漂移"),
    ("Surface Roughness", "海面粗糙度"),
    ("SSP Perturbation", "声速剖面扰动"),
    ("Blind MC Depth RMSE", "盲测蒙特卡洛深度 RMSE"),
    ("Depth RMSE", "深度 RMSE"),
    ("INS Drift", "惯导漂移"),
    ("Proposed (Soft)", "本文方法 (软约束)"),
    ("Proposed (Hard)", "本文方法 (硬约束)"),
    ("Proposed", "本文方法"),
    ("Baseline", "基线方法"),
    ("Static-WF", "静态波前 (Static-WF)"),
    ("3D-Iso", "三维等声速 (3D-Iso)"),
    ("tighter", "更紧致"),
    ("gain", "增益"),
    ("Bit Error Rate", "误码率"),
    ("Signal-to-Noise Ratio", "信噪比"),
    ("Mean Squared Error", "均方误差"),
    ("Root Mean Squared Error", "均方根误差"),
    ("Cumulative Distribution Function", "累积分布函数"),
    ("Probability Density", "概率密度"),
    ("Convergence", "收敛曲线"),
    ("Robustness", "鲁棒性"),
    ("Comparison", "性能对比"),
    ("Performance", "性能"),
    ("Threshold", "阈值"),
    ("Iteration", "迭代次数"),
    ("Epochs", "训练轮次"),
    ("Epoch", "轮次"),
    ("Frequency", "频率"),
    ("Amplitude", "幅度"),
    ("Phase", "相位"),
    ("Range", "距离"),
    ("Depth", "深度"),
    ("Time", "时间"),
    ("Error", "误差"),
    ("Loss", "损失"),
    ("Accuracy", "准确率"),
    ("Throughput", "吞吐量"),
    ("Latency", "时延"),
    ("Power", "功率"),
    ("Temperature", "温度"),
    ("Velocity", "速度"),
    ("Pressure", "声压"),
    ("Density", "密度"),
    ("Normalized", "归一化"),
    ("Average", "平均"),
    ("Optimal", "最优"),
    ("Soft", "软约束"),
    ("Hard", "硬约束"),
    ("Method", "方法"),
    ("Model", "模型"),
    ("Sample", "样本"),
    ("Count", "计数"),
    ("Value", "数值"),
]

_ZH_TO_EN: List[Tuple[str, str]] = [(zh, en) for en, zh in _EN_TO_ZH]
_ZH_TO_EN.sort(key=lambda pair: len(pair[0]), reverse=True)
_EN_TO_ZH.sort(key=lambda pair: len(pair[0]), reverse=True)


def detect_spec_language(spec: PlotSpec) -> LangCode:
    """Detect whether the figure's current visible texts are predominantly Chinese or English."""
    samples: List[str] = [spec.layout.suptitle]
    for ax in spec.axes:
        samples.extend([ax.title, ax.xlabel, ax.ylabel, ax.ylabel_right, ax.zlabel])
        samples.extend(s.label for s in ax.series)
        samples.extend(a.text for a in ax.annotations)
    joined = " ".join(x for x in samples if x)
    cjk_count = len(_CJK_RE.findall(joined))
    return "zh" if cjk_count >= 2 else "en"


def extract_text_bundle(spec: PlotSpec) -> Dict[str, Any]:
    """Snapshot all user-facing textual fields of a PlotSpec without touching any numerical data or layout."""
    axes_texts: List[Dict[str, Any]] = []
    for ax in spec.axes:
        axes_texts.append(
            {
                "id": ax.id,
                "title": ax.title,
                "xlabel": ax.xlabel,
                "ylabel": ax.ylabel,
                "ylabel_right": ax.ylabel_right,
                "zlabel": ax.zlabel,
                "legend_title": ax.legend.title,
                "series_labels": [s.label for s in ax.series],
                "annotations": [a.text for a in ax.annotations],
                "refline_labels": [r.label for r in ax.reference_lines],
            }
        )
    return {
        "meta_title": spec.meta.title,
        "suptitle": spec.layout.suptitle,
        "axes": axes_texts,
    }


def apply_text_bundle(spec: PlotSpec, bundle: Dict[str, Any], target_lang: LangCode) -> PlotSpec:
    """Apply a language text bundle onto a deep copy of PlotSpec (zero numerical data mutation!)."""
    out = spec.model_copy(deep=True)
    if "meta_title" in bundle and isinstance(bundle["meta_title"], str):
        out.meta.title = bundle["meta_title"]
    if "suptitle" in bundle and isinstance(bundle["suptitle"], str):
        out.layout.suptitle = bundle["suptitle"]

    ax_bundles = bundle.get("axes") or []
    for idx, ax in enumerate(out.axes):
        if idx >= len(ax_bundles) or not isinstance(ax_bundles[idx], dict):
            continue
        ab = ax_bundles[idx]
        for fld in ("title", "xlabel", "ylabel", "ylabel_right", "zlabel"):
            if fld in ab and isinstance(ab[fld], str):
                setattr(ax, fld, ab[fld])
        if "legend_title" in ab and isinstance(ab["legend_title"], str):
            ax.legend.title = ab["legend_title"]
        s_labels = ab.get("series_labels") or []
        for s_i, s in enumerate(ax.series):
            if s_i < len(s_labels) and isinstance(s_labels[s_i], str):
                s.label = s_labels[s_i]
        anns = ab.get("annotations") or []
        for a_i, ann in enumerate(ax.annotations):
            if a_i < len(anns) and isinstance(anns[a_i], str):
                ann.text = anns[a_i]
        rls = ab.get("refline_labels") or []
        for r_i, rl in enumerate(ax.reference_lines):
            if r_i < len(rls) and isinstance(rls[r_i], str):
                rl.label = rls[r_i]

    out.text_lang = target_lang
    out.touch()
    return out


def _translate_single_text_offline(text: str, target_lang: LangCode) -> str:
    if not text or not text.strip():
        return text
    parts = _MATH_SPLIT_RE.split(text)
    pairs = _EN_TO_ZH if target_lang == "zh" else _ZH_TO_EN
    out_parts: List[str] = []
    for seg in parts:
        if not seg:
            continue
        if seg.startswith("$") and seg.endswith("$"):
            # Preserve LaTeX math segments verbatim!
            out_parts.append(seg)
            continue
        res = seg
        for src, dst in pairs:
            if target_lang == "zh" and src.isascii():
                res = re.sub(rf"(?<!\w){re.escape(src)}(?!\w)", dst, res, flags=re.IGNORECASE)
            else:
                res = res.replace(src, dst)
        out_parts.append(res)
    return "".join(out_parts)


def offline_translate_bundle(bundle: Dict[str, Any], target_lang: LangCode) -> Dict[str, Any]:
    """Fast offline scientific glossary translation preserving all $LaTeX$ math expressions intact."""
    t = lambda s: _translate_single_text_offline(s, target_lang) if isinstance(s, str) else s
    out_axes = []
    for ab in bundle.get("axes") or []:
        out_axes.append(
            {
                "id": ab.get("id", ""),
                "title": t(ab.get("title", "")),
                "xlabel": t(ab.get("xlabel", "")),
                "ylabel": t(ab.get("ylabel", "")),
                "ylabel_right": t(ab.get("ylabel_right", "")),
                "zlabel": t(ab.get("zlabel", "")),
                "legend_title": t(ab.get("legend_title", "")),
                "series_labels": [t(x) for x in (ab.get("series_labels") or [])],
                "annotations": [t(x) for x in (ab.get("annotations") or [])],
                "refline_labels": [t(x) for x in (ab.get("refline_labels") or [])],
            }
        )
    return {
        "meta_title": t(bundle.get("meta_title", "")),
        "suptitle": t(bundle.get("suptitle", "")),
        "axes": out_axes,
    }


def _sanitize_math_cjk(text: str) -> str:
    """Keep CJK characters outside $...$ blocks if an LLM accidentally wrapped Chinese inside math mode."""
    if not text or "$" not in text or not _CJK_RE.search(text):
        return text
    # Convert $\text{中文}$ -> 中文 cleanly
    cleaned = re.sub(r"\\(?:text|mathrm)\{([^}]*[\u3400-\u9fff]+[^}]*)\}", r"$\1$", text)
    # Remove redundant empty $$
    return cleaned.replace("$$", "").strip()


def _sanitize_bundle(bundle: Dict[str, Any]) -> Dict[str, Any]:
    s = lambda x: _sanitize_math_cjk(x) if isinstance(x, str) else x
    out_axes = []
    for ab in bundle.get("axes") or []:
        out_axes.append(
            {
                "id": ab.get("id", ""),
                "title": s(ab.get("title", "")),
                "xlabel": s(ab.get("xlabel", "")),
                "ylabel": s(ab.get("ylabel", "")),
                "ylabel_right": s(ab.get("ylabel_right", "")),
                "zlabel": s(ab.get("zlabel", "")),
                "legend_title": s(ab.get("legend_title", "")),
                "series_labels": [s(x) for x in (ab.get("series_labels") or [])],
                "annotations": [s(x) for x in (ab.get("annotations") or [])],
                "refline_labels": [s(x) for x in (ab.get("refline_labels") or [])],
            }
        )
    return {
        "meta_title": s(bundle.get("meta_title", "")),
        "suptitle": s(bundle.get("suptitle", "")),
        "axes": out_axes,
    }


def translate_bundle_with_ai(
    bundle: Dict[str, Any],
    target_lang: LangCode,
    host: Optional[HostContext] = None,
    backend: str = "smart_host",
) -> Tuple[Dict[str, Any], str]:
    """Translate a compact text bundle via available AI backend (DeepSeek/OpenAI/Codex/Claude) with offline fallback."""
    if backend == "local":
        return offline_translate_bundle(bundle, target_lang), "本地学术词库"

    from .ai_copilot import _call_claude_cli, _call_codex_cli, _call_openai_compat_api, _extract_json_object
    import os
    import shutil

    lang_desc = "concise publication-grade Simplified Chinese (中文顶刊/学位论文标准术语)" if target_lang == "zh" else "concise publication-grade IEEE/Nature English"
    prompt = (
        f"Translate ALL textual strings in this scientific figure JSON bundle into {lang_desc}.\n"
        "Strict rules:\n"
        "1. Return ONLY a valid JSON object with the EXACT SAME structure and keys.\n"
        "2. Preserve EVERY $...$ LaTeX math expression and numeric unit verbatim (e.g. $\\sigma_h$, (m), (dB), RMSE, SNR, MC).\n"
        "3. NEVER place Chinese characters inside $...$ — keep Chinese outside $...$ (e.g. '海面粗糙度 $\\sigma_h$ (m)').\n"
        "4. Leave empty strings empty.\n\n"
        f"Input JSON:\n{json.dumps(bundle, ensure_ascii=False, indent=2)}\n"
    )

    has_api = bool(
        os.environ.get("PUBFIG_AI_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or os.environ.get("DEEPSEEK_API_KEY")
    )
    has_codex = bool(shutil.which("codex"))
    has_claude = bool(shutil.which("claude"))

    order: List[str] = []
    if backend in {"api", "codex", "claude"}:
        order.append(backend)
    else:
        if has_api:
            order.append("api")
        if host and host.agent == "codex" and has_codex:
            order.insert(0, "codex")
        elif host and host.agent == "claude" and has_claude:
            order.insert(0, "claude")
        if has_codex and "codex" not in order:
            order.append("codex")
        if has_claude and "claude" not in order:
            order.append("claude")

    for cand in order:
        try:
            if cand == "api":
                raw, prov = _call_openai_compat_api(prompt, timeout_s=30)
                tag = f"{prov} 翻译"
            elif cand == "codex":
                raw = _call_codex_cli(prompt, timeout_s=45, cwd=host.cwd if host else None)
                tag = "Codex 翻译"
            elif cand == "claude":
                raw = _call_claude_cli(prompt, timeout_s=45, cwd=host.cwd if host else None)
                tag = "Claude 翻译"
            else:
                continue
            parsed = _extract_json_object(raw)
            if isinstance(parsed, dict) and isinstance(parsed.get("axes"), list):
                return _sanitize_bundle(parsed), tag
        except Exception:
            continue

    return offline_translate_bundle(bundle, target_lang), "本地学术词库"


def switch_spec_language(
    spec: PlotSpec,
    target_lang: LangCode,
    use_ai: bool = True,
    force_retranslate: bool = False,
    host: Optional[HostContext] = None,
    backend: str = "smart_host",
) -> Tuple[PlotSpec, str, bool]:
    """Switch PlotSpec between English ('en') and Chinese ('zh') losslessly while caching both text layers.

    Returns (updated_spec, status_note, used_cache).
    """
    updated = spec.model_copy(deep=True)
    current_lang = detect_spec_language(updated)

    # Always snapshot the active language's latest edits before switching!
    updated.i18n_texts[current_lang] = extract_text_bundle(updated)

    if current_lang == target_lang and not force_retranslate:
        updated.text_lang = target_lang
        return updated, f"当前已是{'中文' if target_lang == 'zh' else '英文'}版", True

    if not force_retranslate and target_lang in updated.i18n_texts:
        cached = updated.i18n_texts[target_lang]
        switched = apply_text_bundle(updated, cached, target_lang)
        switched.i18n_texts = updated.i18n_texts
        if target_lang == "zh" and not switched.style.cjk_fallback:
            switched.style.cjk_fallback = "SimSun"
        return switched, f"已瞬切至缓存的{'中文' if target_lang == 'zh' else '英文'}版（双语已保留）", True

    # Need fresh translation from current_lang (or opposite cached snapshot if force_retranslate on same lang)
    src_lang: LangCode = "en" if target_lang == "zh" else "zh"
    src_bundle = updated.i18n_texts.get(src_lang) or extract_text_bundle(updated)
    if use_ai:
        translated, via = translate_bundle_with_ai(src_bundle, target_lang, host=host, backend=backend)
    else:
        translated, via = offline_translate_bundle(src_bundle, target_lang), "本地学术词库"

    updated.i18n_texts[target_lang] = translated
    switched = apply_text_bundle(updated, translated, target_lang)
    switched.i18n_texts = updated.i18n_texts
    if target_lang == "zh" and not switched.style.cjk_fallback:
        switched.style.cjk_fallback = "SimSun"
    return switched, f"已通过{via}生成{'中文' if target_lang == 'zh' else '英文'}版（原版已保留，可一键互切）", False
