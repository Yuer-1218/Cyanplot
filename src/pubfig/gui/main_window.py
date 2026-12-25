"""PubFig Desktop Studio Main Window: Multi-tab, Before/After Live Compare, Data Integrity Lock, and Single-Instance IPC."""

from __future__ import annotations

import hashlib
import json
import sys
import time
import traceback
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from ..ai_copilot import AIEditResult, detect_available_backends, run_ai_edit, try_local_ai_edit
from ..auditor import DataIntegritySnapshot, compare_integrity, compute_data_snapshot, lock_spec_fingerprints, run_full_audit
from ..bilingual import LangCode, detect_spec_language, switch_spec_language
from ..codegen import save_standalone_python
from ..data_loader import rebase_data_sources
from ..gallery import build_sample, save_to_user_gallery
from ..host_bridge import HostContext, detect_caller_host, record_gui_event
from ..merge import MergeResult, merge_plot_specs
from ..renderer import export_figure
from ..schema import PlotSpec, ensure_plot_json_path
from ..style_sync import StyleSyncOptions, sync_style
from ..themes import FONT_PRESETS
from .canvas import BeforeAfterCompareWidget, LaTeXRenderWorker, ScriptPreviewWidget
from .dialogs import DataRecommendDialog, GalleryDialog, LaTeXPreviewDialog, StyleSyncDialog
from .inspector import PropertyInspector
from .ipc import LocalIPCServer, write_active_session
from .qt_compat import (
    APP_STYLESHEET,
    QT_API,
    QtCore,
    QtGui,
    QtWidgets,
    Signal,
    exec_app,
    exec_dialog,
    qt_horiz,
    qt_user_role,
)


def _spec_digest(spec: PlotSpec) -> str:
    # Ignore updated_at timestamp so pure timestamps don't trigger false diffs
    d = spec.model_dump(mode="json")
    d.get("meta", {}).pop("updated_at", None)
    return hashlib.sha256(str(d).encode("utf-8")).hexdigest()[:16]


class AICopilotWorker(QtCore.QThread):
    """Runs external Host Agent / Codex CLI / Claude CLI / API plot edits off the Qt UI thread."""

    finished_result = Signal(object, object, float)  # (target_tab, AIEditResult, elapsed_ms)

    def __init__(
        self,
        target_tab: Any,
        spec: PlotSpec,
        instruction: str,
        backend: str,
        active_ax: int,
        active_series: int,
        host: HostContext,
        spec_path: Optional[Path],
    ):
        super().__init__()
        self._target_tab = target_tab
        self._spec = spec.model_copy(deep=True)
        self._instruction = instruction
        self._backend = backend
        self._active_ax = active_ax
        self._active_series = active_series
        self._host = host
        self._spec_path = spec_path

    def run(self) -> None:
        t0 = time.perf_counter()
        res = run_ai_edit(
            self._spec,
            self._instruction,
            backend=self._backend,
            active_ax=self._active_ax,
            active_series=self._active_series,
            host=self._host,
            spec_path=self._spec_path,
        )
        self.finished_result.emit(self._target_tab, res, (time.perf_counter() - t0) * 1000.0)


class BilingualSwitchWorker(QtCore.QThread):
    """Translates figure text layer (EN <-> ZH) off the Qt UI thread while preserving $LaTeX$ math & SHA-256 data."""

    finished_lang = Signal(object, object, str, float)  # (target_tab, updated_spec, note, elapsed_ms)
    failed_lang = Signal(str)

    def __init__(
        self,
        target_tab: Any,
        spec: PlotSpec,
        target_lang: LangCode,
        force_retranslate: bool,
        host: HostContext,
        backend: str,
    ):
        super().__init__()
        self._target_tab = target_tab
        self._spec = spec.model_copy(deep=True)
        self._target_lang = target_lang
        self._force_retranslate = force_retranslate
        self._host = host
        self._backend = backend

    def run(self) -> None:
        t0 = time.perf_counter()
        try:
            updated, note, _ = switch_spec_language(
                self._spec,
                self._target_lang,
                use_ai=self._backend != "local",
                force_retranslate=self._force_retranslate,
                host=self._host,
                backend=self._backend,
            )
            self.finished_lang.emit(self._target_tab, updated, note, (time.perf_counter() - t0) * 1000.0)
        except Exception as exc:
            self.failed_lang.emit(str(exc))


