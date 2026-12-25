"""Standalone zero-dependency pure Matplotlib Python code generator (100% parity with all 21 archetypes)."""

from __future__ import annotations

import pprint
import re
from pathlib import Path
from typing import Any, List, Optional, Union

from .data_loader import rebase_data_path
from .renderer import _resolve_series_visuals, build_rc_params
from .schema import AxesSpec, PlotSpec, SeriesSpec, StyleProfile

_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def _cjk_ff_kw(text: str, style: StyleProfile) -> str:
    if text and "$" in text and _CJK_RE.search(text):
        return f", fontfamily={(style.cjk_fallback or 'SimSun')!r}"
    return ""


def _emit_series_code(
    lines: List[str],
    t_ax: str,
    s: SeriesSpec,
    s_idx: int,
    style: StyleProfile,
    is_inset: bool = False,
) -> None:
    vis = _resolve_series_visuals(s, s_idx, style)
    palette = style.palette or ["#0C5DA5"]
    df_ref = f"DATA[{s.data_source!r}]"
    mat_ref = f"MATRICES[{s.data_source!r}]"
    lbl_expr = "None" if is_inset else repr(s.label or s.y or s.z or f"Series {s_idx + 1}")
    zorder = vis["zorder"] if vis["zorder"] is not None else (3 + s_idx)

    if s.type == "line":
        if s.group_by:
            lines.append(f"for _gi, (_gn, _grp) in enumerate({df_ref}.groupby({s.group_by!r}, sort=False)):")
            lines.append(f"    _c = {palette!r}[({s_idx} + _gi) % {len(palette)}]")
            lines.append(f"    {t_ax}.plot(_grp[{s.x!r}], _grp[{s.y!r}], label={('None' if is_inset else 'str(_gn)')}, color=_c, linewidth={vis['linewidth']}, zorder={zorder})")
            return
        x_e = f"{df_ref}[{s.x!r}]" if s.x else f"np.arange(len({df_ref}[{s.y!r}]))"
        y_e = f"pd.to_numeric({df_ref}[{s.y!r}], errors='coerce')"
        mk_parts = ""
        if vis["marker"]:
            mk_parts += f", marker={vis['marker']!r}, markersize={vis['markersize'] * (0.85 if is_inset else 1.0):.2f}"
            if vis["markevery"]:
                mk_parts += f", markevery={vis['markevery']}"
        lines.append(
            f"{t_ax}.plot({x_e}, {y_e}, label={lbl_expr}, color={vis['color']!r}, "
            f"linestyle={vis['linestyle']!r}, linewidth={vis['linewidth'] * (0.9 if is_inset else 1.0):.2f}, "
            f"alpha={vis['alpha']}, zorder={zorder}{mk_parts})"
        )
        if s.y_lower and s.y_upper:
            lines.append(
                f"{t_ax}.fill_between({x_e}, pd.to_numeric({df_ref}[{s.y_lower!r}], errors='coerce'), "
                f"pd.to_numeric({df_ref}[{s.y_upper!r}], errors='coerce'), color={vis['color']!r}, alpha={s.band_alpha}, linewidth=0, zorder={max(1, zorder - 1)})"
            )
        elif s.yerr:
            lines.append(
                f"_err = pd.to_numeric({df_ref}[{s.yerr!r}], errors='coerce'); "
                f"{t_ax}.fill_between({x_e}, {y_e} - _err, {y_e} + _err, color={vis['color']!r}, alpha={s.band_alpha}, linewidth=0, zorder={max(1, zorder - 1)})"
            )

    elif s.type == "step":
        x_e = f"{df_ref}[{s.x!r}]" if s.x else f"np.arange(len({df_ref}[{s.y!r}]))"
        lines.append(
            f"{t_ax}.step({x_e}, pd.to_numeric({df_ref}[{s.y!r}], errors='coerce'), where='mid', "
            f"label={lbl_expr}, color={vis['color']!r}, linestyle={vis['linestyle']!r}, linewidth={vis['linewidth']}, alpha={vis['alpha']}, zorder={zorder})"
        )

    elif s.type == "stem":
        x_e = f"{df_ref}[{s.x!r}]" if s.x else f"np.arange(len({df_ref}[{s.y!r}]))"
        lines.append(f"_ml, _sl, _bl = {t_ax}.stem({x_e}, pd.to_numeric({df_ref}[{s.y!r}], errors='coerce'), label={lbl_expr})")
        lines.append(f"plt.setp(_ml, color={vis['color']!r}, markersize={vis['markersize']}); plt.setp(_sl, color={vis['color']!r}, linewidth={vis['linewidth']}); plt.setp(_bl, visible=False)")

    elif s.type == "area":
        cols = s.y_columns or ([s.y] if s.y else [])
        x_e = f"{df_ref}[{s.x!r}]" if s.x else f"np.arange(len({df_ref}))"
        cols_expr = "[" + ", ".join(f"pd.to_numeric({df_ref}[{c!r}], errors='coerce').fillna(0.0)" for c in cols) + "]"
        colors = [palette[i % len(palette)] for i in range(len(cols))]
        lines.append(
            f"{t_ax}.stackplot({x_e}, *{cols_expr}, labels={('None' if is_inset else repr(cols))}, "
            f"colors={colors!r}, alpha={s.fill_alpha}, edgecolor='#FFFFFF', linewidth=0.5, zorder={zorder})"
        )

    elif s.type == "scatter":
        if s.group_by:
            lines.append(f"for _gi, (_gn, _grp) in enumerate({df_ref}.groupby({s.group_by!r}, sort=False)):")
            lines.append(f"    _c = {palette!r}[({s_idx} + _gi) % {len(palette)}]")
            lines.append(f"    _xv = pd.to_numeric(_grp[{s.x!r}], errors='coerce').to_numpy(dtype=float)")
            lines.append(f"    _yv = pd.to_numeric(_grp[{s.y!r}], errors='coerce').to_numpy(dtype=float)")
            lines.append(f"    {t_ax}.scatter(_xv, _yv, label={('None' if is_inset else 'str(_gn)')}, color=_c, s={max(14.0, vis['markersize']**2 * 1.4):.1f}, alpha={min(0.88, vis['alpha'])}, edgecolors='white', linewidths=0.45, zorder={zorder})")
            if s.show_regression:
                lines.append("    _m = np.isfinite(_xv) & np.isfinite(_yv)")
                lines.append("    if _m.sum() >= 3:")
                lines.append("        _coef = np.polyfit(_xv[_m], _yv[_m], 1)")
                lines.append("        _xl = np.linspace(float(np.min(_xv[_m])), float(np.max(_xv[_m])), 80)")
                lines.append(f"        _yl = np.polyval(_coef, _xl); {t_ax}.plot(_xl, _yl, color=_c, linestyle='--', linewidth=1.35, alpha=0.92, zorder={zorder + 1})")
                if s.show_ci_band:
                    lines.append("        if _m.sum() >= 5:")
                    lines.append("            _res = _yv[_m] - np.polyval(_coef, _xv[_m])")
                    lines.append("            _se = np.sqrt(np.sum(_res**2) / max(1, _m.sum() - 2))")
                    lines.append("            _xm = float(np.mean(_xv[_m])); _sxx = float(np.sum((_xv[_m] - _xm)**2)) + 1e-12")
                    lines.append("            _ci = 1.96 * _se * np.sqrt(1.0 / _m.sum() + (_xl - _xm)**2 / _sxx)")
                    lines.append(f"            {t_ax}.fill_between(_xl, _yl - _ci, _yl + _ci, color=_c, alpha=0.14, linewidth=0)")
            return

        lines.append(f"_xv = pd.to_numeric({df_ref}[{s.x!r}], errors='coerce').to_numpy(dtype=float)")
        lines.append(f"_yv = pd.to_numeric({df_ref}[{s.y!r}], errors='coerce').to_numpy(dtype=float)")
        size_e = (
            f"np.clip(pd.to_numeric({df_ref}[{s.size_col!r}], errors='coerce').fillna(30).to_numpy(dtype=float), 14, 320)"
            if s.size_col
            else f"{max(14.0, vis['markersize']**2 * 1.5):.1f}"
        )
        if s.color_col:
            lines.append(
                f"_sc = {t_ax}.scatter(_xv, _yv, c=pd.to_numeric({df_ref}[{s.color_col!r}], errors='coerce').to_numpy(dtype=float), "
                f"cmap={vis['cmap']!r}, s={size_e}, marker={(vis['marker'] or 'o')!r}, alpha={min(0.86, vis['alpha'])}, edgecolors='white', linewidths=0.45, label={lbl_expr}, zorder={zorder})"
            )
            if s.show_colorbar and not is_inset:
                lines.append(f"fig.colorbar(_sc, ax={t_ax}, pad=0.025, fraction=0.046, label={(s.colorbar_label or s.color_col)!r})")
        else:
            lines.append(
                f"{t_ax}.scatter(_xv, _yv, color={vis['color']!r}, s={size_e}, marker={(vis['marker'] or 'o')!r}, "
                f"alpha={min(0.86, vis['alpha'])}, edgecolors='white', linewidths=0.45, label={lbl_expr}, zorder={zorder})"
            )
        if s.show_regression:
            lines.append("_m = np.isfinite(_xv) & np.isfinite(_yv)")
            lines.append("if _m.sum() >= 3:")
            lines.append("    _coef = np.polyfit(_xv[_m], _yv[_m], 1)")
            lines.append("    _xl = np.linspace(float(np.min(_xv[_m])), float(np.max(_xv[_m])), 80)")
            lines.append(f"    {t_ax}.plot(_xl, np.polyval(_coef, _xl), color={vis['color']!r}, linestyle='--', linewidth=1.35, alpha=0.92, zorder={zorder + 1})")

    elif s.type in {"bar", "barh"}:
        fn = "bar" if s.type == "bar" else "barh"
        lines.append(f"_ys = pd.to_numeric({df_ref}[{s.y!r}], errors='coerce'); _vm = _ys.notna(); _yv = _ys[_vm].to_numpy(dtype=float)")
        lines.append("_pos = np.arange(len(_yv), dtype=float)")
        err_kw = ""
        if s.yerr:
            lines.append(f"_ye = pd.to_numeric({df_ref}.loc[_vm, {s.yerr!r}], errors='coerce').to_numpy(dtype=float)")
            err_kw = f", {'yerr' if s.type == 'bar' else 'xerr'}=_ye, capsize={s.capsize}, error_kw={{'elinewidth': 0.9, 'ecolor': '#333333'}}"
        if s.bar_group_count and s.bar_group_count > 1 and s.bar_group_index is not None:
            w = s.bar_width / s.bar_group_count
            off = (s.bar_group_index - (s.bar_group_count - 1) / 2.0) * w
            lines.append(
                f"_bars = {t_ax}.{fn}(_pos + ({off:.4f}), _yv, {w:.4f}, label={lbl_expr}, color={vis['color']!r}, "
                f"alpha={vis['alpha']}, edgecolor={(vis['edgecolor'] or '#222222')!r}, linewidth=0.6, zorder={zorder}{err_kw})"
            )
        else:
            lines.append(
                f"_bars = {t_ax}.{fn}(_pos, _yv, {s.bar_width * 0.72:.4f}, label={lbl_expr}, color={vis['color']!r}, "
                f"alpha={vis['alpha']}, edgecolor={(vis['edgecolor'] or '#222222')!r}, linewidth=0.6, zorder={zorder}{err_kw})"
            )
        if s.x:
            if s.type == "bar":
                lines.append(f"{t_ax}.set_xticks(_pos); {t_ax}.set_xticklabels({df_ref}.loc[_vm, {s.x!r}].astype(str))")
            else:
                lines.append(f"{t_ax}.set_yticks(_pos); {t_ax}.set_yticklabels({df_ref}.loc[_vm, {s.x!r}].astype(str))")
        if s.show_values and s.type == "bar" and not is_inset:
            lines.append("for _bi, _rect in enumerate(_bars):")
            lines.append("    _h = _rect.get_height()")
            lines.append(f"    _ep = float(_ye[_bi]) if {bool(s.yerr)} else 0.0")
            lines.append(
                f"    {t_ax}.annotate({s.value_fmt!r}.format(_h), xy=(_rect.get_x() + _rect.get_width()/2, _h + _ep), "
                f"xytext=(0, 3), textcoords='offset points', ha='center', va='bottom', fontsize={max(6.5, style.tick_fontsize - 0.8):.1f})"
            )

    elif s.type == "stacked_bar":
        lines.append(f"_pos = np.arange(len({df_ref}), dtype=float); _bot = np.zeros(len({df_ref}), dtype=float)")
        for i, col in enumerate(s.y_columns):
            c = palette[i % len(palette)]
            lines.append(f"_v = pd.to_numeric({df_ref}[{col!r}], errors='coerce').fillna(0.0).to_numpy(dtype=float)")
            lines.append(f"{t_ax}.bar(_pos, _v, bottom=_bot, width=0.58, label={('None' if is_inset else repr(col))}, color={c!r}, alpha=0.88, edgecolor='#222222', linewidth=0.55, zorder={zorder}); _bot += _v")
        if s.x:
            lines.append(f"{t_ax}.set_xticks(_pos); {t_ax}.set_xticklabels({df_ref}[{s.x!r}].astype(str))")

    elif s.type == "lollipop":
        lines.append(f"_yv = pd.to_numeric({df_ref}[{s.y!r}], errors='coerce').to_numpy(dtype=float); _pos = np.arange(len(_yv), dtype=float)")
        lines.append(f"{t_ax}.hlines(y=_pos, xmin=0.0, xmax=_yv, color={vis['color']!r}, linewidth={max(1.5, vis['linewidth'])}, alpha=0.85, zorder={zorder})")
        lines.append(f"{t_ax}.scatter(_yv, _pos, color={vis['color']!r}, s={max(36.0, vis['markersize']**2 * 2.2):.1f}, label={lbl_expr}, zorder={zorder + 1})")
        if s.x:
            lines.append(f"{t_ax}.set_yticks(_pos); {t_ax}.set_yticklabels({df_ref}[{s.x!r}].astype(str))")
        if s.show_values and not is_inset:
            lines.append(f"for _pi, _val in zip(_pos, _yv): {t_ax}.annotate({s.value_fmt!r}.format(_val), xy=(_val, _pi), xytext=(6, 0), textcoords='offset points', va='center', ha='left', fontsize={max(6.8, style.tick_fontsize - 0.4):.1f})")

    elif s.type == "box":
        cols = s.y_columns or ([s.y] if s.y else [])
        lines.append(f"_arrs = [pd.to_numeric({df_ref}[c], errors='coerce').dropna().to_numpy() for c in {cols!r}]")
        lines.append(f"_bp = {t_ax}.boxplot(_arrs, tick_labels={cols!r}, patch_artist=True, widths=0.52, medianprops={{'color': '#111111', 'linewidth': 1.4}})")
        lines.append(f"for _i, _p in enumerate(_bp['boxes']): _p.set_facecolor({palette!r}[_i % {len(palette)}]); _p.set_alpha(0.72); _p.set_edgecolor('#222222')")
        if s.show_strip:
            lines.append("_rng = np.random.default_rng(42)")
            lines.append(f"for _i, _a in enumerate(_arrs): {t_ax}.scatter(np.full(len(_a), _i + 1.0) + _rng.uniform(-0.14, 0.14, len(_a)), _a, color='#222222', s=10, alpha=0.45, edgecolors='none', zorder={zorder + 2})")
        lines.append(f"{t_ax}.set_xticks(np.arange(1, {len(cols) + 1})); {t_ax}.set_xticklabels({cols!r}); {t_ax}.set_xlim(0.45, {len(cols) + 0.55})")

    elif s.type == "violin":
        cols = s.y_columns or ([s.y] if s.y else [])
        lines.append(f"_arrs = [pd.to_numeric({df_ref}[c], errors='coerce').dropna().to_numpy() for c in {cols!r}]")
        lines.append(f"_vp = {t_ax}.violinplot(_arrs, showmeans=False, showmedians=True, widths=0.68)")
        lines.append(f"for _i, _b in enumerate(_vp['bodies']): _b.set_facecolor({palette!r}[_i % {len(palette)}]); _b.set_edgecolor('#222222'); _b.set_alpha(0.68)")
        lines.append("if 'cmedians' in _vp: _vp['cmedians'].set_color('#111111'); _vp['cmedians'].set_linewidth(1.5)")
        if s.show_strip:
            lines.append("_rng = np.random.default_rng(42)")
            lines.append(f"for _i, _a in enumerate(_arrs): {t_ax}.scatter(np.full(len(_a), _i + 1.0) + _rng.uniform(-0.11, 0.11, len(_a)), _a, color='#1F2937', s=8, alpha=0.42, edgecolors='none', zorder={zorder + 2})")
        lines.append(f"{t_ax}.set_xticks(np.arange(1, {len(cols) + 1})); {t_ax}.set_xticklabels({cols!r}); {t_ax}.set_xlim(0.45, {len(cols) + 0.55})")

    elif s.type in {"hist", "kde"}:
        lines.append(f"_vals = pd.to_numeric({df_ref}[{s.y!r}], errors='coerce').dropna().to_numpy()")
        if s.type == "hist":
            lines.append(f"{t_ax}.hist(_vals, bins={s.bins}, density={bool(s.density or s.show_kde)}, label={lbl_expr}, color={vis['color']!r}, alpha={min(0.55, vis['alpha'])}, edgecolor='#222222', linewidth=0.55, zorder={zorder})")
        if s.type == "kde" or s.show_kde:
            lines.append("if len(_vals) >= 2:")
            lines.append("    from scipy.stats import gaussian_kde")
            lines.append("    _kde = gaussian_kde(_vals); _kx = np.linspace(float(np.min(_vals)), float(np.max(_vals)), 180)")
            kde_lbl = "None" if (is_inset or s.type == "hist") else lbl_expr
            lines.append(f"    {t_ax}.plot(_kx, _kde(_kx), color={vis['color']!r}, linewidth={max(1.5, vis['linewidth'])}, label={kde_lbl}, zorder={zorder + 1})")
            if s.type == "kde":
                lines.append(f"    {t_ax}.fill_between(_kx, 0, _kde(_kx), color={vis['color']!r}, alpha=0.22)")

    elif s.type == "cdf":
        lines.append(f"_v = np.sort(pd.to_numeric({df_ref}[{s.y!r}], errors='coerce').dropna().to_numpy())")
        mk_str = f", marker={vis['marker']!r}, markersize={vis['markersize']}, markevery={vis['markevery'] or 'max(1, len(_v)//12)'}" if vis["marker"] else ""
        lines.append(f"if len(_v): {t_ax}.plot(_v, np.arange(1, len(_v) + 1) / len(_v), label={lbl_expr}, color={vis['color']!r}, linestyle={vis['linestyle']!r}, linewidth={vis['linewidth']}, alpha={vis['alpha']}, zorder={zorder}{mk_str})")

    elif s.type in {"radar", "polar"}:
        if s.type == "radar":
            lines.append(f"_vals = pd.to_numeric({df_ref}[{s.y!r}], errors='coerce').fillna(0.0).to_numpy(dtype=float)")
            cat_e = repr(s.radar_categories) if s.radar_categories else (f"{df_ref}[{s.x!r}].astype(str).tolist()" if s.x else "[f'M{i+1}' for i in range(len(_vals))]")
            lines.append(f"_cats = {cat_e}; _ang = np.linspace(0, 2*np.pi, len(_vals), endpoint=False).tolist()")
            lines.append("_ang_c = _ang + _ang[:1]; _val_c = _vals.tolist() + _vals[:1].tolist()")
            lines.append(f"{t_ax}.plot(_ang_c, _val_c, label={lbl_expr}, color={vis['color']!r}, linestyle={vis['linestyle']!r}, linewidth={vis['linewidth']}, marker={vis['marker']!r}, markersize={vis['markersize']}, zorder={zorder})")
            lines.append(f"{t_ax}.fill(_ang_c, _val_c, color={vis['color']!r}, alpha={s.fill_alpha}, zorder={max(1, zorder - 1)})")
            lines.append(f"{t_ax}.set_xticks(_ang); {t_ax}.set_xticklabels(_cats)")
        else:
            th_e = f"pd.to_numeric({df_ref}[{s.x!r}], errors='coerce').to_numpy(dtype=float)" if s.x else f"np.linspace(0, 2*np.pi, len({df_ref}[{s.y!r}]))"
            lines.append(f"{t_ax}.plot({th_e}, pd.to_numeric({df_ref}[{s.y!r}], errors='coerce'), label={lbl_expr}, color={vis['color']!r}, linestyle={vis['linestyle']!r}, linewidth={vis['linewidth']}, zorder={zorder})")

    elif s.type in {"heatmap", "annotated_heatmap", "contour", "contourf", "surface3d"}:
        if s.z:
            lines.append(f"if {s.z!r} in {mat_ref}:")
            lines.append(f"    _Z = np.asarray({mat_ref}[{s.z!r}], dtype=float)")
            lines.append(f"    _xs = pd.to_numeric({df_ref}[{s.x!r}], errors='coerce').dropna().to_numpy() if ({s.x!r} and {s.x!r} in {df_ref}.columns) else None")
            lines.append(f"    _ys = pd.to_numeric({df_ref}[{s.y!r}], errors='coerce').dropna().to_numpy() if ({s.y!r} and {s.y!r} in {df_ref}.columns) else None")
            lines.append("else:")
            lines.append(f"    _piv = {df_ref}.pivot_table(index={s.y!r}, columns={s.x!r}, values={s.z!r}, aggfunc='mean')")
            lines.append("    _xs, _ys, _Z = _piv.columns.to_numpy(dtype=float), _piv.index.to_numpy(dtype=float), _piv.to_numpy(dtype=float)")

        if s.type in {"heatmap", "annotated_heatmap"}:
            if s.type == "annotated_heatmap":
                lines.append(f"_vmin = -1.0 if (np.nanmin(_Z) >= -1.01 and np.nanmax(_Z) <= 1.01 and np.nanmin(_Z) < 0) else None")
                lines.append(f"_vmax = 1.0 if _vmin is not None else None")
                lines.append(f"_im = {t_ax}.imshow(_Z, origin='upper', aspect='equal', cmap={vis['cmap']!r}, interpolation='nearest', vmin=_vmin, vmax=_vmax, zorder=1)")
                lines.append(f"{t_ax}.set_xticks(np.arange(_Z.shape[1])); {t_ax}.set_yticks(np.arange(_Z.shape[0]))")
            else:
                lines.append("_ext = [float(_xs[0]), float(_xs[-1]), float(_ys[0]), float(_ys[-1])] if (_xs is not None and _ys is not None and len(_xs) >= 2 and len(_ys) >= 2) else None")
                lines.append(f"_im = {t_ax}.imshow(_Z, origin='lower', aspect='auto', cmap={vis['cmap']!r}, extent=_ext, interpolation='bilinear', zorder=1)")
            if (s.annotate_cells or s.type == "annotated_heatmap") and not is_inset:
                lines.append("for _r in range(_Z.shape[0]):")
                lines.append("    for _c in range(_Z.shape[1]):")
                lines.append("        _rgba = _im.cmap(_im.norm(_Z[_r, _c]))")
                lines.append("        _tc = '#111111' if (0.299*_rgba[0] + 0.587*_rgba[1] + 0.114*_rgba[2]) > 0.58 else '#FFFFFF'")
                lines.append(f"        {t_ax}.text(_c, _r, {s.cell_fmt!r}.format(_Z[_r, _c]), ha='center', va='center', color=_tc, fontsize={max(6.5, style.tick_fontsize - 0.5):.1f})")
            if s.show_colorbar and not is_inset:
                lines.append(f"fig.colorbar(_im, ax={t_ax}, pad=0.025, fraction=0.048, label={s.colorbar_label!r})")

        elif s.type == "contourf":
            lines.append("_X = _xs if (_xs is not None and len(_xs) == _Z.shape[1]) else np.arange(_Z.shape[1])")
            lines.append("_Y = _ys if (_ys is not None and len(_ys) == _Z.shape[0]) else np.arange(_Z.shape[0])")
            lines.append(f"_cf = {t_ax}.contourf(_X, _Y, _Z, levels={s.contour_levels}, cmap={vis['cmap']!r}, zorder=1)")
            if s.show_colorbar and not is_inset:
                lines.append(f"fig.colorbar(_cf, ax={t_ax}, pad=0.025, fraction=0.048, label={s.colorbar_label!r})")

        elif s.type == "contour":
            lines.append("_X = _xs if (_xs is not None and len(_xs) == _Z.shape[1]) else np.arange(_Z.shape[1])")
            lines.append("_Y = _ys if (_ys is not None and len(_ys) == _Z.shape[0]) else np.arange(_Z.shape[0])")
            lines.append(f"_cs = {t_ax}.contour(_X, _Y, _Z, levels={s.contour_levels}, colors={(s.style.color or '#111111')!r}, linewidths={s.style.linewidth or 0.85}, alpha={vis['alpha']}, zorder={zorder})")
            if s.contour_labels and not is_inset:
                lines.append(f"{t_ax}.clabel(_cs, inline=True, fontsize={max(6.5, style.tick_fontsize - 1.0):.1f}, fmt='%.2g')")

        elif s.type == "surface3d":
            lines.append("_X = _xs if (_xs is not None and len(_xs) == _Z.shape[1]) else np.arange(_Z.shape[1], dtype=float)")
            lines.append("_Y = _ys if (_ys is not None and len(_ys) == _Z.shape[0]) else np.arange(_Z.shape[0], dtype=float)")
            lines.append("_XX, _YY = np.meshgrid(_X, _Y)")
            lines.append(f"_surf = {t_ax}.plot_surface(_XX, _YY, _Z, cmap={vis['cmap']!r}, edgecolor='none', antialiased=True, alpha=0.92)")
            lines.append("_zoff = float(np.nanmin(_Z)) - 0.15 * max(1e-6, float(np.nanmax(_Z) - np.nanmin(_Z)))")
            lines.append(f"{t_ax}.contourf(_XX, _YY, _Z, zdir='z', offset=_zoff, cmap={vis['cmap']!r}, alpha=0.45, levels=10)")
            lines.append(f"{t_ax}.set_zlim(_zoff, float(np.nanmax(_Z)) * 1.05)")
            if s.show_colorbar and not is_inset:
                lines.append(f"fig.colorbar(_surf, ax={t_ax}, pad=0.08, shrink=0.65, aspect=14, label={s.colorbar_label!r})")

    elif s.type == "quiver":
        lines.append(f"_U = np.asarray({mat_ref}[{s.u!r}], dtype=float); _V = np.asarray({mat_ref}[{s.v!r}], dtype=float)")
        lines.append(f"_qx = pd.to_numeric({df_ref}[{s.x!r}], errors='coerce').dropna().to_numpy() if ({s.x!r} and {s.x!r} in {df_ref}.columns) else np.arange(_U.shape[1], dtype=float)")
        lines.append(f"_qy = pd.to_numeric({df_ref}[{s.y!r}], errors='coerce').dropna().to_numpy() if ({s.y!r} and {s.y!r} in {df_ref}.columns) else np.arange(_U.shape[0], dtype=float)")
        lines.append(f"_QX, _QY = np.meshgrid(_qx, _qy); {t_ax}.quiver(_QX, _QY, _U, _V, color={(s.style.color or '#FFFFFF')!r}, alpha={vis['alpha']}, zorder={zorder})")


