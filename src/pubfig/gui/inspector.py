"""Right-hand fast property inspector (Style, Axes/Inset, Series, Data Audit & Export) — compact zero-clipping layout."""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from ..bilingual import detect_spec_language
from ..schema import AnnotationSpec, InsetSpec, PlotSpec, ReferenceLineSpec
from ..themes import (
    CJK_FONT_CHOICES,
    FIGURE_SIZE_PRESETS,
    FONT_PRESETS,
    LATIN_FONT_CHOICES,
    PALETTES,
    THEME_DESCRIPTIONS,
    get_theme_profile,
)
from .qt_compat import QtCore, QtGui, QtWidgets, Signal, qt_no_frame


def _parse_pair(a: str, b: str) -> Optional[Tuple[float, float]]:
    a, b = a.strip(), b.strip()
    if not a or not b:
        return None
    try:
        return (float(a), float(b))
    except ValueError:
        return None


def _hbar_off():
    return (
        QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        if hasattr(QtCore.Qt, "ScrollBarPolicy")
        else QtCore.Qt.ScrollBarAlwaysOff
    )


def _combo_min_policy():
    if hasattr(QtWidgets.QComboBox, "SizeAdjustPolicy"):
        return QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    return QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon


def _expanding_fixed_policy():
    if hasattr(QtWidgets.QSizePolicy, "Policy"):
        return (QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
    return (QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)


def _form_grow_all():
    if hasattr(QtWidgets.QFormLayout, "FieldGrowthPolicy"):
        return QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
    return QtWidgets.QFormLayout.AllNonFixedFieldsGrow


class PropertyInspector(QtWidgets.QTabWidget):
    """Fast visual property sidebar synchronized with active PlotSpec, guaranteed zero horizontal clipping."""

    spec_changed = Signal(str, str)  # (reason, scope: 'series'|'style_fast'|'axes_fast'|'full')
    style_sync_requested = Signal()
    save_to_gallery_requested = Signal()
    copy_agent_prompt_requested = Signal()
    run_audit_requested = Signal()
    export_requested = Signal(list, int, bool)
    latex_preview_requested = Signal()
    figure_lang_requested = Signal(str, bool)  # (target_lang: 'en'|'zh', force_retranslate)

    STYLE_TAB_INDEX = 0
    AXES_TAB_INDEX = 1
    SERIES_TAB_INDEX = 2
    TEXT_ANNOT_TAB_INDEX = 3
    AUDIT_TAB_INDEX = 4

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.setMinimumWidth(385)
        self.setMaximumWidth(500)
        self.setUsesScrollButtons(False)

        self._spec: Optional[PlotSpec] = None
        self._live_axes_rects: Dict[int, Tuple[float, float, float, float]] = {}
        self._ax_idx: int = 0
        self._series_idx: int = 0
        self._ann_idx: int = 0
        self._rl_idx: int = 0
        self._loading: bool = False

        self._build_style_tab()
        self._build_axes_tab()
        self._build_series_tab()
        self._build_text_annot_tab()
        self._build_audit_export_tab()

    def _mk_scroll_tab(self, title: str) -> Tuple[QtWidgets.QWidget, QtWidgets.QVBoxLayout]:
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(_hbar_off())
        scroll.setFrameShape(qt_no_frame())
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        scroll.setWidget(w)
        self.addTab(scroll, title)
        return w, lay

    def _mk_form(self, group: QtWidgets.QGroupBox) -> QtWidgets.QFormLayout:
        f = QtWidgets.QFormLayout(group)
        f.setContentsMargins(6, 8, 6, 6)
        f.setHorizontalSpacing(6)
        f.setVerticalSpacing(5)
        f.setFieldGrowthPolicy(_form_grow_all())
        return f

    def _mk_combo(self, editable: bool = False) -> QtWidgets.QComboBox:
        cb = QtWidgets.QComboBox()
        cb.setEditable(editable)
        cb.setSizeAdjustPolicy(_combo_min_policy())
        cb.setMinimumContentsLength(3)
        cb.setMinimumWidth(56)
        cb.setSizePolicy(*_expanding_fixed_policy())
        return cb

    def _mk_dspin(self, lo: float, hi: float, step: float, val: float) -> QtWidgets.QDoubleSpinBox:
        sp = QtWidgets.QDoubleSpinBox()
        sp.setRange(lo, hi)
        sp.setSingleStep(step)
        sp.setDecimals(2)
        sp.setValue(val)
        sp.setMinimumWidth(48)
        sp.setSizePolicy(*_expanding_fixed_policy())
        return sp

    def _mk_line(self, placeholder: str = "") -> QtWidgets.QLineEdit:
        ed = QtWidgets.QLineEdit()
        if placeholder:
            ed.setPlaceholderText(placeholder)
        ed.setSizePolicy(*_expanding_fixed_policy())
        ed.setMinimumWidth(40)
        return ed

    # ------------------------------------------------------------------
    # Tab 1: Style & Layout
    # ------------------------------------------------------------------
    def _build_style_tab(self) -> None:
        _, lay = self._mk_scroll_tab("风格")

        g_t = QtWidgets.QGroupBox("主题与配色")
        f_t = self._mk_form(g_t)

        self.theme_combo = self._mk_combo()
        for k, d in THEME_DESCRIPTIONS.items():
            short = d.split("(")[0].strip()
            self.theme_combo.addItem(f"{k} ({short})", k)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        f_t.addRow("主题:", self.theme_combo)

        self.keep_times_chk = QtWidgets.QCheckBox("保留 Times 字体")
        self.keep_times_chk.setToolTip("启用后切换 Seaborn / Plotly 等主题时仍保留 Times New Roman + STIX 学术字体")
        self.keep_times_chk.setChecked(True)
        f_t.addRow(self.keep_times_chk)

        self.palette_combo = self._mk_combo()
        for k, (lbl, _) in PALETTES.items():
            self.palette_combo.addItem(lbl, k)
        self.palette_combo.currentIndexChanged.connect(self._on_palette_changed)
        f_t.addRow("色板:", self.palette_combo)

        self.cmap_combo = self._mk_combo()
        self.cmap_combo.addItems(["viridis", "plasma", "cividis", "inferno", "magma", "mako", "rocket_r", "RdBu_r", "coolwarm", "turbo"])
        self.cmap_combo.currentTextChanged.connect(self._on_style_full_changed)
        f_t.addRow("色带:", self.cmap_combo)

        row_act = QtWidgets.QHBoxLayout()
        row_act.setSpacing(6)
        btn_sync = QtWidgets.QPushButton("同步风格")
        btn_sync.setToolTip("将当前视觉风格同步到其他图（绝不改变目标图型）")
        btn_sync.clicked.connect(self.style_sync_requested.emit)
        btn_gal = QtWidgets.QPushButton("存为样例")
        btn_gal.setToolTip("将当前图存入个人样例库 ~/.pubfig/my_gallery/")
        btn_gal.clicked.connect(self.save_to_gallery_requested.emit)
        row_act.addWidget(btn_sync)
        row_act.addWidget(btn_gal)
        f_t.addRow(row_act)
        lay.addWidget(g_t)

        g_f = QtWidgets.QGroupBox("字体与中英双文")
        f_f = self._mk_form(g_f)

        self.font_preset_combo = self._mk_combo()
        self.font_preset_combo.addItem("自定义字体搭配", "")
        for k, fp in FONT_PRESETS.items():
            self.font_preset_combo.addItem(fp.label, k)
        self.font_preset_combo.currentIndexChanged.connect(self._on_font_preset_changed)
        f_f.addRow("字体方案:", self.font_preset_combo)

        self.font_combo = self._mk_combo(editable=True)
        self.font_combo.addItems(LATIN_FONT_CHOICES)
        self.font_combo.currentTextChanged.connect(self._on_style_full_changed)
        f_f.addRow("西文字体:", self.font_combo)

        self.cjk_font_combo = self._mk_combo()
        for fam, lbl in CJK_FONT_CHOICES:
            self.cjk_font_combo.addItem(lbl, fam)
        self.cjk_font_combo.currentIndexChanged.connect(self._on_style_full_changed)
        f_f.addRow("中文字体:", self.cjk_font_combo)

        self.math_combo = self._mk_combo()
        self.math_combo.addItems(["stix", "cm", "dejavuserif", "dejavusans"])
        self.math_combo.currentTextChanged.connect(self._on_style_full_changed)
        f_f.addRow("公式体:", self.math_combo)

        row_lang = QtWidgets.QHBoxLayout()
        row_lang.setSpacing(4)
        self.btn_lang_en = QtWidgets.QPushButton("英文 EN")
        self.btn_lang_en.setCheckable(True)
        self.btn_lang_en.clicked.connect(lambda: self.figure_lang_requested.emit("en", False))
        self.btn_lang_zh = QtWidgets.QPushButton("中文 中")
        self.btn_lang_zh.setCheckable(True)
        self.btn_lang_zh.clicked.connect(lambda: self.figure_lang_requested.emit("zh", False))
        self.btn_lang_retrans = QtWidgets.QPushButton("重译")
        self.btn_lang_retrans.setFixedWidth(48)
        self.btn_lang_retrans.setToolTip("使用 AI 重新翻译当前图文字并更新缓存")
        self.btn_lang_retrans.clicked.connect(
            lambda: self.figure_lang_requested.emit("zh" if self.btn_lang_zh.isChecked() else "en", True)
        )
        row_lang.addWidget(self.btn_lang_en, 1)
        row_lang.addWidget(self.btn_lang_zh, 1)
        row_lang.addWidget(self.btn_lang_retrans)
        f_f.addRow("图内双语:", row_lang)

        self.lbl_size_spin = self._mk_dspin(5, 24, 0.5, 9.0)
        self.tick_size_spin = self._mk_dspin(5, 20, 0.5, 8.0)
        self.leg_size_spin = self._mk_dspin(5, 20, 0.5, 8.0)
        self.title_size_spin = self._mk_dspin(6, 26, 0.5, 9.5)
        for sp in (self.lbl_size_spin, self.tick_size_spin, self.leg_size_spin, self.title_size_spin):
            sp.valueChanged.connect(self._on_style_changed)

        f_f.addRow("轴标字号:", self.lbl_size_spin)
        f_f.addRow("刻度字号:", self.tick_size_spin)
        f_f.addRow("图例字号:", self.leg_size_spin)
        f_f.addRow("标题字号:", self.title_size_spin)
        lay.addWidget(g_f)

        g_sz = QtWidgets.QGroupBox("期刊尺寸与边框刻度")
        f_sz = self._mk_form(g_sz)

        self.size_preset_combo = self._mk_combo()
        self.size_preset_combo.addItem("自定义尺寸", "")
        for k, pr in FIGURE_SIZE_PRESETS.items():
            self.size_preset_combo.addItem(pr.label, k)
        self.size_preset_combo.currentIndexChanged.connect(self._on_size_preset_changed)
        f_sz.addRow("期刊预设:", self.size_preset_combo)

        row_wh = QtWidgets.QHBoxLayout()
        row_wh.setSpacing(4)
        self.width_spin = self._mk_dspin(1.5, 16.0, 0.1, 3.5)
        self.height_spin = self._mk_dspin(1.2, 14.0, 0.1, 2.65)
        self.width_spin.valueChanged.connect(self._on_layout_changed)
        self.height_spin.valueChanged.connect(self._on_layout_changed)
        row_wh.addWidget(QtWidgets.QLabel("宽"))
        row_wh.addWidget(self.width_spin)
        row_wh.addWidget(QtWidgets.QLabel("高"))
        row_wh.addWidget(self.height_spin)
        f_sz.addRow("英寸:", row_wh)

        self.tick_dir_combo = self._mk_combo()
        self.tick_dir_combo.addItems(["in", "out", "inout"])
        self.tick_dir_combo.currentTextChanged.connect(self._on_style_changed)
        f_sz.addRow("刻度向:", self.tick_dir_combo)

        row_lm = QtWidgets.QHBoxLayout()
        row_lm.setSpacing(4)
        self.lw_global_spin = self._mk_dspin(0.4, 5.0, 0.1, 1.5)
        self.ms_global_spin = self._mk_dspin(1.0, 14.0, 0.5, 4.5)
        self.lw_global_spin.valueChanged.connect(self._on_style_changed)
        self.ms_global_spin.valueChanged.connect(self._on_style_changed)
        row_lm.addWidget(QtWidgets.QLabel("线宽"))
        row_lm.addWidget(self.lw_global_spin)
        row_lm.addWidget(QtWidgets.QLabel("标点"))
        row_lm.addWidget(self.ms_global_spin)
        f_sz.addRow("默认:", row_lm)

        self.grid_chk = QtWidgets.QCheckBox("主网格")
        self.spine_chk = QtWidgets.QCheckBox("IEEE框")
        self.minor_chk = QtWidgets.QCheckBox("次刻度")
        self.leg_frame_chk = QtWidgets.QCheckBox("图例框")
        self.global_leg_chk = QtWidgets.QCheckBox("总图例")
        self.auto_panel_chk = QtWidgets.QCheckBox("(a)(b)")
        for c in (self.grid_chk, self.spine_chk, self.minor_chk, self.leg_frame_chk):
            c.stateChanged.connect(self._on_style_changed)
        for c in (self.global_leg_chk, self.auto_panel_chk):
            c.stateChanged.connect(self._on_layout_changed)

        chk_grid = QtWidgets.QGridLayout()
        chk_grid.setSpacing(6)
        chk_grid.addWidget(self.grid_chk, 0, 0)
        chk_grid.addWidget(self.spine_chk, 0, 1)
        chk_grid.addWidget(self.minor_chk, 1, 0)
        chk_grid.addWidget(self.leg_frame_chk, 1, 1)
        chk_grid.addWidget(self.global_leg_chk, 2, 0)
        chk_grid.addWidget(self.auto_panel_chk, 2, 1)
        f_sz.addRow(chk_grid)
        lay.addWidget(g_sz)
        lay.addStretch(1)

    # ------------------------------------------------------------------
    # Tab 2: Axes & Inset
    # ------------------------------------------------------------------
    def _build_axes_tab(self) -> None:
        _, lay = self._mk_scroll_tab("坐标")

        g_ax = QtWidgets.QGroupBox("子图坐标轴 (Axes)")
        f_ax = self._mk_form(g_ax)

        self.ax_selector = self._mk_combo()
        self.ax_selector.currentIndexChanged.connect(self._on_ax_selected)
        f_ax.addRow("子图:", self.ax_selector)

        self.ax_title_edit = self._mk_line()
        self.ax_panel_edit = self._mk_line("例如 (a)")
        self.ax_xlabel_edit = self._mk_line()
        self.ax_ylabel_edit = self._mk_line()
        self.ax_yright_edit = self._mk_line()
        for ed in (self.ax_title_edit, self.ax_panel_edit, self.ax_xlabel_edit, self.ax_ylabel_edit, self.ax_yright_edit):
            ed.editingFinished.connect(self._on_axes_edited)
        f_ax.addRow("标题:", self.ax_title_edit)
        f_ax.addRow("标号:", self.ax_panel_edit)
        f_ax.addRow("X 标签:", self.ax_xlabel_edit)
        f_ax.addRow("Y 标签:", self.ax_ylabel_edit)
        f_ax.addRow("右 Y 轴:", self.ax_yright_edit)

        row_sc = QtWidgets.QHBoxLayout()
        row_sc.setSpacing(4)
        self.xscale_combo = self._mk_combo()
        self.xscale_combo.addItems(["linear", "log"])
        self.yscale_combo = self._mk_combo()
        self.yscale_combo.addItems(["linear", "log"])
        self.xscale_combo.currentTextChanged.connect(self._on_axes_edited)
        self.yscale_combo.currentTextChanged.connect(self._on_axes_edited)
        row_sc.addWidget(QtWidgets.QLabel("X:"))
        row_sc.addWidget(self.xscale_combo)
        row_sc.addWidget(QtWidgets.QLabel("Y:"))
        row_sc.addWidget(self.yscale_combo)
        f_ax.addRow("刻度:", row_sc)

        row_xl = QtWidgets.QHBoxLayout()
        row_xl.setSpacing(4)
        self.xmin_edit, self.xmax_edit = self._mk_line("auto"), self._mk_line("auto")
        self.xmin_edit.editingFinished.connect(self._on_axes_edited)
        self.xmax_edit.editingFinished.connect(self._on_axes_edited)
        row_xl.addWidget(self.xmin_edit)
        row_xl.addWidget(QtWidgets.QLabel("~"))
        row_xl.addWidget(self.xmax_edit)
        f_ax.addRow("X 范围:", row_xl)

        row_yl = QtWidgets.QHBoxLayout()
        row_yl.setSpacing(4)
        self.ymin_edit, self.ymax_edit = self._mk_line("auto"), self._mk_line("auto")
        self.ymin_edit.editingFinished.connect(self._on_axes_edited)
        self.ymax_edit.editingFinished.connect(self._on_axes_edited)
        row_yl.addWidget(self.ymin_edit)
        row_yl.addWidget(QtWidgets.QLabel("~"))
        row_yl.addWidget(self.ymax_edit)
        f_ax.addRow("Y 范围:", row_yl)
        lay.addWidget(g_ax)

        g_leg = QtWidgets.QGroupBox("图例设置 (画布可直拖)")
        f_leg = self._mk_form(g_leg)
        self.leg_vis_chk = QtWidgets.QCheckBox("显示图例")
        self.leg_vis_chk.stateChanged.connect(self._on_axes_edited)
        f_leg.addRow(self.leg_vis_chk)

        self.leg_loc_combo = self._mk_combo()
        self.leg_loc_combo.addItems(["best", "upper right", "upper left", "lower left", "lower right", "upper center", "lower center"])
        self.leg_loc_combo.currentTextChanged.connect(self._on_axes_edited)
        f_leg.addRow("停靠:", self.leg_loc_combo)

        self.leg_ncol_spin = QtWidgets.QSpinBox()
        self.leg_ncol_spin.setRange(1, 6)
        self.leg_ncol_spin.valueChanged.connect(self._on_axes_edited)
        f_leg.addRow("列数:", self.leg_ncol_spin)

        btn_reset = QtWidgets.QPushButton("恢复自动停靠")
        btn_reset.clicked.connect(self._on_reset_legend)
        f_leg.addRow(btn_reset)
        lay.addWidget(g_leg)

        g_ins = QtWidgets.QGroupBox("局部放大图 (Inset)")
        f_ins = self._mk_form(g_ins)
        self.ins_enable_chk = QtWidgets.QCheckBox("启用放大子图")
        self.ins_enable_chk.stateChanged.connect(self._on_inset_edited)
        self.ins_conn_chk = QtWidgets.QCheckBox("显示指示线")
        self.ins_conn_chk.setChecked(True)
        self.ins_conn_chk.stateChanged.connect(self._on_inset_edited)
        row_ic = QtWidgets.QHBoxLayout()
        row_ic.addWidget(self.ins_enable_chk)
        row_ic.addWidget(self.ins_conn_chk)
        f_ins.addRow(row_ic)

        row_ix = QtWidgets.QHBoxLayout()
        row_ix.setSpacing(4)
        self.ins_xmin, self.ins_xmax = self._mk_line("x1"), self._mk_line("x2")
        self.ins_xmin.editingFinished.connect(self._on_inset_edited)
        self.ins_xmax.editingFinished.connect(self._on_inset_edited)
        row_ix.addWidget(self.ins_xmin)
        row_ix.addWidget(QtWidgets.QLabel("~"))
        row_ix.addWidget(self.ins_xmax)
        f_ins.addRow("放大 X:", row_ix)

        row_iy = QtWidgets.QHBoxLayout()
        row_iy.setSpacing(4)
        self.ins_ymin, self.ins_ymax = self._mk_line("y1"), self._mk_line("y2")
        self.ins_ymin.editingFinished.connect(self._on_inset_edited)
        self.ins_ymax.editingFinished.connect(self._on_inset_edited)
        row_iy.addWidget(self.ins_ymin)
        row_iy.addWidget(QtWidgets.QLabel("~"))
        row_iy.addWidget(self.ins_ymax)
        f_ins.addRow("放大 Y:", row_iy)
        lay.addWidget(g_ins)

        g_pos = QtWidgets.QGroupBox("子图位置 (Alt+拖)")
        f_pos = self._mk_form(g_pos)
        row_pxy = QtWidgets.QHBoxLayout()
        row_pxy.setSpacing(4)
        self.ax_pos_x_spin = self._mk_dspin(0.01, 0.98, 0.005, 0.12)
        self.ax_pos_y_spin = self._mk_dspin(0.01, 0.98, 0.005, 0.14)
        self.ax_pos_x_spin.setDecimals(3)
        self.ax_pos_y_spin.setDecimals(3)
        self.ax_pos_x_spin.valueChanged.connect(self._on_subplot_rect_edited)
        self.ax_pos_y_spin.valueChanged.connect(self._on_subplot_rect_edited)
        row_pxy.addWidget(QtWidgets.QLabel("X"))
        row_pxy.addWidget(self.ax_pos_x_spin)
        row_pxy.addWidget(QtWidgets.QLabel("Y"))
        row_pxy.addWidget(self.ax_pos_y_spin)
        f_pos.addRow("位置:", row_pxy)

        row_pwh = QtWidgets.QHBoxLayout()
        row_pwh.setSpacing(4)
        self.ax_pos_w_spin = self._mk_dspin(0.08, 0.98, 0.005, 0.78)
        self.ax_pos_h_spin = self._mk_dspin(0.08, 0.98, 0.005, 0.74)
        self.ax_pos_w_spin.setDecimals(3)
        self.ax_pos_h_spin.setDecimals(3)
        self.ax_pos_w_spin.valueChanged.connect(self._on_subplot_rect_edited)
        self.ax_pos_h_spin.valueChanged.connect(self._on_subplot_rect_edited)
        row_pwh.addWidget(QtWidgets.QLabel("W"))
        row_pwh.addWidget(self.ax_pos_w_spin)
        row_pwh.addWidget(QtWidgets.QLabel("H"))
        row_pwh.addWidget(self.ax_pos_h_spin)
        f_pos.addRow("大小:", row_pwh)

        btn_reset_grid = QtWidgets.QPushButton("重置全部子图网格排布")
        btn_reset_grid.clicked.connect(self._on_reset_subplot_grid)
        f_pos.addRow(btn_reset_grid)
        lay.addWidget(g_pos)
        lay.addStretch(1)

    # ------------------------------------------------------------------
    # Tab 3: Series
    # ------------------------------------------------------------------
    def _build_series_tab(self) -> None:
        _, lay = self._mk_scroll_tab("曲线")

        g_s = QtWidgets.QGroupBox("数据系列样式")
        f_s = self._mk_form(g_s)

        self.series_selector = self._mk_combo()
        self.series_selector.currentIndexChanged.connect(self._on_series_selected)
        f_s.addRow("系列:", self.series_selector)

        self.series_type_lbl = QtWidgets.QLabel("-")
        self.series_type_lbl.setStyleSheet("font-weight: 600; color: #2563EB;")
        f_s.addRow("图型:", self.series_type_lbl)

        self.series_label_edit = self._mk_line()
        self.series_label_edit.editingFinished.connect(self._on_series_edited)
        f_s.addRow("名称:", self.series_label_edit)

        row_col = QtWidgets.QHBoxLayout()
        row_col.setSpacing(6)
        self.color_btn = QtWidgets.QPushButton("选色")
        self.color_btn.setFixedWidth(56)
        self.color_btn.clicked.connect(self._pick_color)
        self.color_hex_edit = self._mk_line("自动配色")
        self.color_hex_edit.editingFinished.connect(self._on_series_edited)
        row_col.addWidget(self.color_btn)
        row_col.addWidget(self.color_hex_edit)
        f_s.addRow("颜色:", row_col)

        # 1-click palette quick-swatch bar (instant ~25ms color switch without modal dialog!)
        self.swatch_row = QtWidgets.QHBoxLayout()
        self.swatch_row.setSpacing(4)
        self._swatch_btns = []
        for _ in range(7):
            b = QtWidgets.QPushButton("")
            b.setFixedSize(22, 20)
            b.setCursor(QtGui.QCursor(getattr(getattr(QtCore.Qt, "CursorShape", QtCore.Qt), "PointingHandCursor")))
            b.clicked.connect(lambda _=False, btn=b: self._apply_quick_swatch(btn.property("hexColor") or ""))
            self.swatch_row.addWidget(b)
            self._swatch_btns.append(b)
        self.swatch_row.addStretch(1)
        f_s.addRow("快选色:", self.swatch_row)

        self.ls_combo = self._mk_combo()
        self.ls_combo.addItems(["(自动)", "-", "--", "-.", ":", "None"])
        self.ls_combo.currentTextChanged.connect(self._on_series_edited)
        f_s.addRow("线型:", self.ls_combo)

        row_lw = QtWidgets.QHBoxLayout()
        row_lw.setSpacing(6)
        self.s_lw_slider = QtWidgets.QSlider(getattr(QtCore.Qt, "Orientation", QtCore.Qt).Horizontal)
        self.s_lw_slider.setRange(0, 60)
        self.s_lw_slider.setMinimumWidth(60)
        self.s_lw_slider.valueChanged.connect(lambda v: self._sync_slider_to_spin(self.s_lw_spin, v / 10.0))
        self.s_lw_spin = self._mk_dspin(0.0, 6.0, 0.15, 0.0)
        self.s_lw_spin.setSpecialValueText("(默认)")
        self.s_lw_spin.valueChanged.connect(self._on_series_lw_changed)
        row_lw.addWidget(self.s_lw_slider, 1)
        row_lw.addWidget(self.s_lw_spin)
        f_s.addRow("线宽:", row_lw)

        self.mk_combo = self._mk_combo()
        self.mk_combo.addItems(["(自动)", "", "o", "s", "^", "D", "v", "P", "X", "*", "+"])
        self.mk_combo.currentTextChanged.connect(self._on_series_edited)
        f_s.addRow("标点:", self.mk_combo)

        row_ms = QtWidgets.QHBoxLayout()
        row_ms.setSpacing(6)
        self.s_ms_slider = QtWidgets.QSlider(getattr(QtCore.Qt, "Orientation", QtCore.Qt).Horizontal)
        self.s_ms_slider.setRange(0, 140)
        self.s_ms_slider.setMinimumWidth(60)
        self.s_ms_slider.valueChanged.connect(lambda v: self._sync_slider_to_spin(self.s_ms_spin, v / 10.0))
        self.s_ms_spin = self._mk_dspin(0.0, 16.0, 0.5, 0.0)
        self.s_ms_spin.setSpecialValueText("(默认)")
        self.s_ms_spin.valueChanged.connect(self._on_series_ms_changed)
        row_ms.addWidget(self.s_ms_slider, 1)
        row_ms.addWidget(self.s_ms_spin)
        f_s.addRow("标点大小:", row_ms)

        self.s_me_spin = QtWidgets.QSpinBox()
        self.s_me_spin.setRange(0, 200)
        self.s_me_spin.setSpecialValueText("全部显示")
        self.s_me_spin.valueChanged.connect(self._on_series_edited)
        f_s.addRow("抽稀间隔:", self.s_me_spin)

        row_al = QtWidgets.QHBoxLayout()
        row_al.setSpacing(6)
        self.s_alpha_slider = QtWidgets.QSlider(getattr(QtCore.Qt, "Orientation", QtCore.Qt).Horizontal)
        self.s_alpha_slider.setRange(5, 100)
        self.s_alpha_slider.setValue(100)
        self.s_alpha_slider.setMinimumWidth(60)
        self.s_alpha_slider.valueChanged.connect(lambda v: self._sync_slider_to_spin(self.s_alpha_spin, v / 100.0))
        self.s_alpha_spin = self._mk_dspin(0.05, 1.0, 0.05, 1.0)
        self.s_alpha_spin.valueChanged.connect(self._on_series_alpha_changed)
        row_al.addWidget(self.s_alpha_slider, 1)
        row_al.addWidget(self.s_alpha_spin)
        f_s.addRow("透明度:", row_al)

        self.s_yaxis_combo = self._mk_combo()
        self.s_yaxis_combo.addItems(["left", "right"])
        self.s_yaxis_combo.currentTextChanged.connect(self._on_series_full_edited)
        f_s.addRow("Y 轴:", self.s_yaxis_combo)

        self.s_values_chk = QtWidgets.QCheckBox("显示柱顶/棒棒糖数值")
        self.s_values_chk.stateChanged.connect(self._on_series_full_edited)
        f_s.addRow(self.s_values_chk)

        self.s_strip_chk = QtWidgets.QCheckBox("箱线/小提琴叠加散点")
        self.s_strip_chk.stateChanged.connect(self._on_series_full_edited)
        f_s.addRow(self.s_strip_chk)

        lay.addWidget(g_s)
        lay.addStretch(1)

    # ------------------------------------------------------------------
    # Tab 4: Text, Annotations & Reference Lines
    # ------------------------------------------------------------------
    def _build_text_annot_tab(self) -> None:
        _, lay = self._mk_scroll_tab("标注")

        # 1. Global Suptitle & Panel Label Typography
        g_txt = QtWidgets.QGroupBox("总标题与子图标号")
        f_txt = self._mk_form(g_txt)

        self.suptitle_edit = self._mk_line("大图总标题，支持 $LaTeX$")
        self.suptitle_edit.editingFinished.connect(self._on_suptitle_edited)
        f_txt.addRow("总标题:", self.suptitle_edit)

        row_ppos = QtWidgets.QHBoxLayout()
        row_ppos.setSpacing(4)
        self.panel_x_spin = self._mk_dspin(-0.5, 1.2, 0.02, -0.14)
        self.panel_y_spin = self._mk_dspin(-0.3, 1.4, 0.02, 1.06)
        self.panel_x_spin.valueChanged.connect(self._on_panel_pos_changed)
        self.panel_y_spin.valueChanged.connect(self._on_panel_pos_changed)
        row_ppos.addWidget(QtWidgets.QLabel("X"))
        row_ppos.addWidget(self.panel_x_spin)
        row_ppos.addWidget(QtWidgets.QLabel("Y"))
        row_ppos.addWidget(self.panel_y_spin)
        f_txt.addRow("标号位:", row_ppos)

        row_pstyle = QtWidgets.QHBoxLayout()
        row_pstyle.setSpacing(6)
        self.panel_size_spin = self._mk_dspin(6.0, 22.0, 0.5, 9.5)
        self.panel_size_spin.valueChanged.connect(self._on_panel_style_changed)
        self.panel_bold_chk = QtWidgets.QCheckBox("加粗")
        self.panel_bold_chk.setChecked(True)
        self.panel_bold_chk.stateChanged.connect(self._on_panel_style_changed)
        row_pstyle.addWidget(self.panel_size_spin)
        row_pstyle.addWidget(self.panel_bold_chk)
        f_txt.addRow("标号体:", row_pstyle)
        lay.addWidget(g_txt)

        # 2. Draggable Canvas Annotations
        g_ann = QtWidgets.QGroupBox("画布标注 (可直拖/双击)")
        f_ann = self._mk_form(g_ann)

        row_asel = QtWidgets.QHBoxLayout()
        row_asel.setSpacing(4)
        self.ann_selector = self._mk_combo()
        self.ann_selector.currentIndexChanged.connect(self._on_ann_selected)
        self.btn_add_ann = QtWidgets.QPushButton("+ 新增")
        self.btn_add_ann.setFixedWidth(54)
        self.btn_add_ann.clicked.connect(self._add_annotation)
        self.btn_del_ann = QtWidgets.QPushButton("删")
        self.btn_del_ann.setFixedWidth(30)
        self.btn_del_ann.clicked.connect(self._delete_annotation)
        row_asel.addWidget(self.ann_selector, 1)
        row_asel.addWidget(self.btn_add_ann)
        row_asel.addWidget(self.btn_del_ann)
        f_ann.addRow("标注:", row_asel)

        self.ann_text_edit = self._mk_line("如 Optimal ($\\Delta c=0$)")
        self.ann_text_edit.editingFinished.connect(self._on_ann_edited)
        f_ann.addRow("文字:", self.ann_text_edit)

        self.ann_size_spin = self._mk_dspin(0.0, 24.0, 0.5, 0.0)
        self.ann_size_spin.setSpecialValueText("(默认)")
        self.ann_size_spin.valueChanged.connect(self._on_ann_edited)
        f_ann.addRow("字号:", self.ann_size_spin)

        row_ac = QtWidgets.QHBoxLayout()
        row_ac.setSpacing(4)
        self.ann_color_btn = QtWidgets.QPushButton("选色")
        self.ann_color_btn.setFixedWidth(50)
        self.ann_color_btn.clicked.connect(self._pick_ann_color)
        self.ann_color_edit = self._mk_line("#111111")
        self.ann_color_edit.editingFinished.connect(self._on_ann_edited)
        row_ac.addWidget(self.ann_color_btn)
        row_ac.addWidget(self.ann_color_edit)
        f_ann.addRow("颜色:", row_ac)

        row_aopt = QtWidgets.QHBoxLayout()
        row_aopt.setSpacing(4)
        self.ann_coords_combo = self._mk_combo()
        self.ann_coords_combo.addItems(["axes", "data"])
        self.ann_coords_combo.currentTextChanged.connect(self._on_ann_edited)
        self.ann_arrow_chk = QtWidgets.QCheckBox("箭头")
        self.ann_arrow_chk.stateChanged.connect(self._on_ann_edited)
        self.ann_box_chk = QtWidgets.QCheckBox("底框")
        self.ann_box_chk.stateChanged.connect(self._on_ann_edited)
        row_aopt.addWidget(self.ann_coords_combo)
        row_aopt.addWidget(self.ann_arrow_chk)
        row_aopt.addWidget(self.ann_box_chk)
        f_ann.addRow("模式:", row_aopt)

        row_axy = QtWidgets.QHBoxLayout()
        row_axy.setSpacing(4)
        self.ann_x_edit = self._mk_line("x")
        self.ann_y_edit = self._mk_line("y")
        self.ann_x_edit.editingFinished.connect(self._on_ann_edited)
        self.ann_y_edit.editingFinished.connect(self._on_ann_edited)
        row_axy.addWidget(QtWidgets.QLabel("x"))
        row_axy.addWidget(self.ann_x_edit)
        row_axy.addWidget(QtWidgets.QLabel("y"))
        row_axy.addWidget(self.ann_y_edit)
        f_ann.addRow("锚点:", row_axy)
        lay.addWidget(g_ann)

        # 3. Reference / Threshold Lines
        g_rl = QtWidgets.QGroupBox("参考线 / 阈值线")
        f_rl = self._mk_form(g_rl)

        row_rsel = QtWidgets.QHBoxLayout()
        row_rsel.setSpacing(4)
        self.rl_selector = self._mk_combo()
        self.rl_selector.currentIndexChanged.connect(self._on_rl_selected)
        self.btn_add_rl = QtWidgets.QPushButton("+ 新增")
        self.btn_add_rl.setFixedWidth(54)
        self.btn_add_rl.clicked.connect(self._add_refline)
        self.btn_del_rl = QtWidgets.QPushButton("删")
        self.btn_del_rl.setFixedWidth(30)
        self.btn_del_rl.clicked.connect(self._delete_refline)
        row_rsel.addWidget(self.rl_selector, 1)
        row_rsel.addWidget(self.btn_add_rl)
        row_rsel.addWidget(self.btn_del_rl)
        f_rl.addRow("参考线:", row_rsel)

        row_rov = QtWidgets.QHBoxLayout()
        row_rov.setSpacing(4)
        self.rl_orient_combo = self._mk_combo()
        self.rl_orient_combo.addItem("水平 y=", "h")
        self.rl_orient_combo.addItem("垂直 x=", "v")
        self.rl_orient_combo.currentIndexChanged.connect(self._on_rl_edited)
        self.rl_val_edit = self._mk_line("0.0 (支持 1e-4)")
        self.rl_val_edit.editingFinished.connect(self._on_rl_edited)
        row_rov.addWidget(self.rl_orient_combo)
        row_rov.addWidget(self.rl_val_edit)
        f_rl.addRow("方向/值:", row_rov)

        self.rl_label_edit = self._mk_line("图例名，如 CRLB / Threshold")
        self.rl_label_edit.editingFinished.connect(self._on_rl_edited)
        f_rl.addRow("标签:", self.rl_label_edit)

        row_rcol = QtWidgets.QHBoxLayout()
        row_rcol.setSpacing(4)
        self.rl_color_btn = QtWidgets.QPushButton("选色")
        self.rl_color_btn.setFixedWidth(50)
        self.rl_color_btn.clicked.connect(self._pick_rl_color)
        self.rl_color_edit = self._mk_line("#555555")
        self.rl_color_edit.editingFinished.connect(self._on_rl_edited)
        row_rcol.addWidget(self.rl_color_btn)
        row_rcol.addWidget(self.rl_color_edit)
        f_rl.addRow("颜色:", row_rcol)

        row_rst = QtWidgets.QHBoxLayout()
        row_rst.setSpacing(4)
        self.rl_ls_combo = self._mk_combo()
        self.rl_ls_combo.addItems(["--", "-", "-.", ":"])
        self.rl_ls_combo.currentTextChanged.connect(self._on_rl_edited)
        self.rl_lw_spin = self._mk_dspin(0.3, 5.0, 0.2, 1.0)
        self.rl_lw_spin.valueChanged.connect(self._on_rl_edited)
        row_rst.addWidget(self.rl_ls_combo)
        row_rst.addWidget(self.rl_lw_spin)
        f_rl.addRow("线型/宽:", row_rst)
        lay.addWidget(g_rl)
        lay.addStretch(1)

    # ------------------------------------------------------------------
    # Tab 5: Audit, Agent & Export
    # ------------------------------------------------------------------
    def _build_audit_export_tab(self) -> None:
        _, lay = self._mk_scroll_tab("导出")

        g_aud = QtWidgets.QGroupBox("数据指纹锁 & AI 体检")
        v_aud = QtWidgets.QVBoxLayout(g_aud)
        v_aud.setContentsMargins(8, 10, 8, 8)
        v_aud.setSpacing(6)
        self.watch_lbl = QtWidgets.QLabel("● 实时热监听就绪")
        self.watch_lbl.setMinimumWidth(40)
        ign = QtWidgets.QSizePolicy.Policy.Ignored if hasattr(QtWidgets.QSizePolicy, "Policy") else QtWidgets.QSizePolicy.Ignored
        pref = QtWidgets.QSizePolicy.Policy.Preferred if hasattr(QtWidgets.QSizePolicy, "Policy") else QtWidgets.QSizePolicy.Preferred
        self.watch_lbl.setSizePolicy(ign, pref)
        self.watch_lbl.setStyleSheet("color: #059669; font-size: 11px;")
        v_aud.addWidget(self.watch_lbl)

        self.audit_text = QtWidgets.QPlainTextEdit()
        self.audit_text.setReadOnly(True)
        self.audit_text.setMaximumHeight(130)
        self.audit_text.setStyleSheet("font-family: Consolas, monospace; font-size: 11px; background: #F8FAFC;")
        v_aud.addWidget(self.audit_text)

        row_aud = QtWidgets.QHBoxLayout()
        row_aud.setSpacing(6)
        btn_audit = QtWidgets.QPushButton("执行体检")
        btn_audit.setToolTip("检查 SHA-256 指纹、静默裁切与异常值")
        btn_audit.clicked.connect(self.run_audit_requested.emit)
        btn_copy = QtWidgets.QPushButton("复制给 Agent")
        btn_copy.setToolTip("复制当前图路径与修改上下文给 Codex / Claude Code / DSH")
        btn_copy.clicked.connect(self.copy_agent_prompt_requested.emit)
        row_aud.addWidget(btn_audit)
        row_aud.addWidget(btn_copy)
        v_aud.addLayout(row_aud)
        lay.addWidget(g_aud)

        g_exp = QtWidgets.QGroupBox("论文终稿导出 & LaTeX")
        f_exp = self._mk_form(g_exp)

        self.dpi_combo = self._mk_combo()
        self.dpi_combo.addItems(["300", "600", "900", "1200"])
        self.dpi_combo.setCurrentText("600")
        f_exp.addRow("DPI:", self.dpi_combo)

        self.fmt_pdf = QtWidgets.QCheckBox("PDF")
        self.fmt_pdf.setChecked(True)
        self.fmt_png = QtWidgets.QCheckBox("PNG")
        self.fmt_png.setChecked(True)
        self.fmt_svg = QtWidgets.QCheckBox("SVG")
        self.fmt_eps = QtWidgets.QCheckBox("EPS")
        self.fmt_py = QtWidgets.QCheckBox("纯净 .py 脚本")
        self.fmt_py.setChecked(True)

        fg = QtWidgets.QGridLayout()
        fg.setSpacing(6)
        fg.addWidget(self.fmt_pdf, 0, 0)
        fg.addWidget(self.fmt_png, 0, 1)
        fg.addWidget(self.fmt_svg, 1, 0)
        fg.addWidget(self.fmt_eps, 1, 1)
        fg.addWidget(self.fmt_py, 2, 0, 1, 2)
        f_exp.addRow("格式:", fg)

        self.exp_tex_chk = QtWidgets.QCheckBox("导出用真 LaTeX")
        self.exp_tex_chk.setToolTip("导出时调用本机 TeX Live 2024 进行真 LaTeX 编译（较慢，仅终稿建议开启）")
        f_exp.addRow(self.exp_tex_chk)

        btn_tex = QtWidgets.QPushButton("后台 LaTeX 预览")
        btn_tex.setToolTip("在后台线程使用本机 TeX Live (usetex=True) 编译校对预览")
        btn_tex.clicked.connect(self.latex_preview_requested.emit)
        f_exp.addRow(btn_tex)

        btn_exp = QtWidgets.QPushButton("一键导出终稿")
        btn_exp.setObjectName("primaryBtn")
        btn_exp.clicked.connect(self._emit_export)
        f_exp.addRow(btn_exp)
        lay.addWidget(g_exp)
        lay.addStretch(1)

    # ------------------------------------------------------------------
    # Binding & Handlers
    # ------------------------------------------------------------------
    def load_spec(
        self,
        spec: PlotSpec,
        ax_idx: Optional[int] = None,
        series_idx: Optional[int] = None,
        file_path: Optional[str] = None,
        live_axes_rects: Optional[Dict[int, Tuple[float, float, float, float]]] = None,
    ) -> None:
        self._loading = True
        self._spec = spec
        if live_axes_rects is not None:
            self._live_axes_rects = dict(live_axes_rects)
        if ax_idx is not None:
            self._ax_idx = ax_idx
        self._ax_idx = max(0, min(self._ax_idx, len(spec.axes) - 1)) if spec.axes else 0
        if series_idx is not None:
            self._series_idx = series_idx

        ti = self.theme_combo.findData(spec.style.theme)
        if ti >= 0:
            self.theme_combo.setCurrentIndex(ti)
        self.cmap_combo.setCurrentText(spec.style.colormap)
        self.font_combo.setCurrentText(spec.style.font_family)
        ci = self.cjk_font_combo.findData(spec.style.cjk_fallback)
        if ci >= 0:
            self.cjk_font_combo.setCurrentIndex(ci)
        self.math_combo.setCurrentText(spec.style.math_fontset)

        # Match font preset combo if exact match
        matched_fp = ""
        for k, fp in FONT_PRESETS.items():
            if fp.font_family == spec.style.font_family and fp.cjk_fallback == spec.style.cjk_fallback:
                matched_fp = k
                break
        fpi = self.font_preset_combo.findData(matched_fp)
        if fpi >= 0:
            self.font_preset_combo.setCurrentIndex(fpi)

        cur_lang = detect_spec_language(spec)
        self.btn_lang_en.setChecked(cur_lang == "en")
        self.btn_lang_zh.setChecked(cur_lang == "zh")
        self.lbl_size_spin.setValue(spec.style.label_fontsize)
        self.tick_size_spin.setValue(spec.style.tick_fontsize)
        self.leg_size_spin.setValue(spec.style.legend_fontsize)
        self.title_size_spin.setValue(spec.style.title_fontsize)
        self.width_spin.setValue(spec.layout.width_inches)
        self.height_spin.setValue(spec.layout.height_inches)
        self.grid_chk.setChecked(spec.style.grid)
        self.spine_chk.setChecked(spec.style.spine_top and spec.style.spine_right)
        self.minor_chk.setChecked(spec.style.minor_ticks)
        self.leg_frame_chk.setChecked(spec.style.legend_frameon)
        self.global_leg_chk.setChecked(spec.layout.global_legend)
        self.auto_panel_chk.setChecked(spec.layout.auto_panel_labels)
        self.suptitle_edit.setText(spec.layout.suptitle)
        self.panel_size_spin.setValue(spec.style.panel_label_fontsize)
        self.panel_bold_chk.setChecked(spec.style.panel_label_bold)
        self.tick_dir_combo.setCurrentText(spec.style.tick_direction)
        self.lw_global_spin.setValue(spec.style.line_width)
        self.ms_global_spin.setValue(spec.style.marker_size)
        self._refresh_quick_swatches(spec.style.palette)

        self.ax_selector.clear()
        for i, ax in enumerate(spec.axes):
            self.ax_selector.addItem(f"{ax.id} {ax.panel_label} {ax.title}".strip(), i)
        self.ax_selector.setCurrentIndex(self._ax_idx)
        self._load_active_axes()

        if file_path:
            from pathlib import Path

            self.watch_lbl.setText(f"● 热监听：{Path(file_path).name}")
            self.watch_lbl.setToolTip(f"实时热监听路径：{file_path}")
        else:
            self.watch_lbl.setText("○ 未保存（保存后支持热更新）")
            self.watch_lbl.setToolTip("")
        self._loading = False

    def set_audit_report(self, report: Dict[str, Any]) -> None:
        lines = [f"SHA-256: {report.get('overall_data_sha256', '-')[:12]}"]
        cnt = report.get("issue_counts", {})
        lines.append(f"诊断: {cnt.get('error', 0)} 错误 | {cnt.get('warning', 0)} 警告 | {cnt.get('info', 0)} 提示")
        for st in report.get("series_summary", []):
            y_rng = f"[{st['y_min']:.3g}, {st['y_max']:.3g}]" if st.get("y_min") is not None else "-"
            lines.append(f"• {st['ax_id']}/{st['label']} ({st['chart_type']}): n={st['n_valid']}, nan={st['n_nan']}, y∈{y_rng}")
        for iss in report.get("issues", []):
            lines.append(f"[{iss['severity'].upper()}] {iss['location']}: {iss['message']}")
        self.audit_text.setPlainText("\n".join(lines))

    def _load_active_axes(self) -> None:
        if self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        self.ax_title_edit.setText(ax.title)
        self.ax_panel_edit.setText(ax.panel_label)
        self.ax_xlabel_edit.setText(ax.xlabel)
        self.ax_ylabel_edit.setText(ax.ylabel)
        self.ax_yright_edit.setText(ax.ylabel_right)
        self.xscale_combo.setCurrentText(ax.xscale)
        self.yscale_combo.setCurrentText(ax.yscale)
        self.xmin_edit.setText("" if not ax.xlim else str(ax.xlim[0]))
        self.xmax_edit.setText("" if not ax.xlim else str(ax.xlim[1]))
        self.ymin_edit.setText("" if not ax.ylim else str(ax.ylim[0]))
        self.ymax_edit.setText("" if not ax.ylim else str(ax.ylim[1]))
        self.leg_vis_chk.setChecked(ax.legend.visible)
        self.leg_loc_combo.setCurrentText(ax.legend.loc)
        self.leg_ncol_spin.setValue(ax.legend.ncol)

        if ax.insets:
            ins = ax.insets[0]
            self.ins_enable_chk.setChecked(ins.enabled)
            self.ins_conn_chk.setChecked(ins.show_connectors)
            self.ins_xmin.setText("" if not ins.xlim else str(ins.xlim[0]))
            self.ins_xmax.setText("" if not ins.xlim else str(ins.xlim[1]))
            self.ins_ymin.setText("" if not ins.ylim else str(ins.ylim[0]))
            self.ins_ymax.setText("" if not ins.ylim else str(ins.ylim[1]))
        else:
            self.ins_enable_chk.setChecked(False)
            for e in (self.ins_xmin, self.ins_xmax, self.ins_ymin, self.ins_ymax):
                e.clear()

        rect = ax.manual_rect or self._live_axes_rects.get(self._ax_idx) or (0.12, 0.14, 0.78, 0.74)
        self.ax_pos_x_spin.setValue(float(rect[0]))
        self.ax_pos_y_spin.setValue(float(rect[1]))
        self.ax_pos_w_spin.setValue(float(rect[2]))
        self.ax_pos_h_spin.setValue(float(rect[3]))

        self.series_selector.clear()
        for i, s in enumerate(ax.series):
            self.series_selector.addItem(f"{s.id}: {s.label or s.y or s.type} [{s.type}]", i)
        if ax.series:
            self._series_idx = max(0, min(self._series_idx, len(ax.series) - 1))
            self.series_selector.setCurrentIndex(self._series_idx)
        self._load_active_series()
        self._load_active_text_elements()

    def _load_active_text_elements(self) -> None:
        if self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        self.panel_x_spin.setValue(float(ax.panel_label_pos[0]))
        self.panel_y_spin.setValue(float(ax.panel_label_pos[1]))

        self.ann_selector.clear()
        for i, ann in enumerate(ax.annotations):
            preview = ann.text[:18] + ("…" if len(ann.text) > 18 else "")
            self.ann_selector.addItem(f"{ann.id}: {preview}", i)
        has_ann = bool(ax.annotations)
        for w in (
            self.btn_del_ann,
            self.ann_text_edit,
            self.ann_size_spin,
            self.ann_color_btn,
            self.ann_color_edit,
            self.ann_coords_combo,
            self.ann_arrow_chk,
            self.ann_box_chk,
            self.ann_x_edit,
            self.ann_y_edit,
        ):
            w.setEnabled(has_ann)
        if has_ann:
            self._ann_idx = max(0, min(self._ann_idx, len(ax.annotations) - 1))
            self.ann_selector.setCurrentIndex(self._ann_idx)
            ann = ax.annotations[self._ann_idx]
            self.ann_text_edit.setText(ann.text)
            self.ann_size_spin.setValue(ann.fontsize or 0.0)
            self.ann_color_edit.setText(ann.color or "")
            self.ann_color_btn.setStyleSheet(f"background:{ann.color}; color:#fff;" if ann.color else "")
            self.ann_coords_combo.setCurrentText(ann.coords)
            self.ann_arrow_chk.setChecked(ann.arrow)
            self.ann_box_chk.setChecked(ann.box)
            self.ann_x_edit.setText(str(ann.xy[0]))
            self.ann_y_edit.setText(str(ann.xy[1]))
        else:
            self.ann_text_edit.clear()
            self.ann_color_edit.clear()
            self.ann_color_btn.setStyleSheet("")
            self.ann_x_edit.clear()
            self.ann_y_edit.clear()

        self.rl_selector.clear()
        for i, rl in enumerate(ax.reference_lines):
            axis_ch = "y" if rl.orientation == "h" else "x"
            self.rl_selector.addItem(f"{axis_ch}={rl.value:g} {rl.label}".strip(), i)
        has_rl = bool(ax.reference_lines)
        for w in (
            self.btn_del_rl,
            self.rl_orient_combo,
            self.rl_val_edit,
            self.rl_label_edit,
            self.rl_color_btn,
            self.rl_color_edit,
            self.rl_ls_combo,
            self.rl_lw_spin,
        ):
            w.setEnabled(has_rl)
        if has_rl:
            self._rl_idx = max(0, min(self._rl_idx, len(ax.reference_lines) - 1))
            self.rl_selector.setCurrentIndex(self._rl_idx)
            rl = ax.reference_lines[self._rl_idx]
            oi = self.rl_orient_combo.findData(rl.orientation)
            if oi >= 0:
                self.rl_orient_combo.setCurrentIndex(oi)
            self.rl_val_edit.setText(f"{rl.value:g}")
            self.rl_label_edit.setText(rl.label)
            self.rl_color_edit.setText(rl.color)
            self.rl_color_btn.setStyleSheet(f"background:{rl.color}; color:#fff;")
            self.rl_ls_combo.setCurrentText(rl.linestyle)
            self.rl_lw_spin.setValue(rl.linewidth)
        else:
            self.rl_val_edit.clear()
            self.rl_label_edit.clear()
            self.rl_color_edit.clear()
            self.rl_color_btn.setStyleSheet("")

    def _load_active_series(self) -> None:
        if self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        if not ax.series:
            self.series_type_lbl.setText("-")
            return
        s = ax.series[self._series_idx]
        self.series_type_lbl.setText(s.type)
        self.series_label_edit.setText(s.label)
        self.color_hex_edit.setText(s.style.color or "")
        self.color_btn.setStyleSheet(f"background:{s.style.color}; color:#fff; font-weight:600;" if s.style.color else "")
        self.ls_combo.setCurrentText(s.style.linestyle if s.style.linestyle is not None else "(自动)")
        self.s_lw_spin.setValue(s.style.linewidth or 0.0)
        self.s_lw_slider.blockSignals(True)
        self.s_lw_slider.setValue(int(round((s.style.linewidth or 0.0) * 10)))
        self.s_lw_slider.blockSignals(False)
        self.mk_combo.setCurrentText(s.style.marker if s.style.marker is not None else "(自动)")
        self.s_ms_spin.setValue(s.style.markersize or 0.0)
        self.s_ms_slider.blockSignals(True)
        self.s_ms_slider.setValue(int(round((s.style.markersize or 0.0) * 10)))
        self.s_ms_slider.blockSignals(False)
        self.s_me_spin.setValue(s.style.markevery or 0)
        eff_alpha = s.style.alpha if s.style.alpha is not None else 1.0
        self.s_alpha_spin.setValue(eff_alpha)
        self.s_alpha_slider.blockSignals(True)
        self.s_alpha_slider.setValue(int(round(eff_alpha * 100)))
        self.s_alpha_slider.blockSignals(False)
        self.s_yaxis_combo.setCurrentText(s.yaxis)
        self.s_values_chk.setChecked(s.show_values)
        self.s_strip_chk.setChecked(s.show_strip)

    def select_element(self, ax_idx: int, series_idx: int) -> None:
        if self._spec is None:
            return
        self._loading = True
        self._ax_idx = max(0, min(ax_idx, len(self._spec.axes) - 1))
        self.ax_selector.setCurrentIndex(self._ax_idx)
        if series_idx >= 0:
            self._series_idx = series_idx
        self._load_active_axes()
        self._loading = False
        self.setCurrentIndex(self.SERIES_TAB_INDEX if series_idx >= 0 else self.AXES_TAB_INDEX)

    def focus_element(self, kind: str, ax_idx: int, item_idx: int = -1, steal_focus: bool = True) -> None:
        """Select any fine-grained figure element (title, xlabel, ylabel, panel_label, suptitle, series, annotation, refline, legend, inset)."""
        if self._spec is None or not self._spec.axes:
            return
        self._loading = True
        self._ax_idx = max(0, min(ax_idx, len(self._spec.axes) - 1))
        self.ax_selector.setCurrentIndex(self._ax_idx)
        if kind == "series" and item_idx >= 0:
            self._series_idx = item_idx
        elif kind == "annotation" and item_idx >= 0:
            self._ann_idx = item_idx
        elif kind == "refline" and item_idx >= 0:
            self._rl_idx = item_idx
        self._load_active_axes()
        self._loading = False

        if kind == "series":
            self.setCurrentIndex(self.SERIES_TAB_INDEX)
        elif kind in {"annotation", "refline", "suptitle"}:
            self.setCurrentIndex(self.TEXT_ANNOT_TAB_INDEX)
            if steal_focus:
                if kind == "suptitle":
                    self.suptitle_edit.setFocus()
                    self.suptitle_edit.selectAll()
                elif kind == "annotation":
                    self.ann_text_edit.setFocus()
        elif kind == "panel_label":
            self.setCurrentIndex(self.AXES_TAB_INDEX)
            if steal_focus:
                self.ax_panel_edit.setFocus()
                self.ax_panel_edit.selectAll()
        else:
            self.setCurrentIndex(self.AXES_TAB_INDEX)
            focus_map = {
                "title": self.ax_title_edit,
                "xlabel": self.ax_xlabel_edit,
                "ylabel": self.ax_ylabel_edit,
                "ylabel_right": self.ax_yright_edit,
            }
            if steal_focus and kind in focus_map:
                focus_map[kind].setFocus()
                focus_map[kind].selectAll()

    def _refresh_quick_swatches(self, palette: list) -> None:
        for i, btn in enumerate(self._swatch_btns):
            if i < len(palette):
                hx = palette[i]
                btn.setProperty("hexColor", hx)
                btn.setToolTip(f"一键切换颜色 {hx}")
                btn.setStyleSheet(f"QPushButton {{ background-color: {hx}; border: 1px solid #475569; border-radius: 4px; padding: 0; }}")
                btn.setVisible(True)
            else:
                btn.setVisible(False)

    def _sync_slider_to_spin(self, spin: QtWidgets.QDoubleSpinBox, val: float) -> None:
        if self._loading:
            return
        if abs(spin.value() - val) > 1e-4:
            spin.setValue(val)

    def _on_series_lw_changed(self, val: float) -> None:
        self.s_lw_slider.blockSignals(True)
        self.s_lw_slider.setValue(int(round(val * 10)))
        self.s_lw_slider.blockSignals(False)
        self._on_series_edited()

    def _on_series_ms_changed(self, val: float) -> None:
        self.s_ms_slider.blockSignals(True)
        self.s_ms_slider.setValue(int(round(val * 10)))
        self.s_ms_slider.blockSignals(False)
        self._on_series_edited()

    def _on_series_alpha_changed(self, val: float) -> None:
        self.s_alpha_slider.blockSignals(True)
        self.s_alpha_slider.setValue(int(round(val * 100)))
        self.s_alpha_slider.blockSignals(False)
        self._on_series_edited()

    def _apply_quick_swatch(self, hex_color: str) -> None:
        if not hex_color or self._spec is None or not self._spec.axes:
            return
        self.color_hex_edit.setText(hex_color.upper())
        self._on_series_edited()

    def _on_theme_changed(self) -> None:
        if self._loading or self._spec is None:
            return
        key = self.theme_combo.currentData()
        if key:
            self._spec.style = get_theme_profile(key, keep_times_font=self.keep_times_chk.isChecked())
            self.load_spec(self._spec, self._ax_idx, self._series_idx)
            self.spec_changed.emit(f"切换主题 {key}", "full")

    def _on_palette_changed(self) -> None:
        if self._loading or self._spec is None:
            return
        key = self.palette_combo.currentData()
        if key in PALETTES:
            pal = list(PALETTES[key][1])
            self._spec.style.palette = pal
            self._refresh_quick_swatches(pal)
            for ax in self._spec.axes:
                for idx, s in enumerate(ax.series):
                    if s.type not in {"heatmap", "annotated_heatmap", "contour", "contourf", "surface3d"}:
                        s.style.color = pal[idx % len(pal)]
            self.spec_changed.emit(f"切换色板 {PALETTES[key][0]}", "series")

    def _on_size_preset_changed(self) -> None:
        if self._loading or self._spec is None:
            return
        key = self.size_preset_combo.currentData()
        if key in FIGURE_SIZE_PRESETS:
            pr = FIGURE_SIZE_PRESETS[key]
            self._loading = True
            self.width_spin.setValue(pr.width)
            self.height_spin.setValue(pr.height)
            self._loading = False
            self._spec.layout.width_inches = pr.width
            self._spec.layout.height_inches = pr.height
            self.spec_changed.emit(f"期刊尺寸 {pr.label}", "full")

    def set_ui_language(self, lang: str) -> None:
        """Switch Inspector tab headers between Simplified Chinese ('zh') and English ('en')."""
        titles = (
            ("Style", "Axes", "Series", "Annot", "Export")
            if lang == "en"
            else ("风格", "坐标", "曲线", "标注", "导出")
        )
        for i, t in enumerate(titles):
            if i < self.count():
                self.setTabText(i, t)

    def _on_font_preset_changed(self) -> None:
        if self._loading or self._spec is None:
            return
        key = self.font_preset_combo.currentData()
        if key in FONT_PRESETS:
            fp = FONT_PRESETS[key]
            self._loading = True
            self.font_combo.setCurrentText(fp.font_family)
            ci = self.cjk_font_combo.findData(fp.cjk_fallback)
            if ci >= 0:
                self.cjk_font_combo.setCurrentIndex(ci)
            self.math_combo.setCurrentText(fp.math_fontset)
            self._loading = False
            self._spec.style.font_family = fp.font_family
            self._spec.style.cjk_fallback = fp.cjk_fallback
            self._spec.style.math_fontset = fp.math_fontset  # type: ignore[assignment]
            self.spec_changed.emit(f"切换字体方案 {fp.label}", "full")

    def _sync_style_fields_to_spec(self) -> None:
        assert self._spec is not None
        st = self._spec.style
        st.font_family = self.font_combo.currentText().strip() or "Times New Roman"
        cjk_val = self.cjk_font_combo.currentData()
        if cjk_val:
            st.cjk_fallback = str(cjk_val)
        st.math_fontset = self.math_combo.currentText()  # type: ignore[assignment]
        st.colormap = self.cmap_combo.currentText()
        st.label_fontsize = self.lbl_size_spin.value()
        st.base_fontsize = st.label_fontsize
        st.tick_fontsize = self.tick_size_spin.value()
        st.legend_fontsize = self.leg_size_spin.value()
        st.title_fontsize = self.title_size_spin.value()
        st.grid = self.grid_chk.isChecked()
        box = self.spine_chk.isChecked()
        st.spine_top = st.spine_right = st.tick_top = st.tick_right = box
        st.minor_ticks = self.minor_chk.isChecked()
        st.legend_frameon = self.leg_frame_chk.isChecked()
        st.tick_direction = self.tick_dir_combo.currentText()  # type: ignore[assignment]
        st.line_width = self.lw_global_spin.value()
        st.marker_size = self.ms_global_spin.value()

    def _on_style_changed(self) -> None:
        if self._loading or self._spec is None:
            return
        self._sync_style_fields_to_spec()
        self.spec_changed.emit("修改视觉风格", "style_fast")

    def _on_style_full_changed(self) -> None:
        if self._loading or self._spec is None:
            return
        self._sync_style_fields_to_spec()
        self.spec_changed.emit("切换字体/色带", "full")

    def _on_layout_changed(self) -> None:
        if self._loading or self._spec is None:
            return
        self._spec.layout.width_inches = self.width_spin.value()
        self._spec.layout.height_inches = self.height_spin.value()
        self._spec.layout.global_legend = self.global_leg_chk.isChecked()
        self._spec.layout.auto_panel_labels = self.auto_panel_chk.isChecked()
        self.spec_changed.emit("调整画布尺寸与多子图布局", "full")

    def _on_ax_selected(self, idx: int) -> None:
        if self._loading or self._spec is None or idx < 0:
            return
        self._loading = True
        self._ax_idx, self._series_idx = idx, 0
        self._load_active_axes()
        self._loading = False

    def _on_axes_edited(self) -> None:
        if self._loading or self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        prev_loc, prev_ncol = ax.legend.loc, ax.legend.ncol
        ax.title = self.ax_title_edit.text()
        ax.panel_label = self.ax_panel_edit.text()
        ax.xlabel = self.ax_xlabel_edit.text()
        ax.ylabel = self.ax_ylabel_edit.text()
        ax.ylabel_right = self.ax_yright_edit.text()
        ax.xscale = self.xscale_combo.currentText()  # type: ignore[assignment]
        ax.yscale = self.yscale_combo.currentText()  # type: ignore[assignment]
        ax.xlim = _parse_pair(self.xmin_edit.text(), self.xmax_edit.text())
        ax.ylim = _parse_pair(self.ymin_edit.text(), self.ymax_edit.text())
        ax.legend.visible = self.leg_vis_chk.isChecked()
        ax.legend.loc = self.leg_loc_combo.currentText()
        ax.legend.ncol = self.leg_ncol_spin.value()
        scope = "full" if (ax.legend.loc != prev_loc or ax.legend.ncol != prev_ncol) else "axes_fast"
        self.spec_changed.emit("修改坐标轴与图例", scope)

    def _on_subplot_rect_edited(self) -> None:
        if self._loading or self._spec is None or not self._spec.axes:
            return
        # Freeze sibling live rects before modifying one subplot so siblings stay steady
        for idx, ax_s in enumerate(self._spec.axes):
            if ax_s.manual_rect is None and idx in self._live_axes_rects:
                ax_s.manual_rect = self._live_axes_rects[idx]
        ax = self._spec.axes[self._ax_idx]
        ax.manual_rect = (
            round(self.ax_pos_x_spin.value(), 4),
            round(self.ax_pos_y_spin.value(), 4),
            round(self.ax_pos_w_spin.value(), 4),
            round(self.ax_pos_h_spin.value(), 4),
        )
        self.spec_changed.emit(f"调整子图 {ax.id} 位置与大小", "axes_fast")

    def _on_reset_subplot_grid(self) -> None:
        if self._spec is None:
            return
        for ax in self._spec.axes:
            ax.manual_rect = None
        self.spec_changed.emit("重置全部子图网格排布", "full")

    def _on_reset_legend(self) -> None:
        if self._spec and self._spec.axes:
            self._spec.axes[self._ax_idx].legend.bbox_to_anchor = None
            self._spec.axes[self._ax_idx].legend.loc = "best"
            self.spec_changed.emit("恢复图例自动停靠", "full")

    def _on_inset_edited(self) -> None:
        if self._loading or self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        en = self.ins_enable_chk.isChecked()
        if not ax.insets:
            if not en:
                return
            ax.insets.append(InsetSpec(id="inset1", enabled=True))
        ins = ax.insets[0]
        ins.enabled = en
        ins.show_connectors = self.ins_conn_chk.isChecked()
        ins.xlim = _parse_pair(self.ins_xmin.text(), self.ins_xmax.text())
        ins.ylim = _parse_pair(self.ins_ymin.text(), self.ins_ymax.text())
        self.spec_changed.emit("调整局部放大图 (Inset)", "full")

    def _on_series_selected(self, idx: int) -> None:
        if self._loading or self._spec is None or idx < 0:
            return
        self._loading = True
        self._series_idx = idx
        self._load_active_series()
        self._loading = False

    def _pick_color(self) -> None:
        if self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        if not ax.series:
            return
        cur = ax.series[self._series_idx].style.color or "#0C5DA5"
        c = QtWidgets.QColorDialog.getColor(QtGui.QColor(cur), self, "选择颜色")
        if c.isValid():
            self.color_hex_edit.setText(c.name().upper())
            self._on_series_edited()

    def _sync_series_fields_to_spec(self) -> Tuple[str, bool]:
        assert self._spec is not None
        ax = self._spec.axes[self._ax_idx]
        s = ax.series[self._series_idx]
        old_label = s.label
        s.label = self.series_label_edit.text()
        ct = self.color_hex_edit.text().strip()
        s.style.color = ct or None
        self.color_btn.setStyleSheet(f"background:{ct}; color:#fff; font-weight:600;" if ct else "")
        ls = self.ls_combo.currentText()
        s.style.linestyle = None if ls == "(自动)" else ls
        s.style.linewidth = None if self.s_lw_spin.value() <= 0.01 else self.s_lw_spin.value()
        mk = self.mk_combo.currentText()
        s.style.marker = None if mk == "(自动)" else mk
        s.style.markersize = None if self.s_ms_spin.value() <= 0.01 else self.s_ms_spin.value()
        s.style.markevery = None if self.s_me_spin.value() == 0 else self.s_me_spin.value()
        s.style.alpha = self.s_alpha_spin.value()
        s.yaxis = self.s_yaxis_combo.currentText()  # type: ignore[assignment]
        s.show_values = self.s_values_chk.isChecked()
        s.show_strip = self.s_strip_chk.isChecked()
        return (s.label or s.id, s.label != old_label)

    def _on_series_edited(self) -> None:
        if self._loading or self._spec is None or not self._spec.axes or not self._spec.axes[self._ax_idx].series:
            return
        name, label_changed = self._sync_series_fields_to_spec()
        self.spec_changed.emit(f"调整系列 '{name}'", "full" if label_changed else "series")

    def _on_series_full_edited(self) -> None:
        if self._loading or self._spec is None or not self._spec.axes or not self._spec.axes[self._ax_idx].series:
            return
        name, _ = self._sync_series_fields_to_spec()
        self.spec_changed.emit(f"调整系列 '{name}'", "full")

    def _on_suptitle_edited(self) -> None:
        if self._loading or self._spec is None:
            return
        self._spec.layout.suptitle = self.suptitle_edit.text()
        self.spec_changed.emit("修改全局总标题", "full")

    def _on_panel_pos_changed(self) -> None:
        if self._loading or self._spec is None or not self._spec.axes:
            return
        self._spec.axes[self._ax_idx].panel_label_pos = (
            round(self.panel_x_spin.value(), 3),
            round(self.panel_y_spin.value(), 3),
        )
        self.spec_changed.emit("调整子图标号位置", "axes_fast")

    def _on_panel_style_changed(self) -> None:
        if self._loading or self._spec is None:
            return
        self._spec.style.panel_label_fontsize = self.panel_size_spin.value()
        self._spec.style.panel_label_bold = self.panel_bold_chk.isChecked()
        self.spec_changed.emit("调整子图标号字体", "full")

    def _on_ann_selected(self, idx: int) -> None:
        if self._loading or self._spec is None or idx < 0:
            return
        self._loading = True
        self._ann_idx = idx
        self._load_active_text_elements()
        self._loading = False

    def _add_annotation(self) -> None:
        if self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        new_id = f"ann{len(ax.annotations) + 1}"
        ax.annotations.append(
            AnnotationSpec(
                id=new_id,
                text="New Note",
                xy=(0.55, 0.78),
                xytext=(0.68, 0.86),
                coords="axes",
                arrow=True,
                box=True,
            )
        )
        self._ann_idx = len(ax.annotations) - 1
        self._loading = True
        self._load_active_text_elements()
        self._loading = False
        self.spec_changed.emit(f"新增标注 {new_id}", "full")

    def _delete_annotation(self) -> None:
        if self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        if 0 <= self._ann_idx < len(ax.annotations):
            removed = ax.annotations.pop(self._ann_idx)
            self._ann_idx = max(0, self._ann_idx - 1)
            self._loading = True
            self._load_active_text_elements()
            self._loading = False
            self.spec_changed.emit(f"删除标注 {removed.id}", "full")

    def _pick_ann_color(self) -> None:
        if self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        if not (0 <= self._ann_idx < len(ax.annotations)):
            return
        cur = ax.annotations[self._ann_idx].color or "#111111"
        c = QtWidgets.QColorDialog.getColor(QtGui.QColor(cur), self, "选择标注颜色")
        if c.isValid():
            self.ann_color_edit.setText(c.name().upper())
            self._on_ann_edited()

    def _on_ann_edited(self) -> None:
        if self._loading or self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        if not (0 <= self._ann_idx < len(ax.annotations)):
            return
        ann = ax.annotations[self._ann_idx]
        ann.text = self.ann_text_edit.text() or "Note"
        ann.fontsize = None if self.ann_size_spin.value() <= 0.01 else self.ann_size_spin.value()
        ct = self.ann_color_edit.text().strip() or None
        ann.color = ct
        self.ann_color_btn.setStyleSheet(f"background:{ct}; color:#fff;" if ct else "")
        ann.coords = self.ann_coords_combo.currentText()  # type: ignore[assignment]
        ann.arrow = self.ann_arrow_chk.isChecked()
        ann.box = self.ann_box_chk.isChecked()
        pair = _parse_pair(self.ann_x_edit.text(), self.ann_y_edit.text())
        if pair is not None:
            ann.xy = pair
        if ann.arrow and ann.xytext is None:
            if ann.coords == "axes":
                ann.xytext = (min(0.92, ann.xy[0] + 0.14), min(0.92, ann.xy[1] + 0.12))
            else:
                ann.xytext = ann.xy
        self.spec_changed.emit(f"更新标注 {ann.id}", "full")

    def _on_rl_selected(self, idx: int) -> None:
        if self._loading or self._spec is None or idx < 0:
            return
        self._loading = True
        self._rl_idx = idx
        self._load_active_text_elements()
        self._loading = False

    def _add_refline(self) -> None:
        if self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        default_val = 0.0
        if ax.ylim:
            default_val = round(0.5 * (ax.ylim[0] + ax.ylim[1]), 3)
        ax.reference_lines.append(
            ReferenceLineSpec(orientation="h", value=default_val, label="Threshold", color="#D62728", linestyle="--", linewidth=1.1)
        )
        self._rl_idx = len(ax.reference_lines) - 1
        self._loading = True
        self._load_active_text_elements()
        self._loading = False
        self.spec_changed.emit("新增参考线", "full")

    def _delete_refline(self) -> None:
        if self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        if 0 <= self._rl_idx < len(ax.reference_lines):
            ax.reference_lines.pop(self._rl_idx)
            self._rl_idx = max(0, self._rl_idx - 1)
            self._loading = True
            self._load_active_text_elements()
            self._loading = False
            self.spec_changed.emit("删除参考线", "full")

    def _pick_rl_color(self) -> None:
        if self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        if not (0 <= self._rl_idx < len(ax.reference_lines)):
            return
        cur = ax.reference_lines[self._rl_idx].color or "#555555"
        c = QtWidgets.QColorDialog.getColor(QtGui.QColor(cur), self, "选择参考线颜色")
        if c.isValid():
            self.rl_color_edit.setText(c.name().upper())
            self._on_rl_edited()

    def _on_rl_edited(self) -> None:
        if self._loading or self._spec is None or not self._spec.axes:
            return
        ax = self._spec.axes[self._ax_idx]
        if not (0 <= self._rl_idx < len(ax.reference_lines)):
            return
        rl = ax.reference_lines[self._rl_idx]
        rl.orientation = self.rl_orient_combo.currentData() or "h"
        try:
            rl.value = float(self.rl_val_edit.text().strip())
        except ValueError:
            pass
        rl.label = self.rl_label_edit.text()
        ct = self.rl_color_edit.text().strip() or "#555555"
        rl.color = ct
        self.rl_color_btn.setStyleSheet(f"background:{ct}; color:#fff;")
        rl.linestyle = self.rl_ls_combo.currentText()
        rl.linewidth = self.rl_lw_spin.value()
        self.spec_changed.emit("更新参考线", "full")

    def commit_pending_edits(self) -> bool:
        """Flush any live unfocused text / spinbox keyboard edits into active PlotSpec without creating false dirty diffs."""
        if self._loading or self._spec is None:
            return False
        before = self._spec.model_dump(mode="json")
        before.get("meta", {}).pop("updated_at", None)

        # Force any focused QSpinBox / QDoubleSpinBox to interpret uncommitted typed text
        for sp in self.findChildren(QtWidgets.QAbstractSpinBox):
            try:
                if sp.hasFocus():
                    sp.interpretText()
            except Exception:
                pass

        # Flush style text fields ONLY if changed
        st = self._spec.style
        font_txt = self.font_combo.currentText().strip()
        if font_txt and font_txt != st.font_family:
            st.font_family = font_txt
        if self.suptitle_edit.text() != self._spec.layout.suptitle:
            self._spec.layout.suptitle = self.suptitle_edit.text()

        # Flush active axes, inset & series line edits (never clobbering None defaults with unchanged UI defaults!)
        if self._spec.axes and 0 <= self._ax_idx < len(self._spec.axes):
            ax = self._spec.axes[self._ax_idx]
            ax.title = self.ax_title_edit.text()
            ax.panel_label = self.ax_panel_edit.text()
            ax.xlabel = self.ax_xlabel_edit.text()
            ax.ylabel = self.ax_ylabel_edit.text()
            ax.ylabel_right = self.ax_yright_edit.text()
            ax.xlim = _parse_pair(self.xmin_edit.text(), self.xmax_edit.text())
            ax.ylim = _parse_pair(self.ymin_edit.text(), self.ymax_edit.text())

            if ax.insets or self.ins_enable_chk.isChecked():
                if not ax.insets:
                    ax.insets.append(InsetSpec(id="inset1", enabled=True))
                ins = ax.insets[0]
                ins.enabled = self.ins_enable_chk.isChecked()
                ins.show_connectors = self.ins_conn_chk.isChecked()
                ins.xlim = _parse_pair(self.ins_xmin.text(), self.ins_xmax.text())
                ins.ylim = _parse_pair(self.ins_ymin.text(), self.ins_ymax.text())

            if ax.series and 0 <= self._series_idx < len(ax.series):
                s = ax.series[self._series_idx]
                s.label = self.series_label_edit.text()
                ct = self.color_hex_edit.text().strip() or None
                if ct != s.style.color:
                    s.style.color = ct
                    self.color_btn.setStyleSheet(f"background:{ct}; color:#fff; font-weight:600;" if ct else "")
                ls = self.ls_combo.currentText()
                new_ls = None if ls == "(自动)" else ls
                if new_ls != s.style.linestyle:
                    s.style.linestyle = new_ls
                new_lw = None if self.s_lw_spin.value() <= 0.01 else self.s_lw_spin.value()
                if new_lw != s.style.linewidth:
                    s.style.linewidth = new_lw
                mk = self.mk_combo.currentText()
                new_mk = None if mk == "(自动)" else mk
                if new_mk != s.style.marker:
                    s.style.marker = new_mk
                new_ms = None if self.s_ms_spin.value() <= 0.01 else self.s_ms_spin.value()
                if new_ms != s.style.markersize:
                    s.style.markersize = new_ms
                new_me = None if self.s_me_spin.value() == 0 else self.s_me_spin.value()
                if new_me != s.style.markevery:
                    s.style.markevery = new_me
                alpha_val = self.s_alpha_spin.value()
                if s.style.alpha is not None or abs(alpha_val - 1.0) > 1e-4:
                    s.style.alpha = alpha_val

            if ax.annotations and 0 <= self._ann_idx < len(ax.annotations):
                ann = ax.annotations[self._ann_idx]
                txt = self.ann_text_edit.text()
                if txt and txt != ann.text:
                    ann.text = txt
                ct = self.ann_color_edit.text().strip() or None
                if ct != ann.color:
                    ann.color = ct
                pair = _parse_pair(self.ann_x_edit.text(), self.ann_y_edit.text())
                if pair is not None and pair != ann.xy:
                    ann.xy = pair

            if ax.reference_lines and 0 <= self._rl_idx < len(ax.reference_lines):
                rl = ax.reference_lines[self._rl_idx]
                try:
                    rv = float(self.rl_val_edit.text().strip())
                    if rv != rl.value:
                        rl.value = rv
                except ValueError:
                    pass
                if self.rl_label_edit.text() != rl.label:
                    rl.label = self.rl_label_edit.text()
                ct = self.rl_color_edit.text().strip()
                if ct and ct != rl.color:
                    rl.color = ct

        after = self._spec.model_dump(mode="json")
        after.get("meta", {}).pop("updated_at", None)
        if after != before:
            self.spec_changed.emit("提交待确认编辑", "full")
            return True
        return False

    def _emit_export(self) -> None:
        fmts = [f for f, chk in [("pdf", self.fmt_pdf), ("png", self.fmt_png), ("svg", self.fmt_svg), ("eps", self.fmt_eps), ("py", self.fmt_py)] if chk.isChecked()]
        self.export_requested.emit(fmts or ["pdf"], int(self.dpi_combo.currentText()), self.exp_tex_chk.isChecked())
