"""Show a linked answer in Anki's native previewer without taking keyboard focus."""

from pathlib import Path
from typing import Optional

from anki.errors import NotFoundError
from anki.notes import NoteId
from aqt import mw
from aqt.browser.previewer import Previewer
from aqt.qt import (
    QApplication,
    QCheckBox,
    QCursor,
    QHBoxLayout,
    QIcon,
    QLabel,
    QPainter,
    QPen,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QToolButton,
)
from aqt.reviewer import Reviewer

from . import state
from .configuration import config
from .i18n import getTr
from .lifecycle import enable_immediate_profile_close
from .state import getWebFileLink


class HoverPreview(Previewer):
    def __init__(self, source, card, card_ids):
        self.source = source
        self._card = card
        self.card_ids = card_ids
        self.index = 0
        super().__init__(None, mw, self._clear_reference)
        flags = getattr(Qt, "WindowType", Qt)
        self.setWindowFlags(flags.Tool | flags.FramelessWindowHint | flags.WindowDoesNotAcceptFocus)
        attributes = getattr(Qt, "WidgetAttribute", Qt)
        self.setAttribute(attributes.WA_ShowWithoutActivating)
        self.setAttribute(attributes.WA_TranslucentBackground)
        enable_immediate_profile_close(self)
        self.leave_timer = QTimer(self)
        self.leave_timer.setSingleShot(True)
        self.leave_timer.timeout.connect(self.close_if_outside)

    def card(self):
        return self._card

    def card_changed(self):
        return False

    def open(self):
        # Skip Previewer.open's saved geometry and keep its rendering pipeline intact.
        self._create_gui()
        self.bbox.hide()
        # Keep the rectangular WebView inside the antialiased corners.
        self.vbox.setContentsMargins(4, 4, 4, 0)
        self.vbox.setSpacing(0)
        self._restore_side()
        self._add_toolbar()
        self._setup_web_view()
        pos = QCursor.pos()
        screen = QApplication.screenAt(pos) or QApplication.primaryScreen()
        bounds = screen.availableGeometry()
        width = min(440, bounds.width())
        height = min(380, bounds.height())
        x = min(pos.x() + 12, bounds.right() - width + 1)
        y = pos.y() + 16
        if y + height > bounds.bottom() + 1:
            y = pos.y() - height - 16
        self.setGeometry(max(bounds.left(), x), max(bounds.top(), y), width, height)
        self.render_card()
        self.show()

    def paintEvent(self, event):
        # A QRegion mask quantizes the outline to whole logical pixels.
        painter = QPainter(self)
        try:
            painter.setRenderHint(getattr(QPainter, "RenderHint", QPainter).Antialiasing)
            border = self.palette().windowText().color()
            border.setAlpha(48)
            painter.setPen(QPen(border, 1))
            painter.setBrush(self.palette().window())
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        finally:
            painter.end()

    def _add_toolbar(self):
        bar = QHBoxLayout()
        bar.setContentsMargins(4, 6, 4, 6)
        bar.setSpacing(4)
        theme = "dark" if self.palette().window().color().lightness() < 128 else "light"
        tint = "255,255,255" if theme == "dark" else "0,0,0"
        button_style = f"""
            QToolButton {{
                border: none; border-radius: 7px; padding: 0;
                background-color: rgba({tint}, 16);
            }}
            QToolButton:enabled:hover {{ background-color: rgba({tint}, 34); }}
            QToolButton:enabled:pressed {{ background-color: rgba({tint}, 54); }}
            QToolButton:disabled {{ background-color: transparent; }}
        """
        icons = Path(state.addon_path) / "web/dist/vendor/toolbar"

        def button(icon, label, action):
            item = QToolButton(self)
            item.setStyleSheet(button_style)
            item.setFixedSize(30, 30)
            item.setIconSize(QSize(17, 17))
            item.setIcon(QIcon(str(icons / f"{icon}-{theme}.svg")))
            item.setToolTip(getTr(label))
            item.setAccessibleName(getTr(label))
            item.clicked.connect(lambda checked=False: action())
            bar.addWidget(item)
            return item

        self.previous_button = button("chevron-left", "Previous card", lambda: self._move(-1))
        self.counter = QLabel(self)
        self.counter.setAlignment(getattr(Qt, "AlignmentFlag", Qt).AlignCenter)
        self.counter.setMinimumWidth(40)
        self.counter.setToolTip(getTr("Current card / total cards in this note"))
        bar.addWidget(self.counter)
        self.next_button = button("chevron-right", "Next card", lambda: self._move(1))
        bar.addSpacing(8)
        back_only = QCheckBox(getTr("Back side only"), self)
        back_only.setChecked(self._state == "answer")
        back_only.setToolTip(getTr("Uncheck to show the front of the card."))
        back_only.toggled.connect(self._set_back_only)
        bar.addWidget(back_only)
        bar.addStretch()
        button("pencil", "Edit note", lambda: self._launch(state.addon.openNoteInNewEditor, False))
        button("eye", "Open in previewer", lambda: self._launch(state.addon.openNoteInPreviewer))
        button("search", "Open in browser", lambda: self._launch(state.addon.openNoteInBrowser))
        bar.addSpacing(6)
        button("x", "Close preview", self.close)
        self.vbox.addLayout(bar)
        self._update_toolbar()

    def _update_toolbar(self):
        self.previous_button.setEnabled(self.index > 0)
        self.next_button.setEnabled(self.index + 1 < len(self.card_ids))
        self.counter.setText(f"{self.index + 1} / {len(self.card_ids)}")

    def _restore_side(self):
        self._show_both_sides = config.get("hoverPreviewBackOnly", True)
        self._state = "answer" if self._show_both_sides else "question"

    def _set_back_only(self, checked: bool):
        config["hoverPreviewBackOnly"] = checked
        mw.addonManager.writeConfig(__name__, config)
        self._restore_side()
        self.render_card()

    def _move(self, step):
        index = self.index + step
        if not 0 <= index < len(self.card_ids):
            return
        try:
            card = mw.col.get_card(self.card_ids[index])
        except NotFoundError:
            self.close()
            return
        card.autoplay = lambda: False
        self._card = card
        self.index = index
        self._update_toolbar()
        self.render_card()

    def _launch(self, action, use_card=True):
        card = self._card
        self.close()
        try:
            action(self.source, card.nid, **({"card_id": card.id} if use_card else {}))
        except NotFoundError:
            return

    def close_if_outside(self):
        if not self.frameGeometry().contains(QCursor.pos()):
            self.close()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.leave_timer.start(150)

    def _on_finished(self, result):
        # Never overwrite the regular preview window's saved geometry.
        if not self._open:
            return
        self.leave_timer.stop()
        if hasattr(self, "cancel_timer"):
            self.cancel_timer()
        self._on_close()

    def _clear_reference(self):
        global _preview
        if _preview is self:
            _preview = None