def _path_expr_for_script(raw_path: str, base_dir: Optional[Path], script_dir: Optional[Path]) -> str:
    """Build a portable Path expression rooted at SCRIPT_DIR when relative."""
    if Path(raw_path).is_absolute():
        return f"Path({Path(raw_path).as_posix()!r})"
    if script_dir is not None:
        rebased = rebase_data_path(raw_path, base_dir, script_dir)
    else:
        rebased = raw_path.replace("\\", "/")
    if Path(rebased).is_absolute():
        return f"Path({rebased!r})"
    return f"(SCRIPT_DIR / {rebased!r})"


def generate_standalone_python(
    spec: PlotSpec,
    export_filename: str = "figure.pdf",
    use_tex: Optional[bool] = None,
    base_dir: Optional[Path] = None,
    script_dir: Optional[Path] = None,
) -> str:
    """Emit a self-contained pure Matplotlib .py script with 100% parity and portable SCRIPT_DIR paths."""
    eff_tex = spec.export.usetex_on_export if use_tex is None else use_tex
    rc = build_rc_params(spec.style, use_tex=eff_tex, latex_preamble=spec.export.latex_preamble)

    lines: List[str] = [
        '"""Standalone Matplotlib script generated by PubFig (zero external dependency on pubfig)."""',
        "",
        "from pathlib import Path",
        "import numpy as np",
        "import pandas as pd",
        "import matplotlib.pyplot as plt",
        "from matplotlib.gridspec import GridSpec",
        "",
        "SCRIPT_DIR = Path(__file__).resolve().parent",
        "",
        f"RC_PARAMS = {pprint.pformat(rc, indent=4, sort_dicts=False)}",
        "plt.rcParams.update(RC_PARAMS)",
        "",
        "# --- Data Loading ---",
        "DATA, MATRICES = {}, {}",
    ]

    for key, ds in spec.data_sources.items():
        if ds.kind == "file" and ds.path:
            p_expr = _path_expr_for_script(ds.path, base_dir=base_dir, script_dir=script_dir)
            ext = Path(ds.path).suffix.lower()
            if ext in {".xlsx", ".xls"}:
                lines.append(f"DATA[{key!r}] = pd.read_excel({p_expr}, sheet_name={ds.sheet!r}); MATRICES[{key!r}] = {{}}")
            elif ext == ".tsv":
                lines.append(f"DATA[{key!r}] = pd.read_csv({p_expr}, sep='\\t'); MATRICES[{key!r}] = {{}}")
            elif ext == ".npz":
                lines.append(f"_npz = np.load({p_expr}, allow_pickle=True)")
                lines.append(f"DATA[{key!r}] = pd.DataFrame({{k: _npz[k] for k in _npz.files if _npz[k].ndim == 1}})")
                lines.append(f"MATRICES[{key!r}] = {{k: _npz[k] for k in _npz.files if _npz[k].ndim == 2}}")
            elif ext == ".mat":
                lines.append(f"from scipy.io import loadmat; _mat = loadmat({p_expr})")
                lines.append(f"DATA[{key!r}] = pd.DataFrame({{k: np.asarray(v).ravel() for k, v in _mat.items() if not k.startswith('__') and np.asarray(v).ndim <= 2 and min(np.asarray(v).shape) == 1}})")
                lines.append(f"MATRICES[{key!r}] = {{k: np.asarray(v, dtype=float) for k, v in _mat.items() if not k.startswith('__') and np.asarray(v).ndim == 2 and min(np.asarray(v).shape) > 1}}")
            else:
                lines.append(f"DATA[{key!r}] = pd.read_csv({p_expr}); MATRICES[{key!r}] = {{}}")
        else:
            lines.append(f"DATA[{key!r}] = pd.DataFrame({repr(ds.columns)})")
            if ds.matrices:
                lines.append(f"MATRICES[{key!r}] = {{k: np.asarray(v, dtype=float) for k, v in {repr(ds.matrices)}.items()}}")
            else:
                lines.append(f"MATRICES[{key!r}] = {{}}")

    has_3d = any(ax.projection == "3d" for ax in spec.axes)
    has_manual_rect = any(ax.manual_rect is not None for ax in spec.axes)
    use_cl = spec.layout.constrained_layout and not has_3d and not has_manual_rect
    gs_extra = ""
    if spec.layout.width_ratios:
        gs_extra += f", width_ratios={spec.layout.width_ratios!r}"
    if spec.layout.height_ratios:
        gs_extra += f", height_ratios={spec.layout.height_ratios!r}"

    lines += [
        "",
        "# --- Figure & Subplots ---",
        f"fig = plt.figure(figsize=({spec.layout.width_inches}, {spec.layout.height_inches}), dpi={spec.export.export_dpi}, constrained_layout={use_cl})",
        f"gs = GridSpec({spec.layout.nrows}, {spec.layout.ncols}, figure=fig{gs_extra})",
        "axes_list = []",
        "_global_h, _global_l = [], []",
        "",
    ]

    first_rect_idx: Optional[int] = None
    for ax_idx, ax in enumerate(spec.axes):
        r0, r1 = ax.row, min(spec.layout.nrows, ax.row + ax.rowspan)
        c0, c1 = ax.col, min(spec.layout.ncols, ax.col + ax.colspan)
        extra = ""
        if ax.projection != "rectilinear":
            extra += f", projection={ax.projection!r}"
        else:
            if first_rect_idx is not None:
                if spec.layout.sharex:
                    extra += f", sharex=axes_list[{first_rect_idx}]"
                if spec.layout.sharey:
                    extra += f", sharey=axes_list[{first_rect_idx}]"
            else:
                first_rect_idx = ax_idx

        if ax.manual_rect is not None:
            lines.append(f"ax{ax_idx} = fig.add_axes({list(ax.manual_rect)!r}{extra})")
        else:
            lines.append(f"ax{ax_idx} = fig.add_subplot(gs[{r0}:{r1}, {c0}:{c1}]{extra})")
        lines.append(f"axes_list.append(ax{ax_idx})")

        if ax.projection == "rectilinear":
            lines.append(f"ax{ax_idx}.spines['top'].set_visible({spec.style.spine_top}); ax{ax_idx}.spines['right'].set_visible({spec.style.spine_right})")
            if spec.style.spine_linewidth == 0:
                lines.append(f"ax{ax_idx}.spines['left'].set_visible(False); ax{ax_idx}.spines['bottom'].set_visible(False)")
            use_grid = spec.style.grid if ax.grid is None else ax.grid
            if use_grid:
                lines.append(f"ax{ax_idx}.grid(True, linestyle={spec.style.grid_linestyle!r}, linewidth={spec.style.grid_linewidth}, alpha={spec.style.grid_alpha}, color={spec.style.grid_color!r}); ax{ax_idx}.set_axisbelow(True)")
            else:
                lines.append(f"ax{ax_idx}.grid(False)")

        has_right = ax.projection == "rectilinear" and any(s.yaxis == "right" for s in ax.series)
        if has_right:
            lines.append(f"ax{ax_idx}_r = ax{ax_idx}.twinx(); ax{ax_idx}_r.grid(False)")

        for s_idx, s in enumerate(ax.series):
            t_ax = f"ax{ax_idx}_r" if (s.yaxis == "right" and has_right) else f"ax{ax_idx}"
            _emit_series_code(lines, t_ax, s, s_idx, spec.style, is_inset=False)

        if ax.projection == "rectilinear":
            for rl in ax.reference_lines:
                fn = "axhline" if rl.orientation == "h" else "axvline"
                lines.append(f"ax{ax_idx}.{fn}({rl.value}, color={rl.color!r}, linestyle={rl.linestyle!r}, linewidth={rl.linewidth}, alpha={rl.alpha}, label={(rl.label or None)!r}, zorder=2)")
            if ax.xscale != "linear":
                lines.append(f"ax{ax_idx}.set_xscale({ax.xscale!r})")
            if ax.yscale != "linear":
                lines.append(f"ax{ax_idx}.set_yscale({ax.yscale!r})")
            if ax.xlim:
                lines.append(f"ax{ax_idx}.set_xlim({tuple(ax.xlim)!r})")
            if ax.ylim:
                lines.append(f"ax{ax_idx}.set_ylim({tuple(ax.ylim)!r})")
            if ax.invert_y:
                lines.append(f"ax{ax_idx}.invert_yaxis()")
        elif ax.projection == "polar":
            if ax.ylim:
                lines.append(f"ax{ax_idx}.set_ylim({tuple(ax.ylim)!r})")
        elif ax.projection == "3d":
            lines.append(f"ax{ax_idx}.view_init(elev={ax.elev}, azim={ax.azim})")
            if ax.zlabel:
                lines.append(f"ax{ax_idx}.set_zlabel({ax.zlabel!r})")
            if ax.zlim:
                lines.append(f"ax{ax_idx}.set_zlim({tuple(ax.zlim)!r})")

        if ax.title:
            if ax.title_pos is not None:
                lines.append(f"ax{ax_idx}.set_title({ax.title!r}, pad=0{_cjk_ff_kw(ax.title, spec.style)})")
                lines.append(f"ax{ax_idx}._autotitlepos = False; ax{ax_idx}.title.set_transform(ax{ax_idx}.transAxes); ax{ax_idx}.title.set_position({tuple(ax.title_pos)!r})")
            else:
                lines.append(f"ax{ax_idx}.set_title({ax.title!r}{_cjk_ff_kw(ax.title, spec.style)})")
        if ax.xlabel and ax.projection != "polar":
            lines.append(f"ax{ax_idx}.set_xlabel({ax.xlabel!r}{_cjk_ff_kw(ax.xlabel, spec.style)})")
            if ax.xlabel_pos is not None:
                lines.append(f"ax{ax_idx}.xaxis.set_label_coords({ax.xlabel_pos[0]}, {ax.xlabel_pos[1]})")
        if ax.ylabel and ax.projection != "polar":
            lines.append(f"ax{ax_idx}.set_ylabel({ax.ylabel!r}{_cjk_ff_kw(ax.ylabel, spec.style)})")
            if ax.ylabel_pos is not None:
                lines.append(f"ax{ax_idx}.yaxis.set_label_coords({ax.ylabel_pos[0]}, {ax.ylabel_pos[1]})")
        if ax.xticks is not None:
            lines.append(f"ax{ax_idx}.set_xticks({ax.xticks!r})")
        if ax.xticklabels is not None:
            if ax.xticks is None and ax.projection == "rectilinear":
                lines.append(f"ax{ax_idx}.set_xticks(np.arange({len(ax.xticklabels)}))")
            lines.append(f"ax{ax_idx}.set_xticklabels({ax.xticklabels!r})")
        if ax.yticks is not None and ax.projection == "rectilinear":
            lines.append(f"ax{ax_idx}.set_yticks({ax.yticks!r})")
        if ax.yticklabels is not None and ax.projection == "rectilinear":
            if ax.yticks is None:
                lines.append(f"ax{ax_idx}.set_yticks(np.arange({len(ax.yticklabels)}))")
            lines.append(f"ax{ax_idx}.set_yticklabels({ax.yticklabels!r})")
        if ax.xtick_rotation and ax.projection == "rectilinear":
            lines.append(f"for _t in ax{ax_idx}.get_xticklabels(): _t.set_rotation({ax.xtick_rotation}); _t.set_ha('right')")

        if has_right:
            if ax.yscale_right != "linear":
                lines.append(f"ax{ax_idx}_r.set_yscale({ax.yscale_right!r})")
            if ax.ylim_right:
                lines.append(f"ax{ax_idx}_r.set_ylim({tuple(ax.ylim_right)!r})")
            if ax.ylabel_right:
                lines.append(f"ax{ax_idx}_r.set_ylabel({ax.ylabel_right!r}{_cjk_ff_kw(ax.ylabel_right, spec.style)})")
                if ax.ylabel_right_pos is not None:
                    lines.append(f"ax{ax_idx}_r.yaxis.set_label_coords({ax.ylabel_right_pos[0]}, {ax.ylabel_right_pos[1]})")

        panel_lbl = ax.panel_label or (f"({chr(97 + ax_idx)})" if (spec.layout.auto_panel_labels and len(spec.axes) > 1) else "")
        if panel_lbl and ax.projection == "rectilinear":
            lines.append(f"ax{ax_idx}.text({ax.panel_label_pos[0]}, {ax.panel_label_pos[1]}, {panel_lbl!r}, transform=ax{ax_idx}.transAxes, fontweight={'bold' if spec.style.panel_label_bold else 'normal'!r}, va='bottom', ha='left')")

        # Legend handles collection
        if has_right:
            lines.append(f"_h1, _l1 = ax{ax_idx}.get_legend_handles_labels(); _h2, _l2 = ax{ax_idx}_r.get_legend_handles_labels(); _ah, _al = _h1 + _h2, _l1 + _l2")
        else:
            lines.append(f"_ah, _al = ax{ax_idx}.get_legend_handles_labels()")
        lines.append("for _hh, _ll in zip(_ah, _al):")
        lines.append("    if _ll not in _global_l: _global_h.append(_hh); _global_l.append(_ll)")

        if ax.legend.visible and not spec.layout.global_legend:
            frameon = spec.style.legend_frameon if ax.legend.frameon is None else ax.legend.frameon
            bbox = f", bbox_to_anchor={tuple(ax.legend.bbox_to_anchor)!r}" if ax.legend.bbox_to_anchor else ""
            lines.append(f"if _al: ax{ax_idx}.legend(_ah, _al, loc={ax.legend.loc!r}, ncol={ax.legend.ncol}, frameon={frameon}{bbox})")

        for ins in ax.insets:
            if not ins.enabled or ax.projection != "rectilinear":
                continue
            lines.append(f"_axins = ax{ax_idx}.inset_axes({list(ins.bounds)!r})")
            for s_idx, s in enumerate(ax.series):
                if s.yaxis == "right" or s.type in {"heatmap", "annotated_heatmap", "contour", "contourf", "box", "violin", "surface3d", "radar", "polar"}:
                    continue
                _emit_series_code(lines, "_axins", s, s_idx, spec.style, is_inset=True)
            if ins.xlim:
                lines.append(f"_axins.set_xlim({tuple(ins.xlim)!r})")
            if ins.ylim:
                lines.append(f"_axins.set_ylim({tuple(ins.ylim)!r})")
            if ax.xscale != "linear":
                lines.append(f"_axins.set_xscale({ax.xscale!r})")
            if ax.yscale != "linear":
                lines.append(f"_axins.set_yscale({ax.yscale!r})")
            if ins.show_connectors:
                lines.append(f"ax{ax_idx}.indicate_inset_zoom(_axins, edgecolor={ins.connector_color!r}, alpha={ins.connector_alpha})")

        if ax.projection == "rectilinear":
            for ann in ax.annotations:
                xyc = "data" if ann.coords == "data" else "axes fraction"
                bbox_c = "{'boxstyle': 'round,pad=0.25', 'facecolor': '#FFFFFF', 'edgecolor': '#888888', 'alpha': 0.9}" if ann.box else "None"
                arr_c = f"{{'arrowstyle': '->', 'color': {(ann.color or '#222222')!r}, 'lw': 1.0}}" if (ann.arrow and ann.xytext is not None) else "None"
                fs_v = ann.fontsize or spec.style.legend_fontsize
                col_v = ann.color or "#111111"
                lines.append(
                    f"ax{ax_idx}.annotate({ann.text!r}, xy={tuple(ann.xy)!r}, xytext={tuple(ann.xytext or ann.xy)!r}, "
                    f"xycoords={xyc!r}, textcoords={xyc!r}, fontsize={fs_v}, color={col_v!r}{_cjk_ff_kw(ann.text, spec.style)}, bbox={bbox_c}, arrowprops={arr_c})"
                )
        lines.append("")

    if spec.layout.global_legend:
        if spec.layout.global_legend_anchor is not None:
            lines.append(
                f"if _global_h: fig.legend(_global_h, _global_l, loc='lower left', bbox_to_anchor={tuple(spec.layout.global_legend_anchor)!r}, "
                f"bbox_transform=fig.transFigure, ncol=min({spec.layout.global_legend_ncol}, len(_global_l)), frameon={spec.style.legend_frameon})"
            )
        else:
            loc_s = "outside upper center" if (spec.layout.global_legend_loc == "top" and use_cl) else ("upper center" if spec.layout.global_legend_loc == "top" else ("outside lower center" if use_cl else "lower center"))
            lines.append(f"if _global_h: fig.legend(_global_h, _global_l, loc={loc_s!r}, ncol=min({spec.layout.global_legend_ncol}, len(_global_l)), frameon={spec.style.legend_frameon})")
    if spec.layout.suptitle:
        sp = f", x={spec.layout.suptitle_pos[0]}, y={spec.layout.suptitle_pos[1]}, in_layout=False" if spec.layout.suptitle_pos is not None else ""
        lines.append(f"fig.suptitle({spec.layout.suptitle!r}{sp}{_cjk_ff_kw(spec.layout.suptitle, spec.style)})")

    exp_expr = (
        f"Path({Path(export_filename).as_posix()!r})"
        if Path(export_filename).is_absolute()
        else f"(SCRIPT_DIR / {export_filename.replace(chr(92), '/')!r})"
    )
    lines += [
        f"fig.savefig({exp_expr}, dpi={spec.export.export_dpi}, bbox_inches='tight', pad_inches={spec.export.pad_inches})",
        "plt.show()",
    ]
    return "\n".join(lines) + "\n"


def save_standalone_python(
    spec: PlotSpec,
    py_path: Union[str, Path],
    export_filename: Optional[str] = None,
    use_tex: Optional[bool] = None,
    base_dir: Optional[Path] = None,
) -> Path:
    p = Path(py_path).resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    out_img = export_filename or f"{p.stem}.pdf"
    p.write_text(
        generate_standalone_python(
            spec,
            export_filename=out_img,
            use_tex=use_tex,
            base_dir=base_dir,
            script_dir=p.parent,
        ),
        encoding="utf-8",
    )
    return p
