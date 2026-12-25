"""3-Way structural merge for Human-GUI + AI-Agent concurrent editing of PlotSpec."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Tuple

from .schema import PlotSpec


@dataclass
class MergeConflict:
    path: str
    base: Any
    local: Any
    remote: Any


@dataclass
class MergeResult:
    merged: PlotSpec
    conflicts: List[MergeConflict] = field(default_factory=list)
    local_preserved_paths: List[str] = field(default_factory=list)
    remote_applied_paths: List[str] = field(default_factory=list)


_IGNORED_META_KEYS = {"updated_at"}


def _is_id_dict_list(val: Any) -> bool:
    return isinstance(val, list) and len(val) > 0 and all(isinstance(x, dict) and "id" in x for x in val)


def _merge_id_list(
    base_l: List[Dict[str, Any]],
    local_l: List[Dict[str, Any]],
    remote_l: List[Dict[str, Any]],
    path: str,
    prefer: Literal["local", "remote"],
    conflicts: List[MergeConflict],
    local_kept: List[str],
    remote_applied: List[str],
) -> List[Dict[str, Any]]:
    b_map = {str(x["id"]): x for x in base_l}
    l_map = {str(x["id"]): x for x in local_l}
    r_map = {str(x["id"]): x for x in remote_l}

    # Order: remote items first (preserving AI order), then local-only newly added items
    ordered_ids: List[str] = []
    for item in remote_l:
        iid = str(item["id"])
        if iid not in ordered_ids:
            ordered_ids.append(iid)
    for item in local_l:
        iid = str(item["id"])
        if iid not in ordered_ids:
            ordered_ids.append(iid)

    out: List[Dict[str, Any]] = []
    for iid in ordered_ids:
        in_b, in_l, in_r = iid in b_map, iid in l_map, iid in r_map
        item_path = f"{path}[id={iid}]"
        if in_l and in_r:
            b_item = b_map.get(iid, {})
            merged_item = _merge_node(
                b_item, l_map[iid], r_map[iid], item_path, prefer, conflicts, local_kept, remote_applied
            )
            out.append(merged_item)
        elif in_l and not in_r:
            if not in_b:
                # Newly added locally
                out.append(l_map[iid])
                local_kept.append(item_path)
            elif l_map[iid] == b_map[iid]:
                # Deleted remotely, untouched locally -> accept remote deletion
                remote_applied.append(f"{item_path} (deleted)")
            else:
                # Edited locally but deleted remotely -> conflict
                conflicts.append(MergeConflict(item_path, b_map[iid], l_map[iid], None))
                if prefer == "local":
                    out.append(l_map[iid])
        elif in_r and not in_l:
            if not in_b:
                # Newly added remotely (by AI)
                out.append(r_map[iid])
                remote_applied.append(item_path)
            elif r_map[iid] == b_map[iid]:
                # Deleted locally, untouched remotely -> keep local deletion
                local_kept.append(f"{item_path} (deleted)")
            else:
                # Edited remotely but deleted locally -> conflict
                conflicts.append(MergeConflict(item_path, b_map[iid], None, r_map[iid]))
                if prefer == "remote":
                    out.append(r_map[iid])
    return out


def _merge_node(
    base: Any,
    local: Any,
    remote: Any,
    path: str,
    prefer: Literal["local", "remote"],
    conflicts: List[MergeConflict],
    local_kept: List[str],
    remote_applied: List[str],
) -> Any:
    if local == remote:
        return local
    if local == base:
        if remote != base:
            remote_applied.append(path)
        return remote
    if remote == base:
        if local != base:
            local_kept.append(path)
        return local

    # Both changed differently: recurse into dicts or ID-keyed lists
    if isinstance(base, dict) and isinstance(local, dict) and isinstance(remote, dict):
        merged: Dict[str, Any] = {}
        all_keys = list(dict.fromkeys(list(base.keys()) + list(local.keys()) + list(remote.keys())))
        for k in all_keys:
            child_path = f"{path}.{k}" if path else str(k)
            if path == "meta" and k in _IGNORED_META_KEYS:
                merged[k] = remote.get(k, local.get(k))
                continue
            in_b, in_l, in_r = k in base, k in local, k in remote
            bv = base.get(k)
            lv = local.get(k)
            rv = remote.get(k)
            if in_l and in_r:
                merged[k] = _merge_node(bv, lv, rv, child_path, prefer, conflicts, local_kept, remote_applied)
            elif in_l and not in_r:
                if not in_b:
                    merged[k] = lv
                    local_kept.append(child_path)
                elif lv != bv:
                    conflicts.append(MergeConflict(child_path, bv, lv, None))
                    if prefer == "local":
                        merged[k] = lv
            elif in_r and not in_l:
                if not in_b:
                    merged[k] = rv
                    remote_applied.append(child_path)
                elif rv != bv:
                    conflicts.append(MergeConflict(child_path, bv, None, rv))
                    if prefer == "remote":
                        merged[k] = rv
        return merged

    if (_is_id_dict_list(base) or not base) and (_is_id_dict_list(local) or not local) and (_is_id_dict_list(remote) or not remote):
        if isinstance(base, list) and isinstance(local, list) and isinstance(remote, list):
            if _is_id_dict_list(local) or _is_id_dict_list(remote) or _is_id_dict_list(base):
                return _merge_id_list(base, local, remote, path, prefer, conflicts, local_kept, remote_applied)

    # Leaf conflict!
    conflicts.append(MergeConflict(path=path, base=base, local=local, remote=remote))
    return local if prefer == "local" else remote


def merge_plot_specs(
    base: PlotSpec,
    local: PlotSpec,
    remote: PlotSpec,
    prefer: Literal["local", "remote"] = "local",
) -> MergeResult:
    """Perform a 3-way field-level merge of `local` (GUI) and `remote` (AI/disk) against `base`.

    Non-conflicting edits (e.g. GUI changes fontsize while AI changes title) merge cleanly
    with ZERO data loss and ZERO conflicts! True same-field conflicts are returned explicitly
    and resolved according to `prefer`.
    """
    b_dict = base.model_dump(mode="python")
    l_dict = local.model_dump(mode="python")
    r_dict = remote.model_dump(mode="python")

    conflicts: List[MergeConflict] = []
    local_kept: List[str] = []
    remote_applied: List[str] = []

    merged_dict = _merge_node(b_dict, l_dict, r_dict, "", prefer, conflicts, local_kept, remote_applied)
    merged_spec = PlotSpec.model_validate(merged_dict)
    return MergeResult(
        merged=merged_spec,
        conflicts=conflicts,
        local_preserved_paths=local_kept,
        remote_applied_paths=remote_applied,
    )