_preview: Optional[HoverPreview] = None


def inject_hover_preview(web_content, context):
    if not config.get("enableLinkHoverPreview") or isinstance(context, HoverPreview):
        return
    if isinstance(context, (Reviewer, Previewer)):
        web_content.head += f'<script src="{getWebFileLink("dist/hover-preview.js")}"></script>'


def close_hover_preview(context=None, *, delayed=False):
    if _preview is None or (context is not None and context is not _preview.source):
        return
    if delayed:
        _preview.leave_timer.start(180)
    else:
        _preview.close()


def show_hover_preview(context, nid: int):
    global _preview
    if not config.get("enableLinkHoverPreview") or not mw.col or isinstance(context, HoverPreview):
        return
    if not isinstance(context, (Reviewer, Previewer)):
        return
    close_hover_preview()
    try:
        note = mw.col.get_note(NoteId(nid))
        if hasattr(note, "card_ids"):
            ids = note.card_ids()
            card = mw.col.get_card(ids[0]) if ids else None
        else:
            cards = note.cards()
            ids = [item.id for item in cards]
            card = cards[0] if cards else None
    except NotFoundError:
        return
    if card is None:
        return
    # Only suppress autoplay on this freshly fetched card, not on the collection.
    card.autoplay = lambda: False
    _preview = HoverPreview(context, card, ids)
    try:
        _preview.open()
    except Exception:
        close_hover_preview()
        raise
