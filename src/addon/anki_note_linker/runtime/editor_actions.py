"""Editor context-menu, shortcut, link, and navigation actions."""

import importlib
import json
import re
import sys
import uuid

import aqt
from anki.cards import Card
from anki.errors import NotFoundError
from anki.notes import NoteId
from aqt import QAction, QApplication, QKeySequence, QMenu, QShortcut, gui_hooks, mw, qconnect
from aqt.browser import Browser
from aqt.browser.previewer import BrowserPreviewer
from aqt.editor import Editor, EditorWebView
from aqt.utils import tooltip

from ..core.links import NOTE_LINK_PATTERN, escape_title, format_new_link, format_note_link
from .configuration import config
from .editor_windows import MyEditCurrent
from .i18n import getTr
from .state import PreviewState


class EditorActionsMixin:
    def injectRightClickMenu(self, context, menu: QMenu):
        editor = self._getEditorFromContext(context)
        if editor is not None:
            if editor.currentField is not None:
                menu.addSeparator()
                insertLinkWithClipboardIDAction = QAction(context)
                insertLinkWithClipboardIDAction.setText(getTr("Insert link with copied note ID"))
                insertLinkWithClipboardIDAction.setShortcut(config["shortcuts-insertLinkWithClipboardID"])
                qconnect(
                    insertLinkWithClipboardIDAction.triggered,
                    lambda _, e=editor: self.insertLinkWithClipboardID(e),
                )
                menu.addAction(insertLinkWithClipboardIDAction)

                insertNewLinkAction = QAction(context)
                insertNewLinkAction.setText(getTr("Insert new link"))
                insertNewLinkAction.setShortcut(config["shortcuts-insertNewLink"])
                qconnect(insertNewLinkAction.triggered, lambda _, e=editor: self.insertNewLink(e))
                menu.addAction(insertNewLinkAction)

                insertLinkTemplateAction = QAction(context)
                insertLinkTemplateAction.setText(getTr("Insert link template"))
                insertLinkTemplateAction.setShortcut(config["shortcuts-insertLinkTemplate"])
                qconnect(insertLinkTemplateAction.triggered, lambda _, e=editor: self.insertLinkTemplate(e))
                menu.addAction(insertLinkTemplateAction)
                menu.addSeparator()
            if editor.addMode:
                return
        menu.addSeparator()
        copyNoteIdAction = QAction(context)
        copyNoteIdAction.setText(getTr("Copy current note ID"))
        copyNoteIdAction.setShortcut(config["shortcuts-copyNoteID"])
        qconnect(copyNoteIdAction.triggered, lambda _, c=context: self.copyNoteID(c))
        menu.addAction(copyNoteIdAction)

        copyNoteLinkAction = QAction(context)
        copyNoteLinkAction.setText(getTr("Copy current note link"))
        copyNoteLinkAction.setShortcut(config["shortcuts-copyNoteLink"])
        qconnect(copyNoteLinkAction.triggered, lambda _, c=context: self.copyNoteLink(c))
        menu.addAction(copyNoteLinkAction)

        openNoteInNewWindowAction = QAction(context)
        openNoteInNewWindowAction.setText(getTr("Open current note in new window"))
        openNoteInNewWindowAction.setShortcut(config["shortcuts-openNoteInNewWindow"])
        qconnect(openNoteInNewWindowAction.triggered, lambda _, c=context: self.openNoteInNewEditor(c))
        menu.addAction(openNoteInNewWindowAction)
        menu.addSeparator()

    def injectShortcuts(self, web: EditorWebView):
        QShortcut(
            QKeySequence(config["shortcuts-insertLinkWithClipboardID"]),
            web,
            lambda: self.insertLinkWithClipboardID(web.editor),
        )
        QShortcut(QKeySequence(config["shortcuts-insertNewLink"]), web, lambda: self.insertNewLink(web.editor))
        QShortcut(
            QKeySequence(config["shortcuts-insertLinkTemplate"]), web, lambda: self.insertLinkTemplate(web.editor)
        )
        if not web.editor.addMode:
            QShortcut(QKeySequence(config["shortcuts-copyNoteID"]), web, lambda: self.copyNoteID(web))
            QShortcut(QKeySequence(config["shortcuts-copyNoteLink"]), web, lambda: self.copyNoteLink(web))
            QShortcut(QKeySequence(config["shortcuts-openNoteInNewWindow"]), web, lambda: self.openNoteInNewEditor(web))

    def convertLink(self, text: str, card: Card, kind: str):
        """Convert note links to HTML hyperlinks, set add-on active flag"""
        modifier = "metaKey" if sys.platform == "darwin" else "ctrlKey"

        def render(match):
            title = match.group(1).replace("\\[", "[")
            nid = match.group(2)
            browse = f"event.preventDefault();pycmd('AnkiNoteLinker-openNoteInBrowser{nid}')"
            return (
                f'<a class="noteLink" data-anl-nid="{nid}" href="javascript:pycmd(\'AnkiNoteLinker-openNoteInPreviewer{nid}\')" '
                f'onclick="if(event.{modifier}){{{browse}}}" '
                f'onmousedown="if(event.button===1){{{browse}}}" '
                'onauxclick="if(event.button===1)event.preventDefault()" '
                f"oncontextmenu=\"event.preventDefault();pycmd('AnkiNoteLinker-openNoteInNewEditor{nid}')\">"
                f"{title}</a>"
            )

        return "<script>window.AnkiNoteLinkerIsActive = true</script>" + NOTE_LINK_PATTERN.sub(render, text)

    def _getEditorFromContext(self, context):
        if isinstance(context, Browser):
            return None
        if isinstance(context, Editor):
            return context
        editor = getattr(context, "editor", None)
        if editor is not None and (hasattr(editor, "note") or hasattr(editor, "nid")):
            return editor
        if hasattr(context, "nid") and hasattr(context, "set_note"):
            return context
        return None

    def _getNoteIDFromContext(self, context):
        if isinstance(context, Browser):
            browser: Browser = context
            if browser.card is None:
                tooltip(getTr("Please select a single note/card"))
                return None
            return browser.card.nid
        editor = self._getEditorFromContext(context)
        if editor is not None:
            note = self.getEditorNote(editor)
            return note.id if note is not None else None
        return None

    def copyNoteID(self, context):
        nid = self._getNoteIDFromContext(context)
        if nid is not None:
            QApplication.clipboard().setText(str(nid))
            tooltip(getTr("Copied note ID"))

    def copyNoteLink(self, context):
        nid = self._getNoteIDFromContext(context)
        if nid is not None:
            QApplication.clipboard().setText(format_note_link(int(nid)))
            tooltip(getTr("Copied note link"))

    def openNoteInNewEditor(self, context, nid=None):
        if nid is None:
            nid = self._getNoteIDFromContext(context)
        if nid is not None:
            ed = MyEditCurrent(NoteId(nid))
            ed.activateWindow()

    def openNoteInPreviewer(self, context, nid=None, *, card_id=None):
        if nid is None:
            nid = self._getNoteIDFromContext(context)
        if nid is not None:
            cards = aqt.mw.col.get_note(NoteId(nid)).cards()
            if not cards:
                return
            previewState = PreviewState(cards)
            if card_id is not None:
                previewState.index = next((i for i, card in enumerate(cards) if card.id == card_id), 0)
                previewState.card = cards[previewState.index]
            # Attempt to support the review button for the hjp-linkmaster addon
            try:
                if not config["useHjpPreviewer"]:
                    raise Exception
                hjp = importlib.import_module("1420819673")
                previewer = hjp.lib.common_tools.funcs.MonkeyPatch.BrowserPreviewer(
                    previewState,
                    mw,
                    previewState.cleanUpState,
                )
            except Exception:
                previewer: BrowserPreviewer = BrowserPreviewer(previewState, mw, previewState.cleanUpState)
            previewState.setPreviewer(previewer)
            previewer.open()

    def openNoteInBrowser(self, context, nid=None, *, card_id=None):
        if nid is None:
            nid = self._getNoteIDFromContext(context)
        if nid is None:
            return
        browser: Browser = aqt.dialogs.open("Browser", aqt.mw)
        browser.activateWindow()

        def select_target():
            if aqt.mw.col is None:
                return
            try:
                note = aqt.mw.col.get_note(NoteId(nid))
            except NotFoundError:
                tooltip(getTr("The corresponding note does not exist"))
                return
            card_ids = note.card_ids() if hasattr(note, "card_ids") else [card.id for card in note.cards()]
            if card_id is not None and card_id in card_ids:
                card_ids = [card_id]
            table = browser.table
            # Anki maps card IDs to the correct row in both cards and notes mode.
            view = getattr(getattr(browser, "form", None), "tableView", None)
            row_for_card = getattr(view.model(), "get_card_row", None) if view is not None else None
            for candidate in card_ids:
                if row_for_card is not None and row_for_card(candidate) is None:
                    continue
                table.select_single_card(candidate)
                if table.has_current():
                    return
            browser.search_for(f"nid:{nid}")
            if card_ids:
                table.select_single_card(card_ids[0])

        save = getattr(browser.editor, "call_after_note_saved", None)
        if save is not None:
            save(select_target)
        else:
            select_target()

    def _editorSelection(self, editor: Editor, action: str, selectedText):
        if selectedText is not None:
            return selectedText
        if not hasattr(editor, "note"):
            editor.web.eval(f"window.AnkiNoteLinkerEditor.runAction({json.dumps(action)});")
            return None
        return editor.web.selectedText()

    def insertLinkTemplate(self, editor: Editor, selectedText=None):
        selection = self._editorSelection(editor, "insertLinkTemplate", selectedText)
        if selection is None:
            return
        text = escape_title(selection)
        self._pasteEditorHtml(editor, f"[{text}|nid]", True)

    def insertLinkWithClipboardID(self, editor: Editor, selectedText=None):
        text = self._editorSelection(editor, "insertLinkWithClipboardID", selectedText)
        if text is None:
            return
        idText = QApplication.clipboard().text()
        if re.fullmatch(r"\d{13}", idText):
            self._pasteEditorHtml(editor, format_note_link(int(idText), text), True)
        else:
            tooltip(getTr("The content in the clipboard is not a note ID"))

    def insertNewLink(self, editor: Editor, selectedText=None):
        text = self._editorSelection(editor, "insertNewLink", selectedText)
        if text is None:
            return
        placeholder = str(uuid.uuid4().int)[0:8]
        self._pasteEditorHtml(editor, format_new_link(placeholder, text), True)

    def _pasteEditorHtml(self, editor: Editor, html: str, internal: bool) -> None:
        paste = getattr(editor, "doPaste", None)
        if paste is not None:
            paste(html, internal)
            return

        editor.web.eval(f"window.AnkiNoteLinkerEditor.pasteHtml({json.dumps(html)}, {json.dumps(internal)});")
        gui_hooks.editor_did_paste(editor, html, internal, False)