class PlotTab(QtWidgets.QWidget):
    """Represents one open .plot.json figure with Baseline Pin, Undo/Redo, Live File Watch, and Integrity Diff."""

    state_changed = Signal()

    def __init__(self, spec: PlotSpec, file_path: Optional[Path] = None, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.file_path: Optional[Path] = file_path.resolve() if file_path else None
        self.base_dir: Optional[Path] = self.file_path.parent if self.file_path else None

        # Three distinct states for safe Human-AI 3-way co-editing:
        #   baseline_spec     : pinned Left-pane "Before" snapshot (updated on Accept/Save)
        #   disk_spec         : latest committed state on disk (never clobbered by local Discard!)
        #   _merge_base_spec  : common ancestor for 3-way merge against external AI edits
        #   current_spec      : live editable GUI working copy
        self.baseline_spec: PlotSpec = spec.model_copy(deep=True)
        self.disk_spec: PlotSpec = spec.model_copy(deep=True)
        self._merge_base_spec: PlotSpec = spec.model_copy(deep=True)
        self.current_spec: PlotSpec = spec.model_copy(deep=True)
        self._baseline_digest: str = _spec_digest(self.baseline_spec)
        self._disk_digest: str = _spec_digest(self.disk_spec)
        self.last_merge_note: str = ""

        # History pointer model + deferred commit during high-FPS slider scrubbing
        self._history: List[str] = [self.current_spec.to_json(indent=0)]
        self._history_idx: int = 0
        self._pending_commit: bool = False
        self._commit_timer = QtCore.QTimer(self)
        self._commit_timer.setSingleShot(True)
        self._commit_timer.setInterval(160)
        self._commit_timer.timeout.connect(self.flush_pending_commit)

        self._in_modal_sync: bool = False
        self.before_save_hook: Optional[Callable[[], Any]] = None
        self._last_disk_mtime: float = self.file_path.stat().st_mtime if (self.file_path and self.file_path.exists()) else 0.0
        self._last_disk_hash: str = ""
        self._disk_hash_verified: bool = False
        if self.file_path and self.file_path.exists():
            loaded_init, init_hash, _ = self._load_disk_spec_with_retry(retries=1, delay_s=0.0)
            if loaded_init is not None and init_hash:
                self._last_disk_hash = init_hash
                self._disk_hash_verified = True

        # Cached SHA-256 data snapshots (pure visual tweaks run in <0.2ms instead of re-hashing CSVs!)
        self._base_snap_key: str = ""
        self._cached_base_snap: Optional[DataIntegritySnapshot] = None
        self._cur_snap_key: str = ""
        self._cached_cur_snap: Optional[DataIntegritySnapshot] = None
        self._before_dirty: bool = True

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.compare_widget = BeforeAfterCompareWidget(self)
        lay.addWidget(self.compare_widget)

        self.compare_widget.accept_requested.connect(self.accept_and_save)
        self.compare_widget.revert_requested.connect(self.discard_and_revert)
        self.compare_widget.compare_toggled.connect(self._on_compare_toggled)
        self.compare_widget.after_canvas.spec_mutated.connect(self.on_canvas_mutated)

        # Render After ONCE and immediately capture crisp <2ms QPixmap snapshot for instant Before/After toggle!
        self.render_after()
        self._capture_baseline_pixmap()

    def _data_binding_key(self, spec: PlotSpec) -> str:
        parts = [
            (k, ds.kind, ds.path, ds.sheet, ds.key, ds.sha256)
            for k, ds in sorted(spec.data_sources.items())
        ]
        s_parts = [
            (ax.id, s.id, s.type, s.data_source, s.x, s.y, tuple(s.y_columns), s.z, s.yerr, s.y_lower, s.y_upper)
            for ax in spec.axes
            for s in ax.series
        ]
        return repr((parts, s_parts))

    def _get_cached_snapshots(self, force_refresh: bool = False) -> Tuple[DataIntegritySnapshot, DataIntegritySnapshot]:
        bk = self._data_binding_key(self.baseline_spec)
        if force_refresh or self._cached_base_snap is None or bk != self._base_snap_key:
            self._cached_base_snap = compute_data_snapshot(self.baseline_spec, base_dir=self.base_dir)
            self._base_snap_key = bk
        ck = self._data_binding_key(self.current_spec)
        if force_refresh or self._cached_cur_snap is None or ck != self._cur_snap_key:
            self._cached_cur_snap = (
                self._cached_base_snap if ck == bk else compute_data_snapshot(self.current_spec, base_dir=self.base_dir)
            )
            self._cur_snap_key = ck
        return self._cached_base_snap, self._cached_cur_snap

    def _capture_baseline_pixmap(self) -> None:
        """Grab <2ms QPixmap directly from After canvas when current_spec == baseline_spec (zero extra Matplotlib render!)."""
        pm = self.compare_widget.after_canvas.grab_snapshot_pixmap()
        if pm is not None and not pm.isNull():
            self.compare_widget.before_canvas.set_snapshot_pixmap(pm)
            self._before_dirty = False
        else:
            self._before_dirty = True

    def _on_compare_toggled(self, enabled: bool) -> None:
        if enabled and self._before_dirty:
            self.compare_widget.before_canvas.render(self.baseline_spec, base_dir=self.base_dir, use_tex=False)
            self._before_dirty = False

    def _read_disk_bytes_and_hash(self) -> Tuple[Optional[bytes], str]:
        if self.file_path and self.file_path.exists():
            try:
                raw = self.file_path.read_bytes()
                return raw, hashlib.sha256(raw).hexdigest()[:16]
            except OSError:
                return None, ""
        return None, ""

    def _read_disk_hash(self) -> str:
        return self._read_disk_bytes_and_hash()[1]

    def _load_disk_spec_with_retry(
        self, retries: int = 3, delay_s: float = 0.04
    ) -> Tuple[Optional[PlotSpec], str, Optional[Exception]]:
        """Atomically read bytes + hash + parse PlotSpec from the same snapshot; fail closed on half-written JSON."""
        last_err: Optional[Exception] = None
        last_hash: str = ""
        for attempt in range(max(1, retries)):
            raw, h = self._read_disk_bytes_and_hash()
            last_hash = h
            if raw is None:
                return None, "", FileNotFoundError(str(self.file_path))
            try:
                parsed = json.loads(raw.decode("utf-8"))
                spec = PlotSpec.model_validate(parsed)
                return spec, h, None
            except Exception as exc:
                last_err = exc
                if attempt + 1 < retries and delay_s > 0:
                    time.sleep(delay_s)
        return None, last_hash, last_err

    @property
    def has_local_unsaved_changes(self) -> bool:
        """True when the GUI holds in-memory edits not yet written to disk."""
        return self._disk_digest != _spec_digest(self.current_spec)

    @property
    def has_external_disk_changes(self) -> bool:
        """True when an external Agent/process has modified disk since our last pinned baseline."""
        return self._baseline_digest != self._disk_digest

    @property
    def has_unaccepted_changes(self) -> bool:
        return self._baseline_digest != _spec_digest(self.current_spec) or self.has_external_disk_changes

    def _refresh_anchor_digests(self) -> None:
        self._baseline_digest = _spec_digest(self.baseline_spec)
        self._disk_digest = _spec_digest(self.disk_spec)

    def schedule_deferred_commit(self) -> None:
        """Defer JSON history serialization & diff banner updates during high-FPS slider dragging (zero stutter)."""
        self._pending_commit = True
        self._commit_timer.start()

    def flush_pending_commit(self) -> None:
        if not self._pending_commit:
            return
        self._commit_timer.stop()
        self._pending_commit = False
        self.record_history()
        self._update_diff_banner(force_rehash=False)
        self.state_changed.emit()

    def display_title(self) -> str:
        name = self.file_path.name if self.file_path else (self.current_spec.meta.title[:22] or "Untitled")
        return f"● {name}" if self.has_unaccepted_changes else name

    def record_history(self) -> None:
        """Record the post-mutation snapshot onto the undo/redo history stack."""
        cur_json = self.current_spec.to_json(indent=0)
        if cur_json == self._history[self._history_idx]:
            return
        self._history = self._history[: self._history_idx + 1]
        self._history.append(cur_json)
        if len(self._history) > 50:
            self._history.pop(0)
        self._history_idx = len(self._history) - 1

    def undo(self) -> bool:
        self.flush_pending_commit()
        if self._history_idx <= 0:
            return False
        self._history_idx -= 1
        self.current_spec = PlotSpec.model_validate_json(self._history[self._history_idx])
        self.render_after()
        self.state_changed.emit()
        return True

    def redo(self) -> bool:
        self.flush_pending_commit()
        if self._history_idx + 1 >= len(self._history):
            return False
        self._history_idx += 1
        self.current_spec = PlotSpec.model_validate_json(self._history[self._history_idx])
        self.render_after()
        self.state_changed.emit()
        return True

    def render_both(self) -> None:
        self.render_after(force_rehash=True)
        # Since render_both is called right after accepting baseline == current, copy pixmap in <2ms!
        if self._baseline_digest == _spec_digest(self.current_spec):
            self._capture_baseline_pixmap()
        else:
            self._before_dirty = True
            if self.compare_widget.is_compare_mode:
                self.compare_widget.before_canvas.render(self.baseline_spec, base_dir=self.base_dir, use_tex=False)
                self._before_dirty = False

    def render_after(self, force_rehash: bool = False) -> None:
        self.compare_widget.after_canvas.render(self.current_spec, base_dir=self.base_dir, use_tex=False)
        self._update_diff_banner(force_rehash=force_rehash)

    def render_after_fast(self, scope: str) -> None:
        """Ultra-fast in-place visual update with deferred JSON bookkeeping (ZERO fig.clear(), ZERO layout jump!)."""
        mpl_scope = "series" if scope == "series" else ("style" if scope == "style_fast" else "axes")
        self.compare_widget.after_canvas.fast_update(self.current_spec, scope=mpl_scope)
        self.schedule_deferred_commit()

    def _update_diff_banner(self, force_rehash: bool = False) -> None:
        sb, sa = self._get_cached_snapshots(force_refresh=force_rehash)
        diff = compare_integrity(self.baseline_spec, self.current_spec, base_dir=self.base_dir, snap_before=sb, snap_after=sa)
        self.compare_widget.update_diff_status(self.has_unaccepted_changes, diff)

    def on_canvas_mutated(self, reason: str) -> None:
        # Blit drag already placed the artist visually — just record history + lightweight diff banner!
        self._pending_commit = False
        self._commit_timer.stop()
        self.record_history()
        self._update_diff_banner(force_rehash=False)
        record_gui_event(str(self.file_path) if self.file_path else None, reason, source="canvas")
        self.state_changed.emit()

    def _merge_external_spec(
        self,
        base_spec: PlotSpec,
        local_spec: PlotSpec,
        loaded: PlotSpec,
        interactive_conflict: bool = True,
    ) -> Optional[MergeResult]:
        """3-way merge external AI/disk spec with local GUI edits; never silently clobbers unsaved edits."""
        res = merge_plot_specs(base_spec, local_spec, loaded, prefer="local")
        if res.conflicts and interactive_conflict:
            conflict_lines = "\n".join(
                f"• {c.path}: 界面={c.local!r} vs AI/磁盘={c.remote!r}" for c in res.conflicts[:6]
            )
            sb = QtWidgets.QMessageBox.StandardButton if hasattr(QtWidgets.QMessageBox, "StandardButton") else QtWidgets.QMessageBox
            ans = QtWidgets.QMessageBox.question(
                self,
                "协同编辑同字段冲突",
                f"检测到你与 AI 同时修改了以下相同字段：\n{conflict_lines}\n\n"
                "• 点「Yes」：保留你的修改（其余非冲突 AI 改动自动合并）\n"
                "• 点「No」：采用 AI/磁盘版本（其余非冲突你的改动自动合并）\n"
                "• 点「Cancel」：取消本次同步/保存",
                sb.Yes | sb.No | sb.Cancel,
                sb.Yes,
            )
            if ans == sb.Cancel:
                return None
            if ans == sb.No:
                res = merge_plot_specs(base_spec, local_spec, loaded, prefer="remote")
        return res

    def _resolve_synced_candidate(
        self, max_cas_attempts: int = 5
    ) -> Tuple[bool, Optional[PlotSpec], Optional[PlotSpec], str]:
        """Fail-closed + CAS-verified 3-way merge against latest disk state before any Save or Save-As.

        Guarantees:
          1. Never overwrites an incomplete / half-written / corrupted JSON file on disk.
          2. Never clobbers newer external edits arriving while a conflict confirmation dialog is open.
          3. Always returns (ok, merged_candidate, observed_disk_spec, verified_disk_hash).
        """
        base_snapshot = self._merge_base_spec.model_copy(deep=True)
        local_snapshot = self.current_spec.model_copy(deep=True)

        if not self.file_path or not self.file_path.exists():
            return True, local_snapshot, self.disk_spec.model_copy(deep=True), ""

        for _ in range(max_cas_attempts):
            _, cur_hash = self._read_disk_bytes_and_hash()
            if cur_hash and cur_hash == self._last_disk_hash and self._disk_hash_verified:
                return True, local_snapshot.model_copy(deep=True), self.disk_spec.model_copy(deep=True), cur_hash

            loaded, loaded_hash, err = self._load_disk_spec_with_retry(retries=3, delay_s=0.04)
            if loaded is None:
                QtWidgets.QMessageBox.warning(
                    self,
                    "无法保存：磁盘工程文件不完整",
                    f"检测到磁盘上的 `{self.file_path.name}` 可能尚未写完或 JSON 格式损坏，已中止操作以避免覆盖外部写入：\n\n{err}",
                )
                return False, None, None, ""

            res = self._merge_external_spec(base_snapshot, local_snapshot, loaded, interactive_conflict=True)
            if res is None:
                return False, None, None, ""

            # Compare-And-Swap re-check: did disk change AGAIN while conflict confirmation was open?
            _, post_hash = self._read_disk_bytes_and_hash()
            if post_hash != loaded_hash:
                continue

            return True, res.merged, loaded, loaded_hash

        QtWidgets.QMessageBox.warning(
            self,
            "检测到持续并发写入",
            "在冲突确认期间磁盘文件被外部持续修改，已中止保存以避免覆盖最新改动。请稍后重试。",
        )
        return False, None, None, ""

    def sync_latest_disk_for_save_as(self) -> Tuple[bool, Optional[PlotSpec]]:
        """Pull & CAS-merge latest external disk changes so Save-As never misses recent AI edits or overwrites bad JSON."""
        self.flush_pending_commit()
        if self._in_modal_sync:
            return False, None
        self._in_modal_sync = True
        try:
            ok, candidate, observed_disk, expected_hash = self._resolve_synced_candidate(max_cas_attempts=5)
            if not ok or candidate is None:
                return False, None
            if observed_disk is not None and expected_hash and expected_hash != self._last_disk_hash:
                self.current_spec = candidate.model_copy(deep=True)
                self.disk_spec = observed_disk.model_copy(deep=True)
                self._merge_base_spec = observed_disk.model_copy(deep=True)
                self._refresh_anchor_digests()
                self._last_disk_hash = expected_hash
                self._disk_hash_verified = True
                if self.file_path and self.file_path.exists():
                    self._last_disk_mtime = self.file_path.stat().st_mtime
                self.record_history()
                self.render_after()
                self.state_changed.emit()
            return True, candidate
        finally:
            self._in_modal_sync = False

    def _confirm_normalized_overwrite(self, raw_path: Path, normalized_path: Path) -> bool:
        """If appending .plot.json caused target to collide with an existing file, explicitly confirm before overwriting."""
        if normalized_path != raw_path and normalized_path.exists():
            sb = QtWidgets.QMessageBox.StandardButton if hasattr(QtWidgets.QMessageBox, "StandardButton") else QtWidgets.QMessageBox
            ans = QtWidgets.QMessageBox.question(
                self,
                "目标文件已存在",
                f"补全后缀后的目标工程文件已存在：\n{normalized_path}\n\n是否确认覆盖？",
                sb.Yes | sb.No,
                sb.No,
            )
            return ans == sb.Yes
        return True

    def accept_and_save(self, prompt_if_unsaved: bool = True) -> bool:
        self.flush_pending_commit()
        if self._in_modal_sync:
            return False
        if self.before_save_hook is not None:
            self.before_save_hook()
        self._in_modal_sync = True
        try:
            old_base_dir = self.base_dir
            newly_bound = False
            target_path = self.file_path
            target_base_dir = self.base_dir
            if target_path is None:
                if not prompt_if_unsaved:
                    return False
                fp, _ = QtWidgets.QFileDialog.getSaveFileName(
                    self, "保存 PubFig 工程文件", "figure.plot.json", "PubFig Spec (*.plot.json)"
                )
                if not fp:
                    return False
                raw_chosen = Path(fp).resolve()
                dst = ensure_plot_json_path(fp)
                if not self._confirm_normalized_overwrite(raw_chosen, dst):
                    return False
                target_path = dst
                target_base_dir = dst.parent
                newly_bound = True

            max_outer_cas = 5
            for _ in range(max_outer_cas):
                if newly_bound:
                    candidate = self.current_spec.model_copy(deep=True)
                    if old_base_dir is not None and old_base_dir != target_base_dir:
                        candidate = rebase_data_sources(candidate, old_base_dir, target_base_dir)
                    expected_hash = self._read_disk_hash() if target_path.exists() else ""
                else:
                    ok, candidate, _observed_disk, expected_hash = self._resolve_synced_candidate(max_cas_attempts=5)
                    if not ok or candidate is None:
                        return False

                # Check for data drift before relocking hashes
                audit = run_full_audit(candidate, base_dir=target_base_dir)
                force_relock = False
                if audit.get("drift_alerts"):
                    ans = QtWidgets.QMessageBox.question(
                        self,
                        "检测到原始数据文件变更",
                        "磁盘上的原始数据文件已发生变化：\n"
                        + "\n".join(audit["drift_alerts"])
                        + "\n\n是否确认接纳新数据并更新锁定指纹？\n（选「否」将保留数据变更提醒，仅保存样式修改）",
                    )
                    yes_btn = QtWidgets.QMessageBox.StandardButton.Yes if hasattr(QtWidgets.QMessageBox, "StandardButton") else QtWidgets.QMessageBox.Yes
                    force_relock = ans == yes_btn

                    # CAS check: did disk change while data-drift confirmation dialog was open?
                    if not newly_bound and target_path.exists() and self._read_disk_hash() != expected_hash:
                        continue

                lock_spec_fingerprints(candidate, base_dir=target_base_dir, force=force_relock)

                # Final pre-write CAS verification right before atomic os.replace!
                if not newly_bound and target_path.exists() and self._read_disk_hash() != expected_hash:
                    continue

                candidate.save(target_path)
                self.file_path = target_path
                self.base_dir = target_base_dir
                self._last_disk_mtime = self.file_path.stat().st_mtime
                self._last_disk_hash = self._read_disk_hash()
                self._disk_hash_verified = True

                self.current_spec = candidate
                self.baseline_spec = candidate.model_copy(deep=True)
                self.disk_spec = candidate.model_copy(deep=True)
                self._merge_base_spec = candidate.model_copy(deep=True)
                self._refresh_anchor_digests()
                self.record_history()
                self.render_both()
                record_gui_event(str(self.file_path), "采纳并覆盖保存基准版", source="save")
                self.state_changed.emit()
                return True

            QtWidgets.QMessageBox.warning(
                self,
                "检测到持续并发写入",
                "保存期间磁盘文件持续发生外部修改，已中止保存以避免覆盖最新改动。请稍后重试。",
            )
            return False
        finally:
            self._in_modal_sync = False

    def discard_local_changes(self) -> None:
        """Discard ONLY unsaved GUI edits without touching disk (preserves AI edits already written to disk!)."""
        self._pending_commit = False
        self._commit_timer.stop()
        if self.file_path and self.file_path.exists():
            loaded, h, _ = self._load_disk_spec_with_retry(retries=2, delay_s=0.03)
            if loaded is not None:
                self.disk_spec = loaded.model_copy(deep=True)
                self._merge_base_spec = loaded.model_copy(deep=True)
                self._last_disk_mtime = self.file_path.stat().st_mtime
                self._last_disk_hash = h
                self._disk_hash_verified = True
        self._refresh_anchor_digests()
        self.current_spec = self.disk_spec.model_copy(deep=True)
        self.record_history()
        self.render_after()
        self.state_changed.emit()

    def discard_and_revert(self) -> None:
        """Diff-bar Revert: drops local edits safely; only writes baseline to disk if explicitly reverting an AI edit."""
        self._pending_commit = False
        self._commit_timer.stop()
        # Refresh disk state first in case AI wrote disk before poll ticked
        if self.file_path and self.file_path.exists():
            cur_hash = self._read_disk_hash()
            if cur_hash and (cur_hash != self._last_disk_hash or not self._disk_hash_verified):
                loaded, h, _ = self._load_disk_spec_with_retry(retries=2, delay_s=0.03)
                if loaded is not None:
                    self.disk_spec = loaded.model_copy(deep=True)
                    self._merge_base_spec = loaded.model_copy(deep=True)
                    self._refresh_anchor_digests()
                    self._last_disk_hash = h
                    self._disk_hash_verified = True
                    self._last_disk_mtime = self.file_path.stat().st_mtime

        if not self.has_external_disk_changes:
            # Pure local GUI edits -> restore memory only, NEVER touch disk
            self.current_spec = self.baseline_spec.model_copy(deep=True)
            self.record_history()
            self.render_after()
            self.state_changed.emit()
            return

        if self.has_local_unsaved_changes:
            # Both local edits AND AI disk edits exist: ask whether to drop local only (safe default!) or revert disk too
            sb = QtWidgets.QMessageBox.StandardButton if hasattr(QtWidgets.QMessageBox, "StandardButton") else QtWidgets.QMessageBox
            ans = QtWidgets.QMessageBox.question(
                self,
                "存在 AI 磁盘改动",
                "磁盘文件已包含 AI 写入的新修改。\n\n"
                "• 点「Yes」：仅放弃你的界面未保存修改（保留 AI 已写入磁盘的修改）\n"
                "• 点「No」：将磁盘文件也强制回滚到改前基准版",
                sb.Yes | sb.No | sb.Cancel,
                sb.Yes,
            )
            if ans == sb.Cancel:
                return
            if ans == sb.Yes:
                self.discard_local_changes()
                return

        # Explicit revert of AI-edited disk back to pinned Before baseline (abort if disk is half-written)
        if self.file_path and self.file_path.exists():
            loaded_chk, _, err = self._load_disk_spec_with_retry(retries=2, delay_s=0.03)
            if loaded_chk is None:
                QtWidgets.QMessageBox.warning(
                    self,
                    "无法回滚：磁盘文件正在写入或损坏",
                    f"磁盘上的 `{self.file_path.name}` 当前不可解析，已中止回滚：\n\n{err}",
                )
                return
            self.baseline_spec.save(self.file_path)
            self._last_disk_mtime = self.file_path.stat().st_mtime
            self._last_disk_hash = self._read_disk_hash()
            self._disk_hash_verified = True

        self.current_spec = self.baseline_spec.model_copy(deep=True)
        self.disk_spec = self.baseline_spec.model_copy(deep=True)
        self._merge_base_spec = self.baseline_spec.model_copy(deep=True)
        self._refresh_anchor_digests()
        self.record_history()
        self.render_after()
        self.state_changed.emit()

    def poll_external_change(self) -> bool:
        """Detect live AI edits on disk and 3-way merge cleanly with CAS protection & fail-closed JSON loading."""
        if self._in_modal_sync or not self.file_path or not self.file_path.exists():
            return False
        mt = self.file_path.stat().st_mtime
        new_hash = self._read_disk_hash()
        if mt == self._last_disk_mtime and new_hash == self._last_disk_hash and self._disk_hash_verified:
            return False
        if new_hash == self._last_disk_hash and self._disk_hash_verified:
            self._last_disk_mtime = mt
            return False

        self.flush_pending_commit()
        self._in_modal_sync = True
        try:
            base_snapshot = self._merge_base_spec.model_copy(deep=True)
            local_snapshot = self.current_spec.model_copy(deep=True)
            had_local = self.has_local_unsaved_changes

            for _ in range(5):
                loaded, loaded_hash, _err = self._load_disk_spec_with_retry(retries=2, delay_s=0.03)
                if loaded is None:
                    # Half-written or invalid JSON: NEVER cache bad hash or mtime!
                    return False
                if loaded_hash == self._last_disk_hash and self._disk_hash_verified:
                    self._last_disk_mtime = self.file_path.stat().st_mtime
                    return False

                if had_local:
                    res = self._merge_external_spec(base_snapshot, local_snapshot, loaded, interactive_conflict=True)
                    if res is None:
                        return False
                    # CAS re-check: if a newer write arrived during conflict dialog, re-sync against T2!
                    if self._read_disk_hash() != loaded_hash:
                        continue
                    merged_spec = res.merged
                    note = (
                        f"已三方合并 AI 改动（保留本地 {len(res.local_preserved_paths)} 处、应用 AI {len(res.remote_applied_paths)} 处）"
                    )
                else:
                    merged_spec = loaded.model_copy(deep=True)
                    note = "已实时加载 AI/外部更新"

                self.current_spec = merged_spec
                self.disk_spec = loaded.model_copy(deep=True)
                self._merge_base_spec = loaded.model_copy(deep=True)
                self._refresh_anchor_digests()
                self._last_disk_hash = loaded_hash
                self._disk_hash_verified = True
                self._last_disk_mtime = self.file_path.stat().st_mtime
                self.last_merge_note = note
                self.record_history()
                self.render_after()
                if self.has_unaccepted_changes:
                    self.compare_widget.set_compare_mode(True)
                self.state_changed.emit()
                return True
            return False
        finally:
            self._in_modal_sync = False


class PubFigMainWindow(QtWidgets.QMainWindow):
    """Main PubFig Studio window with sleek modern UI, zero-jump artboard, deep Host-Agent linkage, and IPC."""

    ipc_open_signal = Signal(list)
    ipc_host_signal = Signal(dict)

    def __init__(self, initial_targets: Optional[List[str]] = None, host: Optional[HostContext] = None):
        super().__init__()
        self.host: HostContext = host or detect_caller_host()
        self.ui_lang: str = "zh"
        self.setWindowTitle("Cyanplot Studio")
        self.resize(1380, 840)

        self._latex_worker: Optional[LaTeXRenderWorker] = None
        self._ai_worker: Optional[AICopilotWorker] = None
        self._lang_worker: Optional[BilingualSwitchWorker] = None

        self._build_toolbar()
        self._build_central()
        self._build_shortcuts()
        self._refresh_host_linkage_ui()
        self.statusBar().showMessage(
            f"就绪 · Times New Roman + STIX 极速引擎 · 当前宿主：{self.host.label}"
        )

        # Start single-instance IPC server (also accepts live Host handoff!)
        self.ipc_open_signal.connect(self._handle_ipc_open)
        self.ipc_host_signal.connect(self._handle_ipc_host_connected)
        self._ipc = LocalIPCServer(
            on_open_targets=lambda ts: self.ipc_open_signal.emit(ts),
            on_host_connected=lambda hd: self.ipc_host_signal.emit(hd),
        )
        try:
            self._ipc.start()
        except Exception:
            pass

        # File watcher timer (600 ms) for instant Agent hot-reload
        self._watch_timer = QtCore.QTimer(self)
        self._watch_timer.timeout.connect(self._poll_all_tabs)
        self._watch_timer.start(600)

        # Debounced secondary UI bookkeeping timer (layer tree & audit text box never block live drawing!)
        self._bookkeep_timer = QtCore.QTimer(self)
        self._bookkeep_timer.setSingleShot(True)
        self._bookkeep_timer.setInterval(150)
        self._bookkeep_timer.timeout.connect(self._run_deferred_bookkeeping)

        # Open initial targets or default IEEE sample
        if initial_targets:
            self._handle_ipc_open(initial_targets)
        else:
            self.open_plot_spec(build_sample("ieee_line_inset"), file_path=None)

    def confirm_close_tab(self, tab: PlotTab) -> bool:
        """Prompt Save / Discard / Cancel before closing a tab with unsaved local edits.

        Clicking Discard drops ONLY unsaved GUI edits and NEVER overwrites AI edits on disk.
        """
        if tab is self.current_plot_tab():
            self.inspector.commit_pending_edits()
        if not tab.has_local_unsaved_changes:
            return True
        name = tab.display_title().lstrip("● ").strip()
        sb = QtWidgets.QMessageBox.StandardButton if hasattr(QtWidgets.QMessageBox, "StandardButton") else QtWidgets.QMessageBox
        ans = QtWidgets.QMessageBox.question(
            self,
            "未保存的修改",
            f"图形「{name}」有尚未保存的界面修改。\n\n"
            "• 保存：将当前修改（含合并的 AI 改动）写入磁盘\n"
            "• 放弃：仅放弃未保存的界面修改，不覆盖磁盘上已有改动",
            sb.Save | sb.Discard | sb.Cancel,
            sb.Save,
        )
        if ans == sb.Save:
            return tab.accept_and_save(prompt_if_unsaved=True)
        if ans == sb.Discard:
            tab.discard_local_changes()
            return True
        return False

    def closeEvent(self, event: Any) -> None:
        self.inspector.commit_pending_edits()
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, PlotTab) and w.has_local_unsaved_changes:
                self.tabs.setCurrentIndex(i)
                if not self.confirm_close_tab(w):
                    event.ignore()
                    return
        self._ipc.stop()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_toolbar(self) -> None:
        tb = self.addToolBar("Main")
        tb.setMovable(False)

        brand = QtWidgets.QLabel("  Cyanplot  ")
        brand.setStyleSheet(
            "font-weight: 700; font-size: 13px; color: #0E7490; letter-spacing: 0.4px; padding-right: 6px;"
        )
        tb.addWidget(brand)
        tb.addSeparator()

        self.act_data = tb.addAction("+ 导入数据")
        self.act_data.setToolTip("读取 CSV/Excel/NPZ/MAT 并智能推荐科研图型")
        self.act_data.triggered.connect(self.open_data_recommender)

        self.act_open = tb.addAction("打开")
        self.act_open.triggered.connect(self.open_file_dialog)

        self.act_gal = tb.addAction("样例库")
        self.act_gal.triggered.connect(self.open_gallery_dialog)

        tb.addSeparator()

        self.act_sync = tb.addAction("同步风格")
        self.act_sync.setToolTip("正交风格同步（绝不改目标图型）")
        self.act_sync.triggered.connect(self.open_style_sync_dialog)

        self.act_undo = tb.addAction("撤销")
        self.act_undo.setToolTip("Ctrl+Z")
        self.act_undo.triggered.connect(self.do_undo)

        self.act_redo = tb.addAction("重做")
        self.act_redo.setToolTip("Ctrl+Y")
        self.act_redo.triggered.connect(self.do_redo)

        tb.addSeparator()

        # Quick Font Preset Selector right in top toolbar (1-click switch Times+宋体 / 微软雅黑 / Arial / 楷体 / 黑体)
        self.font_quick_combo = QtWidgets.QComboBox()
        self.font_quick_combo.setMinimumWidth(116)
        self.font_quick_combo.setMaximumWidth(155)
        self.font_quick_combo.setToolTip("一键切换中英混排字体方案")
        for k, fp in FONT_PRESETS.items():
            short_lbl = fp.label.split("(")[0].strip()
            self.font_quick_combo.addItem(short_lbl, k)
        self.font_quick_combo.currentIndexChanged.connect(self._on_toolbar_font_preset_changed)
        tb.addWidget(self.font_quick_combo)

        # Quick Bilingual Figure Text Switch (EN <-> ZH, lossless & cached!)
        self.btn_fig_lang = QtWidgets.QPushButton("图: EN ⇄ 中")
        self.btn_fig_lang.setObjectName("ghostBtn")
        self.btn_fig_lang.setToolTip("一键无损切换图内文字为中文版或英文版（双语同时保留，不改动原始数据）")
        self.btn_fig_lang.clicked.connect(self.toggle_figure_language)
        tb.addWidget(self.btn_fig_lang)

        tb.addSeparator()

        self.act_save = tb.addAction("保存")
        self.act_save.setToolTip("Ctrl+S 原子保存并更新基准快照")
        self.act_save.triggered.connect(self.save_current_tab)

        self.act_saveas = tb.addAction("另存为")
        self.act_saveas.triggered.connect(lambda _=False: self.save_as_current_tab())

        self.act_agent = tb.addAction("复制上下文")
        self.act_agent.setToolTip("复制当前图路径与修改上下文给外部 Agent")
        self.act_agent.triggered.connect(self.copy_agent_context)

        self.act_tex = tb.addAction("LaTeX")
        self.act_tex.setToolTip("后台 TeX Live 真 LaTeX 编译校对")
        self.act_tex.triggered.connect(self.run_latex_preview)

        spacer = QtWidgets.QWidget()
        exp_h = QtWidgets.QSizePolicy.Policy.Expanding if hasattr(QtWidgets.QSizePolicy, "Policy") else QtWidgets.QSizePolicy.Expanding
        pref_v = QtWidgets.QSizePolicy.Policy.Preferred if hasattr(QtWidgets.QSizePolicy, "Policy") else QtWidgets.QSizePolicy.Preferred
        spacer.setSizePolicy(exp_h, pref_v)
        tb.addWidget(spacer)

        self.btn_ui_lang = QtWidgets.QPushButton("EN")
        self.btn_ui_lang.setObjectName("ghostBtn")
        self.btn_ui_lang.setToolTip("切换工作台界面语言 (中文 / English)")
        self.btn_ui_lang.clicked.connect(self.toggle_ui_language)
        tb.addWidget(self.btn_ui_lang)

        self.btn_exp = QtWidgets.QPushButton("导出终稿")
        self.btn_exp.setObjectName("primaryBtn")
        self.btn_exp.clicked.connect(self.quick_export_dialog)
        tb.addWidget(self.btn_exp)

    def _build_central(self) -> None:
        splitter = QtWidgets.QSplitter(qt_horiz())

        # Left: Sleek Panel Card for Fine-Grained Layer Tree
        left_box = QtWidgets.QFrame()
        left_box.setObjectName("panelCard")
        left_box.setMinimumWidth(205)
        left_box.setMaximumWidth(275)
        lv = QtWidgets.QVBoxLayout(left_box)
        lv.setContentsMargins(8, 8, 8, 8)
        lv.setSpacing(6)

        hdr_row = QtWidgets.QHBoxLayout()
        hdr_row.setSpacing(4)
        self.layer_hdr_lbl = QtWidgets.QLabel("图层结构")
        self.layer_hdr_lbl.setStyleSheet("font-weight: 700; font-size: 12px; color: #334155;")
        hdr_row.addWidget(self.layer_hdr_lbl, 1)

        self.btn_q_ann = QtWidgets.QPushButton("+ 标注")
        self.btn_q_ann.setObjectName("ghostBtn")
        self.btn_q_ann.setToolTip("在当前子图新增可拖动文字/箭头标注")
        self.btn_q_ann.clicked.connect(lambda: self._quick_add_element("annotation"))
        self.btn_q_rl = QtWidgets.QPushButton("+ 参考线")
        self.btn_q_rl.setObjectName("ghostBtn")
        self.btn_q_rl.setToolTip("在当前子图新增水平/垂直参考线")
        self.btn_q_rl.clicked.connect(lambda: self._quick_add_element("refline"))
        self.btn_q_del = QtWidgets.QPushButton("删")
        self.btn_q_del.setObjectName("ghostBtn")
        self.btn_q_del.setFixedWidth(30)
        self.btn_q_del.setToolTip("删除左侧目录中选中的元素 (Delete 键，支持 Ctrl+Z 撤销)")
        self.btn_q_del.clicked.connect(self.delete_selected_layer_item)
        hdr_row.addWidget(self.btn_q_ann)
        hdr_row.addWidget(self.btn_q_rl)
        hdr_row.addWidget(self.btn_q_del)
        lv.addLayout(hdr_row)

        self.layer_tree = QtWidgets.QTreeWidget()
        self.layer_tree.setHeaderHidden(True)
        self.layer_tree.setIndentation(14)
        ctx_pol = (
            QtCore.Qt.ContextMenuPolicy.CustomContextMenu
            if hasattr(QtCore.Qt, "ContextMenuPolicy")
            else QtCore.Qt.CustomContextMenu
        )
        self.layer_tree.setContextMenuPolicy(ctx_pol)
        self.layer_tree.customContextMenuRequested.connect(self._show_layer_context_menu)
        self.layer_tree.itemClicked.connect(self._on_tree_clicked)
        self.layer_tree.itemDoubleClicked.connect(self._on_tree_double_clicked)
        w_ctx = (
            QtCore.Qt.ShortcutContext.WidgetShortcut
            if hasattr(QtCore.Qt, "ShortcutContext")
            else QtCore.Qt.WidgetShortcut
        )
        sc_del = QtWidgets.QShortcut(QtGui.QKeySequence("Delete"), self.layer_tree, self.delete_selected_layer_item)
        sc_del.setContext(w_ctx)
        sc_bs = QtWidgets.QShortcut(QtGui.QKeySequence("Backspace"), self.layer_tree, self.delete_selected_layer_item)
        sc_bs.setContext(w_ctx)
        lv.addWidget(self.layer_tree, 1)
        splitter.addWidget(left_box)

        # Center: Multi-tab Artboard Workspace + Sleek Floating Host-Linked Agent Command Dock
        center_box = QtWidgets.QWidget()
        center_box.setObjectName("centerDesk")
        cv = QtWidgets.QVBoxLayout(center_box)
        cv.setContentsMargins(0, 0, 0, 8)
        cv.setSpacing(6)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        cv.addWidget(self.tabs, 1)

        # Sleek Floating Agent Command Dock
        dock_wrap = QtWidgets.QWidget()
        dock_wrap.setObjectName("dockWrap")
        dw = QtWidgets.QVBoxLayout(dock_wrap)
        dw.setContentsMargins(10, 0, 10, 0)
        dw.setSpacing(0)

        self.ai_bar = QtWidgets.QFrame()
        self.ai_bar.setObjectName("agentDock")
        ai_lay = QtWidgets.QVBoxLayout(self.ai_bar)
        ai_lay.setContentsMargins(10, 8, 10, 7)
        ai_lay.setSpacing(5)

        row_in = QtWidgets.QHBoxLayout()
        row_in.setSpacing(6)

        self.host_pill_lbl = QtWidgets.QLabel("● 本地工作台")
        self.host_pill_lbl.setStyleSheet(
            "background: #EFF6FF; color: #1D4ED8; border: 1px solid #BFDBFE; "
            "border-radius: 10px; padding: 2px 9px; font-size: 11px; font-weight: 600;"
        )
        row_in.addWidget(self.host_pill_lbl)

        self.ai_prompt_edit = QtWidgets.QLineEdit()
        self.ai_prompt_edit.setPlaceholderText(
            "直接发指令回车即改：如「所有的字体都放大1号」「突出 Proposed 加粗」「切换 Nature 风格」「加参考线 y=0.1」..."
        )
        self.ai_prompt_edit.returnPressed.connect(lambda: self.run_in_app_ai_edit())
        row_in.addWidget(self.ai_prompt_edit, 1)

        self.ai_backend_combo = QtWidgets.QComboBox()
        self.ai_backend_combo.setMinimumWidth(124)
        self.ai_backend_combo.setMaximumWidth(155)
        self.ai_backend_combo.setToolTip("智能联动：常见指令 <10ms 本地即改，复杂指令自动路由宿主/API；全程宿主：所有指令直交当前唤起宿主")
        if hasattr(QtWidgets.QComboBox, "SizeAdjustPolicy"):
            self.ai_backend_combo.setSizeAdjustPolicy(
                QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
        else:
            self.ai_backend_combo.setSizeAdjustPolicy(
                QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon
            )
        self.ai_backend_combo.setMinimumContentsLength(6)
        row_in.addWidget(self.ai_backend_combo)

        self.ai_run_btn = QtWidgets.QPushButton("发送")
        self.ai_run_btn.setObjectName("primaryBtn")
        self.ai_run_btn.clicked.connect(lambda _=False: self.run_in_app_ai_edit())
        row_in.addWidget(self.ai_run_btn)
        ai_lay.addLayout(row_in)

        row_chips = QtWidgets.QHBoxLayout()
        row_chips.setSpacing(5)
        for chip_lbl, chip_cmd in [
            ("全部字体 +1号", "所有的字体都放大1号"),
            ("Nature 风格", "切换 Nature 风格，去掉上右边框"),
            ("IEEE 双栏", "改成 IEEE 双栏尺寸"),
            ("Y 轴对数", "所有子图Y轴改成对数坐标"),
        ]:
            chip = QtWidgets.QPushButton(chip_lbl)
            chip.setObjectName("chipBtn")
            chip.clicked.connect(lambda _=False, cmd=chip_cmd: self.run_in_app_ai_edit(cmd))
            row_chips.addWidget(chip)

        self.ai_status_lbl = QtWidgets.QLabel("谁唤起就联动谁 · 简单改图 <10ms · 数据 SHA-256 锁定")
        self.ai_status_lbl.setMinimumWidth(40)
        ign = QtWidgets.QSizePolicy.Policy.Ignored if hasattr(QtWidgets.QSizePolicy, "Policy") else QtWidgets.QSizePolicy.Ignored
        pref = QtWidgets.QSizePolicy.Policy.Preferred if hasattr(QtWidgets.QSizePolicy, "Policy") else QtWidgets.QSizePolicy.Preferred
        self.ai_status_lbl.setSizePolicy(ign, pref)
        self.ai_status_lbl.setStyleSheet("color: #64748B; font-size: 11px; border: none;")
        row_chips.addWidget(self.ai_status_lbl, 1)
        ai_lay.addLayout(row_chips)
        dw.addWidget(self.ai_bar)
        cv.addWidget(dock_wrap)
        splitter.addWidget(center_box)

        # Right: Property Inspector
        self.inspector = PropertyInspector()
        self.inspector.spec_changed.connect(self._on_inspector_changed)
        self.inspector.style_sync_requested.connect(self.open_style_sync_dialog)
        self.inspector.save_to_gallery_requested.connect(self.save_current_to_gallery)
        self.inspector.copy_agent_prompt_requested.connect(self.copy_agent_context)
        self.inspector.run_audit_requested.connect(self.refresh_audit_panel)
        self.inspector.export_requested.connect(self.export_current_tab)
        self.inspector.latex_preview_requested.connect(self.run_latex_preview)
        self.inspector.figure_lang_requested.connect(
            lambda lang, force: self.switch_figure_language(lang, force_retranslate=force)
        )
        self.inspector.currentChanged.connect(
            lambda idx: self.refresh_audit_panel() if idx == self.inspector.AUDIT_TAB_INDEX else None
        )
        splitter.addWidget(self.inspector)

        splitter.setSizes([210, 755, 415])
        self.setCentralWidget(splitter)

    def _refresh_host_linkage_ui(self) -> None:
        """Update bottom Host Pill badge & backend selector whenever a new Agent host invokes PubFig."""
        prev_data = self.ai_backend_combo.currentData()
        self.ai_backend_combo.blockSignals(True)
        self.ai_backend_combo.clear()
        for bid, blbl in detect_available_backends(self.host):
            self.ai_backend_combo.addItem(blbl, bid)
        if prev_data and self.ai_backend_combo.findData(prev_data) >= 0:
            self.ai_backend_combo.setCurrentIndex(self.ai_backend_combo.findData(prev_data))
        self.ai_backend_combo.blockSignals(False)

        if self.host.agent != "terminal":
            self.host_pill_lbl.setText(f"● 已联机 · {self.host.label}")
            self.host_pill_lbl.setStyleSheet(
                "background: #ECFDF5; color: #047857; border: 1px solid #A7F3D0; "
                "border-radius: 10px; padding: 2px 9px; font-size: 11px; font-weight: 600;"
            )
            tip = f"由 {self.host.label} 唤起（检测方式：{self.host.detected_via}）\n工作目录：{self.host.cwd}"
            if self.host.session_id:
                tip += f"\n原对话 ID：{self.host.session_id}"
            self.host_pill_lbl.setToolTip(tip)
        else:
            self.host_pill_lbl.setText("● 本地工作台")
            self.host_pill_lbl.setStyleSheet(
                "background: #F1F5F9; color: #475569; border: 1px solid #CBD5E1; "
                "border-radius: 10px; padding: 2px 9px; font-size: 11px; font-weight: 600;"
            )
            self.host_pill_lbl.setToolTip("由本地终端启动；从 Codex / Claude Code / Antigravity 调用 `pubfig open` 将自动深度联机")

    def _handle_ipc_host_connected(self, host_dict: dict) -> None:
        new_host = HostContext.from_dict(host_dict)
        if new_host.agent != "terminal" or self.host.agent == "terminal":
            self.host = new_host
            self._refresh_host_linkage_ui()
            self._publish_active_session()
            self.statusBar().showMessage(f"已与唤起宿主建立深度联动：{self.host.label} ({self.host.cwd})")

    def _build_shortcuts(self) -> None:
        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+Z"), self, self.do_undo)
        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+Y"), self, self.do_redo)
        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+S"), self, self.save_current_tab)
        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+="), self, lambda: self._shortcut_zoom(1))
        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl++"), self, lambda: self._shortcut_zoom(1))
        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+-"), self, lambda: self._shortcut_zoom(-1))
        QtWidgets.QShortcut(QtGui.QKeySequence("Ctrl+0"), self, lambda: self._shortcut_zoom(0))

    def _shortcut_zoom(self, direction: int) -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        if direction == 0:
            tab.compare_widget.zoom_combo.setCurrentIndex(0)
            tab.compare_widget.after_canvas.set_zoom(None)
            tab.compare_widget.before_canvas.set_zoom(None)
        else:
            tab.compare_widget.after_canvas.step_smooth_zoom(direction)

    # ------------------------------------------------------------------
    # Tab Management & IPC
    # ------------------------------------------------------------------
    def current_plot_tab(self) -> Optional[PlotTab]:
        w = self.tabs.currentWidget()
        return w if isinstance(w, PlotTab) else None

    def open_plot_spec(self, spec: PlotSpec, file_path: Optional[Path] = None) -> PlotTab:
        # If file_path is already open, focus & refresh it!
        if file_path is not None:
            resolved = file_path.resolve()
            for i in range(self.tabs.count()):
                w = self.tabs.widget(i)
                if isinstance(w, PlotTab) and w.file_path == resolved:
                    self.tabs.setCurrentIndex(i)
                    w.poll_external_change()
                    return w

        tab = PlotTab(spec, file_path=file_path, parent=self)
        tab.before_save_hook = lambda t=tab: self.inspector.commit_pending_edits() if t is self.current_plot_tab() else None
        tab.state_changed.connect(lambda t=tab: self._sync_tab_ui(t))
        tab.compare_widget.after_canvas.selection_changed.connect(self._on_canvas_selection)
        tab.compare_widget.after_canvas.element_selected.connect(self._on_canvas_element_selected)
        tab.compare_widget.after_canvas.delete_requested.connect(self.delete_layer_element)
        tab.compare_widget.after_canvas.render_finished.connect(
            lambda ms, mode: self.statusBar().showMessage(f"⚡ {mode}: {ms:.0f} ms | 选中元素支持拖动、8点缩放、方向键微调与参考线对齐")
        )
        idx = self.tabs.addTab(tab, tab.display_title())
        self.tabs.setCurrentIndex(idx)
        self._sync_tab_ui(tab)
        self._publish_active_session()
        return tab

    def open_custom_script(self, script_path: Path) -> None:
        resolved = script_path.resolve()
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, ScriptPreviewWidget) and w.script_path == resolved:
                self.tabs.setCurrentIndex(i)
                w.reload_script()
                return
        w = ScriptPreviewWidget(resolved, parent=self)
        idx = self.tabs.addTab(w, f"🐍 {resolved.name}")
        self.tabs.setCurrentIndex(idx)
        self._publish_active_session()

    def _handle_ipc_open(self, targets: List[str]) -> None:
        for t in targets:
            if t.startswith("sample:"):
                sid = t[len("sample:") :]
                try:
                    self.open_plot_spec(build_sample(sid), file_path=None)
                except Exception as exc:
                    self.statusBar().showMessage(f"打开样例失败: {exc}")
                continue
            p = Path(t)
            if not p.exists():
                continue
            if p.name.endswith(".plot.json") or p.suffix.lower() == ".json":
                try:
                    self.open_plot_spec(PlotSpec.load(p), file_path=p)
                except Exception:
                    dlg = DataRecommendDialog(initial_file=str(p), parent=self)
                    if exec_dialog(dlg) and dlg.generated_spec is not None:
                        self.open_plot_spec(dlg.generated_spec, file_path=None)
            elif p.suffix.lower() == ".py":
                self.open_custom_script(p)
            else:
                dlg = DataRecommendDialog(initial_file=str(p), parent=self)
                if exec_dialog(dlg) and dlg.generated_spec is not None:
                    self.open_plot_spec(dlg.generated_spec, file_path=None)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _close_tab(self, idx: int) -> None:
        w = self.tabs.widget(idx)
        if isinstance(w, PlotTab) and not self.confirm_close_tab(w):
            return
        self.tabs.removeTab(idx)
        self._publish_active_session()

    def _on_tab_changed(self, _idx: int) -> None:
        tab = self.current_plot_tab()
        if tab is not None:
            self._sync_tab_ui(tab)
        self._publish_active_session()

    def _publish_active_session(self) -> None:
        open_files: List[str] = []
        active: Optional[str] = None
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            fp = str(w.file_path) if isinstance(w, PlotTab) and w.file_path else (str(w.script_path) if isinstance(w, ScriptPreviewWidget) else None)
            if fp:
                open_files.append(fp)
                if i == self.tabs.currentIndex():
                    active = fp
        write_active_session(active, open_files, ipc_port=self._ipc.port or None, host_info=self.host.to_dict())

    def _sync_tab_ui(self, tab: PlotTab) -> None:
        idx = self.tabs.indexOf(tab)
        if idx >= 0:
            self.tabs.setTabText(idx, tab.display_title())
        if tab is self.current_plot_tab():
            live_rects = {
                ai: tuple(round(float(v), 4) for v in ax_obj.get_position().bounds)
                for ai, ax_obj in tab.compare_widget.after_canvas._handles.axes_map.items()
            }
            self.inspector.load_spec(
                tab.current_spec,
                file_path=str(tab.file_path) if tab.file_path else None,
                live_axes_rects=live_rects,
            )
            self._sync_toolbar_font_and_lang(tab.current_spec)
            self._rebuild_layer_tree(tab.current_spec)
            # Only run heavy data audit panel refresh when the Audit/Export tab is actually visible!
            if self.inspector.currentIndex() == self.inspector.AUDIT_TAB_INDEX:
                self.refresh_audit_panel()
            self._publish_active_session()

    def _sync_toolbar_font_and_lang(self, spec: PlotSpec) -> None:
        cur_lang = detect_spec_language(spec)
        self.btn_fig_lang.setText("图: 中文 ⇄ EN" if cur_lang == "zh" else "图: EN ⇄ 中文")
        self.font_quick_combo.blockSignals(True)
        for idx in range(self.font_quick_combo.count()):
            k = self.font_quick_combo.itemData(idx)
            fp = FONT_PRESETS.get(k)
            if fp and fp.font_family == spec.style.font_family and fp.cjk_fallback == spec.style.cjk_fallback:
                self.font_quick_combo.setCurrentIndex(idx)
                break
        self.font_quick_combo.blockSignals(False)

    def _on_toolbar_font_preset_changed(self) -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        key = self.font_quick_combo.currentData()
        if key not in FONT_PRESETS:
            return
        fp = FONT_PRESETS[key]
        tab.current_spec.style.font_family = fp.font_family
        tab.current_spec.style.cjk_fallback = fp.cjk_fallback
        tab.current_spec.style.math_fontset = fp.math_fontset  # type: ignore[assignment]
        tab.record_history()
        tab.render_after(force_rehash=False)
        self._sync_tab_ui(tab)
        record_gui_event(str(tab.file_path) if tab.file_path else None, f"切换字体方案 {fp.label}", source="toolbar")
        self.statusBar().showMessage(f"已切换字体方案：{fp.label}")

    def toggle_figure_language(self) -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        cur = detect_spec_language(tab.current_spec)
        target: LangCode = "en" if cur == "zh" else "zh"
        self.switch_figure_language(target, force_retranslate=False)

    def switch_figure_language(
        self,
        target_lang: LangCode,
        force_retranslate: bool = False,
        use_ai: Optional[bool] = None,
    ) -> Optional[PlotSpec]:
        """Switch figure text layer between English and Chinese losslessly (instant if cached, async AI on first translate)."""
        tab = self.current_plot_tab()
        if tab is None:
            return None
        self.inspector.commit_pending_edits()
        tab.flush_pending_commit()

        cur_lang = detect_spec_language(tab.current_spec)
        already_cached = (not force_retranslate) and (target_lang in tab.current_spec.i18n_texts or cur_lang == target_lang)
        chosen_backend = self.ai_backend_combo.currentData() or "smart_host"
        sync_fast = already_cached or (use_ai is False) or (chosen_backend == "local")

        if sync_fast:
            t0 = time.perf_counter()
            updated, note, _ = switch_spec_language(
                tab.current_spec,
                target_lang,
                use_ai=False,
                force_retranslate=force_retranslate,
                host=self.host,
                backend="local",
            )
            self._on_bilingual_switch_done(tab, updated, note, (time.perf_counter() - t0) * 1000.0)
            return updated

        # First-time translation with AI runs off the UI thread so GUI stays 100% responsive!
        self.btn_fig_lang.setEnabled(False)
        self.ai_run_btn.setEnabled(False)
        self.ai_status_lbl.setStyleSheet("color: #1D4ED8; font-weight: 600; font-size: 11px; border: none;")
        self.ai_status_lbl.setText(
            f"⏳ 正在通过 AI 生成{'中文' if target_lang == 'zh' else '英文'}双语版（保留原版与所有 $LaTeX$ 公式）..."
        )
        self._lang_worker = BilingualSwitchWorker(
            tab, tab.current_spec, target_lang, force_retranslate, self.host, chosen_backend
        )
        self._lang_worker.finished_lang.connect(self._on_bilingual_switch_done)
        self._lang_worker.failed_lang.connect(self._on_bilingual_switch_failed)
        self._lang_worker.start()
        return None

    def _on_bilingual_switch_done(self, tab: PlotTab, updated: PlotSpec, note: str, elapsed_ms: float) -> None:
        self.btn_fig_lang.setEnabled(True)
        self.ai_run_btn.setEnabled(True)
        if self.tabs.indexOf(tab) < 0:
            return
        tab.current_spec = updated
        tab.record_history()
        tab.render_after(force_rehash=False)
        tab.compare_widget.set_compare_mode(True)
        self._sync_tab_ui(tab)
        record_gui_event(str(tab.file_path) if tab.file_path else None, note, source="bilingual")
        self.ai_status_lbl.setStyleSheet("color: #047857; font-weight: 600; font-size: 11px; border: none;")
        self.ai_status_lbl.setText(f"✓ [{elapsed_ms:.0f}ms] {note}")
        self.statusBar().showMessage(f"{note} ({elapsed_ms:.0f} ms)")

    def _on_bilingual_switch_failed(self, err: str) -> None:
        self.btn_fig_lang.setEnabled(True)
        self.ai_run_btn.setEnabled(True)
        self.ai_status_lbl.setStyleSheet("color: #B91C1C; font-size: 11px; border: none;")
        self.ai_status_lbl.setText(f"双语切换失败: {err}")

    def toggle_ui_language(self) -> None:
        self.set_ui_language("en" if self.ui_lang == "zh" else "zh")

    def set_ui_language(self, lang: str) -> None:
        """Switch Studio desktop UI labels cleanly between Simplified Chinese ('zh') and English ('en')."""
        self.ui_lang = "en" if lang == "en" else "zh"
        is_en = self.ui_lang == "en"
        self.btn_ui_lang.setText("中文" if is_en else "EN")
        self.act_data.setText("+ Import Data" if is_en else "+ 导入数据")
        self.act_open.setText("Open" if is_en else "打开")
        self.act_gal.setText("Gallery" if is_en else "样例库")
        self.act_sync.setText("Sync Style" if is_en else "同步风格")
        self.act_undo.setText("Undo" if is_en else "撤销")
        self.act_redo.setText("Redo" if is_en else "重做")
        self.act_save.setText("Save" if is_en else "保存")
        self.act_saveas.setText("Save As" if is_en else "另存为")
        self.act_agent.setText("Copy Context" if is_en else "复制上下文")
        self.btn_exp.setText("Export" if is_en else "导出终稿")
        self.layer_hdr_lbl.setText("Layers" if is_en else "图层结构")
        self.btn_q_ann.setText("+ Note" if is_en else "+ 标注")
        self.btn_q_rl.setText("+ Line" if is_en else "+ 参考线")
        self.btn_q_del.setText("Del" if is_en else "删")
        self.ai_run_btn.setText("Send" if is_en else "发送")
        self.ai_prompt_edit.setPlaceholderText(
            "Type an edit command (e.g., 'increase all fonts by 1pt', 'Nature theme', 'switch to Chinese')..."
            if is_en
            else "直接发指令回车即改：如「所有的字体都放大1号」「突出 Proposed 加粗」「切换 Nature 风格」「加参考线 y=0.1」..."
        )
        self.inspector.set_ui_language(self.ui_lang)
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, PlotTab):
                w.compare_widget.set_ui_language(self.ui_lang)

    def _rebuild_layer_tree(self, spec: PlotSpec) -> None:
        self.layer_tree.clear()
        pal = spec.style.palette or ["#0C5DA5"]

        # Figure-level separable items (Suptitle & Global Legend)
        sup_lbl = f"T  总标题: {spec.layout.suptitle}" if spec.layout.suptitle else "T  总标题: (双击添加)"
        sup_node = QtWidgets.QTreeWidgetItem([sup_lbl])
        sup_node.setData(0, qt_user_role(), ("suptitle", 0, -1))
        self.layer_tree.addTopLevelItem(sup_node)

        if spec.layout.global_legend:
            gl_node = QtWidgets.QTreeWidgetItem([f"≡  全局总图例 ({spec.layout.global_legend_loc})"])
            gl_node.setData(0, qt_user_role(), ("global_legend", 0, -1))
            self.layer_tree.addTopLevelItem(gl_node)

        for ax_idx, ax in enumerate(spec.axes):
            ax_node = QtWidgets.QTreeWidgetItem([f"⊞  {ax.id} {ax.panel_label} {ax.title}".strip()])
            ax_node.setData(0, qt_user_role(), ("axes", ax_idx, -1))

            # Separable text & chrome nodes
            t_node = QtWidgets.QTreeWidgetItem([f"T  标题: {ax.title or '(空)'}"])
            t_node.setData(0, qt_user_role(), ("title", ax_idx, -1))
            ax_node.addChild(t_node)

            x_node = QtWidgets.QTreeWidgetItem([f"X  X 轴: {ax.xlabel or '(空)'}"])
            x_node.setData(0, qt_user_role(), ("xlabel", ax_idx, -1))
            ax_node.addChild(x_node)

            y_node = QtWidgets.QTreeWidgetItem([f"Y  Y 轴: {ax.ylabel or '(空)'}"])
            y_node.setData(0, qt_user_role(), ("ylabel", ax_idx, -1))
            ax_node.addChild(y_node)

            if ax.ylabel_right or any(s.yaxis == "right" for s in ax.series):
                yr_node = QtWidgets.QTreeWidgetItem([f"Y₂ 右 Y 轴: {ax.ylabel_right or '(空)'}"])
                yr_node.setData(0, qt_user_role(), ("ylabel_right", ax_idx, -1))
                ax_node.addChild(yr_node)

            if ax.panel_label or spec.layout.auto_panel_labels:
                p_lbl = ax.panel_label or f"({chr(97 + ax_idx)})"
                p_node = QtWidgets.QTreeWidgetItem([f"#  子图标号: {p_lbl}"])
                p_node.setData(0, qt_user_role(), ("panel_label", ax_idx, -1))
                ax_node.addChild(p_node)

            if ax.legend.visible and not spec.layout.global_legend:
                l_node = QtWidgets.QTreeWidgetItem([f"≡  图例 ({ax.legend.loc})"])
                l_node.setData(0, qt_user_role(), ("legend", ax_idx, -1))
                ax_node.addChild(l_node)

            for s_idx, s in enumerate(ax.series):
                col = s.style.color or pal[s_idx % len(pal)]
                s_node = QtWidgets.QTreeWidgetItem([f"●  {s.label or s.y or s.id}  [{s.type}]"])
                s_node.setForeground(0, QtGui.QColor(col))
                s_node.setData(0, qt_user_role(), ("series", ax_idx, s_idx))
                ax_node.addChild(s_node)

            for ann_idx, ann in enumerate(ax.annotations):
                preview = ann.text[:18] + ("…" if len(ann.text) > 18 else "")
                a_node = QtWidgets.QTreeWidgetItem([f"✎  标注: {preview}"])
                a_node.setData(0, qt_user_role(), ("annotation", ax_idx, ann_idx))
                ax_node.addChild(a_node)

            for rl_idx, rl in enumerate(ax.reference_lines):
                axis_ch = "y" if rl.orientation == "h" else "x"
                r_node = QtWidgets.QTreeWidgetItem([f"—  参考线: {axis_ch}={rl.value:g} {rl.label}".strip()])
                r_node.setForeground(0, QtGui.QColor(rl.color))
                r_node.setData(0, qt_user_role(), ("refline", ax_idx, rl_idx))
                ax_node.addChild(r_node)

            for ins_idx, ins in enumerate(ax.insets):
                if ins.enabled:
                    i_node = QtWidgets.QTreeWidgetItem([f"⌖  局部放大图 ({ins.id})"])
                    i_node.setData(0, qt_user_role(), ("inset", ax_idx, ins_idx))
                    ax_node.addChild(i_node)

            self.layer_tree.addTopLevelItem(ax_node)
            ax_node.setExpanded(True)

    def _quick_add_element(self, kind: str) -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        self.inspector.setCurrentIndex(self.inspector.TEXT_ANNOT_TAB_INDEX)
        if kind == "annotation":
            self.inspector._add_annotation()
        elif kind == "refline":
            self.inspector._add_refline()

    def _show_layer_context_menu(self, pos: QtCore.QPoint) -> None:
        item = self.layer_tree.itemAt(pos)
        if item is None:
            return
        self.layer_tree.setCurrentItem(item)
        data = item.data(0, qt_user_role())
        if not (isinstance(data, tuple) and len(data) == 3):
            return
        kind, ax_idx, item_idx = data
        menu = QtWidgets.QMenu(self)
        if kind in {"suptitle", "title", "xlabel", "ylabel", "ylabel_right", "panel_label", "annotation"}:
            act_edit = menu.addAction("编辑文字")
            act_edit.triggered.connect(
                lambda: self.current_plot_tab().compare_widget.after_canvas.edit_text_element(kind, ax_idx, item_idx)
                if self.current_plot_tab()
                else None
            )
        if kind in {"suptitle", "global_legend", "axes", "title", "xlabel", "ylabel", "ylabel_right", "panel_label", "legend"}:
            act_rst = menu.addAction("重置为默认位置")
            act_rst.triggered.connect(lambda: self.reset_element_position(kind, ax_idx, item_idx))
        menu.addSeparator()
        act_del = menu.addAction("删除此元素 (Delete)")
        act_del.triggered.connect(lambda: self.delete_layer_element(kind, ax_idx, item_idx))
        menu.exec_(self.layer_tree.viewport().mapToGlobal(pos)) if hasattr(menu, "exec_") else menu.exec(
            self.layer_tree.viewport().mapToGlobal(pos)
        )

    def delete_selected_layer_item(self) -> bool:
        item = self.layer_tree.currentItem()
        if item is None:
            return False
        data = item.data(0, qt_user_role())
        if isinstance(data, tuple) and len(data) == 3:
            return self.delete_layer_element(data[0], data[1], data[2])
        return False

    def delete_layer_element(self, kind: str, ax_idx: int, item_idx: int = -1) -> bool:
        """Delete or hide any element directly from the Left Layer Tree (fully undoable via Ctrl+Z!)."""
        tab = self.current_plot_tab()
        if tab is None:
            return False
        tab.flush_pending_commit()
        spec = tab.current_spec
        msg = ""

        if kind == "suptitle":
            if not spec.layout.suptitle:
                return False
            spec.layout.suptitle = ""
            spec.layout.suptitle_pos = None
            msg = "删除全局总标题"
        elif kind == "global_legend":
            spec.layout.global_legend = False
            spec.layout.global_legend_anchor = None
            msg = "隐藏全局总图例"
        elif kind == "axes":
            if len(spec.axes) <= 1 or not (0 <= ax_idx < len(spec.axes)):
                self.statusBar().showMessage("至少需保留 1 个子图，无法删除最后一个子图")
                return False
            removed = spec.axes.pop(ax_idx)
            # Re-index grid cleanly if single row or single column without manual_rect
            if spec.layout.nrows == 1 and spec.layout.ncols == len(spec.axes) + 1:
                spec.layout.ncols = len(spec.axes)
                for i, ax in enumerate(spec.axes):
                    ax.col = i
            elif spec.layout.ncols == 1 and spec.layout.nrows == len(spec.axes) + 1:
                spec.layout.nrows = len(spec.axes)
                for i, ax in enumerate(spec.axes):
                    ax.row = i
            msg = f"删除子图 {removed.id}"
        else:
            if not (0 <= ax_idx < len(spec.axes)):
                return False
            ax = spec.axes[ax_idx]
            if kind == "title":
                ax.title = ""
                ax.title_pos = None
                msg = f"删除子图 {ax.id} 标题"
            elif kind == "xlabel":
                ax.xlabel = ""
                ax.xlabel_pos = None
                msg = f"删除子图 {ax.id} X 轴标签"
            elif kind == "ylabel":
                ax.ylabel = ""
                ax.ylabel_pos = None
                msg = f"删除子图 {ax.id} Y 轴标签"
            elif kind == "ylabel_right":
                ax.ylabel_right = ""
                ax.ylabel_right_pos = None
                msg = f"删除子图 {ax.id} 右 Y 轴标签"
            elif kind == "panel_label":
                if spec.layout.auto_panel_labels:
                    for i, sibling in enumerate(spec.axes):
                        if i != ax_idx and not sibling.panel_label:
                            sibling.panel_label = f"({chr(97 + i)})"
                    spec.layout.auto_panel_labels = False
                ax.panel_label = ""
                msg = f"删除子图 {ax.id} 标号"
            elif kind == "legend":
                ax.legend.visible = False
                msg = f"隐藏子图 {ax.id} 图例"
            elif kind == "series" and 0 <= item_idx < len(ax.series):
                rem = ax.series.pop(item_idx)
                msg = f"删除曲线 '{rem.label or rem.id}'"
            elif kind == "annotation" and 0 <= item_idx < len(ax.annotations):
                rem = ax.annotations.pop(item_idx)
                msg = f"删除标注 '{rem.text[:16]}'"
            elif kind == "refline" and 0 <= item_idx < len(ax.reference_lines):
                rem = ax.reference_lines.pop(item_idx)
                msg = f"删除参考线 ({rem.orientation}={rem.value:g})"
            elif kind == "inset" and 0 <= item_idx < len(ax.insets):
                rem = ax.insets.pop(item_idx)
                msg = f"删除局部放大图 ({rem.id})"
            else:
                return False

        tab.record_history()
        tab.render_after(force_rehash=False)
        self._sync_tab_ui(tab)
        record_gui_event(str(tab.file_path) if tab.file_path else None, msg, source="layer_tree")
        self.statusBar().showMessage(f"已{msg}（可按 Ctrl+Z 撤销）")
        return True

    def reset_element_position(self, kind: str, ax_idx: int, item_idx: int = -1) -> bool:
        """Reset custom dragged coordinates for a text element, legend, or subplot back to automatic layout."""
        _ = item_idx
        tab = self.current_plot_tab()
        if tab is None:
            return False
        spec = tab.current_spec
        if kind == "suptitle":
            spec.layout.suptitle_pos = None
        elif kind == "global_legend":
            spec.layout.global_legend_anchor = None
        elif kind == "axes":
            for ax in spec.axes:
                ax.manual_rect = None
        elif 0 <= ax_idx < len(spec.axes):
            ax = spec.axes[ax_idx]
            if kind == "title":
                ax.title_pos = None
            elif kind == "xlabel":
                ax.xlabel_pos = None
            elif kind == "ylabel":
                ax.ylabel_pos = None
            elif kind == "ylabel_right":
                ax.ylabel_right_pos = None
            elif kind == "panel_label":
                ax.panel_label_pos = (-0.14, 1.06)
            elif kind == "legend":
                ax.legend.bbox_to_anchor = None
                ax.legend.loc = "best"
            else:
                return False
        else:
            return False
        tab.record_history()
        tab.render_after(force_rehash=False)
        self._sync_tab_ui(tab)
        self.statusBar().showMessage("已恢复默认自动位置")
        return True

    def _on_tree_clicked(self, item: QtWidgets.QTreeWidgetItem, _col: int) -> None:
        tab = self.current_plot_tab()
        data = item.data(0, qt_user_role())
        if isinstance(data, tuple) and len(data) == 3:
            kind, ax_idx, item_idx = data
            if kind in {"style", "global_legend"}:
                self.inspector.setCurrentIndex(self.inspector.STYLE_TAB_INDEX)
            else:
                self.inspector.focus_element(kind, ax_idx, item_idx, steal_focus=False)
            if tab is not None:
                tab.compare_widget.after_canvas.select_element_overlay(kind, ax_idx, item_idx)
        elif isinstance(data, tuple) and len(data) == 2:
            self.inspector.select_element(data[0], data[1])

    def _on_tree_double_clicked(self, item: QtWidgets.QTreeWidgetItem, _col: int) -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        data = item.data(0, qt_user_role())
        if isinstance(data, tuple) and len(data) == 3:
            kind, ax_idx, item_idx = data
            if kind in {"suptitle", "title", "xlabel", "ylabel", "ylabel_right", "panel_label", "annotation"}:
                tab.compare_widget.after_canvas.edit_text_element(kind, ax_idx, item_idx)

    def _on_canvas_selection(self, ax_idx: int, s_idx: int) -> None:
        self.inspector.select_element(ax_idx, s_idx)

    def _on_canvas_element_selected(self, kind: str, ax_idx: int, item_idx: int) -> None:
        # Never steal keyboard focus from the canvas so draw.io arrow-key nudging works immediately!
        self.inspector.focus_element(kind, ax_idx, item_idx, steal_focus=False)

    # ------------------------------------------------------------------
    # Built-in Live AI Instant Edit Copilot
    # ------------------------------------------------------------------
    def _apply_ai_edit_result(self, tab: PlotTab, res: AIEditResult, elapsed_ms: float) -> None:
        self.ai_run_btn.setEnabled(True)
        self.ai_prompt_edit.setEnabled(True)
        if not res.ok:
            self.ai_status_lbl.setStyleSheet("color: #B91C1C; font-size: 11px; border: none;")
            self.ai_status_lbl.setText(f"未执行 ({res.backend_used}): {res.error}")
            self.statusBar().showMessage(f"AI 改图未执行: {res.error}")
            return

        if res.queued_request_id and res.spec is None:
            self.ai_status_lbl.setStyleSheet("color: #1D4ED8; font-weight: 600; font-size: 11px; border: none;")
            self.ai_status_lbl.setText(res.summary)
            self.statusBar().showMessage(res.summary)
            return

        if res.spec is None or self.tabs.indexOf(tab) < 0:
            return
        tab.current_spec = res.spec
        tab.record_history()
        tab.render_after(force_rehash=False)
        tab.compare_widget.set_compare_mode(True)
        self._sync_tab_ui(tab)
        record_gui_event(str(tab.file_path) if tab.file_path else None, f"[AI/{res.backend_used}] {res.summary}", source="ai_bar")
        self.ai_status_lbl.setStyleSheet("color: #047857; font-weight: 600; font-size: 11px; border: none;")
        self.ai_status_lbl.setText(
            f"✓ [{res.backend_used} · {elapsed_ms:.0f}ms] {res.summary}"
        )
        self.statusBar().showMessage(f"AI 即时改图完成 ({elapsed_ms:.0f} ms): {res.summary}")

    def run_in_app_ai_edit(
        self,
        prompt_text: Optional[str] = None,
        backend: Optional[str] = None,
    ) -> Optional[AIEditResult]:
        """Run natural-language AI edit directly on the active PlotTab (instant local or host-linked Codex/Claude/MCP)."""
        tab = self.current_plot_tab()
        if tab is None:
            self.ai_status_lbl.setText("当前标签页不是可编辑的 .plot.json 工程")
            return None

        text = (prompt_text if prompt_text is not None else self.ai_prompt_edit.text()).strip()
        if not text:
            self.ai_prompt_edit.setFocus()
            return None

        self.inspector.commit_pending_edits()
        tab.flush_pending_commit()
        chosen_backend = backend or self.ai_backend_combo.currentData() or "smart_host"
        ax_idx = self.inspector._ax_idx
        s_idx = self.inspector._series_idx

        # Smart lossless bilingual shortcut when user asks to translate/switch whole figure between Chinese & English
        low_txt = text.lower()
        if chosen_backend != "host_direct" and len(text) <= 28:
            if any(k in low_txt for k in ("翻译成中文", "改成中文", "切换成中文", "切换中文", "切回中文", "转成中文", "switch to chinese")):
                if prompt_text is None:
                    self.ai_prompt_edit.clear()
                force_tr = "重译" in text or "重新翻译" in text
                self.switch_figure_language("zh", force_retranslate=force_tr)
                return AIEditResult(ok=True, spec=tab.current_spec, summary="正在切换为中文版", backend_used="bilingual")
            if any(k in low_txt for k in ("翻译成英文", "改成英文", "切换成英文", "切换英文", "切回英文", "转成英文", "switch to english")):
                if prompt_text is None:
                    self.ai_prompt_edit.clear()
                force_tr = "重译" in text or "重新翻译" in text
                self.switch_figure_language("en", force_retranslate=force_tr)
                return AIEditResult(ok=True, spec=tab.current_spec, summary="正在切换为英文版", backend_used="bilingual")

        # Instant offline fast-path (<10ms on UI thread, zero flicker or wait! Never crashes Qt slot!)
        if chosen_backend in {"local", "auto", "smart_host"}:
            t0 = time.perf_counter()
            try:
                local_res = try_local_ai_edit(tab.current_spec, text, active_ax=ax_idx, active_series=s_idx)
            except Exception as exc:
                err_res = AIEditResult(ok=False, backend_used="local", error=f"解析指令异常: {exc}")
                self._apply_ai_edit_result(tab, err_res, (time.perf_counter() - t0) * 1000.0)
                return err_res
            if local_res is not None:
                if self.host.agent != "terminal":
                    local_res.backend_used = f"极速本地 · 已同步{self.host.label}"
                if prompt_text is None:
                    self.ai_prompt_edit.clear()
                self._apply_ai_edit_result(tab, local_res, (time.perf_counter() - t0) * 1000.0)
                return local_res
            if chosen_backend == "local":
                fail_res = AIEditResult(
                    ok=False,
                    backend_used="local",
                    error="本地语义引擎未识别该复杂指令，请切换到「智能联动」或「全程宿主 AI」模式",
                )
                self._apply_ai_edit_result(tab, fail_res, (time.perf_counter() - t0) * 1000.0)
                return fail_res

        # Async real Host-Agent / CLI / API path (keeps GUI 100% responsive!)
        if prompt_text is None:
            self.ai_prompt_edit.clear()
        self.ai_run_btn.setEnabled(False)
        self.ai_prompt_edit.setEnabled(False)
        target_lbl = self.host.label if (chosen_backend in {"host_direct", "smart_host"} and self.host.agent != "terminal") else chosen_backend
        self.ai_status_lbl.setStyleSheet("color: #1D4ED8; font-weight: 600; font-size: 11px; border: none;")
        self.ai_status_lbl.setText(f"⏳ 正在通过 {target_lbl} 基于当前上下文改图（原始数据 SHA-256 锁定）...")
        self.statusBar().showMessage(f"正在调用 {target_lbl} 处理指令: {text}")

        self._ai_worker = AICopilotWorker(
            tab, tab.current_spec, text, chosen_backend, ax_idx, s_idx, self.host, tab.file_path
        )
        self._ai_worker.finished_result.connect(self._apply_ai_edit_result)
        self._ai_worker.start()
        return None

    def _on_inspector_changed(self, reason: str, scope: str = "full") -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        if scope in {"series", "style_fast", "axes_fast"}:
            tab.render_after_fast(scope)
        else:
            tab.record_history()
            tab.render_after(force_rehash=False)
            idx = self.tabs.indexOf(tab)
            if idx >= 0:
                self.tabs.setTabText(idx, tab.display_title())
        self._bookkeep_timer.start()
        self.statusBar().showMessage(f"已更新: {reason}")

    def _run_deferred_bookkeeping(self) -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        self._rebuild_layer_tree(tab.current_spec)
        # Only refresh audit text widget when Audit tab is visible or lightly
        if self.inspector.currentIndex() == self.inspector.AUDIT_TAB_INDEX:
            self.refresh_audit_panel()

    def _poll_all_tabs(self) -> None:
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, PlotTab):
                if w.poll_external_change():
                    self.statusBar().showMessage(f"↻ {w.last_merge_note} ({w.file_path.name if w.file_path else ''})")
            elif isinstance(w, ScriptPreviewWidget):
                w.poll_file_change()

    # ------------------------------------------------------------------
    # Actions & Dialogs
    # ------------------------------------------------------------------
    def do_undo(self) -> None:
        tab = self.current_plot_tab()
        if tab and tab.undo():
            self.statusBar().showMessage("已撤销 (Ctrl+Z)")

    def do_redo(self) -> None:
        tab = self.current_plot_tab()
        if tab and tab.redo():
            self.statusBar().showMessage("已重做 (Ctrl+Y)")

    def save_current_tab(self) -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        self.inspector.commit_pending_edits()
        if tab.accept_and_save():
            self.statusBar().showMessage(f"✓ 已覆盖保存并更新基准快照: {tab.file_path}")

    def save_as_current_tab(self, target_path: Optional[Path] = None) -> Optional[Path]:
        tab = self.current_plot_tab()
        if tab is None:
            return None
        # 1. Flush any uncommitted typed edits in PropertyInspector BEFORE dialog & copy
        self.inspector.commit_pending_edits()

        if target_path is None:
            default_name = tab.file_path.name if tab.file_path else "figure_copy.plot.json"
            fp, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, "另存为 PubFig 工程", default_name, "PubFig Spec (*.plot.json)"
            )
            if not fp:
                return None
            raw_chosen = Path(fp).resolve()
            dst = ensure_plot_json_path(fp)
        else:
            raw_chosen = Path(target_path).resolve()
            dst = ensure_plot_json_path(target_path)

        # 2. If Save-As targets the exact same file, route through full accept_and_save() CAS path
        if tab.file_path is not None and dst == tab.file_path:
            return dst if tab.accept_and_save() else None

        # 3. If suffix normalization changed the path and target already exists, explicitly confirm overwrite!
        if not tab._confirm_normalized_overwrite(raw_chosen, dst):
            return None

        # 4. Pull & CAS-merge any external AI disk edits (including ones written while Save-As dialog was open!)
        self.inspector.commit_pending_edits()
        ok, synced_spec = tab.sync_latest_disk_for_save_as()
        if not ok or synced_spec is None:
            return None

        # 5. Rebase any relative file data_sources cleanly from tab.base_dir -> dst.parent and write atomically!
        rebased = rebase_data_sources(synced_spec, tab.base_dir, dst.parent)
        rebased.save(dst)
        self.open_plot_spec(PlotSpec.load(dst), file_path=dst)
        self.statusBar().showMessage(f"📑 已另存并自动重算相对数据路径: {dst}")
        return dst

    def open_file_dialog(self) -> None:
        fp, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "打开 PubFig 工程或自定义脚本", "", "PubFig & Scripts (*.plot.json *.py *.csv *.npz *.mat);;All Files (*)"
        )
        if fp:
            self._handle_ipc_open([fp])

    def open_data_recommender(self) -> None:
        dlg = DataRecommendDialog(parent=self)
        if exec_dialog(dlg) and dlg.generated_spec is not None:
            self.open_plot_spec(dlg.generated_spec, file_path=None)

    def open_gallery_dialog(self) -> None:
        dlg = GalleryDialog(parent=self)
        if not exec_dialog(dlg) or dlg.chosen_spec is None:
            return
        if dlg.chosen_action == "open":
            self.open_plot_spec(dlg.chosen_spec, file_path=None)
        elif dlg.chosen_action == "style":
            tab = self.current_plot_tab()
            if tab is None:
                self.open_plot_spec(dlg.chosen_spec, file_path=None)
                return
            synced, summary = sync_style(dlg.chosen_spec, tab.current_spec, StyleSyncOptions(match_series_by_label=False))
            tab.current_spec = synced
            tab.record_history()
            tab.render_after()
            tab.compare_widget.set_compare_mode(True)
            self._sync_tab_ui(tab)
            self.statusBar().showMessage(f"✓ 已套用样例风格（未改变当前图型）: {'；'.join(summary)}")

    def save_current_to_gallery(self) -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "存入我的个人样例库", "模板名称:", text=tab.current_spec.meta.title)
        if ok and name.strip():
            dst = save_to_user_gallery(tab.current_spec, name.strip(), base_dir=tab.base_dir)
            self.statusBar().showMessage(f"★ 已存入个人样例库: {dst}")

    def open_style_sync_dialog(self) -> None:
        src_tab = self.current_plot_tab()
        if src_tab is None:
            return
        others: List[Tuple[int, str]] = []
        for i in range(self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, PlotTab) and w is not src_tab:
                others.append((i, w.display_title()))

        dlg = StyleSyncDialog(src_tab.display_title(), others, parent=self)
        if not exec_dialog(dlg):
            return
        opts = dlg.get_options()
        synced_count = 0
        for idx in dlg.selected_tab_indices():
            w = self.tabs.widget(idx)
            if isinstance(w, PlotTab):
                w.current_spec, _ = sync_style(src_tab.current_spec, w.current_spec, opts)
                w.record_history()
                w.render_after()
                w.compare_widget.set_compare_mode(True)
                self.tabs.setTabText(idx, w.display_title())
                synced_count += 1

        for fp in dlg.disk_files:
            try:
                tgt = PlotSpec.load(fp)
                updated, _ = sync_style(src_tab.current_spec, tgt, opts)
                updated.save(fp)
                synced_count += 1
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, "磁盘同步失败", f"{fp.name}: {exc}")

        self.statusBar().showMessage(f"✨ 风格同步完成（共 {synced_count} 张图，目标原图型全部保留）")

    def refresh_audit_panel(self) -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        report = run_full_audit(tab.current_spec, base_dir=tab.base_dir, baseline_spec=tab.baseline_spec)
        self.inspector.set_audit_report(report)

    def copy_agent_context(self) -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        if tab.file_path is None:
            if not tab.accept_and_save():
                return
        msg = (
            f"请直接原地修改当前 PubFig 图形工程 `{tab.file_path}`（不要改动原始数值，修改完请跑 `pubfig audit` 自检，"
            f"PubFig 桌面端会自动左右对比并让我选择采纳或还原）：\n"
            f"- 当前主题: {tab.current_spec.style.theme} ({tab.current_spec.style.font_family})\n"
            f"- 我的修改要求: "
        )
        QtWidgets.QApplication.clipboard().setText(msg)
        self.statusBar().showMessage("🤖 已复制 Agent 联动上下文到剪贴板，直接粘贴进 Codex / CC / DSH 对话即可！")

    def run_latex_preview(self) -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        self.inspector.commit_pending_edits()
        self.statusBar().showMessage("🧪 正在后台线程使用 TeX Live (usetex=True) 编译校对预览，主界面可继续操作...")
        self._latex_worker = LaTeXRenderWorker(tab.current_spec, base_dir=tab.base_dir, dpi=220)
        self._latex_worker.finished_ok.connect(self._on_latex_ok)
        self._latex_worker.failed.connect(self._on_latex_err)
        self._latex_worker.start()

    def _on_latex_ok(self, img_path: str, elapsed: float) -> None:
        self.statusBar().showMessage(f"✓ 真 LaTeX 预览编译完成 ({elapsed:.2f}s)")
        dlg = LaTeXPreviewDialog(img_path, elapsed, parent=self)
        exec_dialog(dlg)

    def _on_latex_err(self, err: str) -> None:
        self.statusBar().showMessage("✕ LaTeX 编译失败")
        QtWidgets.QMessageBox.warning(self, "LaTeX (usetex=True) 编译失败", f"请检查本机 LaTeX 环境或公式语法：\n\n{err}")

    def quick_export_dialog(self) -> None:
        self.inspector.setCurrentIndex(self.inspector.AUDIT_TAB_INDEX)

    def export_current_tab(self, formats: List[str], dpi: int, use_tex: bool) -> None:
        tab = self.current_plot_tab()
        if tab is None:
            return
        self.inspector.commit_pending_edits()
        default_dir = str(tab.file_path.parent) if tab.file_path else str(Path.cwd())
        out_dir = QtWidgets.QFileDialog.getExistingDirectory(self, "选择导出目录", default_dir)
        if not out_dir:
            return
        stem = tab.file_path.name[:-len(".plot.json")] if (tab.file_path and tab.file_path.name.endswith(".plot.json")) else "pubfig_output"
        out_root = Path(out_dir)
        img_fmts = [f for f in formats if f != "py"]
        saved_paths: List[Path] = []
        try:
            if img_fmts:
                targets = [out_root / f"{stem}.{ext}" for ext in img_fmts]
                saved_paths.extend(export_figure(tab.current_spec, targets, base_dir=tab.base_dir, dpi=dpi, use_tex=use_tex))
            if "py" in formats:
                py_p = save_standalone_python(
                    tab.current_spec,
                    out_root / f"{stem}.py",
                    export_filename=f"{stem}.pdf",
                    use_tex=use_tex,
                    base_dir=tab.base_dir,
                )
                saved_paths.append(py_p)
            QtWidgets.QMessageBox.information(self, "导出成功", "已导出以下文件：\n" + "\n".join(str(p) for p in saved_paths))
            self.statusBar().showMessage(f"📤 已成功导出 {len(saved_paths)} 个文件至 {out_root}")
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "导出失败", str(exc))


def _install_qt_excepthook(parent_win: QtWidgets.QWidget) -> None:
    """Prevent unhandled Python exceptions in PyQt5 slots from aborting the GUI process silently."""
    log_path = Path.home() / ".pubfig" / "gui.log"

    def _hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        tb_txt = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as fh:
                fh.write(f"\n--- PubFig GUI Exception ---\n{tb_txt}\n")
        except Exception:
            pass
        try:
            QtWidgets.QMessageBox.warning(
                parent_win,
                "操作未完成（已自动拦截异常防止闪退）",
                f"{exc_type.__name__}: {exc_value}\n\n详细日志已写入: {log_path}",
            )
        except Exception:
            pass

    sys.excepthook = _hook


def launch_gui(targets: Optional[List[str]] = None, host: Optional[HostContext] = None) -> int:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    app.setStyleSheet(APP_STYLESHEET)
    win = PubFigMainWindow(initial_targets=targets, host=host)
    _install_qt_excepthook(win)
    win.show()
    return exec_app(app)
