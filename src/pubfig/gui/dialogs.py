"""Dialogs for PubFig Studio: 21-Archetype Gallery, Data Recommender, Style Sync, LaTeX Preview, and Agent Guide."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..data_loader import inspect_data_file
from ..gallery import SampleEntry, build_sample, list_gallery, list_gallery_categories
from ..recommender import build_spec_from_recommendation, recommend_for_data
from ..renderer import export_figure
from ..schema import PlotSpec
from ..style_sync import StyleSyncOptions
from ..themes import THEME_DESCRIPTIONS
from .qt_compat import (
    QtCore,
    QtGui,
    QtWidgets,
    qt_align_center,
    qt_keep_aspect,
    qt_smooth_transform,
    qt_user_role,
)

THUMB_CACHE_DIR = Path.home() / ".pubfig" / "thumb_cache"


def _render_thumbnail(entry: SampleEntry) -> Path:
    THUMB_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = hashlib.md5(f"{entry.sample_id}:{entry.theme}:{entry.file_path}".encode("utf-8")).hexdigest()[:12]
    out = THUMB_CACHE_DIR / f"{key}.png"
    if out.exists() and not entry.is_user_sample:
        return out
    spec = entry.builder()
    export_figure(spec, out, dpi=95, use_tex=False)
    return out


class GalleryDialog(QtWidgets.QDialog):
    """Browse 6-category x 21-archetype scientific gallery + personal user templates."""

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("PubFig 科研样式 & 图型样例库 (21 类 + 个人样例)")
        self.resize(980, 660)
        self.chosen_action: Optional[str] = None  # "open" | "style"
        self.chosen_spec: Optional[PlotSpec] = None
        self.chosen_id: Optional[str] = None

        lay = QtWidgets.QVBoxLayout(self)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("分类:"))
        self.cat_combo = QtWidgets.QComboBox()
        self.cat_combo.addItems(list_gallery_categories())
        self.cat_combo.currentTextChanged.connect(self._populate)
        top.addWidget(self.cat_combo)

        self.search_edit = QtWidgets.QLineEdit()
        self.search_edit.setPlaceholderText("搜索关键词（如 inset / seaborn / plotly / 雷达 / 3d / 热力图）...")
        self.search_edit.textChanged.connect(self._populate)
        top.addWidget(self.search_edit, 1)
        lay.addLayout(top)

        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.grid_holder = QtWidgets.QWidget()
        self.grid = QtWidgets.QGridLayout(self.grid_holder)
        self.grid.setSpacing(12)
        self.scroll.setWidget(self.grid_holder)
        lay.addWidget(self.scroll, 1)

        foot = QtWidgets.QHBoxLayout()
        foot.addWidget(QtWidgets.QLabel("提示：点击「打开样例」可直接编辑或替换数据；点击「仅套用风格」不改变你当前的图型！"))
        foot.addStretch(1)
        btn_close = QtWidgets.QPushButton("关闭")
        btn_close.clicked.connect(self.reject)
        foot.addWidget(btn_close)
        lay.addLayout(foot)

        self._populate()

    def _populate(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        entries = list_gallery(category=self.cat_combo.currentText(), query=self.search_edit.text())
        cols = 3
        for i, entry in enumerate(entries):
            card = self._make_card(entry)
            self.grid.addWidget(card, i // cols, i % cols)

    def _make_card(self, entry: SampleEntry) -> QtWidgets.QFrame:
        frame = QtWidgets.QFrame()
        frame.setStyleSheet("QFrame { background: #FFFFFF; border: 1px solid #DCE1E8; border-radius: 8px; }")
        v = QtWidgets.QVBoxLayout(frame)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(6)

        thumb_lbl = QtWidgets.QLabel()
        thumb_lbl.setFixedSize(270, 175)
        thumb_lbl.setAlignment(qt_align_center())
        thumb_lbl.setStyleSheet("background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 4px;")
        try:
            img_p = _render_thumbnail(entry)
            pm = QtGui.QPixmap(str(img_p))
            if not pm.isNull():
                thumb_lbl.setPixmap(pm.scaled(264, 169, qt_keep_aspect(), qt_smooth_transform()))
        except Exception as exc:
            thumb_lbl.setText(f"预览失败:\n{exc}")
        v.addWidget(thumb_lbl, 0, qt_align_center())

        title = QtWidgets.QLabel(entry.title)
        title.setStyleSheet("font-weight: 600; font-size: 12px; color: #0F172A;")
        title.setWordWrap(True)
        v.addWidget(title)

        meta = QtWidgets.QLabel(f"{entry.category}  |  主题: {entry.theme}")
        meta.setStyleSheet("font-size: 10px; color: #2563EB;")
        v.addWidget(meta)

        desc = QtWidgets.QLabel(entry.description)
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 11px; color: #475569;")
        v.addWidget(desc)

        row = QtWidgets.QHBoxLayout()
        btn_open = QtWidgets.QPushButton("打开样例")
        btn_open.setObjectName("primaryBtn")
        btn_open.clicked.connect(lambda _=False, e=entry: self._pick(e, "open"))
        btn_style = QtWidgets.QPushButton("仅套用风格")
        btn_style.clicked.connect(lambda _=False, e=entry: self._pick(e, "style"))
        row.addWidget(btn_open)
        row.addWidget(btn_style)
        v.addLayout(row)
        return frame

    def _pick(self, entry: SampleEntry, action: str) -> None:
        self.chosen_action = action
        self.chosen_id = entry.sample_id
        self.chosen_spec = entry.builder()
        self.accept()


class DataRecommendDialog(QtWidgets.QDialog):
    """Universal data probe + Data-to-Viz Recommended vs Feasible chart recommender."""

    def __init__(self, initial_file: Optional[str] = None, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("导入数据 & 智能图型诊断 (推荐 vs 可行)")
        self.resize(760, 580)
        self.generated_spec: Optional[PlotSpec] = None
        self.selected_file: Optional[Path] = None

        lay = QtWidgets.QVBoxLayout(self)

        row_f = QtWidgets.QHBoxLayout()
        self.path_edit = QtWidgets.QLineEdit()
        self.path_edit.setPlaceholderText("选择 CSV / TSV / TXT / Excel / Parquet / JSON / NPY / NPZ / MAT / HDF5 / PKL...")
        btn_browse = QtWidgets.QPushButton("选择数据文件...")
        btn_browse.clicked.connect(self._browse)
        row_f.addWidget(self.path_edit, 1)
        row_f.addWidget(btn_browse)
        lay.addLayout(row_f)

        self.probe_lbl = QtWidgets.QLabel("请选择数据文件以查看客观数据结构、SHA-256 指纹及推荐/可行图型。")
        self.probe_lbl.setWordWrap(True)
        self.probe_lbl.setStyleSheet("background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 5px; padding: 8px; color: #334155;")
        lay.addWidget(self.probe_lbl)

        self.list_widget = QtWidgets.QListWidget()
        self.list_widget.itemDoubleClicked.connect(self._create_selected)
        lay.addWidget(self.list_widget, 1)

        self.excl_lbl = QtWidgets.QLabel("")
        self.excl_lbl.setWordWrap(True)
        self.excl_lbl.setStyleSheet("color: #64748B; font-size: 11px;")
        lay.addWidget(self.excl_lbl)

        foot = QtWidgets.QHBoxLayout()
        foot.addWidget(QtWidgets.QLabel("初始主题:"))
        self.theme_combo = QtWidgets.QComboBox()
        for k in THEME_DESCRIPTIONS:
            self.theme_combo.addItem(k, k)
        foot.addWidget(self.theme_combo)
        foot.addStretch(1)

        btn_cancel = QtWidgets.QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QtWidgets.QPushButton("生成选中图型")
        btn_ok.setObjectName("primaryBtn")
        btn_ok.clicked.connect(self._create_selected)
        foot.addWidget(btn_cancel)
        foot.addWidget(btn_ok)
        lay.addLayout(foot)

        if initial_file:
            self._load_file(Path(initial_file))

    def _browse(self) -> None:
        fp, _ = QtWidgets.QFileDialog.getOpenFileName(
            self,
            "选择科研数据文件",
            "",
            "All Scientific Data (*.csv *.tsv *.txt *.dat *.xlsx *.xls *.parquet *.feather *.json *.npy *.npz *.mat *.h5 *.hdf5 *.pkl);;All Files (*)",
        )
        if fp:
            self._load_file(Path(fp))

    def _load_file(self, p: Path) -> None:
        self.selected_file = p
        self.path_edit.setText(str(p))
        self.list_widget.clear()
        try:
            probe = inspect_data_file(p)
            report = recommend_for_data(p)
        except Exception as exc:
            self.probe_lbl.setText(f"读取失败: {exc}")
            return

        prof = report.profile
        self.probe_lbl.setText(
            f"文件: {p.name} | SHA-256: {probe['sha256']} | 表格: {prof.nrows} 行 × {prof.ncols} 列"
            f" | 数值列: {', '.join(prof.numeric_cols[:8]) or '无'}"
            f" | 类别列: {', '.join(prof.categorical_cols[:4]) or '无'}"
            f" | 二维矩阵: {', '.join(prof.matrices) or '无'}"
        )

        for opt in report.recommended:
            it = QtWidgets.QListWidgetItem(f"★ [推荐 {int(opt.score*100)}%] {opt.title}  ({opt.category})\n    理由: {opt.reason}")
            it.setData(qt_user_role(), opt.chart_id)
            it.setForeground(QtGui.QColor("#065F46"))
            self.list_widget.addItem(it)

        for opt in report.feasible:
            it = QtWidgets.QListWidgetItem(f"✓ [可行 {int(opt.score*100)}%] {opt.title}  ({opt.category})\n    说明: {opt.reason}")
            it.setData(qt_user_role(), opt.chart_id)
            it.setForeground(QtGui.QColor("#1E3A8A"))
            self.list_widget.addItem(it)

        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

        excl_txt = " | ".join(f"{k}: {v}" for k, v in report.excluded.items())
        self.excl_lbl.setText(f"已排除不适用图型 — {excl_txt}" if excl_txt else "")

    def _create_selected(self) -> None:
        if not self.selected_file:
            return
        cur = self.list_widget.currentItem()
        cid = cur.data(qt_user_role()) if cur else "auto"
        theme = self.theme_combo.currentData() or "ieee_times"
        try:
            self.generated_spec = build_spec_from_recommendation(self.selected_file, chart_id=cid, theme=theme)
            self.accept()
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "生成失败", str(exc))


class StyleSyncDialog(QtWidgets.QDialog):
    """Orthogonal style-only synchronization dialog (preserves target chart geometry!)."""

    def __init__(
        self,
        source_title: str,
        other_tabs: List[Tuple[int, str]],
        parent: Optional[QtWidgets.QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("正交风格一键同步 (绝不改变目标图型)")
        self.resize(520, 440)
        self.disk_files: List[Path] = []

        lay = QtWidgets.QVBoxLayout(self)
        hdr = QtWidgets.QLabel(f"源风格图：{source_title}\n同步仅传递视觉语言，柱状图仍为柱状图、热力图仍为热力图。")
        hdr.setStyleSheet("font-weight: 600; color: #1E293B; padding: 4px 0;")
        lay.addWidget(hdr)

        g_opts = QtWidgets.QGroupBox("同步维度")
        v_o = QtWidgets.QVBoxLayout(g_opts)
        self.chk_typo = QtWidgets.QCheckBox("字体与字号 (Times New Roman / STIX / 各级字号)")
        self.chk_typo.setChecked(True)
        self.chk_pal = QtWidgets.QCheckBox("配色板与热力图色带 (Palette & Colormap)")
        self.chk_pal.setChecked(True)
        self.chk_mk = QtWidgets.QCheckBox("线型与 Marker 风格 (仅作用于折线/散点/CDF，不改柱状/箱线/热力)")
        self.chk_mk.setChecked(True)
        self.chk_lbl = QtWidgets.QCheckBox("同名系列视觉对齐 (如各图的 Proposed / MMSE 保持同色同标)")
        self.chk_lbl.setChecked(True)
        self.chk_chr = QtWidgets.QCheckBox("坐标轴、边框、网格、刻度朝向与图例框规范")
        self.chk_chr.setChecked(True)
        self.chk_sz = QtWidgets.QCheckBox("同步画布物理尺寸 (默认关闭，避免单栏尺寸覆盖多子图)")
        self.chk_sz.setChecked(False)
        for c in (self.chk_typo, self.chk_pal, self.chk_mk, self.chk_lbl, self.chk_chr, self.chk_sz):
            v_o.addWidget(c)
        lay.addWidget(g_opts)

        g_tgt = QtWidgets.QGroupBox("同步目标（已打开标签页 + 磁盘 .plot.json 文件）")
        v_t = QtWidgets.QVBoxLayout(g_tgt)
        self.tab_checks: List[Tuple[int, QtWidgets.QCheckBox]] = []
        if other_tabs:
            for tab_idx, name in other_tabs:
                cb = QtWidgets.QCheckBox(f"[标签页] {name}")
                cb.setChecked(True)
                self.tab_checks.append((tab_idx, cb))
                v_t.addWidget(cb)
        else:
            v_t.addWidget(QtWidgets.QLabel("（当前无其他已打开的 .plot.json 标签页，可添加磁盘文件）"))

        btn_add_files = QtWidgets.QPushButton("+ 添加磁盘上的 .plot.json 文件...")
        btn_add_files.clicked.connect(self._add_disk_files)
        v_t.addWidget(btn_add_files)
        self.disk_lbl = QtWidgets.QLabel("")
        self.disk_lbl.setWordWrap(True)
        self.disk_lbl.setStyleSheet("color: #475569; font-size: 11px;")
        v_t.addWidget(self.disk_lbl)
        lay.addWidget(g_tgt)

        row_b = QtWidgets.QHBoxLayout()
        row_b.addStretch(1)
        b_cancel = QtWidgets.QPushButton("取消")
        b_cancel.clicked.connect(self.reject)
        b_ok = QtWidgets.QPushButton("立即同步风格")
        b_ok.setObjectName("primaryBtn")
        b_ok.clicked.connect(self.accept)
        row_b.addWidget(b_cancel)
        row_b.addWidget(b_ok)
        lay.addLayout(row_b)

    def _add_disk_files(self) -> None:
        files, _ = QtWidgets.QFileDialog.getOpenFileNames(self, "选择目标 .plot.json", "", "PubFig Spec (*.plot.json *.json)")
        for f in files:
            p = Path(f)
            if p not in self.disk_files:
                self.disk_files.append(p)
        self.disk_lbl.setText("已选磁盘文件: " + ", ".join(p.name for p in self.disk_files))

    def get_options(self) -> StyleSyncOptions:
        return StyleSyncOptions(
            sync_typography=self.chk_typo.isChecked(),
            sync_palette=self.chk_pal.isChecked(),
            sync_markers_and_lines=self.chk_mk.isChecked(),
            match_series_by_label=self.chk_lbl.isChecked(),
            sync_axes_chrome=self.chk_chr.isChecked(),
            sync_figure_size=self.chk_sz.isChecked(),
        )

    def selected_tab_indices(self) -> List[int]:
        return [idx for idx, cb in self.tab_checks if cb.isChecked()]


class LaTeXPreviewDialog(QtWidgets.QDialog):
    """Display true TeX Live usetex=True rendered image cleanly."""

    def __init__(self, image_path: str, elapsed_sec: float, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle(f"真 LaTeX (usetex=True) 终稿校对预览 — 编译耗时 {elapsed_sec:.2f}s")
        self.resize(780, 600)
        lay = QtWidgets.QVBoxLayout(self)
        info = QtWidgets.QLabel(f"✓ 本机 TeX Live 编译完成（耗时 {elapsed_sec:.2f} 秒）。交互调图仍保持 Times/STIX 毫秒级极速预览。")
        info.setStyleSheet("color: #065F46; font-weight: 600;")
        lay.addWidget(info)

        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        lbl = QtWidgets.QLabel()
        lbl.setAlignment(qt_align_center())
        pm = QtGui.QPixmap(image_path)
        lbl.setPixmap(pm)
        scroll.setWidget(lbl)
        lay.addWidget(scroll, 1)

        btn = QtWidgets.QPushButton("关闭")
        btn.clicked.connect(self.accept)
        lay.addWidget(btn)
