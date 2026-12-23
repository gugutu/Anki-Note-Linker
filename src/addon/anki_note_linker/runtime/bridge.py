"""Dispatch validated WebView commands to Anki services."""

from typing import Any

import aqt
from anki import notetypes_pb2
from anki.collection import SearchNode
from anki.notes import NoteId
from aqt.browser import Browser
from aqt.editor import Editor
from aqt.utils import tooltip

from ..core.bridge import BridgeAction, EditorAction, parse_bridge_command
from ..core.links import find_new_link_title
from .editor_windows import MyAddCards
from .hover_preview import close_hover_preview, show_hover_preview
from .i18n import getTr

try:
    from anki.models import StockNotetype
except ImportError:
    StockNotetype = None


class BridgeMixin:
    _canvas_hint_shown = False

    def handlePycmd(self, handled: tuple[bool, Any], message: str, context: Any):
        """Handle commands received from add-on WebViews."""

        def validateNid(nid):
            if len(aqt.mw.col.find_notes(f"nid:{nid}")) == 0:
                tooltip(getTr("The corresponding note does not exist"))
                return False
            return True

        command = parse_bridge_command(message)
        if command is None:
            return handled

        if command.action is BridgeAction.EDITOR_ACTION:
            editor = self._getEditorFromContext(context)
            if editor is None or editor.web is None:
                return handled
            if command.editor_action is EditorAction.INSERT_LINK_WITH_CLIPBOARD_ID:
                self.insertLinkWithClipboardID(editor, command.selected_text)
            elif command.editor_action is EditorAction.INSERT_NEW_LINK:
                self.insertNewLink(editor, command.selected_text)
            elif command.editor_action is EditorAction.INSERT_LINK_TEMPLATE:
                self.insertLinkTemplate(editor, command.selected_text)
            elif not editor.addMode:
                if command.editor_action is EditorAction.COPY_NOTE_ID:
                    self.copyNoteID(editor)
                elif command.editor_action is EditorAction.COPY_NOTE_LINK:
                    self.copyNoteLink(editor)
                elif command.editor_action is EditorAction.OPEN_NOTE_IN_EDITOR:
                    self.openNoteInNewEditor(editor)
            return True, None

        if command.action in (BridgeAction.HOVER_CLOSE, BridgeAction.HOVER_LEAVE):
            close_hover_preview(context, delayed=command.action is BridgeAction.HOVER_LEAVE)
            return True, None

        if command.note_id is not None:
            nid = command.note_id
            if command.action is BridgeAction.HOVER_PREVIEW:
                show_hover_preview(context, nid)
                return True, None
            if not validateNid(nid):
                return True, None
            if command.action is BridgeAction.SET_NOTE_TO_EDITOR:
                editor: Editor = context
                editor.set_note(aqt.mw.col.get_note(NoteId(nid)), focusTo=0)
            elif command.action is BridgeAction.OPEN_NOTE_IN_BROWSER:
                self.openNoteInBrowser(context, nid)
            elif command.action is BridgeAction.OPEN_NOTE_IN_EDITOR:
                self.openNoteInNewEditor(context, nid)
            elif command.action is BridgeAction.OPEN_NOTE_IN_PREVIEWER:
                self.openNoteInPreviewer(context, nid)
            return True, None

        if command.action is BridgeAction.OPEN_ADD_NOTE_WINDOW:
            placeholder = command.payload
            if placeholder is None:
                return handled
            editor: Editor = context
            if editor.addMode:
                tooltip(getTr("Please add the current note first"))
                return True, None
            save_note = getattr(editor, "call_after_note_saved", None)
            if save_note is None:
                save_note = getattr(editor, "saveNow", None)
            if save_note is None:
                self.openAddNoteWindow(editor, placeholder)
            else:
                save_note(lambda: self.openAddNoteWindow(editor, placeholder))
            return True, None

        if command.action is BridgeAction.SEARCH_TAG:
            tag = command.payload
            if tag is None:
                return handled
            browser: Browser = aqt.dialogs.open("Browser", aqt.mw)
            browser.activateWindow()
            browser.search_for(aqt.mw.col.build_search_string(SearchNode(tag=tag)))
            return True, None

        if command.action is BridgeAction.CANVAS_RENDERER:
            if not self._canvas_hint_shown:
                self._canvas_hint_shown = True
                tooltip(
                    getTr(
                        'Please select a video driver other than "Software" in Anki preferences for better performance.'
                    ),
                    10000,
                )
            return True, None
        return handled

    def openAddNoteWindow(self, editor: Editor, placeholder: str) -> None:
        """Read the parent note after pending edits have been saved."""
        editorNote = self.getEditorNote(editor)
        if editorNote is None:
            return
        text = find_new_link_title(editorNote.joined_fields(), placeholder) or ""
        note = aqt.mw.col.new_note(editorNote.note_type())
        if (
            StockNotetype is not None
            and note.note_type().get("originalStockKind")
            == StockNotetype.OriginalStockKind.ORIGINAL_STOCK_KIND_IMAGE_OCCLUSION
        ):
            for flds in note.note_type()["flds"]:
                if flds["tag"] == notetypes_pb2.IMAGE_OCCLUSION_FIELD_HEADER:
                    note.fields[flds["ord"]] = text
                    break
        else:
            note.fields[0] = text
        add = MyAddCards(editorNote, placeholder)
        add.set_note(note, editorNote.cards()[0].did)
