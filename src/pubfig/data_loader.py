"""Universal read-only scientific data loader & transparent AI data probe.

Supports CSV, TSV, TXT (auto-sniffed delimiter), Excel, Parquet, Feather, JSON,
NPY, NPZ, MAT (v5 & v7.3 HDF5), HDF5, Pickle, and direct Python arrays/DataFrames/Tensors.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import pickle
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
import pandas as pd

from .schema import DataSourceSpec, PlotSpec


@dataclass
class LoadedDataset:
    """In-memory normalized read-only data representation (tabular + 2D matrices)."""

    df: pd.DataFrame = field(default_factory=pd.DataFrame)
    matrices: Dict[str, np.ndarray] = field(default_factory=dict)
    source_path: Optional[str] = None
    sha256: str = ""
    raw_notes: List[str] = field(default_factory=list)


# mtime-keyed cache so interactive style tweaks NEVER re-read disk
_FILE_CACHE: Dict[Tuple[str, str, str, float], LoadedDataset] = {}


def clear_data_cache() -> None:
    _FILE_CACHE.clear()


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def compute_inline_sha256(columns: Dict[str, Any], matrices: Dict[str, Any]) -> str:
    payload = json.dumps({"columns": columns, "matrices": matrices}, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _resolve_path(path_str: str, base_dir: Optional[Path] = None) -> Path:
    p = Path(path_str)
    if p.is_absolute() or p.exists():
        return p
    if base_dir is not None:
        cand = base_dir / p
        if cand.exists():
            return cand
    return p


def _to_numpy(obj: Any) -> np.ndarray:
    """Convert numpy array, list, or PyTorch/TF tensor cleanly to numpy without hard dependency."""
    if hasattr(obj, "detach") and callable(obj.detach):
        obj = obj.detach()
    if hasattr(obj, "cpu") and callable(obj.cpu):
        obj = obj.cpu()
    if hasattr(obj, "numpy") and callable(obj.numpy):
        return np.asarray(obj.numpy())
    return np.asarray(obj)


def _pad_columns_to_df(cols: Dict[str, Any]) -> pd.DataFrame:
    if not cols:
        return pd.DataFrame()
    clean: Dict[str, Any] = {}
    max_len = 0
    for k, v in cols.items():
        arr = _to_numpy(v).ravel()
        clean[str(k)] = arr
        max_len = max(max_len, len(arr))
    padded: Dict[str, Any] = {}
    for k, arr in clean.items():
        if len(arr) == max_len:
            padded[k] = arr
        else:
            pad = np.full(max_len, np.nan, dtype=object)
            pad[: len(arr)] = arr
            padded[k] = pad
    return pd.DataFrame(padded)


def _ingest_array(name: str, arr: np.ndarray, cols: Dict[str, Any], matrices: Dict[str, np.ndarray], notes: List[str]) -> None:
    arr = np.asarray(arr)
    if arr.ndim == 0:
        return
    if arr.ndim == 1:
        cols[name] = arr
    elif arr.ndim == 2:
        if arr.shape[0] == 1 or arr.shape[1] == 1:
            cols[name] = arr.ravel()
        else:
            matrices[name] = arr.astype(float, copy=False) if np.issubdtype(arr.dtype, np.number) else arr
    elif arr.ndim == 3:
        # Expose first up-to-6 slices transparently as 2D matrices so nothing is silently hidden
        n_slices = min(arr.shape[0], 6)
        for i in range(n_slices):
            matrices[f"{name}[{i}]"] = np.asarray(arr[i], dtype=float)
        notes.append(f"3D array '{name}' shape={arr.shape}: exposed first {n_slices} slices as '{name}[i]'")
    else:
        notes.append(f"Skipped >3D array '{name}' shape={arr.shape}; slice explicitly in Python before plotting.")


def _read_delimited_text(resolved: Path) -> pd.DataFrame:
    sample = resolved.read_text(encoding="utf-8", errors="replace")[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t ")
        sep = dialect.delimiter
    except Exception:
        sep = ","
    if sep == " ":
        return pd.read_csv(resolved, sep=r"\s+", engine="python")
    return pd.read_csv(resolved, sep=sep)


def load_file_dataset(
    path: Union[str, Path],
    sheet: Optional[Union[str, int]] = 0,
    key: Optional[str] = None,
    base_dir: Optional[Path] = None,
) -> LoadedDataset:
    """Load virtually any scientific data file into a cached read-only LoadedDataset."""
    resolved = _resolve_path(str(path), base_dir=base_dir)
    if not resolved.exists():
        raise FileNotFoundError(f"Data file not found: {resolved}")

    mtime = resolved.stat().st_mtime
    cache_key = (str(resolved.resolve()), str(sheet), str(key), mtime)
    if cache_key in _FILE_CACHE:
        return _FILE_CACHE[cache_key]

    sha = compute_file_sha256(resolved)
    ext = resolved.suffix.lower()
    df = pd.DataFrame()
    cols: Dict[str, Any] = {}
    matrices: Dict[str, np.ndarray] = {}
    notes: List[str] = []

    if ext == ".csv":
        df = pd.read_csv(resolved)
    elif ext == ".tsv":
        df = pd.read_csv(resolved, sep="\t")
    elif ext in {".txt", ".dat"}:
        df = _read_delimited_text(resolved)
    elif ext in {".xlsx", ".xls"}:
        df = pd.read_excel(resolved, sheet_name=sheet if sheet is not None else 0)
    elif ext == ".parquet":
        df = pd.read_parquet(resolved)
    elif ext == ".feather":
        df = pd.read_feather(resolved)
    elif ext == ".json":
        obj = json.loads(resolved.read_text(encoding="utf-8"))
        if key and isinstance(obj, dict) and key in obj:
            obj = obj[key]
        if isinstance(obj, list):
            df = pd.DataFrame(obj)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, list):
                    arr = np.asarray(v)
                    _ingest_array(str(k), arr, cols, matrices, notes)
            if cols:
                df = _pad_columns_to_df(cols)
    elif ext == ".npy":
        arr = np.load(resolved, allow_pickle=True)
        _ingest_array(resolved.stem, arr, cols, matrices, notes)
        if cols:
            df = _pad_columns_to_df(cols)
    elif ext == ".npz":
        npz = np.load(resolved, allow_pickle=True)
        for k in npz.files:
            if key and k != key:
                continue
            _ingest_array(str(k), npz[k], cols, matrices, notes)
        if cols:
            df = _pad_columns_to_df(cols)
    elif ext == ".mat":
        try:
            from scipy.io import loadmat

            mat = loadmat(resolved, squeeze_me=False)
            for k, v in mat.items():
                if k.startswith("__"):
                    continue
                if key and k != key:
                    continue
                arr = np.asarray(v)
                if arr.dtype.names:
                    # MATLAB struct: unpack first scalar struct fields cleanly
                    try:
                        elem = arr.ravel()[0]
                        for fn in arr.dtype.names:
                            _ingest_array(f"{k}.{fn}", np.asarray(elem[fn]), cols, matrices, notes)
                    except Exception:
                        notes.append(f"Skipped complex MATLAB struct '{k}'")
                else:
                    _ingest_array(str(k), arr, cols, matrices, notes)
        except NotImplementedError:
            # MATLAB v7.3 (HDF5) fallback
            import h5py  # type: ignore

            with h5py.File(resolved, "r") as hf:
                for k in hf.keys():
                    if key and k != key:
                        continue
                    if isinstance(hf[k], h5py.Dataset):
                        _ingest_array(str(k), np.asarray(hf[k]), cols, matrices, notes)
        if cols:
            df = _pad_columns_to_df(cols)
    elif ext in {".h5", ".hdf5"}:
        import h5py  # type: ignore

        with h5py.File(resolved, "r") as hf:
            def _visit(name: str, obj: Any) -> None:
                if isinstance(obj, h5py.Dataset):
                    if key and name != key:
                        return
                    _ingest_array(name, np.asarray(obj), cols, matrices, notes)

            hf.visititems(_visit)
        if cols:
            df = _pad_columns_to_df(cols)
    elif ext in {".pkl", ".pickle"}:
        with resolved.open("rb") as f:
            obj = pickle.load(f)
        if isinstance(obj, pd.DataFrame):
            df = obj.copy()
        elif isinstance(obj, dict):
            for k, v in obj.items():
                _ingest_array(str(k), _to_numpy(v), cols, matrices, notes)
            if cols:
                df = _pad_columns_to_df(cols)
        else:
            _ingest_array(resolved.stem, _to_numpy(obj), cols, matrices, notes)
            if cols:
                df = _pad_columns_to_df(cols)
    else:
        df = _read_delimited_text(resolved)

    dataset = LoadedDataset(df=df, matrices=matrices, source_path=str(resolved), sha256=sha, raw_notes=notes)
    _FILE_CACHE[cache_key] = dataset
    return dataset


def load_data_source(source: DataSourceSpec, base_dir: Optional[Path] = None) -> LoadedDataset:
    """Resolve a DataSourceSpec (external read-only file or inline data) into a LoadedDataset."""
    if source.kind == "file" and source.path:
        ds = load_file_dataset(source.path, sheet=source.sheet, key=source.key, base_dir=base_dir)
        if source.columns or source.matrices:
            df = ds.df.copy()
            for k, v in source.columns.items():
                if len(df) == 0 or len(v) == len(df):
                    df[k] = v
            mats = dict(ds.matrices)
            for k, m in source.matrices.items():
                mats[k] = np.asarray(m, dtype=float)
            return LoadedDataset(df=df, matrices=mats, source_path=ds.source_path, sha256=ds.sha256, raw_notes=ds.raw_notes)
        return ds

    df = _pad_columns_to_df(source.columns) if source.columns else pd.DataFrame()
    matrices = {k: np.asarray(m, dtype=float) for k, m in source.matrices.items()}
    sha = compute_inline_sha256(source.columns, source.matrices)
    return LoadedDataset(df=df, matrices=matrices, source_path=None, sha256=sha)


def save_arrays_bundle(
    output_npz: Union[str, Path],
    **arrays: Any,
) -> Path:
    """Helper for experiment scripts: normalize numpy/pandas/torch tensors into a clean .npz bundle."""
    out = Path(output_npz)
    out.parent.mkdir(parents=True, exist_ok=True)
    clean: Dict[str, np.ndarray] = {}
    for k, v in arrays.items():
        if isinstance(v, pd.DataFrame):
            for col in v.columns:
                clean[f"{k}__{col}" if len(arrays) > 1 else str(col)] = v[col].to_numpy()
        else:
            clean[k] = _to_numpy(v)
    np.savez(out, **clean)
    return out


def inspect_data_file(
    path: Union[str, Path],
    sheet: Optional[Union[str, int]] = 0,
    key: Optional[str] = None,
    preview_rows: int = 5,
) -> Dict[str, Any]:
    """Transparent data probe for AI Agents (Codex / DSH / Claude Code / Antigravity).

    Reports exact columns, dtypes, NaN counts, value ranges, sample values, matrices,
    and SHA-256 fingerprint WITHOUT silently altering or guessing semantics.
    """
    p = Path(path)
    ds = load_file_dataset(p, sheet=sheet, key=key)
    df = ds.df

    col_reports: List[Dict[str, Any]] = []
    for col in df.columns:
        s = df[col]
        n_total = int(len(s))
        n_nan = int(s.isna().sum())
        n_valid = n_total - n_nan
        is_num = bool(pd.api.types.is_numeric_dtype(s))
        entry: Dict[str, Any] = {
            "name": str(col),
            "dtype": str(s.dtype),
            "is_numeric": is_num,
            "n_total": n_total,
            "n_valid": n_valid,
            "n_nan": n_nan,
            "n_unique": int(s.nunique(dropna=True)),
        }
        if is_num and n_valid > 0:
            vals = pd.to_numeric(s, errors="coerce").dropna().to_numpy(dtype=float)
            entry["min"] = float(np.min(vals))
            entry["max"] = float(np.max(vals))
            entry["mean"] = float(np.mean(vals))
            entry["std"] = float(np.std(vals))
            entry["is_monotonic"] = bool(s.dropna().is_monotonic_increasing or s.dropna().is_monotonic_decreasing)
            entry["sample"] = [round(float(x), 6) for x in vals[:preview_rows]]
        else:
            vals_str = [str(x) for x in s.dropna().head(preview_rows).tolist()]
            entry["sample"] = vals_str
        col_reports.append(entry)

    mat_reports: List[Dict[str, Any]] = []
    for m_name, mat in ds.matrices.items():
        finite = mat[np.isfinite(mat)] if np.issubdtype(mat.dtype, np.number) else np.array([])
        mat_reports.append(
            {
                "name": m_name,
                "shape": list(mat.shape),
                "dtype": str(mat.dtype),
                "n_nan": int(np.isnan(mat).sum()) if np.issubdtype(mat.dtype, np.floating) else 0,
                "min": float(np.min(finite)) if len(finite) else None,
                "max": float(np.max(finite)) if len(finite) else None,
                "mean": float(np.mean(finite)) if len(finite) else None,
            }
        )

    return {
        "file": str(p.resolve()),
        "format": p.suffix.lower(),
        "sha256": ds.sha256,
        "nrows": int(len(df)),
        "ncols": int(len(df.columns)),
        "columns": col_reports,
        "matrices": mat_reports,
        "notes": ds.raw_notes,
    }


def rebase_data_path(path_str: str, old_base_dir: Optional[Path], new_base_dir: Path) -> str:
    """Rebase a relative external data path cleanly from `old_base_dir` to `new_base_dir`.

    Preserves portability with forward slashes (e.g. `../exp1/data.csv`). Falls back to
    an absolute POSIX-style path only when crossing drives on Windows (e.g. C: vs D:).
    """
    raw = Path(path_str)
    if raw.is_absolute():
        return path_str
    origin = (old_base_dir if old_base_dir is not None else Path.cwd()).resolve()
    abs_target = (origin / raw).resolve()
    new_root = new_base_dir.resolve()
    try:
        rel = os.path.relpath(str(abs_target), str(new_root))
        return rel.replace("\\", "/")
    except ValueError:
        return abs_target.as_posix()


def rebase_data_sources(spec: PlotSpec, old_base_dir: Optional[Path], new_base_dir: Path) -> PlotSpec:
    """Return a deep copy of `spec` with all relative file data_sources rebased to `new_base_dir`."""
    out = spec.model_copy(deep=True)
    if old_base_dir is not None and old_base_dir.resolve() == new_base_dir.resolve():
        return out
    for ds in out.data_sources.values():
        if ds.kind == "file" and ds.path:
            ds.path = rebase_data_path(ds.path, old_base_dir, new_base_dir)
    return out

