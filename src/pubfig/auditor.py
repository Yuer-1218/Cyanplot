"""Data integrity lock, silent-clipping detector, and AI visual-numerical cross-auditor."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from .data_loader import LoadedDataset, load_data_source
from .schema import AxesSpec, PlotSpec, SeriesSpec


class SeriesDataStats(BaseModel):
    ax_id: str
    series_id: str
    label: str
    chart_type: str
    data_source: str
    source_sha256: str
    n_total: int = 0
    n_valid: int = 0
    n_nan: int = 0
    x_min: Optional[float] = None
    x_max: Optional[float] = None
    y_min: Optional[float] = None
    y_max: Optional[float] = None
    y_mean: Optional[float] = None
    series_sha256: str = ""


class DataIntegritySnapshot(BaseModel):
    source_hashes: Dict[str, str] = Field(default_factory=dict)
    series_stats: List[SeriesDataStats] = Field(default_factory=list)
    overall_sha256: str = ""


class AuditIssue(BaseModel):
    severity: Literal["info", "warning", "error"]
    code: str
    location: str
    message: str


class IntegrityDiff(BaseModel):
    status: Literal["unchanged", "data_changed", "warning"]
    headline: str
    data_unchanged: bool
    changes: List[str] = Field(default_factory=list)
    warnings: List[AuditIssue] = Field(default_factory=list)


def _hash_arrays(*arrays: Optional[np.ndarray]) -> str:
    h = hashlib.sha256()
    for arr in arrays:
        if arr is None:
            h.update(b"<NONE>")
        else:
            a = np.asarray(arr)
            h.update(str(a.shape).encode("utf-8"))
            h.update(str(a.dtype).encode("utf-8"))
            if np.issubdtype(a.dtype, np.number):
                h.update(np.ascontiguousarray(a.astype(np.float64)).tobytes())
            else:
                h.update(json.dumps([str(v) for v in a.ravel().tolist()]).encode("utf-8"))
    return h.hexdigest()[:16]


def _extract_series_stats(ax: AxesSpec, s: SeriesSpec, ds: LoadedDataset) -> SeriesDataStats:
    df = ds.df
    st = SeriesDataStats(
        ax_id=ax.id,
        series_id=s.id,
        label=s.label or s.y or s.z or s.id,
        chart_type=s.type,
        data_source=s.data_source,
        source_sha256=ds.sha256,
    )

    if s.z and s.z in ds.matrices:
        mat = np.asarray(ds.matrices[s.z], dtype=float)
        finite = mat[np.isfinite(mat)]
        st.n_total = int(mat.size)
        st.n_valid = int(finite.size)
        st.n_nan = st.n_total - st.n_valid
        if finite.size:
            st.y_min = float(np.min(finite))
            st.y_max = float(np.max(finite))
            st.y_mean = float(np.mean(finite))
        st.series_sha256 = _hash_arrays(mat)
        return st

    if s.y_columns:
        cols = [c for c in s.y_columns if c in df.columns]
        arrs = [pd.to_numeric(df[c], errors="coerce").to_numpy(dtype=float) for c in cols]
        if arrs:
            flat = np.concatenate(arrs)
            finite = flat[np.isfinite(flat)]
            st.n_total = int(flat.size)
            st.n_valid = int(finite.size)
            st.n_nan = st.n_total - st.n_valid
            if finite.size:
                st.y_min = float(np.min(finite))
                st.y_max = float(np.max(finite))
                st.y_mean = float(np.mean(finite))
            st.series_sha256 = _hash_arrays(*arrs)
        return st

    x_arr: Optional[np.ndarray] = None
    y_arr: Optional[np.ndarray] = None
    if s.x and s.x in df.columns:
        x_raw = df[s.x]
        if pd.api.types.is_numeric_dtype(x_raw):
            x_arr = pd.to_numeric(x_raw, errors="coerce").to_numpy(dtype=float)
            xf = x_arr[np.isfinite(x_arr)]
            if xf.size:
                st.x_min = float(np.min(xf))
                st.x_max = float(np.max(xf))
        else:
            x_arr = x_raw.astype(str).to_numpy()

    if s.y and s.y in df.columns:
        y_arr = pd.to_numeric(df[s.y], errors="coerce").to_numpy(dtype=float)
        yf = y_arr[np.isfinite(y_arr)]
        st.n_total = int(y_arr.size)
        st.n_valid = int(yf.size)
        st.n_nan = st.n_total - st.n_valid
        if yf.size:
            st.y_min = float(np.min(yf))
            st.y_max = float(np.max(yf))
            st.y_mean = float(np.mean(yf))

    st.series_sha256 = _hash_arrays(x_arr, y_arr)
    return st


def compute_data_snapshot(spec: PlotSpec, base_dir: Optional[Path] = None) -> DataIntegritySnapshot:
    """Compute immutable cryptographic fingerprint and numerical summary of all plotted data."""
    datasets: Dict[str, LoadedDataset] = {}
    source_hashes: Dict[str, str] = {}
    for key, src in spec.data_sources.items():
        try:
            ds = load_data_source(src, base_dir=base_dir)
            datasets[key] = ds
            source_hashes[key] = ds.sha256
        except Exception:
            datasets[key] = LoadedDataset()
            source_hashes[key] = "MISSING"

    stats_list: List[SeriesDataStats] = []
    for ax in spec.axes:
        for s in ax.series:
            ds = datasets.get(s.data_source, LoadedDataset())
            stats_list.append(_extract_series_stats(ax, s, ds))

    overall_payload = json.dumps(
        {
            "sources": source_hashes,
            "series": [
                (st.ax_id, st.series_id, st.chart_type, st.data_source, st.series_sha256)
                for st in stats_list
            ],
        },
        sort_keys=True,
    ).encode("utf-8")
    overall = hashlib.sha256(overall_payload).hexdigest()[:16]

    return DataIntegritySnapshot(
        source_hashes=source_hashes,
        series_stats=stats_list,
        overall_sha256=overall,
    )


def detect_plot_issues(spec: PlotSpec, snapshot: DataIntegritySnapshot) -> List[AuditIssue]:
    """Detect silent axis clipping, log-scale non-positive values, NaN drops, and missing columns."""
    issues: List[AuditIssue] = []

    for src_key, h in snapshot.source_hashes.items():
        if h == "MISSING":
            issues.append(
                AuditIssue(
                    severity="error",
                    code="DATA_SOURCE_MISSING",
                    location=src_key,
                    message=f"数据源 '{src_key}' 文件不存在或无法读取。",
                )
            )

    stats_by_key = {(st.ax_id, st.series_id): st for st in snapshot.series_stats}

    for ax in spec.axes:
        seen_labels: Dict[str, int] = {}
        for s in ax.series:
            loc = f"{ax.id}/{s.label or s.id}"
            st = stats_by_key.get((ax.id, s.id))
            if st is None:
                continue

            if st.n_valid == 0:
                issues.append(
                    AuditIssue(
                        severity="error",
                        code="EMPTY_SERIES",
                        location=loc,
                        message=f"系列 '{s.label or s.id}' 未匹配到任何有效数值（请检查列名映射 x={s.x}, y={s.y}, z={s.z}）。",
                    )
                )
                continue

            if st.n_nan > 0:
                issues.append(
                    AuditIssue(
                        severity="warning",
                        code="NAN_PRESENT",
                        location=loc,
                        message=f"包含 {st.n_nan}/{st.n_total} 个 NaN/空值，绘图时已跳过。",
                    )
                )

            # Log scale safety check
            y_scale = ax.yscale_right if s.yaxis == "right" else ax.yscale
            if y_scale == "log" and st.y_min is not None and st.y_min <= 0:
                issues.append(
                    AuditIssue(
                        severity="warning",
                        code="LOG_NON_POSITIVE",
                        location=loc,
                        message=f"Y 轴为对数刻度，但数据存在非正值 (y_min={st.y_min:.4g})，可能导致部分点不显示。",
                    )
                )

            # Silent clipping detection!
            if ax.xlim and st.x_min is not None and st.x_max is not None:
                lo, hi = min(ax.xlim), max(ax.xlim)
                if st.x_min < lo - 1e-9 or st.x_max > hi + 1e-9:
                    issues.append(
                        AuditIssue(
                            severity="warning",
                            code="SILENT_X_CLIP",
                            location=loc,
                            message=f"xlim={ax.xlim} 截断了部分数据范围 (原始 x ∈ [{st.x_min:.4g}, {st.x_max:.4g}])。",
                        )
                    )

            ylim = ax.ylim_right if s.yaxis == "right" else ax.ylim
            if ylim and st.y_min is not None and st.y_max is not None:
                lo, hi = min(ylim), max(ylim)
                if st.y_min < lo - 1e-9 or st.y_max > hi + 1e-9:
                    issues.append(
                        AuditIssue(
                            severity="warning",
                            code="SILENT_Y_CLIP",
                            location=loc,
                            message=f"ylim={ylim} 截断了部分数据极值 (原始 y ∈ [{st.y_min:.4g}, {st.y_max:.4g}])。",
                        )
                    )

            if s.label:
                seen_labels[s.label] = seen_labels.get(s.label, 0) + 1

        for lbl, cnt in seen_labels.items():
            if cnt > 1:
                issues.append(
                    AuditIssue(
                        severity="info",
                        code="DUPLICATE_LABEL",
                        location=ax.id,
                        message=f"子图 {ax.id} 中存在 {cnt} 个同名图例 '{lbl}'，请确认是否预期。",
                    )
                )

        if not ax.xlabel and not ax.ylabel and ax.projection == "rectilinear":
            issues.append(
                AuditIssue(
                    severity="info",
                    code="MISSING_AXIS_LABELS",
                    location=ax.id,
                    message=f"子图 {ax.id} 缺少 X/Y 轴标签（论文插图建议补齐物理量与单位）。",
                )
            )

    return issues


def compare_integrity(
    before_spec: PlotSpec,
    after_spec: PlotSpec,
    base_dir: Optional[Path] = None,
    snap_before: Optional[DataIntegritySnapshot] = None,
    snap_after: Optional[DataIntegritySnapshot] = None,
) -> IntegrityDiff:
    """Compare Before (baseline) vs After (current edit) to verify zero accidental data tampering.

    Accepts optional precomputed DataIntegritySnapshots so pure visual edits run in < 0.2 ms!
    """
    snap_before = snap_before or compute_data_snapshot(before_spec, base_dir=base_dir)
    snap_after = snap_after or compute_data_snapshot(after_spec, base_dir=base_dir)
    warnings = detect_plot_issues(after_spec, snap_after)

    changes: List[str] = []

    # Check if any external file on disk drifted from its originally locked SHA-256 fingerprint!
    for key, src in after_spec.data_sources.items():
        locked_sha = src.sha256 or (before_spec.data_sources[key].sha256 if key in before_spec.data_sources else None)
        cur_sha = snap_after.source_hashes.get(key)
        if locked_sha and cur_sha and cur_sha != locked_sha:
            msg = f"数据源 '{key}' 磁盘文件内容已变化 (锁定指纹 {locked_sha} != 当前 {cur_sha})"
            changes.append(msg)
            warnings.append(
                AuditIssue(
                    severity="warning",
                    code="SOURCE_FILE_DRIFT",
                    location=key,
                    message=msg,
                )
            )

    if snap_before.overall_sha256 != snap_after.overall_sha256:
        b_map = {(st.ax_id, st.series_id): st for st in snap_before.series_stats}
        a_map = {(st.ax_id, st.series_id): st for st in snap_after.series_stats}

        for k in a_map:
            if k not in b_map:
                changes.append(f"新增数据系列: {k[0]}/{a_map[k].label} (n={a_map[k].n_valid})")
            elif a_map[k].series_sha256 != b_map[k].series_sha256:
                changes.append(
                    f"数据变化: {k[0]}/{a_map[k].label} "
                    f"(n: {b_map[k].n_valid}→{a_map[k].n_valid}, sha: {b_map[k].series_sha256[:6]}→{a_map[k].series_sha256[:6]})"
                )
            elif a_map[k].chart_type != b_map[k].chart_type:
                changes.append(f"图型变化: {k[0]}/{a_map[k].label} ({b_map[k].chart_type}→{a_map[k].chart_type})")
        for k in b_map:
            if k not in a_map:
                changes.append(f"移除数据系列: {k[0]}/{b_map[k].label}")

    data_unchanged = len(changes) == 0
    has_warn = any(w.severity in {"warning", "error"} for w in warnings)

    if not data_unchanged:
        return IntegrityDiff(
            status="data_changed",
            headline=f"⚠ 数据绑定或数值已变化（{len(changes)} 项），请核对后再覆盖保存",
            data_unchanged=False,
            changes=changes,
            warnings=warnings,
        )
    if has_warn:
        return IntegrityDiff(
            status="warning",
            headline=f"✓ 原始数据指纹未变，但检测到 {sum(1 for w in warnings if w.severity != 'info')} 条裁切/异常提醒",
            data_unchanged=True,
            changes=[],
            warnings=warnings,
        )
    return IntegrityDiff(
        status="unchanged",
        headline=f"✓ 数据指纹一致 ({snap_after.overall_sha256[:8]})：仅视觉与版式变更，数据安全",
        data_unchanged=True,
        changes=[],
        warnings=warnings,
    )


def lock_spec_fingerprints(spec: PlotSpec, base_dir: Optional[Path] = None, force: bool = False) -> PlotSpec:
    """Stamp SHA-256 hashes onto spec.data_sources.

    When force=False (default), ONLY stamps newly added unlocked sources (sha256 is None)
    so that existing SOURCE_FILE_DRIFT alerts are NEVER silently cleared by style/theme edits.
    Pass force=True only when the user explicitly confirms relocking updated data.
    """
    snap = compute_data_snapshot(spec, base_dir=base_dir)
    for k, h in snap.source_hashes.items():
        if k in spec.data_sources and h != "MISSING":
            if force or not spec.data_sources[k].sha256:
                spec.data_sources[k].sha256 = h
    return spec


def run_full_audit(
    spec: PlotSpec,
    base_dir: Optional[Path] = None,
    baseline_spec: Optional[PlotSpec] = None,
) -> Dict[str, Any]:
    """Produce a comprehensive JSON audit report for AI Agents to inspect numerical & layout health."""
    snap = compute_data_snapshot(spec, base_dir=base_dir)
    issues = detect_plot_issues(spec, snap)

    # Check if any stored data_source.sha256 drifted from disk!
    drift_alerts: List[str] = []
    for key, src in spec.data_sources.items():
        if src.sha256 and key in snap.source_hashes and snap.source_hashes[key] != src.sha256:
            drift_alerts.append(
                f"数据源 '{key}' 磁盘文件内容已变化 (记录指纹 {src.sha256} != 当前 {snap.source_hashes[key]})"
            )
            issues.append(
                AuditIssue(
                    severity="warning",
                    code="SOURCE_FILE_DRIFT",
                    location=key,
                    message=drift_alerts[-1],
                )
            )

    diff_dict = None
    if baseline_spec is not None:
        diff_dict = compare_integrity(baseline_spec, spec, base_dir=base_dir).model_dump()

    return {
        "overall_data_sha256": snap.overall_sha256,
        "source_hashes": snap.source_hashes,
        "drift_alerts": drift_alerts,
        "series_summary": [st.model_dump() for st in snap.series_stats],
        "issues": [iss.model_dump() for iss in issues],
        "issue_counts": {
            "error": sum(1 for i in issues if i.severity == "error"),
            "warning": sum(1 for i in issues if i.severity == "warning"),
            "info": sum(1 for i in issues if i.severity == "info"),
        },
        "diff_vs_baseline": diff_dict,
    }
