"""Ultra-silky interactive Matplotlib Studio canvas: 1000 FPS Qt ghost dragging for ALL texts/legends/insets/subplots, 25%-400% cursor-anchored zoom, and zero-jump updates."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from ..auditor import IntegrityDiff
from ..renderer import RenderHandles, apply_inplace_update, export_figure, render_spec
from ..schema import PlotSpec
from ..script_host import render_custom_script
from ..themes import THEME_DESCRIPTIONS, get_theme_profile
from .qt_compat import (
    FigureCanvasQTAgg,
    NavigationToolbar2QT,
    QtCore,
    QtGui,
    QtWidgets,
    Signal,
    qt_align_center,
    qt_horiz,
    qt_keep_aspect,
    qt_smooth_transform,
)


def _cursor(name: str):
    shape_enum = getattr(QtCore.Qt, "CursorShape", QtCore.Qt)
    return QtGui.QCursor(getattr(shape_enum, name))


def _qimage_from_agg_canvas(canvas_agg: Any) -> QtGui.QPixmap:
    """Fast conversion of Matplotlib Agg RGBA buffer to a crisp QPixmap (< 2 ms)."""
    buf = canvas_agg.buffer_rgba()
    w, h = canvas_agg.get_width_height()
    fmt = (
        QtGui.QImage.Format.Format_RGBA8888
        if hasattr(QtGui.QImage, "Format")
        else QtGui.QImage.Format_RGBA8888
    )
    img = QtGui.QImage(bytes(buf), w, h, w * 4, fmt)
    return QtGui.QPixmap.fromImage(img)


class LaTeXRenderWorker(QtCore.QThread):
    """Compiles publication usetex=True preview off the UI thread so editing never stalls."""

    finished_ok = Signal(str, float)
    failed = Signal(str)

    def __init__(self, spec: PlotSpec, base_dir: Optional[Path] = None, dpi: int = 220):
        super().__init__()
        self._spec = spec.model_copy(deep=True)
        self._base_dir = base_dir
        self._dpi = dpi

    def run(self) -> None:
        t0 = time.perf_counter()
        try:
            tmp = Path(tempfile.gettempdir()) / f"pubfig_latex_preview_{int(time.time() * 1000)}.png"
            export_figure(self._spec, tmp, base_dir=self._base_dir, dpi=self._dpi, use_tex=True)
            self.finished_ok.emit(str(tmp), time.perf_counter() - t0)
        except Exception as exc:
            self.failed.emit(str(exc))


class BeforeSnapshotView(QtWidgets.QWidget):
    """Lightweight read-only Before-Baseline viewer rendered as an instant HiDPI QPixmap (< 5 ms toggle, zero double-render lag)."""

    ctrl_wheel_zoom = Signal(int)  # +1 zoom in, -1 zoom out

    def __init__(self, header_text: str = "改前基准版 (Before)", parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self._pixmap: Optional[QtGui.QPixmap] = None
        self._zoom: float = 0.0  # 0.0 = Auto-Fit inside pane

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.header_lbl = QtWidgets.QLabel(header_text)
        self.header_lbl.setStyleSheet(
            "background: #F8FAFC; color: #64748B; font-weight: 600; font-size: 11px; "
            "padding: 5px 12px; border-bottom: 1px solid #E2E8F0;"
        )
        lay.addWidget(self.header_lbl)

        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setStyleSheet("background-color: #ECEFF4;")
        self.scroll.viewport().installEventFilter(self)

        desk = QtWidgets.QWidget()
        desk.setObjectName("studioDesk")
        dl = QtWidgets.QVBoxLayout(desk)
        dl.setContentsMargins(20, 20, 20, 20)
        dl.setAlignment(qt_align_center())

        self.card = QtWidgets.QFrame()
        self.card.setObjectName("artboardCard")
        cl = QtWidgets.QVBoxLayout(self.card)
        cl.setContentsMargins(4, 4, 4, 4)

        self.img_lbl = QtWidgets.QLabel("基准快照准备中…")
        self.img_lbl.setAlignment(qt_align_center())
        self.img_lbl.setStyleSheet("background: #FFFFFF; color: #94A3B8; padding: 12px;")
        cl.addWidget(self.img_lbl)
        dl.addWidget(self.card, 0, qt_align_center())

        self.scroll.setWidget(desk)
        lay.addWidget(self.scroll, 1)

    def eventFilter(self, obj: Any, event: Any) -> bool:
        ev_wheel = getattr(QtCore.QEvent, "Type", QtCore.QEvent).Wheel
        ctrl_mod = getattr(QtCore.Qt, "KeyboardModifier", QtCore.Qt).ControlModifier
        if event.type() == ev_wheel and (event.modifiers() & ctrl_mod):
            delta = event.angleDelta().y() if hasattr(event, "angleDelta") else 0
            if delta != 0:
                self.ctrl_wheel_zoom.emit(1 if delta > 0 else -1)
                event.accept()
                return True
        return super().eventFilter(obj, event)

    def set_snapshot_pixmap(self, pm: QtGui.QPixmap) -> None:
        self._pixmap = pm
        self._refresh_display()

    def set_zoom(self, zoom: Optional[float]) -> None:
        self._zoom = zoom if zoom is not None else 0.0
        self._refresh_display()

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        if self._zoom == 0.0 and self._pixmap is not None:
            self._refresh_display()

    def _refresh_display(self) -> None:
        if self._pixmap is None or self._pixmap.isNull():
            return
        if self._zoom <= 0.0:
            avail_w = max(240, self.scroll.viewport().width() - 48)
            avail_h = max(180, self.scroll.viewport().height() - 48)
            scale = min(1.0, avail_w / max(1, self._pixmap.width()), avail_h / max(1, self._pixmap.height()))
            scale = max(0.35, scale)
        else:
            scale = max(0.25, min(4.0, self._zoom))
        w = max(160, int(self._pixmap.width() * scale))
        h = max(120, int(self._pixmap.height() * scale))
        fast_mode = (
            QtCore.Qt.TransformationMode.FastTransformation
            if hasattr(QtCore.Qt, "TransformationMode")
            else QtCore.Qt.FastTransformation
        )
        scaled = (
            self._pixmap
            if abs(scale - 1.0) < 1e-3
            else self._pixmap.scaled(w, h, qt_keep_aspect(), fast_mode if scale > 1.8 else qt_smooth_transform())
        )
        self.img_lbl.setPixmap(scaled)
        self.img_lbl.setFixedSize(scaled.size())

    def render(self, spec: PlotSpec, base_dir: Optional[Path] = None, use_tex: bool = False) -> None:
        """Render a static offscreen snapshot of baseline_spec when needed."""
        eff_dpi = min(130, max(108, spec.export.preview_dpi))
        fig = Figure(figsize=(spec.layout.width_inches, spec.layout.height_inches), dpi=eff_dpi)
        agg = FigureCanvasAgg(fig)
        render_spec(spec, fig=fig, base_dir=base_dir, use_tex=use_tex, dpi=eff_dpi)
        agg.draw()
        self.set_snapshot_pixmap(_qimage_from_agg_canvas(agg))


class DrawIOOverlay(QtWidgets.QWidget):
    """Ultra-lightweight (<0.2ms) native Qt overlay for draw.io selection box, 8 resize handles, ghost drag & smart guides."""

    HANDLE_RADIUS = 4

    def __init__(self, parent: QtWidgets.QWidget):
        super().__init__(parent)
        wa_trans = (
            QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents
            if hasattr(QtCore.Qt, "WidgetAttribute")
            else QtCore.Qt.WA_TransparentForMouseEvents
        )
        wa_nobg = (
            QtCore.Qt.WidgetAttribute.WA_NoSystemBackground
            if hasattr(QtCore.Qt, "WidgetAttribute")
            else QtCore.Qt.WA_NoSystemBackground
        )
        self.setAttribute(wa_trans, True)
        self.setAttribute(wa_nobg, True)

        self.selection_rect: Optional[QtCore.QRect] = None
        self.show_handles: bool = False
        self.drag_rect: Optional[QtCore.QRect] = None
        self.drag_pixmap: Optional[QtGui.QPixmap] = None
        self.drag_label: str = ""
        # Each guide: (orient 'v'|'h', coord_px, span_start_px, span_end_px, color_hex)
        self.guides: List[Tuple[str, int, int, int, str]] = []
        self.badge_text: str = ""
        self.badge_pos: Tuple[int, int] = (0, 0)

    @staticmethod
    def handle_points(rect: QtCore.QRect) -> Dict[str, Tuple[int, int]]:
        x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()
        xm, ym = (x0 + x1) // 2, (y0 + y1) // 2
        return {
            "nw": (x0, y0),
            "n": (xm, y0),
            "ne": (x1, y0),
            "e": (x1, ym),
            "se": (x1, y1),
            "s": (xm, y1),
            "sw": (x0, y1),
            "w": (x0, ym),
        }

    def clear_drag_visuals(self) -> None:
        self.drag_rect = None
        self.drag_pixmap = None
        self.drag_label = ""
        self.guides = []
        self.badge_text = ""
        self.update()

    def clear_all(self) -> None:
        self.selection_rect = None
        self.show_handles = False
        self.clear_drag_visuals()

    def paintEvent(self, _event: Any) -> None:
        if self.selection_rect is None and self.drag_rect is None and not self.guides and not self.badge_text:
            return
        painter = QtGui.QPainter(self)
        aa = (
            QtGui.QPainter.RenderHint.Antialiasing
            if hasattr(QtGui.QPainter, "RenderHint")
            else QtGui.QPainter.Antialiasing
        )
        painter.setRenderHint(aa, True)
        dash_line = getattr(QtCore.Qt, "PenStyle", QtCore.Qt).DashLine
        solid_line = getattr(QtCore.Qt, "PenStyle", QtCore.Qt).SolidLine
        no_brush = getattr(QtCore.Qt, "BrushStyle", QtCore.Qt).NoBrush

        # 1. Active Selection Frame (draw.io crisp blue box + 8 handles for resizable elements)
        if self.selection_rect is not None and self.drag_rect is None:
            r = self.selection_rect
            pen = QtGui.QPen(QtGui.QColor("#2563EB"), 1.5, solid_line if self.show_handles else dash_line)
            painter.setPen(pen)
            painter.setBrush(no_brush)
            painter.drawRect(r)

            if self.show_handles:
                h_pen = QtGui.QPen(QtGui.QColor("#2563EB"), 1.3, solid_line)
                painter.setPen(h_pen)
                painter.setBrush(QtGui.QColor("#FFFFFF"))
                rad = self.HANDLE_RADIUS
                for hx, hy in self.handle_points(r).values():
                    painter.drawRect(QtCore.QRect(hx - rad, hy - rad, rad * 2, rad * 2))
            else:
                painter.setPen(QtGui.QPen(QtGui.QColor("#2563EB"), 1.0, solid_line))
                painter.setBrush(QtGui.QColor("#FFFFFF"))
                for cx, cy in ((r.left(), r.top()), (r.right(), r.top()), (r.left(), r.bottom()), (r.right(), r.bottom())):
                    painter.drawEllipse(QtCore.QPoint(cx, cy), 2, 2)

        # 2. Smart Alignment Guides (draw.io magenta / cyan dashed reference lines)
        for orient, coord, s0, s1, col in self.guides:
            gpen = QtGui.QPen(QtGui.QColor(col), 1.2, dash_line)
            painter.setPen(gpen)
            if orient == "v":
                painter.drawLine(coord, s0, coord, s1)
            else:
                painter.drawLine(s0, coord, s1, coord)

        # 3. Live Drag / Resize Ghost Preview
        if self.drag_rect is not None:
            dr = self.drag_rect
            if self.drag_pixmap is not None and not self.drag_pixmap.isNull():
                painter.setOpacity(0.88)
                painter.drawPixmap(dr.topLeft(), self.drag_pixmap)
                painter.setOpacity(1.0)
                painter.setPen(QtGui.QPen(QtGui.QColor("#2563EB"), 1.4, dash_line))
                painter.setBrush(no_brush)
                painter.drawRect(dr)
            else:
                painter.setPen(QtGui.QPen(QtGui.QColor("#2563EB"), 1.6, dash_line))
                painter.setBrush(QtGui.QColor(59, 130, 246, 30))
                painter.drawRect(dr)
                if self.drag_label:
                    painter.setPen(QtGui.QColor("#1D4ED8"))
                    f = painter.font()
                    f.setPointSize(8)
                    f.setBold(True)
                    painter.setFont(f)
                    painter.drawText(dr, qt_align_center(), self.drag_label)

        # 4. Sleek Floating Coordinate / Snap Pill Badge
        if self.badge_text:
            f = painter.font()
            f.setPointSize(8)
            f.setBold(False)
            painter.setFont(f)
            fm = QtGui.QFontMetrics(f)
            tw = fm.horizontalAdvance(self.badge_text) if hasattr(fm, "horizontalAdvance") else fm.width(self.badge_text)
            th = fm.height()
            bx = max(6, min(self.width() - tw - 16, self.badge_pos[0]))
            by = max(6, min(self.height() - th - 10, self.badge_pos[1]))
            pill = QtCore.QRect(bx, by, tw + 12, th + 6)
            painter.setPen(QtGui.QPen(QtGui.QColor("#1E293B"), 1.0))
            painter.setBrush(QtGui.QColor(15, 23, 42, 224))
            painter.drawRoundedRect(pill, 4, 4)
            painter.setPen(QtGui.QColor("#F8FAFC"))
            painter.drawText(pill, qt_align_center(), self.badge_text)

        painter.end()


class InteractivePlotCanvas(QtWidgets.QWidget):
    """Native Matplotlib Qt canvas on a centered paper artboard with draw.io selection/guides/arrow-nudging & 25%-400% free zoom."""

    spec_mutated = Signal(str)
    selection_changed = Signal(int, int)
    element_selected = Signal(str, int, int)  # (kind, ax_idx, item_idx)
    delete_requested = Signal(str, int, int)  # (kind, ax_idx, item_idx) from Delete/Backspace on canvas
    render_finished = Signal(float, str)  # (elapsed_ms, mode_label)
    zoom_changed = Signal(float)  # live zoom factor during 25%-400% smooth zoom

    def __init__(self, interactive: bool = True, header_text: str = "", parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self._interactive = interactive
        self._zoom_mode: Optional[float] = None  # None = Auto-Fit inside studio desk
        self._zoom: float = 1.0
        self._base_px_size: Tuple[int, int] = (460, 340)
        self._subplot_layout_mode: bool = False  # True = drag/resize any subplot freely!
        self._smart_guides_enabled: bool = True  # draw.io dynamic alignment guides (hold Shift to bypass snap)

        self.figure = Figure(figsize=(3.5, 2.65), dpi=120)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.canvas.setStyleSheet("background-color: #FFFFFF;")
        strong_focus = getattr(QtCore.Qt, "FocusPolicy", QtCore.Qt).StrongFocus
        self.canvas.setFocusPolicy(strong_focus)
        self.setFocusPolicy(strong_focus)

        self.toolbar = NavigationToolbar2QT(self.canvas, self) if interactive else None
        if self.toolbar is not None:
            self.toolbar.setVisible(False)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        if header_text:
            self.header_lbl = QtWidgets.QLabel(header_text)
            self.header_lbl.setStyleSheet(
                "background: #F8FAFC; color: #1E40AF; font-weight: 600; font-size: 11px; "
                "padding: 5px 12px; border-bottom: 1px solid #E2E8F0;"
            )
            layout.addWidget(self.header_lbl)
        else:
            self.header_lbl = None

        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setStyleSheet("background-color: #ECEFF4;")

        desk = QtWidgets.QWidget()
        desk.setObjectName("studioDesk")
        h_lay = QtWidgets.QVBoxLayout(desk)
        h_lay.setContentsMargins(20, 20, 20, 20)
        h_lay.setAlignment(qt_align_center())

        self.artboard_card = QtWidgets.QFrame()
        self.artboard_card.setObjectName("artboardCard")
        card_lay = QtWidgets.QVBoxLayout(self.artboard_card)
        card_lay.setContentsMargins(4, 4, 4, 4)
        card_lay.addWidget(self.canvas)

        # Lightweight smooth-zoom QLabel overlay: 25%-400% Ctrl+Wheel at 500+ FPS (<2ms/notch, ZERO Agg lag!)
        self._zoom_preview_lbl = QtWidgets.QLabel()
        self._zoom_preview_lbl.setAlignment(qt_align_center())
        self._zoom_preview_lbl.setStyleSheet("background-color: #FFFFFF;")
        self._zoom_preview_lbl.setVisible(False)
        card_lay.addWidget(self._zoom_preview_lbl)

        h_lay.addWidget(self.artboard_card, 0, qt_align_center())
        self.scroll.setWidget(desk)
        layout.addWidget(self.scroll, 1)

        # Native Qt draw.io overlay directly inside self.canvas (0 ms press latency, 1000+ FPS guides, selection & drag!)
        self._overlay = DrawIOOverlay(self.canvas)
        self._overlay.setGeometry(0, 0, self.canvas.width(), self.canvas.height())
        self._overlay.raise_()
        self._overlay.show()

        # Capture Ctrl+Wheel & keyboard arrow-nudging smoothly anywhere on canvas/viewport
        self.scroll.viewport().installEventFilter(self)
        self.canvas.installEventFilter(self)
        self._zoom_preview_lbl.installEventFilter(self)
        self._wheel_zoom_pm: Optional[QtGui.QPixmap] = None
        self._wheel_commit_timer = QtCore.QTimer(self)
        self._wheel_commit_timer.setSingleShot(True)
        self._wheel_commit_timer.setInterval(160)
        self._wheel_commit_timer.timeout.connect(self._commit_wheel_zoom)

        self._spec: Optional[PlotSpec] = None
        self._base_dir: Optional[Path] = None
        self._handles = RenderHandles()

        # Static axes/ticks/labels background cache for fast series styling blit + flicker-free idle pre-warm!
        self._chrome_bg: Any = None
        self._chrome_bg_size: Tuple[int, int] = (0, 0)
        self._prewarm_timer = QtCore.QTimer(self)
        self._prewarm_timer.setSingleShot(True)
        self._prewarm_timer.setInterval(150)
        self._prewarm_timer.timeout.connect(self._idle_prewarm_chrome_bg)

        # Draw.io selection, drag, resize & arrow-nudge state
        self._selected: Optional[Tuple[str, Any]] = None  # (kind, target)
        self._drag_kind: Optional[str] = None
        self._drag_target: Any = None
        self._drag_resize_handle: str = "se"
        self._drag_start_px: Tuple[float, float] = (0.0, 0.0)
        self._drag_orig_data: Any = None
        self._drag_qt_rect: Tuple[int, int, int, int] = (0, 0, 20, 20)
        self._drag_snapped_dx: float = 0.0
        self._drag_snapped_dy: float = 0.0
        self._drag_snap_targets: Dict[str, Any] = {}
        self._drag_started: bool = False
        self._last_hover_ts: float = 0.0
        self._hover_cursor_state: str = ""

        # Coalesced arrow-key nudge commit (smooth continuous nudging -> single Undo entry on release!)
        self._nudge_pending_msg: str = ""
        self._nudge_commit_timer = QtCore.QTimer(self)
        self._nudge_commit_timer.setSingleShot(True)
        self._nudge_commit_timer.setInterval(240)
        self._nudge_commit_timer.timeout.connect(self._flush_nudge_commit)

        # Batched coalescer so rapid spinbox / slider events run apply_inplace_update + draw ONCE per 32ms!
        self._pending_fast_scope: Optional[str] = None
        self._coalesce_timer = QtCore.QTimer(self)
        self._coalesce_timer.setSingleShot(True)
        self._coalesce_timer.setInterval(32)
        self._coalesce_timer.timeout.connect(self._flush_coalesced_draw)

        if interactive:
            self.canvas.mpl_connect("button_press_event", self._on_press)
            self.canvas.mpl_connect("motion_notify_event", self._on_motion)
            self.canvas.mpl_connect("button_release_event", self._on_release)
            self.canvas.mpl_connect("pick_event", self._on_pick)
            self.canvas.mpl_connect("resize_event", self._on_mpl_resize)

    def _on_mpl_resize(self, _event: Any = None) -> None:
        self._invalidate_chrome_bg()
        self._sync_overlay_geometry()
        self._refresh_selection_overlay()

    def _sync_overlay_geometry(self) -> None:
        self._overlay.setGeometry(0, 0, self.canvas.width(), self.canvas.height())
        self._overlay.raise_()

    def set_subplot_layout_mode(self, enabled: bool) -> None:
        self._subplot_layout_mode = bool(enabled)
        if not enabled:
            self._set_cursor_state("arrow")

    def set_smart_guides_enabled(self, enabled: bool) -> None:
        self._smart_guides_enabled = bool(enabled)
        if not enabled:
            self._overlay.guides = []
            self._overlay.update()

    def clear_selection(self) -> None:
        self._selected = None
        self._overlay.clear_all()

    def select_element_overlay(self, kind: str, ax_idx: int, item_idx: int = -1) -> None:
        """Visually highlight any element on the canvas with draw.io selection box (and 8 resize handles for axes/inset)."""
        selectable = {"suptitle", "global_legend", "axes", "title", "xlabel", "ylabel", "ylabel_right", "panel_label", "legend", "annotation", "inset"}
        if kind not in selectable:
            self.clear_selection()
            return
        if kind in {"annotation", "inset"}:
            target: Any = (ax_idx, max(0, item_idx))
        elif kind in {"suptitle", "global_legend"}:
            target = 0
        else:
            target = ax_idx
        self._selected = (kind, target)
        self._refresh_selection_overlay()

    def _get_element_qt_rect(self, kind: str, target: Any) -> Optional[QtCore.QRect]:
        art = self._get_artist_for_drag("subplot_move" if kind == "axes" else kind, target)
        if art is None:
            return None
        try:
            if kind in {"axes", "inset"}:
                bb = art.bbox
            else:
                bb = art.get_window_extent(renderer=self.canvas.get_renderer())
        except Exception:
            return None
        if bb is None or bb.width < 1 or bb.height < 1:
            return None
        x0, y0, w, h = self._mpl_bbox_to_qt_rect(bb)
        return QtCore.QRect(x0, y0, w, h)

    def _refresh_selection_overlay(self, badge_text: str = "") -> None:
        self._sync_overlay_geometry()
        if self._selected is None or self._spec is None:
            self._overlay.selection_rect = None
            self._overlay.show_handles = False
            if not badge_text:
                self._overlay.badge_text = ""
            self._overlay.update()
            return
        kind, target = self._selected
        rect = self._get_element_qt_rect(kind, target)
        self._overlay.selection_rect = rect
        self._overlay.show_handles = kind in {"axes", "inset"}
        if badge_text and rect is not None:
            self._overlay.badge_text = badge_text
            self._overlay.badge_pos = (rect.left(), max(4, rect.top() - 24))
        elif not badge_text:
            self._overlay.badge_text = ""
        self._overlay.update()

    def _invalidate_chrome_bg(self) -> None:
        self._chrome_bg = None
        self._prewarm_timer.stop()

    def _idle_prewarm_chrome_bg(self) -> None:
        if self._interactive and self._drag_kind is None and self._chrome_bg is None and self.canvas.isVisible():
            try:
                self._ensure_chrome_bg(restore_foreground=True)
            except Exception:
                pass

    def grab_snapshot_pixmap(self) -> Optional[QtGui.QPixmap]:
        """Grab the current rendered Agg RGBA buffer in < 2 ms for zero-lag compare, zoom, and ghost drag."""
        try:
            return _qimage_from_agg_canvas(self.canvas)
        except Exception:
            return None

    def eventFilter(self, obj: Any, event: Any) -> bool:
        ev_type = getattr(QtCore.QEvent, "Type", QtCore.QEvent)
        ctrl_mod = getattr(QtCore.Qt, "KeyboardModifier", QtCore.Qt).ControlModifier
        if event.type() == ev_type.Wheel and (event.modifiers() & ctrl_mod):
            delta = event.angleDelta().y() if hasattr(event, "angleDelta") else 0
            if delta != 0:
                anchor = None
                try:
                    pos = event.position() if hasattr(event, "position") else event.pos()
                    gpos = obj.mapTo(self.scroll.viewport(), QtCore.QPoint(int(pos.x()), int(pos.y())))
                    anchor = (gpos.x(), gpos.y())
                except Exception:
                    pass
                self.step_smooth_zoom(1 if delta > 0 else -1, anchor_vp_pos=anchor)
                event.accept()
                return True
        if obj is self.canvas and event.type() == ev_type.KeyPress:
            if self._handle_canvas_key(event):
                event.accept()
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event: Any) -> None:
        if self._handle_canvas_key(event):
            event.accept()
            return
        super().keyPressEvent(event)

    def _handle_canvas_key(self, event: Any) -> bool:
        """Draw.io-style keyboard control: Arrow keys nudge selected element (1/2/10 px), Delete removes it, Esc deselects."""
        if not self._interactive or self._spec is None or self._toolbar_active():
            return False
        qt_key = getattr(QtCore.Qt, "Key", QtCore.Qt)
        mod_enum = getattr(QtCore.Qt, "KeyboardModifier", QtCore.Qt)
        key = event.key()
        mods = event.modifiers()

        if key == qt_key.Key_Escape:
            if self._selected is not None or self._subplot_layout_mode:
                self.clear_selection()
                return True
            return False

        if self._selected is None:
            return False

        if key in (qt_key.Key_Delete, qt_key.Key_Backspace):
            kind, target = self._selected
            if isinstance(target, tuple):
                ax_idx, item_idx = int(target[0]), int(target[1])
            elif kind in {"suptitle", "global_legend"}:
                ax_idx, item_idx = 0, -1
            else:
                ax_idx, item_idx = int(target), -1
            self.clear_selection()
            self.delete_requested.emit(kind, ax_idx, item_idx)
            return True

        arrow_map = {
            qt_key.Key_Left: (-1.0, 0.0),
            qt_key.Key_Right: (1.0, 0.0),
            qt_key.Key_Up: (0.0, 1.0),
            qt_key.Key_Down: (0.0, -1.0),
        }
        if key in arrow_map:
            if mods & mod_enum.ShiftModifier:
                step = 10.0
            elif (mods & mod_enum.ControlModifier) or (mods & mod_enum.AltModifier):
                step = 1.0
            else:
                step = 2.0
            ux, uy = arrow_map[key]
            return self.nudge_selected(ux * step, uy * step)
        return False

    def step_smooth_zoom(self, direction: int, anchor_vp_pos: Optional[Tuple[int, int]] = None) -> float:
        """Two-stage Figma-style continuous 25%-400% zoom: <2ms QPixmap scaling anchored on cursor, crisp Agg render once settled!"""
        factor = 1.14 if direction > 0 else (1.0 / 1.14)
        old_zoom = self._zoom
        next_zoom = round(max(0.25, min(4.0, old_zoom * factor)), 3)
        if abs(next_zoom - old_zoom) < 1e-3:
            return old_zoom

        if self._wheel_zoom_pm is None:
            self._wheel_zoom_pm = self.grab_snapshot_pixmap()

        # Remember scrollbar anchor ratio before resizing artboard
        hbar = self.scroll.horizontalScrollBar()
        vbar = self.scroll.verticalScrollBar()
        vp = self.scroll.viewport()
        ax_px = anchor_vp_pos[0] if anchor_vp_pos else vp.width() // 2
        ay_px = anchor_vp_pos[1] if anchor_vp_pos else vp.height() // 2
        ratio = next_zoom / max(0.05, old_zoom)
        old_hx = hbar.value() + ax_px
        old_vy = vbar.value() + ay_px

        self._zoom = next_zoom
        self._zoom_mode = next_zoom
        target_w = max(140, int(self._base_px_size[0] * next_zoom))
        target_h = max(100, int(self._base_px_size[1] * next_zoom))

        if self._wheel_zoom_pm is not None and not self._wheel_zoom_pm.isNull():
            fast_mode = (
                QtCore.Qt.TransformationMode.FastTransformation
                if hasattr(QtCore.Qt, "TransformationMode")
                else QtCore.Qt.FastTransformation
            )
            scaled = self._wheel_zoom_pm.scaled(target_w, target_h, qt_keep_aspect(), fast_mode)
            self._zoom_preview_lbl.setPixmap(scaled)
            self._zoom_preview_lbl.setFixedSize(scaled.size())
            if self.canvas.isVisible():
                self.canvas.setVisible(False)
            if not self._zoom_preview_lbl.isVisible():
                self._zoom_preview_lbl.setVisible(True)
            hbar.setValue(max(0, int(old_hx * ratio - ax_px)))
            vbar.setValue(max(0, int(old_vy * ratio - ay_px)))

        self.zoom_changed.emit(next_zoom)
        self._wheel_commit_timer.start()
        return next_zoom

    def _commit_wheel_zoom(self) -> None:
        """Re-render crisp high-DPI vector canvas ONCE after Ctrl+Wheel stops rolling."""
        self._wheel_zoom_pm = None
        if self._spec is not None:
            self.render(self._spec, base_dir=self._base_dir, use_tex=False)
        self._zoom_preview_lbl.setVisible(False)
        self.canvas.setVisible(True)

    def _compute_display_scale(self, base_w: int, base_h: int) -> float:
        if self._zoom_mode is not None:
            return max(0.25, min(4.0, self._zoom_mode))
        vp_w = self.scroll.viewport().width()
        vp_h = self.scroll.viewport().height()
        avail_w = (vp_w - 52) if vp_w > 260 else 690
        avail_h = (vp_h - 52) if vp_h > 200 else 520
        return max(0.45, min(1.0, avail_w / max(1, base_w), avail_h / max(1, base_h)))

    def set_zoom(self, zoom: Optional[float]) -> None:
        self._wheel_commit_timer.stop()
        self._wheel_zoom_pm = None
        self._zoom_preview_lbl.setVisible(False)
        self.canvas.setVisible(True)
        self._zoom_mode = zoom
        if self._spec is not None:
            self.render(self._spec, base_dir=self._base_dir, use_tex=False)
            return
        scale = self._compute_display_scale(*self._base_px_size)
        self._zoom = scale
        w = max(140, int(self._base_px_size[0] * scale))
        h = max(100, int(self._base_px_size[1] * scale))
        self.canvas.setFixedSize(w, h)
        self._invalidate_chrome_bg()
        self.canvas.draw_idle()

    def toggle_pan(self) -> bool:
        if self.toolbar is None:
            return False
        self.toolbar.pan()
        return "pan" in str(getattr(self.toolbar, "mode", "")).lower()

    def toggle_zoom_box(self) -> bool:
        if self.toolbar is None:
            return False
        self.toolbar.zoom()
        return "zoom" in str(getattr(self.toolbar, "mode", "")).lower()

    def reset_view(self) -> None:
        if self.toolbar is not None:
            self.toolbar.home()
            self._invalidate_chrome_bg()

    def rebalance_layout(self) -> None:
        """Explicit on-demand constrained_layout rebalance (resets manual_rect only if none set)."""
        if self._spec is None or self._drag_kind is not None:
            return
        if any(a.projection == "3d" for a in self._spec.axes):
            return
        if any(a.manual_rect is not None for a in self._spec.axes):
            # Re-render cleanly preserving manual_rect
            self.render(self._spec, base_dir=self._base_dir, use_tex=False)
            return
        try:
            self._invalidate_chrome_bg()
            self.figure.set_layout_engine("constrained")
            self.canvas.draw()
            self.figure.set_layout_engine(None)
        except Exception:
            pass

    def _dynamic_artists_ordered(self):
        """Yield (owner_axes_or_fig, artist) for all dynamic foreground artists in z-order (main + inset)."""
        for (ax_idx, _s_idx), bands in self._handles.series_bands.items():
            ax = self._handles.axes_map.get(ax_idx)
            if ax is not None:
                for b in bands:
                    yield (ax, b)
        for (ax_idx, s_idx), arts in self._handles.series_artists.items():
            ax_spec = self._spec.axes[ax_idx] if (self._spec and ax_idx < len(self._spec.axes)) else None
            is_right = bool(ax_spec and s_idx < len(ax_spec.series) and ax_spec.series[s_idx].yaxis == "right")
            ax = self._handles.right_axes_map.get(ax_idx) if is_right else self._handles.axes_map.get(ax_idx)
            if ax is not None:
                for a in arts:
                    yield (ax, a)
        for (ax_idx, _ins_idx), axins in self._handles.inset_map.items():
            for (ia, _is), ibands in self._handles.inset_series_bands.items():
                if ia == ax_idx:
                    for b in ibands:
                        yield (axins, b)
            for (ia, _is), iarts in self._handles.inset_series_artists.items():
                if ia == ax_idx:
                    for a in iarts:
                        yield (axins, a)
        for (ax_idx, _a_idx), ann in self._handles.annotation_map.items():
            ax = self._handles.axes_map.get(ax_idx)
            if ax is not None:
                yield (ax, ann)
        for ax_idx, leg in self._handles.legend_map.items():
            ax = self._handles.axes_map.get(ax_idx)
            if ax is not None and leg.get_visible():
                yield (ax, leg)
        if self._handles.global_legend is not None and self._handles.global_legend.get_visible():
            yield (self.figure, self._handles.global_legend)

    def _ensure_chrome_bg(self, restore_foreground: bool = False) -> bool:
        """Capture static axes/ticks/grid/labels background ONCE without EVER blanking curves on screen!"""
        if self._spec is None or any(a.projection == "3d" for a in self._spec.axes):
            return False
        cur_size = (self.canvas.width(), self.canvas.height())
        if self._chrome_bg is not None and self._chrome_bg_size == cur_size:
            return True
        dyn = list(self._dynamic_artists_ordered())
        if not dyn:
            return False
        try:
            self.figure.set_layout_engine(None)
        except Exception:
            pass
        for _, art in dyn:
            try:
                art.set_animated(True)
            except Exception:
                pass
        try:
            # Render into offscreen Agg RGBA buffer ONLY (never schedule a blank-lines Qt paintEvent!)
            FigureCanvasAgg.draw(self.canvas)
            self._chrome_bg = self.canvas.copy_from_bbox(self.figure.bbox)
            self._chrome_bg_size = cur_size
        finally:
            for _, art in dyn:
                try:
                    art.set_animated(False)
                except Exception:
                    pass
        if restore_foreground and self._chrome_bg is not None:
            # Immediately redraw all curves/bands/legends right back onto Agg buffer so lines NEVER vanish!
            self.canvas.restore_region(self._chrome_bg)
            for owner, art in dyn:
                try:
                    owner.draw_artist(art)
                except Exception:
                    self.canvas.draw()
                    return True
            self.canvas.blit(self.figure.bbox)
        return True

    def _blit_series_layer(self) -> bool:
        if not self._ensure_chrome_bg(restore_foreground=False):
            return False
        self.canvas.restore_region(self._chrome_bg)
        for owner, art in self._dynamic_artists_ordered():
            try:
                owner.draw_artist(art)
            except Exception:
                return False
        self.canvas.blit(self.figure.bbox)
        return True

    def _flush_coalesced_draw(self) -> None:
        scope = self._pending_fast_scope
        if scope is None or self._spec is None:
            return
        self._pending_fast_scope = None
        t0 = time.perf_counter()
        ok = apply_inplace_update(self.figure, self._handles, self._spec, scope=scope)
        if not ok:
            self.render(self._spec, base_dir=self._base_dir, use_tex=False)
            return
        self._invalidate_chrome_bg()
        self.canvas.draw_idle()
        self._refresh_selection_overlay()
        self.render_finished.emit((time.perf_counter() - t0) * 1000.0, "原位零跳变刷新")

    # ------------------------------------------------------------------
    # Full Render vs Chrome-Blit / Batched Zero-Jump Fast Update
    # ------------------------------------------------------------------
    def render(self, spec: PlotSpec, base_dir: Optional[Path] = None, use_tex: bool = False) -> None:
        self._coalesce_timer.stop()
        self._wheel_commit_timer.stop()
        self._wheel_zoom_pm = None
        self._zoom_preview_lbl.setVisible(False)
        self.canvas.setVisible(True)
        self._overlay.clear_drag_visuals()
        self._pending_fast_scope = None
        self._invalidate_chrome_bg()
        self._spec = spec
        self._base_dir = base_dir
        t0 = time.perf_counter()

        # Crisp fixed-aspect artboard (cap backing buffer cleanly at extreme 400% zoom so memory & speed stay awesome!)
        eff_dpi = min(130, max(108, spec.export.preview_dpi))
        px_w = max(320, int(spec.layout.width_inches * eff_dpi))
        px_h = max(230, int(spec.layout.height_inches * eff_dpi))
        self._base_px_size = (px_w, px_h)
        scale = self._compute_display_scale(px_w, px_h)
        self._zoom = scale
        target_w = max(140, int(px_w * scale))
        target_h = max(100, int(px_h * scale))
        # Cap Agg pixel raster at 2000px so 300-400% zoom stays ultra-responsive!
        max_dim = max(target_w, target_h)
        dpi_cap_factor = (2000.0 / max_dim) if max_dim > 2000 else 1.0
        render_dpi = max(48, int(round(eff_dpi * scale * dpi_cap_factor)))

        if self.canvas.width() != target_w or self.canvas.height() != target_h:
            self.canvas.setFixedSize(target_w, target_h)
            self.canvas.updateGeometry()
            self.artboard_card.adjustSize()

        _, handles = render_spec(spec, fig=self.figure, base_dir=base_dir, use_tex=use_tex, dpi=render_dpi)
        self._handles = handles
        self.canvas.draw()

        try:
            self.figure.set_layout_engine(None)
        except Exception:
            pass
        self._sync_overlay_geometry()
        self._refresh_selection_overlay()
        if self._interactive:
            self._prewarm_timer.start()
        self.render_finished.emit((time.perf_counter() - t0) * 1000.0, "全量渲染")

    def fast_update(self, spec: PlotSpec, scope: str = "series", need_settle: bool = False) -> None:
        """Apply visual change directly onto existing Matplotlib artists (instant series blit or 32ms coalesced redraw)."""
        _ = need_settle
        if self._zoom_preview_lbl.isVisible():
            self._wheel_commit_timer.stop()
            self._wheel_zoom_pm = None
            self._zoom_preview_lbl.setVisible(False)
            self.canvas.setVisible(True)
        self._spec = spec

        if scope == "series":
            t0 = time.perf_counter()
            ok = apply_inplace_update(self.figure, self._handles, spec, scope="series")
            if not ok:
                self.render(spec, base_dir=self._base_dir, use_tex=False)
                return
            if self._blit_series_layer():
                self.render_finished.emit((time.perf_counter() - t0) * 1000.0, "极速 Blit")
                return
            self._invalidate_chrome_bg()
            self.canvas.draw_idle()
            self.render_finished.emit((time.perf_counter() - t0) * 1000.0, "原位刷新")
            return

        # Coalesce style/axes updates: apply ONCE after 32ms so rapid spinbox ticks never pile up!
        if self._pending_fast_scope is None or self._pending_fast_scope == scope:
            self._pending_fast_scope = scope
        else:
            self._pending_fast_scope = "all"
        self._coalesce_timer.start()

    def _toolbar_active(self) -> bool:
        return bool(getattr(self.toolbar, "mode", "")) if self.toolbar else False

    def _set_cursor_state(self, state: str) -> None:
        if state == self._hover_cursor_state:
            return
        self._hover_cursor_state = state
        cursor_map = {
            "open_hand": "OpenHandCursor",
            "closed_hand": "ClosedHandCursor",
            "pointing": "PointingHandCursor",
            "size_all": "SizeAllCursor",
            "size_fdiag": "SizeFDiagCursor",
            "size_bdiag": "SizeBDiagCursor",
            "size_hor": "SizeHorCursor",
            "size_ver": "SizeVerCursor",
        }
        self.canvas.setCursor(_cursor(cursor_map.get(state, "ArrowCursor")))

    @staticmethod
    def _cursor_for_handle(handle: str) -> str:
        if handle in {"nw", "se"}:
            return "size_fdiag"
        if handle in {"ne", "sw"}:
            return "size_bdiag"
        if handle in {"e", "w"}:
            return "size_hor"
        return "size_ver"

    # ------------------------------------------------------------------
    # Hit-Testing (Draw.io 8 Handles, Texts, Legends, Insets, Subplots)
    # ------------------------------------------------------------------
    def _on_pick(self, event: Any) -> None:
        if self._toolbar_active() or self._drag_kind is not None or self._subplot_layout_mode:
            return
        if event.artist in self._handles.artist_to_series:
            ax_idx, s_idx = self._handles.artist_to_series[event.artist]
            self.selection_changed.emit(ax_idx, s_idx)
            self.element_selected.emit("series", ax_idx, s_idx)
        elif event.artist in self._handles.artist_to_refline:
            ax_idx, rl_idx = self._handles.artist_to_refline[event.artist]
            self.element_selected.emit("refline", ax_idx, rl_idx)

    def _hit_test_active_resize_handle(self, event: Any) -> Optional[Tuple[str, Any, str]]:
        """Check if pointer hits any of the 8 draw.io resize handles on the currently selected subplot or inset."""
        if self._selected is None or self._overlay.selection_rect is None or not self._overlay.show_handles:
            return None
        if event.x is None or event.y is None:
            return None
        qx = float(event.x)
        qy = float(self.canvas.height()) - float(event.y)
        pts = DrawIOOverlay.handle_points(self._overlay.selection_rect)
        for h_id, (hx, hy) in pts.items():
            if abs(qx - hx) <= 8.0 and abs(qy - hy) <= 8.0:
                sel_kind, sel_target = self._selected
                drag_kind = "subplot_resize" if sel_kind == "axes" else "inset_resize"
                return (drag_kind, sel_target, h_id)
        return None

    def _hit_test_subplot_handle(self, event: Any, require_mode_or_alt: bool = True) -> Optional[Tuple[str, int, str]]:
        """Detect subplot move or 8-point corner/edge resize handle (active in layout mode, Alt held, or on border)."""
        if event.x is None or event.y is None:
            return None
        alt_mod = getattr(QtCore.Qt, "KeyboardModifier", QtCore.Qt).AltModifier
        alt_down = bool(QtWidgets.QApplication.keyboardModifiers() & alt_mod)
        full_access = self._subplot_layout_mode or alt_down
        if require_mode_or_alt and not full_access:
            return None
        for ax_idx, ax in self._handles.axes_map.items():
            bb = ax.bbox
            if bb.x0 - 8 <= event.x <= bb.x1 + 8 and bb.y0 - 8 <= event.y <= bb.y1 + 8:
                near_l = abs(event.x - bb.x0) <= 12
                near_r = abs(event.x - bb.x1) <= 12
                near_b = abs(event.y - bb.y0) <= 12
                near_t = abs(event.y - bb.y1) <= 12
                if near_r and near_b:
                    return ("subplot_resize", ax_idx, "se")
                if near_l and near_t:
                    return ("subplot_resize", ax_idx, "nw")
                if near_r and near_t:
                    return ("subplot_resize", ax_idx, "ne")
                if near_l and near_b:
                    return ("subplot_resize", ax_idx, "sw")
                return ("subplot_move", ax_idx, "")
        return None

    def _hit_test_subplot_border(self, event: Any) -> Optional[int]:
        """Allow directly grabbing a subplot's frame edge in normal mode (draw.io style) without needing Alt!"""
        if event.x is None or event.y is None:
            return None
        for ax_idx, ax in self._handles.axes_map.items():
            bb = ax.bbox
            in_outer = (bb.x0 - 5 <= event.x <= bb.x1 + 5) and (bb.y0 - 5 <= event.y <= bb.y1 + 5)
            in_inner = (bb.x0 + 6 < event.x < bb.x1 - 6) and (bb.y0 + 6 < event.y < bb.y1 - 6)
            if in_outer and not in_inner:
                return ax_idx
        return None

    def _hit_test_text_element(self, event: Any) -> Optional[Tuple[str, int, int]]:
        """Detect hits on ANY editable & draggable text artist (annotations, panel labels, titles, axis labels, suptitle)."""
        for (ax_idx, ann_idx), ann_artist in self._handles.annotation_map.items():
            try:
                ok, _ = ann_artist.contains(event)
                if ok:
                    return ("annotation", ax_idx, ann_idx)
            except Exception:
                pass
        for ax_idx, pt_artist in self._handles.panel_label_map.items():
            try:
                ok, _ = pt_artist.contains(event)
                if ok:
                    return ("panel_label", ax_idx, -1)
            except Exception:
                pass
        if self._handles.suptitle_artist is not None:
            try:
                ok, _ = self._handles.suptitle_artist.contains(event)
                if ok:
                    return ("suptitle", 0, -1)
            except Exception:
                pass
        for ax_idx, ax in self._handles.axes_map.items():
            for kind, artist in (
                ("title", ax.title),
                ("xlabel", ax.xaxis.label),
                ("ylabel", ax.yaxis.label),
            ):
                try:
                    if artist.get_text().strip():
                        ok, _ = artist.contains(event)
                        if ok:
                            return (kind, ax_idx, -1)
                except Exception:
                    pass
        for ax_idx, ax_r in self._handles.right_axes_map.items():
            try:
                if ax_r.yaxis.label.get_text().strip():
                    ok, _ = ax_r.yaxis.label.contains(event)
                    if ok:
                        return ("ylabel_right", ax_idx, -1)
            except Exception:
                pass
        return None

    def _hit_test_draggable(self, event: Any) -> Optional[Tuple[str, Any, str]]:
        # 0. Active draw.io 8 resize handles on currently selected subplot/inset ALWAYS take top priority!
        h_hit = self._hit_test_active_resize_handle(event)
        if h_hit is not None:
            return h_hit
        # 1. Subplot layout mode / Alt+Drag moves or resizes panels effortlessly
        sub_hit = self._hit_test_subplot_handle(event, require_mode_or_alt=True)
        if sub_hit is not None:
            return sub_hit
        # 2. ALL text elements are directly draggable (AND double-click editable)!
        txt_hit = self._hit_test_text_element(event)
        if txt_hit is not None:
            kind, ax_idx, item_idx = txt_hit
            return (kind, (ax_idx, item_idx) if item_idx >= 0 else ax_idx, "")
        # 3. Global legend & per-axes legends
        if self._handles.global_legend is not None and self._handles.global_legend.get_visible():
            try:
                ok, _ = self._handles.global_legend.contains(event)
                if ok:
                    return ("global_legend", 0, "")
            except Exception:
                pass
        for ax_idx, leg in self._handles.legend_map.items():
            try:
                if leg.get_visible():
                    ok, _ = leg.contains(event)
                    if ok:
                        return ("legend", ax_idx, "")
            except Exception:
                pass
        # 4. Inset axes boxes
        for (ax_idx, ins_idx), axins in self._handles.inset_map.items():
            if event.inaxes == axins:
                return ("inset", (ax_idx, ins_idx), "")
        # 5. Subplot border frame -> grab directly like draw.io to move subplot freely!
        b_ax = self._hit_test_subplot_border(event)
        if b_ax is not None:
            return ("subplot_move", b_ax, "")
        return None

    def _is_over_curve_or_refline(self, event: Any) -> bool:
        for art in list(self._handles.artist_to_series) + list(self._handles.artist_to_refline):
            try:
                ok, _ = art.contains(event)
                if ok:
                    return True
            except Exception:
                pass
        return False

    def _mpl_bbox_to_qt_rect(self, bbox: Any) -> Tuple[int, int, int, int]:
        ch = self.canvas.height()
        x0 = max(0, int(round(bbox.x0)) - 2)
        y_top = max(0, int(round(ch - bbox.y1)) - 2)
        w = max(18, int(round(bbox.width)) + 4)
        h = max(14, int(round(bbox.height)) + 4)
        return (x0, y_top, w, h)

    def _get_artist_for_drag(self, kind: str, target: Any) -> Any:
        if kind == "annotation":
            return self._handles.annotation_map.get(target)
        if kind == "panel_label":
            return self._handles.panel_label_map.get(target)
        if kind == "suptitle":
            return self._handles.suptitle_artist
        if kind == "title":
            ax = self._handles.axes_map.get(target)
            return ax.title if ax is not None else None
        if kind == "xlabel":
            ax = self._handles.axes_map.get(target)
            return ax.xaxis.label if ax is not None else None
        if kind == "ylabel":
            ax = self._handles.axes_map.get(target)
            return ax.yaxis.label if ax is not None else None
        if kind == "ylabel_right":
            ax_r = self._handles.right_axes_map.get(target)
            return ax_r.yaxis.label if ax_r is not None else None
        if kind == "legend":
            return self._handles.legend_map.get(target)
        if kind == "global_legend":
            return self._handles.global_legend
        if kind in {"inset", "inset_resize"}:
            return self._handles.inset_map.get(target)
        if kind in {"subplot_move", "subplot_resize", "axes"}:
            return self._handles.axes_map.get(target)
        return None

    def edit_text_element(self, kind: str, ax_idx: int, item_idx: int = -1, new_text: Optional[str] = None) -> bool:
        """Edit an on-canvas text element in-place (prompting via QInputDialog if new_text is None)."""
        if self._spec is None:
            return False
        label_map = {
            "suptitle": ("编辑全局总标题 (Suptitle)", "总标题文本 (支持 $LaTeX$ 公式):"),
            "title": ("编辑子图标题", "子图标题 (支持 $LaTeX$ 公式):"),
            "xlabel": ("编辑 X 轴标签", "X 轴标签 (支持 $LaTeX$ 公式):"),
            "ylabel": ("编辑 Y 轴标签", "Y 轴标签 (支持 $LaTeX$ 公式):"),
            "ylabel_right": ("编辑右 Y 轴标签", "右 Y 轴标签 (支持 $LaTeX$ 公式):"),
            "panel_label": ("编辑子图标号", "子图标号 (如 (a), (b)):"),
            "annotation": ("编辑画布标注文字", "标注文字 (支持 $LaTeX$ 公式):"),
        }
        if kind not in label_map:
            return False

        if kind == "suptitle":
            old_val = self._spec.layout.suptitle
        elif kind == "annotation":
            if not (0 <= ax_idx < len(self._spec.axes) and 0 <= item_idx < len(self._spec.axes[ax_idx].annotations)):
                return False
            old_val = self._spec.axes[ax_idx].annotations[item_idx].text
        else:
            if not (0 <= ax_idx < len(self._spec.axes)):
                return False
            ax_spec = self._spec.axes[ax_idx]
            old_val = getattr(ax_spec, kind, "")

        if new_text is None:
            dlg_title, prompt = label_map[kind]
            txt, ok = QtWidgets.QInputDialog.getText(self, dlg_title, prompt, text=old_val)
            if not ok:
                return False
            new_val = txt
        else:
            new_val = new_text

        if new_val == old_val:
            return False

        if kind == "suptitle":
            self._spec.layout.suptitle = new_val
            self.render(self._spec, base_dir=self._base_dir, use_tex=False)
            self.spec_mutated.emit(f"修改总标题为 {new_val!r}")
        elif kind == "annotation":
            self._spec.axes[ax_idx].annotations[item_idx].text = new_val
            ann_art = self._handles.annotation_map.get((ax_idx, item_idx))
            if ann_art is not None:
                ann_art.set_text(new_val)
                self._invalidate_chrome_bg()
                self.canvas.draw_idle()
            else:
                self.render(self._spec, base_dir=self._base_dir, use_tex=False)
            self.spec_mutated.emit(f"修改标注文字为 {new_val!r}")
        else:
            setattr(self._spec.axes[ax_idx], kind, new_val)
            if kind == "panel_label" and not new_val:
                self.render(self._spec, base_dir=self._base_dir, use_tex=False)
            else:
                self.fast_update(self._spec, scope="axes")
            self.spec_mutated.emit(f"修改 {kind} 为 {new_val!r}")

        self.element_selected.emit(kind, ax_idx, item_idx)
        return True

    # ------------------------------------------------------------------
    # Draw.io Smart Alignment Guides Engine (5px magnetic snap, Shift bypasses!)
    # ------------------------------------------------------------------
    def _collect_snap_targets(self, exclude_kind: str, exclude_target: Any) -> Dict[str, Any]:
        """Gather X/Y edges, centers, and sibling widths/heights for live draw.io smart alignment guides."""
        cw, ch = max(1, self.canvas.width()), max(1, self.canvas.height())
        # Each entry: (coord_px, span_a, span_b, label, color)
        vx: List[Tuple[int, int, int, str, str]] = [(cw // 2, 0, ch, "画布中线 X", "#06B6D4")]
        hy: List[Tuple[int, int, int, str, str]] = [(ch // 2, 0, cw, "画布中线 Y", "#06B6D4")]
        sib_ws: List[Tuple[int, str]] = []
        sib_hs: List[Tuple[int, str]] = []

        def _add_rect(r: QtCore.QRect, tag: str, include_wh: bool = False) -> None:
            l, t, rgt, b = r.left(), r.top(), r.right(), r.bottom()
            cx, cy = (l + rgt) // 2, (t + b) // 2
            vx.append((l, t, b, f"左对齐 {tag}", "#EC4899"))
            vx.append((cx, t, b, f"居中对齐 {tag}", "#EC4899"))
            vx.append((rgt, t, b, f"右对齐 {tag}", "#EC4899"))
            hy.append((t, l, rgt, f"顶对齐 {tag}", "#EC4899"))
            hy.append((cy, l, rgt, f"垂直居中 {tag}", "#EC4899"))
            hy.append((b, l, rgt, f"底对齐 {tag}", "#EC4899"))
            if include_wh:
                sib_ws.append((r.width(), tag))
                sib_hs.append((r.height(), tag))

        # 1. All subplots (always include non-excluded subplots; also include parent subplot when moving a text/legend!)
        is_moving_sub = exclude_kind in {"subplot_move", "subplot_resize", "axes"}
        for ax_idx, ax in self._handles.axes_map.items():
            if is_moving_sub and ax_idx == exclude_target:
                continue
            r = self._get_element_qt_rect("axes", ax_idx)
            if r is not None:
                lbl = self._spec.axes[ax_idx].panel_label or self._spec.axes[ax_idx].id if self._spec else f"ax{ax_idx}"
                _add_rect(r, lbl, include_wh=True)

        # 2. All other texts, legends, and insets
        candidates: List[Tuple[str, Any, str]] = []
        if self._handles.suptitle_artist is not None:
            candidates.append(("suptitle", 0, "总标题"))
        if self._handles.global_legend is not None and self._handles.global_legend.get_visible():
            candidates.append(("global_legend", 0, "总图例"))
        for ax_idx in self._handles.axes_map:
            for k, tag in (("title", "标题"), ("xlabel", "X轴"), ("ylabel", "Y轴"), ("panel_label", "标号"), ("legend", "图例")):
                candidates.append((k, ax_idx, tag))
        for key in self._handles.annotation_map:
            candidates.append(("annotation", key, "标注"))
        for key in self._handles.inset_map:
            candidates.append(("inset", key, "放大框"))

        for k, tgt, tag in candidates:
            if k == exclude_kind and tgt == exclude_target:
                continue
            if exclude_kind == "inset_resize" and k == "inset" and tgt == exclude_target:
                continue
            r = self._get_element_qt_rect(k, tgt)
            if r is not None:
                _add_rect(r, tag, include_wh=False)

        return {"vx": vx, "hy": hy, "ws": sib_ws, "hs": sib_hs}

    def _compute_snap_move(
        self, raw_rect: QtCore.QRect, targets: Dict[str, Any], allow_snap: bool, tol: int = 5
    ) -> Tuple[QtCore.QRect, int, int, List[Tuple[str, int, int, int, str]], str]:
        """Snap a moving rect magnetically (<=5px) to smart guides; returns (rect, corr_x, corr_y, guides, label)."""
        if not allow_snap or not targets:
            return raw_rect, 0, 0, [], ""
        l, t, w, h = raw_rect.left(), raw_rect.top(), raw_rect.width(), raw_rect.height()
        rgt, b = l + w, t + h
        cx, cy = l + w // 2, t + h // 2

        best_dx, best_vx = tol + 1, None
        for tx, sa, sb, lbl, col in targets.get("vx", []):
            for val in (l, cx, rgt):
                d = tx - val
                if abs(d) < abs(best_dx):
                    best_dx = d
                    best_vx = (tx, sa, sb, lbl, col)

        best_dy, best_hy = tol + 1, None
        for ty, sa, sb, lbl, col in targets.get("hy", []):
            for val in (t, cy, b):
                d = ty - val
                if abs(d) < abs(best_dy):
                    best_dy = d
                    best_hy = (ty, sa, sb, lbl, col)

        corr_x = best_dx if (best_vx is not None and abs(best_dx) <= tol) else 0
        corr_y = best_dy if (best_hy is not None and abs(best_dy) <= tol) else 0
        snapped = QtCore.QRect(l + corr_x, t + corr_y, w, h)
        guides: List[Tuple[str, int, int, int, str]] = []
        labels: List[str] = []

        if best_vx is not None and abs(best_dx) <= tol:
            tx, sa, sb, lbl, col = best_vx
            guides.append(("v", tx, min(sa, snapped.top()) - 6, max(sb, snapped.bottom()) + 6, col))
            labels.append(lbl)
        if best_hy is not None and abs(best_dy) <= tol:
            ty, sa, sb, lbl, col = best_hy
            guides.append(("h", ty, min(sa, snapped.left()) - 6, max(sb, snapped.right()) + 6, col))
            labels.append(lbl)
        return snapped, corr_x, corr_y, guides, " · ".join(labels[:2])

    def _compute_snap_resize(
        self, raw_rect: QtCore.QRect, handle: str, targets: Dict[str, Any], allow_snap: bool, tol: int = 5
    ) -> Tuple[QtCore.QRect, List[Tuple[str, int, int, int, str]], str]:
        """Snap active resize edges & match sibling widths/heights like draw.io."""
        if not allow_snap or not targets:
            return raw_rect, [], ""
        l, t, rgt, b = raw_rect.left(), raw_rect.top(), raw_rect.right(), raw_rect.bottom()
        guides: List[Tuple[str, int, int, int, str]] = []
        labels: List[str] = []

        if "w" in handle or "e" in handle:
            edge = l if "w" in handle else rgt
            best_d, best_t = tol + 1, None
            for tx, sa, sb, lbl, col in targets.get("vx", []):
                d = tx - edge
                if abs(d) < abs(best_d):
                    best_d, best_t = d, (tx, sa, sb, lbl, col)
            if best_t is not None and abs(best_d) <= tol:
                if "w" in handle:
                    l += best_d
                else:
                    rgt += best_d
                tx, sa, sb, lbl, col = best_t
                guides.append(("v", tx, min(sa, t) - 6, max(sb, b) + 6, col))
                labels.append(lbl)
            else:
                cur_w = rgt - l
                for sw, stag in targets.get("ws", []):
                    if abs(cur_w - sw) <= tol:
                        if "e" in handle:
                            rgt = l + sw
                        else:
                            l = rgt - sw
                        labels.append(f"等宽 {stag}")
                        break

        if "n" in handle or "s" in handle:
            edge = t if "n" in handle else b
            best_d, best_t = tol + 1, None
            for ty, sa, sb, lbl, col in targets.get("hy", []):
                d = ty - edge
                if abs(d) < abs(best_d):
                    best_d, best_t = d, (ty, sa, sb, lbl, col)
            if best_t is not None and abs(best_d) <= tol:
                if "n" in handle:
                    t += best_d
                else:
                    b += best_d
                ty, sa, sb, lbl, col = best_t
                guides.append(("h", ty, min(sa, l) - 6, max(sb, rgt) + 6, col))
                labels.append(lbl)
            else:
                cur_h = b - t
                for sh, stag in targets.get("hs", []):
                    if abs(cur_h - sh) <= tol:
                        if "s" in handle:
                            b = t + sh
                        else:
                            t = b - sh
                        labels.append(f"等高 {stag}")
                        break

        return QtCore.QRect(l, t, max(36, rgt - l), max(30, b - t)), guides, " · ".join(labels[:2])

    # ------------------------------------------------------------------
    # Zero-Lag 1000 FPS Draw.io Selection, Dragging & Arrow Nudging
    # ------------------------------------------------------------------
    def _on_press(self, event: Any) -> None:
        if self._spec is None or event.button != 1 or self._toolbar_active() or event.x is None or event.y is None:
            return
        self.canvas.setFocus()

        # Double-click on ANY text element opens instant inline text editor!
        if getattr(event, "dblclick", False):
            txt_hit = self._hit_test_text_element(event)
            if txt_hit is not None:
                self.edit_text_element(txt_hit[0], txt_hit[1], txt_hit[2])
                return

        hit = self._hit_test_draggable(event)
        if hit is None:
            # Clicking inside a subplot (not on a curve/refline) selects the subplot with draw.io 8 handles & enables free drag!
            if event.inaxes in self._handles.axes_to_index:
                ax_idx = self._handles.axes_to_index[event.inaxes]
                if self._is_over_curve_or_refline(event):
                    self.clear_selection()
                    return
                already_selected = self._selected == ("axes", ax_idx)
                self._selected = ("axes", ax_idx)
                self._refresh_selection_overlay()
                self.selection_changed.emit(ax_idx, -1)
                self.element_selected.emit("axes", ax_idx, -1)
                if not already_selected:
                    # First click selects & shows 8 handles; user can immediately nudge with arrows or drag on next/continued motion!
                    hit = ("subplot_move", ax_idx, "")
                else:
                    hit = ("subplot_move", ax_idx, "")
            else:
                self.clear_selection()
                return

        kind, target, handle = hit
        art = self._get_artist_for_drag(kind, target)
        if art is None:
            return

        # Record draw.io active selection immediately (blue frame + 8 handles for axes/inset)
        sel_kind = "axes" if kind in {"subplot_move", "subplot_resize"} else ("inset" if kind == "inset_resize" else kind)
        self._selected = (sel_kind, target)
        self._refresh_selection_overlay()

        # Notify Inspector selection immediately (zero draw!)
        if sel_kind in {"annotation", "inset"} and isinstance(target, tuple):
            self.element_selected.emit(sel_kind, target[0], target[1])
        elif sel_kind in {"suptitle", "global_legend"}:
            self.element_selected.emit("suptitle" if sel_kind == "suptitle" else "style", 0, -1)
        elif sel_kind == "axes":
            self.element_selected.emit("axes", int(target), -1)
        else:
            self.element_selected.emit(sel_kind, int(target), -1)

        renderer = self.canvas.get_renderer()
        try:
            bbox = art.bbox if kind in {"inset", "inset_resize", "subplot_move", "subplot_resize"} else art.get_window_extent(renderer=renderer)
        except Exception:
            return

        qt_rect = self._mpl_bbox_to_qt_rect(bbox)
        orig_data: Any = None

        if kind == "annotation":
            ax_idx, ann_idx = target
            ax = self._handles.axes_map[ax_idx]
            ann_spec = self._spec.axes[ax_idx].annotations[ann_idx]
            orig_px = (
                ax.transAxes.transform(ann_spec.xytext or ann_spec.xy)
                if ann_spec.coords == "axes"
                else ax.transData.transform(ann_spec.xytext or ann_spec.xy)
            )
            orig_data = (float(orig_px[0]), float(orig_px[1]))
        elif kind == "panel_label":
            ax = self._handles.axes_map[target]
            orig_px = ax.transAxes.transform(self._spec.axes[target].panel_label_pos)
            orig_data = (float(orig_px[0]), float(orig_px[1]))
        elif kind in {"title", "xlabel", "ylabel", "ylabel_right"}:
            # EXACT display-pixel position of artist's real anchor (0.00 px jump!)
            ax_owner = self._handles.right_axes_map[target] if kind == "ylabel_right" else self._handles.axes_map[target]
            px0 = art.get_transform().transform(art.get_position())
            orig_ax_f = ax_owner.transAxes.inverted().transform(px0)
            orig_data = (float(px0[0]), float(px0[1]), float(orig_ax_f[0]), float(orig_ax_f[1]))
        elif kind == "suptitle":
            px0 = art.get_transform().transform(art.get_position())
            orig_data = (float(px0[0]), float(px0[1]))
        elif kind == "legend":
            ax = self._handles.axes_map[target]
            ax_bb = ax.bbox
            if ax_bb.width <= 0 or ax_bb.height <= 0:
                return
            orig_data = ((bbox.x0 - ax_bb.x0) / ax_bb.width, (bbox.y0 - ax_bb.y0) / ax_bb.height, ax_bb.width, ax_bb.height)
        elif kind == "global_legend":
            fb = self.figure.bbox
            if fb.width <= 0 or fb.height <= 0:
                return
            orig_data = (bbox.x0 / fb.width, bbox.y0 / fb.height, fb.width, fb.height)
        elif kind in {"inset", "inset_resize"}:
            ax_idx, ins_idx = target
            ins = self._spec.axes[ax_idx].insets[ins_idx]
            pb = self._handles.axes_map[ax_idx].bbox
            if pb.width <= 0 or pb.height <= 0:
                return
            orig_data = (ins.bounds, pb.width, pb.height)
        elif kind in {"subplot_move", "subplot_resize"}:
            ax = self._handles.axes_map[target]
            fb = self.figure.bbox
            if fb.width <= 0 or fb.height <= 0:
                return
            orig_data = (tuple(float(v) for v in ax.get_position().bounds), fb.width, fb.height)

        # ZERO canvas.draw() here! Instant < 0.2ms press!
        self._drag_kind = kind
        self._drag_target = target
        self._drag_resize_handle = handle or "se"
        self._drag_start_px = (float(event.x), float(event.y))
        self._drag_orig_data = orig_data
        self._drag_qt_rect = qt_rect
        self._drag_snapped_dx = 0.0
        self._drag_snapped_dy = 0.0
        self._drag_snap_targets = {}
        self._drag_started = False
        if kind in {"subplot_resize", "inset_resize"}:
            self._set_cursor_state(self._cursor_for_handle(self._drag_resize_handle))
        elif kind == "subplot_move":
            self._set_cursor_state("size_all")
        else:
            self._set_cursor_state("closed_hand")

    def _on_motion(self, event: Any) -> None:
        if self._spec is None or event.x is None or event.y is None:
            return

        if self._drag_kind is None:
            if self._toolbar_active():
                return
            now = time.perf_counter()
            if now - self._last_hover_ts < 0.035:
                return
            self._last_hover_ts = now
            h_hit = self._hit_test_active_resize_handle(event)
            if h_hit is not None:
                self._set_cursor_state(self._cursor_for_handle(h_hit[2]))
                return
            sub_hit = self._hit_test_subplot_handle(event, require_mode_or_alt=True)
            if sub_hit is not None:
                self._set_cursor_state(self._cursor_for_handle(sub_hit[2]) if sub_hit[0] == "subplot_resize" else "size_all")
                return
            if self._hit_test_subplot_border(event) is not None:
                self._set_cursor_state("size_all")
                return
            if self._hit_test_draggable(event) is not None:
                self._set_cursor_state("open_hand")
                return
            self._set_cursor_state("pointing" if self._is_over_curve_or_refline(event) else "arrow")
            return

        dx = float(event.x) - self._drag_start_px[0]
        dy = float(event.y) - self._drag_start_px[1]
        if not self._drag_started:
            if dx * dx + dy * dy <= 4.0:
                return
            self._drag_started = True
            self._sync_overlay_geometry()
            self._drag_snap_targets = self._collect_snap_targets(self._drag_kind, self._drag_target) if self._smart_guides_enabled else {}
            x0, y0, w, h = self._drag_qt_rect
            if self._drag_kind in {"subplot_move", "subplot_resize", "inset", "inset_resize"}:
                self._overlay.drag_pixmap = None
                self._overlay.drag_label = (
                    "缩放子图" if self._drag_kind == "subplot_resize" else (
                        "移动子图" if self._drag_kind == "subplot_move" else (
                            "缩放放大框" if self._drag_kind == "inset_resize" else "移动放大框"
                        )
                    )
                )
            else:
                snap = self.grab_snapshot_pixmap()
                if snap is not None and not snap.isNull():
                    crop = snap.copy(x0, y0, min(w, snap.width() - x0), min(h, snap.height() - y0))
                    self._overlay.drag_pixmap = crop
                    self._overlay.drag_label = ""
                else:
                    self._overlay.drag_pixmap = None
                    self._overlay.drag_label = "拖动中"

        # Shift temporarily disables magnetic snap for 100% free sub-pixel placement!
        shift_mod = getattr(QtCore.Qt, "KeyboardModifier", QtCore.Qt).ShiftModifier
        allow_snap = self._smart_guides_enabled and not bool(QtWidgets.QApplication.keyboardModifiers() & shift_mod)

        x0, y0, w, h = self._drag_qt_rect
        if self._drag_kind in {"subplot_resize", "inset_resize"}:
            hd = self._drag_resize_handle
            x1, y1 = x0 + w, y0 + h
            nl, nt, nr, nb = x0, y0, x1, y1
            if "w" in hd:
                nl = min(nr - 36, int(round(x0 + dx)))
            if "e" in hd:
                nr = max(nl + 36, int(round(x1 + dx)))
            if "n" in hd:
                nt = min(nb - 30, int(round(y0 - dy)))
            if "s" in hd:
                nb = max(nt + 30, int(round(y1 - dy)))
            raw_r = QtCore.QRect(nl, nt, max(36, nr - nl), max(30, nb - nt))
            snapped_r, guides, snap_lbl = self._compute_snap_resize(raw_r, hd, self._drag_snap_targets, allow_snap)
            self._drag_snapped_dx = float((snapped_r.left() - x0) if "w" in hd else ((snapped_r.right() - x1) if "e" in hd else 0.0))
            self._drag_snapped_dy = float((y0 - snapped_r.top()) if "n" in hd else ((y1 - snapped_r.bottom()) if "s" in hd else 0.0))
            self._overlay.drag_rect = snapped_r
            self._overlay.guides = guides
            info = f"{snapped_r.width()}×{snapped_r.height()}px" + (f" · {snap_lbl}" if snap_lbl else "")
            self._overlay.badge_text = info
            self._overlay.badge_pos = (snapped_r.left(), max(4, snapped_r.top() - 24))
        else:
            raw_r = QtCore.QRect(int(round(x0 + dx)), int(round(y0 - dy)), w, h)
            snapped_r, corr_x, corr_y, guides, snap_lbl = self._compute_snap_move(raw_r, self._drag_snap_targets, allow_snap)
            self._drag_snapped_dx = dx + corr_x
            self._drag_snapped_dy = dy - corr_y
            self._overlay.drag_rect = snapped_r
            self._overlay.guides = guides
            info = f"Δ({self._drag_snapped_dx:+.0f}, {self._drag_snapped_dy:+.0f})px" + (f" · {snap_lbl}" if snap_lbl else "")
            self._overlay.badge_text = info
            self._overlay.badge_pos = (snapped_r.left(), max(4, snapped_r.top() - 24))

        # Native Qt atomic overlay repaint: < 0.2 ms/frame (1000+ FPS, ZERO Matplotlib lag!)
        self._overlay.update()

    def _on_release(self, event: Any) -> None:
        if self._drag_kind is None or self._spec is None:
            return
        raw_dx = (float(event.x) - self._drag_start_px[0]) if event.x is not None else 0.0
        raw_dy = (float(event.y) - self._drag_start_px[1]) if event.y is not None else 0.0
        moved = self._drag_started and ((raw_dx * raw_dx + raw_dy * raw_dy) > 4.0)
        dx = self._drag_snapped_dx if moved else 0.0
        dy = self._drag_snapped_dy if moved else 0.0

        kind, target, orig, handle = self._drag_kind, self._drag_target, self._drag_orig_data, self._drag_resize_handle
        self._drag_kind = self._drag_target = self._drag_orig_data = None
        self._drag_snap_targets = {}
        self._drag_started = False
        self._overlay.clear_drag_visuals()
        self._set_cursor_state("size_all" if self._subplot_layout_mode else "arrow")

        if not moved:
            self._refresh_selection_overlay()
            return

        self._commit_drag_result(kind, target, orig, dx, dy, handle=handle)

    def _snapshot_all_manual_rects(self) -> None:
        """Freeze all sibling subplots' current figure-fraction positions before adjusting one subplot."""
        assert self._spec is not None
        for idx, ax_spec in enumerate(self._spec.axes):
            if ax_spec.manual_rect is None and idx in self._handles.axes_map:
                b = self._handles.axes_map[idx].get_position().bounds
                ax_spec.manual_rect = (round(float(b[0]), 4), round(float(b[1]), 4), round(float(b[2]), 4), round(float(b[3]), 4))

    def _commit_drag_result(
        self,
        kind: str,
        target: Any,
        orig: Any,
        dx: float,
        dy: float,
        handle: str = "se",
        emit_mutation: bool = True,
    ) -> str:
        assert self._spec is not None
        try:
            self.figure.set_layout_engine(None)
        except Exception:
            pass
        self._invalidate_chrome_bg()
        msg = ""

        if kind == "annotation":
            ax_idx, ann_idx = target
            ax = self._handles.axes_map[ax_idx]
            ann_artist = self._handles.annotation_map[(ax_idx, ann_idx)]
            ann_spec = self._spec.axes[ax_idx].annotations[ann_idx]
            ox, oy = orig
            inv = ax.transAxes.inverted() if ann_spec.coords == "axes" else ax.transData.inverted()
            nx, ny = inv.transform((ox + dx, oy + dy))
            val = (round(float(nx), 4), round(float(ny), 4))
            if ann_spec.arrow and ann_spec.xytext is not None:
                ann_spec.xytext = val
            else:
                ann_spec.xy = val
                if ann_spec.xytext is not None:
                    ann_spec.xytext = val
            ann_artist.set_position(val)
            self.canvas.draw()
            msg = f"移动标注至 ({val[0]:.3g}, {val[1]:.3g})"

        elif kind == "panel_label":
            ax_idx = int(target)
            ax = self._handles.axes_map[ax_idx]
            pt_artist = self._handles.panel_label_map[ax_idx]
            ox, oy = orig
            nx, ny = ax.transAxes.inverted().transform((ox + dx, oy + dy))
            val = (round(float(nx), 4), round(float(ny), 4))
            self._spec.axes[ax_idx].panel_label_pos = val
            pt_artist.set_position(val)
            self.canvas.draw()
            msg = f"移动子图标号至 ({val[0]:.3f}, {val[1]:.3f})"

        elif kind in {"title", "xlabel", "ylabel", "ylabel_right"}:
            ax_idx = int(target)
            ax_owner = self._handles.right_axes_map[ax_idx] if kind == "ylabel_right" else self._handles.axes_map[ax_idx]
            cx, cy = float(orig[0]), float(orig[1])
            nx, ny = ax_owner.transAxes.inverted().transform((cx + dx, cy + dy))
            val = (round(float(nx), 4), round(float(ny), 4))
            ax_spec = self._spec.axes[ax_idx]
            if kind == "title":
                ax_spec.title_pos = val
                ax_owner._autotitlepos = False  # type: ignore[attr-defined]
                ax_owner.title.set_transform(ax_owner.transAxes)
                ax_owner.title.set_position(val)
            elif kind == "xlabel":
                ax_spec.xlabel_pos = val
                ax_owner.xaxis.set_label_coords(val[0], val[1])
            elif kind == "ylabel":
                ax_spec.ylabel_pos = val
                ax_owner.yaxis.set_label_coords(val[0], val[1])
            elif kind == "ylabel_right":
                ax_spec.ylabel_right_pos = val
                ax_owner.yaxis.set_label_coords(val[0], val[1])
            self.canvas.draw()
            msg = f"移动 {kind} 至 ({val[0]:.3f}, {val[1]:.3f})"

        elif kind == "suptitle":
            cx, cy = float(orig[0]), float(orig[1])
            nx, ny = self.figure.transFigure.inverted().transform((cx + dx, cy + dy))
            val = (round(max(0.01, min(0.99, float(nx))), 4), round(max(0.01, min(0.995, float(ny))), 4))
            self._spec.layout.suptitle_pos = val
            if self._handles.suptitle_artist is not None:
                self._handles.suptitle_artist.set_position(val)
            self.canvas.draw()
            msg = f"移动总标题至 ({val[0]:.3f}, {val[1]:.3f})"

        elif kind == "legend":
            ax_idx = int(target)
            ax = self._handles.axes_map[ax_idx]
            leg = self._handles.legend_map[ax_idx]
            x0, y0, aw, ah = orig
            nx = round(max(-0.35, min(1.25, x0 + dx / aw)), 4)
            ny = round(max(-0.35, min(1.25, y0 + dy / ah)), 4)
            self._spec.axes[ax_idx].legend.loc = "lower left"
            self._spec.axes[ax_idx].legend.bbox_to_anchor = (nx, ny)
            leg.set_bbox_to_anchor((nx, ny), transform=ax.transAxes)
            leg._loc = 3
            self.canvas.draw()
            msg = f"移动图例至 ({nx:.3f}, {ny:.3f})"

        elif kind == "global_legend":
            x0, y0, fw, fh = orig
            nx = round(max(0.0, min(0.96, x0 + dx / fw)), 4)
            ny = round(max(0.0, min(0.97, y0 + dy / fh)), 4)
            self._spec.layout.global_legend_anchor = (nx, ny)
            if self._handles.global_legend is not None:
                self._handles.global_legend.set_bbox_to_anchor((nx, ny), transform=self.figure.transFigure)
                self._handles.global_legend._loc = 3
            self.canvas.draw()
            msg = f"移动全局总图例至 ({nx:.3f}, {ny:.3f})"

        elif kind in {"inset", "inset_resize"}:
            ax_idx, ins_idx = target
            (bx, by, bw, bh), pw, ph = orig
            if kind == "inset":
                nx = round(max(0.01, min(0.99 - bw, bx + dx / pw)), 4)
                ny = round(max(0.01, min(0.99 - bh, by + dy / ph)), 4)
                new_b = (nx, ny, round(bw, 4), round(bh, 4))
                msg = f"移动局部放大图至 ({nx:.3f}, {ny:.3f})"
            else:
                left, bottom, right, top = bx, by, bx + bw, by + bh
                if "w" in handle:
                    left = max(0.01, min(right - 0.10, bx + dx / pw))
                if "e" in handle:
                    right = min(0.99, max(left + 0.10, bx + bw + dx / pw))
                if "s" in handle:
                    bottom = max(0.01, min(top - 0.10, by + dy / ph))
                if "n" in handle:
                    top = min(0.99, max(bottom + 0.10, by + bh + dy / ph))
                new_b = (round(left, 4), round(bottom, 4), round(right - left, 4), round(top - bottom, 4))
                msg = f"调整局部放大图大小为 {new_b[2]:.2f}×{new_b[3]:.2f}"
            self._spec.axes[ax_idx].insets[ins_idx].bounds = new_b
            self.render(self._spec, base_dir=self._base_dir, use_tex=False)

        elif kind in {"subplot_move", "subplot_resize"}:
            ax_idx = int(target)
            (ol, ob, ow, oh), fw, fh = orig
            self._snapshot_all_manual_rects()
            if kind == "subplot_move":
                nl = round(max(0.01, min(max(0.01, 0.995 - ow), ol + dx / fw)), 4)
                nb = round(max(0.01, min(max(0.01, 0.995 - oh), ob + dy / fh)), 4)
                new_rect = (nl, nb, round(ow, 4), round(oh, 4))
                msg = f"移动子图 {self._spec.axes[ax_idx].id} 至 ({nl:.3f}, {nb:.3f})"
            else:
                left, bottom, right, top = ol, ob, ol + ow, ob + oh
                if "w" in handle:
                    left = max(0.01, min(right - 0.08, ol + dx / fw))
                if "e" in handle:
                    right = min(0.995, max(left + 0.08, ol + ow + dx / fw))
                if "s" in handle:
                    bottom = max(0.01, min(top - 0.08, ob + dy / fh))
                if "n" in handle:
                    top = min(0.995, max(bottom + 0.08, ob + oh + dy / fh))
                new_rect = (round(left, 4), round(bottom, 4), round(right - left, 4), round(top - bottom, 4))
                msg = f"调整子图 {self._spec.axes[ax_idx].id} 大小为 {new_rect[2]:.2f}×{new_rect[3]:.2f}"
            self._spec.axes[ax_idx].manual_rect = new_rect
            ax = self._handles.axes_map[ax_idx]
            ax.set_position(list(new_rect))
            if ax_idx in self._handles.right_axes_map:
                self._handles.right_axes_map[ax_idx].set_position(list(new_rect))
            self.canvas.draw()

        self._refresh_selection_overlay()
        if self._interactive:
            self._prewarm_timer.start()
        if emit_mutation and msg:
            self.spec_mutated.emit(msg)
        return msg

    def nudge_selected(self, dx_px: float, dy_px: float) -> bool:
        """Draw.io-style pixel-exact arrow-key nudging for ANY selected element (text, legend, annotation, inset, or subplot)."""
        if self._spec is None or self._selected is None:
            return False
        sel_kind, target = self._selected
        drag_kind = "subplot_move" if sel_kind == "axes" else sel_kind
        art = self._get_artist_for_drag(drag_kind, target)
        if art is None:
            return False

        renderer = self.canvas.get_renderer()
        try:
            bbox = art.bbox if sel_kind in {"axes", "inset"} else art.get_window_extent(renderer=renderer)
        except Exception:
            return False

        orig: Any = None
        if sel_kind == "annotation":
            ax_idx, ann_idx = target
            ax = self._handles.axes_map[ax_idx]
            ann_spec = self._spec.axes[ax_idx].annotations[ann_idx]
            px0 = (
                ax.transAxes.transform(ann_spec.xytext or ann_spec.xy)
                if ann_spec.coords == "axes"
                else ax.transData.transform(ann_spec.xytext or ann_spec.xy)
            )
            orig = (float(px0[0]), float(px0[1]))
        elif sel_kind == "panel_label":
            ax = self._handles.axes_map[target]
            px0 = ax.transAxes.transform(self._spec.axes[target].panel_label_pos)
            orig = (float(px0[0]), float(px0[1]))
        elif sel_kind in {"title", "xlabel", "ylabel", "ylabel_right"}:
            px0 = art.get_transform().transform(art.get_position())
            orig = (float(px0[0]), float(px0[1]))
        elif sel_kind == "suptitle":
            px0 = art.get_transform().transform(art.get_position())
            orig = (float(px0[0]), float(px0[1]))
        elif sel_kind == "legend":
            ax = self._handles.axes_map[target]
            ab = ax.bbox
            if ab.width <= 0 or ab.height <= 0:
                return False
            orig = ((bbox.x0 - ab.x0) / ab.width, (bbox.y0 - ab.y0) / ab.height, ab.width, ab.height)
        elif sel_kind == "global_legend":
            fb = self.figure.bbox
            if fb.width <= 0 or fb.height <= 0:
                return False
            orig = (bbox.x0 / fb.width, bbox.y0 / fb.height, fb.width, fb.height)
        elif sel_kind == "inset":
            ax_idx, ins_idx = target
            ins = self._spec.axes[ax_idx].insets[ins_idx]
            pb = self._handles.axes_map[ax_idx].bbox
            if pb.width <= 0 or pb.height <= 0:
                return False
            orig = (ins.bounds, pb.width, pb.height)
        elif sel_kind == "axes":
            ax = self._handles.axes_map[target]
            fb = self.figure.bbox
            if fb.width <= 0 or fb.height <= 0:
                return False
            orig = (tuple(float(v) for v in ax.get_position().bounds), fb.width, fb.height)
        else:
            return False

        msg = self._commit_drag_result(drag_kind, target, orig, dx_px, dy_px, emit_mutation=False)
        self._refresh_selection_overlay(badge_text=f"微调 ({dx_px:+.0f}, {dy_px:+.0f})px")
        self._nudge_pending_msg = msg or f"方向键微调 {sel_kind}"
        self._nudge_commit_timer.start()
        return True

    def _flush_nudge_commit(self) -> None:
        msg = self._nudge_pending_msg
        self._nudge_pending_msg = ""
        self._overlay.badge_text = ""
        self._overlay.update()
        if msg:
            self.spec_mutated.emit(msg)


class BeforeAfterCompareWidget(QtWidgets.QWidget):
    """Unified sleek 38px Studio Canvas Bar + instant pixmap Before vs live After paper artboards."""

    accept_requested = Signal()
    revert_requested = Signal()
    compare_toggled = Signal(bool)

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.diff_bar = QtWidgets.QFrame()
        self.diff_bar.setStyleSheet("QFrame { background: #FFFFFF; border-bottom: 1px solid #E2E8F0; }")
        bar_lay = QtWidgets.QHBoxLayout(self.diff_bar)
        bar_lay.setContentsMargins(10, 5, 10, 5)
        bar_lay.setSpacing(5)

        self.integrity_lbl = QtWidgets.QLabel("● 基准已同步")
        self.integrity_lbl.setMinimumWidth(40)
        ign = QtWidgets.QSizePolicy.Policy.Ignored if hasattr(QtWidgets.QSizePolicy, "Policy") else QtWidgets.QSizePolicy.Ignored
        pref = QtWidgets.QSizePolicy.Policy.Preferred if hasattr(QtWidgets.QSizePolicy, "Policy") else QtWidgets.QSizePolicy.Preferred
        self.integrity_lbl.setSizePolicy(ign, pref)
        self.integrity_lbl.setStyleSheet("color: #475569; font-weight: 500; font-size: 11px; border: none;")
        bar_lay.addWidget(self.integrity_lbl, 1)

        self.btn_layout_mode = QtWidgets.QPushButton("调子图")
        self.btn_layout_mode.setObjectName("ghostBtn")
        self.btn_layout_mode.setCheckable(True)
        self.btn_layout_mode.setToolTip("开启后点选任意子图即可自由拖动或拖 8 个控制点缩放（平时直接点子图空白区/边框或按住 Alt+拖 也可调，选中后支持方向键微调）")
        bar_lay.addWidget(self.btn_layout_mode)

        self.btn_guides = QtWidgets.QPushButton("参考线")
        self.btn_guides.setObjectName("ghostBtn")
        self.btn_guides.setCheckable(True)
        self.btn_guides.setChecked(True)
        self.btn_guides.setToolTip("draw.io 动态对齐参考线（无网格自由定位，靠近画布中心或兄弟元素边缘自动出现磁吸参考线；拖动时按住 Shift 可临时关闭磁吸）")
        bar_lay.addWidget(self.btn_guides)

        self.btn_pan = QtWidgets.QPushButton("平移")
        self.btn_pan.setObjectName("ghostBtn")
        self.btn_pan.setCheckable(True)
        self.btn_pan.setToolTip("平移视图")
        bar_lay.addWidget(self.btn_pan)

        self.btn_zoom = QtWidgets.QPushButton("框选")
        self.btn_zoom.setObjectName("ghostBtn")
        self.btn_zoom.setCheckable(True)
        self.btn_zoom.setToolTip("框选放大局部区域")
        bar_lay.addWidget(self.btn_zoom)

        self.btn_reset_view = QtWidgets.QPushButton("重置")
        self.btn_reset_view.setObjectName("ghostBtn")
        self.btn_reset_view.setToolTip("恢复原始视角")
        bar_lay.addWidget(self.btn_reset_view)

        self.btn_rebalance = QtWidgets.QPushButton("防重叠")
        self.btn_rebalance.setObjectName("ghostBtn")
        self.btn_rebalance.setToolTip("按当前字号重新计算 constrained_layout 边距")
        bar_lay.addWidget(self.btn_rebalance)

        # Free Continuous Zoom Cluster (25% - 400%)
        self.btn_zoom_out = QtWidgets.QPushButton("−")
        self.btn_zoom_out.setObjectName("ghostBtn")
        self.btn_zoom_out.setFixedWidth(24)
        self.btn_zoom_out.setToolTip("缩小画布 (Ctrl+- 或 Ctrl+滚轮)")
        bar_lay.addWidget(self.btn_zoom_out)

        self.zoom_combo = QtWidgets.QComboBox()
        self.zoom_combo.setFixedWidth(74)
        for lbl, val in [
            ("适应", None),
            ("50%", 0.5),
            ("75%", 0.75),
            ("100%", 1.0),
            ("125%", 1.25),
            ("150%", 1.5),
            ("200%", 2.0),
            ("300%", 3.0),
            ("400%", 4.0),
        ]:
            self.zoom_combo.addItem(lbl, val)
        self.zoom_combo.setCurrentIndex(0)
        self.zoom_combo.setToolTip("自由缩放画布 (25%–400%，不改变导出尺寸)")
        bar_lay.addWidget(self.zoom_combo)

        self.btn_zoom_in = QtWidgets.QPushButton("+")
        self.btn_zoom_in.setObjectName("ghostBtn")
        self.btn_zoom_in.setFixedWidth(24)
        self.btn_zoom_in.setToolTip("放大画布 (Ctrl++ 或 Ctrl+滚轮)")
        bar_lay.addWidget(self.btn_zoom_in)

        sep = QtWidgets.QFrame()
        sep.setFrameShape(QtWidgets.QFrame.VLine)
        sep.setStyleSheet("color: #E2E8F0;")
        bar_lay.addWidget(sep)

        self.btn_compare = QtWidgets.QPushButton("⇄ 对比")
        self.btn_compare.setCheckable(True)
        self.btn_compare.toggled.connect(self._on_compare_toggled)
        bar_lay.addWidget(self.btn_compare)

        self.btn_accept = QtWidgets.QPushButton("采纳覆盖")
        self.btn_accept.setObjectName("acceptBtn")
        self.btn_accept.clicked.connect(self.accept_requested.emit)
        bar_lay.addWidget(self.btn_accept)

        self.btn_revert = QtWidgets.QPushButton("放弃还原")
        self.btn_revert.setObjectName("revertBtn")
        self.btn_revert.clicked.connect(self.revert_requested.emit)
        bar_lay.addWidget(self.btn_revert)

        lay.addWidget(self.diff_bar)

        self.splitter = QtWidgets.QSplitter(qt_horiz())
        self.before_canvas = BeforeSnapshotView(header_text="改前基准版 (Before — 已锁定)")
        self.after_canvas = InteractivePlotCanvas(interactive=True, header_text="实时编辑版 (After — 直拖文字/图例/子图 · 双击改字)")
        self.splitter.addWidget(self.before_canvas)
        self.splitter.addWidget(self.after_canvas)
        self.splitter.setSizes([420, 560])
        self.before_canvas.setVisible(False)
        if self.after_canvas.header_lbl:
            self.after_canvas.header_lbl.setVisible(False)
        lay.addWidget(self.splitter, 1)

        # Connect viewport & zoom actions
        self.btn_layout_mode.toggled.connect(self._on_layout_mode_toggled)
        self.btn_guides.toggled.connect(self.after_canvas.set_smart_guides_enabled)
        self.btn_pan.clicked.connect(self._on_pan_clicked)
        self.btn_zoom.clicked.connect(self._on_zoom_clicked)
        self.btn_reset_view.clicked.connect(self.after_canvas.reset_view)
        self.btn_rebalance.clicked.connect(self.after_canvas.rebalance_layout)
        self.btn_zoom_out.clicked.connect(lambda: self.after_canvas.step_smooth_zoom(-1))
        self.btn_zoom_in.clicked.connect(lambda: self.after_canvas.step_smooth_zoom(1))
        self.zoom_combo.currentIndexChanged.connect(self._on_zoom_changed)
        self.after_canvas.zoom_changed.connect(self._on_smooth_zoom_updated)
        self.before_canvas.ctrl_wheel_zoom.connect(self.after_canvas.step_smooth_zoom)

    def _on_layout_mode_toggled(self, checked: bool) -> None:
        self.after_canvas.set_subplot_layout_mode(checked)
        if checked:
            if self.btn_pan.isChecked():
                self.btn_pan.click()
            if self.btn_zoom.isChecked():
                self.btn_zoom.click()

    def _on_smooth_zoom_updated(self, zoom_val: float) -> None:
        self.before_canvas.set_zoom(zoom_val)
        pct = f"{int(round(zoom_val * 100))}%"
        self.zoom_combo.blockSignals(True)
        idx = self.zoom_combo.findText(pct)
        if idx >= 0:
            self.zoom_combo.setCurrentIndex(idx)
        else:
            self.zoom_combo.setItemText(0, f"{pct}")
            self.zoom_combo.setCurrentIndex(0)
        self.zoom_combo.blockSignals(False)

    def _on_pan_clicked(self) -> None:
        active = self.after_canvas.toggle_pan()
        self.btn_pan.setChecked(active)
        if active:
            self.btn_zoom.setChecked(False)
            self.btn_layout_mode.setChecked(False)

    def _on_zoom_clicked(self) -> None:
        active = self.after_canvas.toggle_zoom_box()
        self.btn_zoom.setChecked(active)
        if active:
            self.btn_pan.setChecked(False)
            self.btn_layout_mode.setChecked(False)

    def _on_zoom_changed(self) -> None:
        raw = self.zoom_combo.currentData()
        if raw is None:
            self.zoom_combo.blockSignals(True)
            self.zoom_combo.setItemText(0, "适应")
            self.zoom_combo.blockSignals(False)
        z = None if raw is None else float(raw)
        self.after_canvas.set_zoom(z)
        self.before_canvas.set_zoom(z)

    @property
    def is_compare_mode(self) -> bool:
        return self.btn_compare.isChecked()

    def _on_compare_toggled(self, checked: bool) -> None:
        self.before_canvas.setVisible(checked)
        if self.after_canvas.header_lbl:
            self.after_canvas.header_lbl.setVisible(checked)
        self.compare_toggled.emit(checked)

    def set_ui_language(self, lang: str) -> None:
        """Switch canvas action bar labels between Chinese ('zh') and English ('en')."""
        if lang == "en":
            self.btn_layout_mode.setText("Layout")
            self.btn_guides.setText("Guides")
            self.btn_pan.setText("Pan")
            self.btn_zoom.setText("Zoom")
            self.btn_reset_view.setText("Reset")
            self.btn_rebalance.setText("Reflow")
            self.btn_compare.setText("⇄ Diff")
            self.btn_accept.setText("Accept")
            self.btn_revert.setText("Revert")
            self.zoom_combo.setItemText(0, "Fit")
        else:
            self.btn_layout_mode.setText("调子图")
            self.btn_guides.setText("参考线")
            self.btn_pan.setText("平移")
            self.btn_zoom.setText("框选")
            self.btn_reset_view.setText("重置")
            self.btn_rebalance.setText("防重叠")
            self.btn_compare.setText("⇄ 对比")
            self.btn_accept.setText("采纳覆盖")
            self.btn_revert.setText("放弃还原")
            self.zoom_combo.setItemText(0, "适应")

    def set_compare_mode(self, enabled: bool) -> None:
        self.btn_compare.setChecked(enabled)

    def update_diff_status(self, has_changes: bool, diff: IntegrityDiff) -> None:
        self.btn_accept.setEnabled(has_changes)
        self.btn_revert.setEnabled(has_changes)

        if not has_changes:
            self.diff_bar.setStyleSheet("QFrame { background: #FFFFFF; border-bottom: 1px solid #E2E8F0; }")
            self.integrity_lbl.setStyleSheet("color: #64748B; font-weight: 500; font-size: 11px; border: none;")
            self.integrity_lbl.setText(f"● 基准已同步 · {diff.headline}")
            self.integrity_lbl.setToolTip("")
            return

        if diff.status == "unchanged":
            self.diff_bar.setStyleSheet("QFrame { background: #F0FDF4; border-bottom: 1px solid #BBF7D0; }")
            self.integrity_lbl.setStyleSheet("color: #047857; font-weight: 600; font-size: 11px; border: none;")
            self.integrity_lbl.setText(f"● 未保存修改 · {diff.headline}")
        elif diff.status == "warning":
            self.diff_bar.setStyleSheet("QFrame { background: #FFFBEB; border-bottom: 1px solid #FDE68A; }")
            self.integrity_lbl.setStyleSheet("color: #B45309; font-weight: 600; font-size: 11px; border: none;")
            self.integrity_lbl.setText(f"● 未保存修改 · {diff.headline}")
        else:
            self.diff_bar.setStyleSheet("QFrame { background: #FEF2F2; border-bottom: 1px solid #FECACA; }")
            self.integrity_lbl.setStyleSheet("color: #B91C1C; font-weight: 600; font-size: 11px; border: none;")
            self.integrity_lbl.setText(f"● {diff.headline}")

        tip_lines = list(diff.changes) + [f"[{w.severity.upper()}] {w.location}: {w.message}" for w in diff.warnings]
        self.integrity_lbl.setToolTip("\n".join(tip_lines))


class ScriptPreviewWidget(QtWidgets.QWidget):
    """Scheme B hosted preview & Before/After visual comparison for bespoke Matplotlib .py scripts."""

    def __init__(self, script_path: Path, parent: Optional[QtWidgets.QWidget] = None):
        super().__init__(parent)
        self.script_path = script_path.resolve()
        self._baseline_img: Optional[Path] = None
        self._current_img: Optional[Path] = None
        self._last_mtime: float = 0.0

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        top_bar = QtWidgets.QFrame()
        top_bar.setStyleSheet("QFrame { background: #FFFFFF; border-bottom: 1px solid #E2E8F0; }")
        top = QtWidgets.QHBoxLayout(top_bar)
        top.setContentsMargins(10, 6, 10, 6)
        top.addWidget(QtWidgets.QLabel(f"脚本托管：{self.script_path.name}"))

        self.theme_combo = QtWidgets.QComboBox()
        for key in THEME_DESCRIPTIONS:
            self.theme_combo.addItem(key, key)
        self.theme_combo.currentIndexChanged.connect(self.reload_script)
        top.addWidget(QtWidgets.QLabel("注入主题:"))
        top.addWidget(self.theme_combo)

        self.chk_compare = QtWidgets.QCheckBox("左右对比")
        self.chk_compare.toggled.connect(self._toggle_compare)
        top.addWidget(self.chk_compare)

        btn_pin = QtWidgets.QPushButton("设为基准")
        btn_pin.clicked.connect(self.pin_baseline)
        top.addWidget(btn_pin)

        btn_reload = QtWidgets.QPushButton("重新运行")
        btn_reload.clicked.connect(self.reload_script)
        top.addWidget(btn_reload)

        btn_exp = QtWidgets.QPushButton("导出 600 DPI")
        btn_exp.setObjectName("primaryBtn")
        btn_exp.clicked.connect(self.export_pdf)
        top.addWidget(btn_exp)
        top.addStretch(1)
        lay.addWidget(top_bar)

        self.status_lbl = QtWidgets.QLabel("就绪")
        self.status_lbl.setStyleSheet("background: #F8FAFC; color: #64748B; font-size: 11px; padding: 4px 10px; border-bottom: 1px solid #E2E8F0;")
        lay.addWidget(self.status_lbl)

        self.splitter = QtWidgets.QSplitter(qt_horiz())
        self.lbl_before = QtWidgets.QLabel("暂无基准图")
        self.lbl_before.setAlignment(qt_align_center())
        self.lbl_before.setStyleSheet("background: #ECEFF4;")
        self.lbl_before.setVisible(False)
        self.lbl_after = QtWidgets.QLabel("正在运行脚本渲染...")
        self.lbl_after.setAlignment(qt_align_center())
        self.lbl_after.setStyleSheet("background: #ECEFF4;")
        self.splitter.addWidget(self.lbl_before)
        self.splitter.addWidget(self.lbl_after)
        lay.addWidget(self.splitter, 1)

        self.reload_script(initial=True)

    def _toggle_compare(self, checked: bool) -> None:
        self.lbl_before.setVisible(checked)

    def _show_pixmap(self, lbl: QtWidgets.QLabel, img_path: Path) -> None:
        pm = QtGui.QPixmap(str(img_path))
        if not pm.isNull():
            lbl.setPixmap(pm.scaled(680, 520, qt_keep_aspect(), qt_smooth_transform()))

    def pin_baseline(self) -> None:
        if self._current_img and self._current_img.exists():
            dst = Path(tempfile.gettempdir()) / f"pubfig_script_base_{self.script_path.stem}.png"
            dst.write_bytes(self._current_img.read_bytes())
            self._baseline_img = dst
            self._show_pixmap(self.lbl_before, dst)
            self.status_lbl.setText("已锁定当前脚本输出为改前基准")

    def reload_script(self, initial: bool = False) -> None:
        theme = self.theme_combo.currentData() or "ieee_times"
        t0 = time.perf_counter()
        try:
            out = Path(tempfile.gettempdir()) / f"pubfig_script_cur_{self.script_path.stem}_{int(time.time()*1000)}.png"
            render_custom_script(self.script_path, output_path=out, style=get_theme_profile(theme, keep_times_font=True), dpi=180)
            self._current_img = out
            self._last_mtime = self.script_path.stat().st_mtime
            self._show_pixmap(self.lbl_after, out)
            if initial or self._baseline_img is None:
                self.pin_baseline()
            self.status_lbl.setText(f"渲染成功 ({(time.perf_counter()-t0)*1000:.0f} ms) · 注入主题: {theme}")
        except Exception as exc:
            self.lbl_after.setText(f"脚本运行报错：\n{exc}")
            self.status_lbl.setText("脚本运行失败")

    def poll_file_change(self) -> None:
        if not self.script_path.exists():
            return
        mt = self.script_path.stat().st_mtime
        if mt != self._last_mtime:
            self.reload_script()
            if not self.chk_compare.isChecked():
                self.chk_compare.setChecked(True)

    def export_pdf(self) -> None:
        theme = self.theme_combo.currentData() or "ieee_times"
        out_path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "导出 PDF", str(self.script_path.with_suffix(".pdf")), "PDF (*.pdf);;PNG (*.png)")
        if not out_path:
            return
        try:
            render_custom_script(self.script_path, output_path=Path(out_path), style=get_theme_profile(theme, keep_times_font=True), dpi=600)
            QtWidgets.QMessageBox.information(self, "导出成功", f"已导出至:\n{out_path}")
        except Exception as exc:
            QtWidgets.QMessageBox.critical(self, "导出失败", str(exc))
