"""Exercise editor adapters without initializing Qt or an Anki collection."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def runtime(monkeypatch):
    class Editor:
        pass

    class Browser:
        pass

    class NotFoundError(Exception):
        pass

    mw = SimpleNamespace(col=SimpleNamespace(get_note=Mock()))
    config = {"showForwardLinkTitleInLinksPage": False}
    state = SimpleNamespace(globalGraph=None)
    tooltip = Mock()
    dependencies: dict[str, dict[str, object]] = {
        "anki": {},
        "anki.cards": {"Card": object},
        "anki.notes": {"Note": object, "NoteId": int},
        "anki.errors": {"NotFoundError": NotFoundError},
        "aqt": {"mw": mw, "dialogs": Mock(), "gui_hooks": SimpleNamespace(editor_did_paste=Mock())},
        "aqt.browser": {"Browser": Browser},
        "aqt.browser.previewer": {"BrowserPreviewer": object, "Previewer": type("Previewer", (), {})},
        "aqt.qt": {
            "QApplication": object,
            "QCursor": Mock(),
            "Qt": object,
            "QTimer": object,
            "QHBoxLayout": Mock(),
            "QIcon": Mock(),
            "QLabel": Mock(),
            "QSize": Mock(),
            "QToolButton": Mock(),
            "QCheckBox": Mock(),
            "QPainter": Mock(),
            "QPen": Mock(),
            "QRectF": Mock(),
        },
        "anki_note_linker.runtime.lifecycle": {"enable_immediate_profile_close": Mock()},
        "aqt.reviewer": {"Reviewer": type("Reviewer", (), {})},
        "aqt.editor": {"Editor": Editor, "EditorWebView": object},
        "aqt.utils": {"tooltip": tooltip},
        "anki_note_linker.runtime.configuration": {"config": config},
        "anki_note_linker.runtime.editor_windows": {"MyEditCurrent": object},
        "anki_note_linker.runtime.i18n": {"getTr": lambda text: text},
        "anki_note_linker.runtime.state": {
            "NoteNode": object,
            "PreviewState": object,
            "globalGraph": None,
            "getWebFileLink": str,
        },
    }
    for symbol in ("QAction", "QApplication", "QKeySequence", "QMenu", "QShortcut", "qconnect"):
        dependencies["aqt"][symbol] = object
    for name, attributes in dependencies.items():
        module = ModuleType(name)
        module.__dict__.update(attributes)
        monkeypatch.setitem(sys.modules, name, module)
    package = __import__("anki_note_linker.runtime", fromlist=["runtime"])
    monkeypatch.setattr(package, "state", state, raising=False)
    runtime_root = Path(__file__).resolve().parents[3] / "src/addon/anki_note_linker/runtime"
    loaded = []
    for name in ("notes", "editor_actions", "hover_preview"):
        module_name = f"anki_note_linker.runtime.{name}"
        spec = importlib.util.spec_from_file_location(module_name, runtime_root / f"{name}.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, module_name, module)
        spec.loader.exec_module(module)
        loaded.append(module)
    controller = type("Controller", (loaded[0].NoteServiceMixin, loaded[1].EditorActionsMixin), {})()
    controller.editors = set()
    controller.refreshPage = Mock()
    return SimpleNamespace(
        controller=controller,
        hover=loaded[2],
        mw=mw,
        state=state,
        Editor=Editor,
        Browser=Browser,
        tooltip=tooltip,
        error=NotFoundError,
        config=config,
    )


def new_editor(note_id=1234567890123, hidden=False):
    return SimpleNamespace(
        nid=note_id,
        widget=SimpleNamespace(isHidden=lambda: hidden),
        web=Mock(),
        set_note=Mock(),
        addMode=False,
    )


@pytest.mark.parametrize("platform, modifier", [("darwin", "metaKey"), ("linux", "ctrlKey"), ("win32", "ctrlKey")])
def test_card_link_navigation(runtime, monkeypatch, platform, modifier):
    monkeypatch.setattr(sys, "platform", platform)
    html = runtime.controller.convertLink("[<b>Title</b>|nid1234567890123]", None, "reviewQuestion")
    assert f"if(event.{modifier})" in html
    assert "event.button===1" in html
    assert "AnkiNoteLinker-openNoteInBrowser1234567890123" in html
    assert "AnkiNoteLinker-openNoteInPreviewer1234567890123" in html
    assert "AnkiNoteLinker-openNoteInNewEditor1234567890123" in html
    assert "<b>Title</b></a>" in html


@pytest.mark.parametrize("visible", [True, False])
def test_browser_navigation_preserves_filters_when_a_sibling_card_is_visible(runtime, visible):
    browser = sys.modules["aqt"].dialogs.open.return_value
    browser.form.tableView.model.return_value.get_card_row.side_effect = [None, 0 if visible else None]
    browser.table.has_current.return_value = True
    runtime.mw.col.get_note.return_value.card_ids.return_value = [11, 22]
    runtime.controller.openNoteInBrowser(None, 1234567890123)
    browser.table.select_single_card.assert_not_called()
    browser.editor.call_after_note_saved.call_args.args[0]()
    if visible:
        browser.search_for.assert_not_called()
        browser.table.select_single_card.assert_called_once_with(22)
    else:
        browser.search_for.assert_called_once_with("nid:1234567890123")
        browser.table.select_single_card.assert_called_once_with(11)


def test_browser_navigation_handles_older_api_and_notes_without_cards(runtime):
    browser = sys.modules["aqt"].dialogs.open.return_value
    browser.editor = SimpleNamespace()
    browser.form = None
    runtime.mw.col.get_note.return_value = SimpleNamespace(cards=lambda: [])
    runtime.controller.openNoteInBrowser(None, 1234567890123)
    browser.search_for.assert_called_once_with("nid:1234567890123")
    browser.table.select_single_card.assert_not_called()


@pytest.mark.parametrize("review", [True, False])
def test_hover_preview_is_opt_in_and_uses_native_preview(runtime, review, monkeypatch):
    hover = runtime.hover
    context = hover.Reviewer() if review else hover.Previewer()
    content = SimpleNamespace(head="")
    hover.inject_hover_preview(content, context)
    assert content.head == ""
    hover.show_hover_preview(context, 1234567890123)
    runtime.mw.col.get_note.assert_not_called()
    runtime.config["enableLinkHoverPreview"] = True
    hover.inject_hover_preview(content, runtime.Editor())
    assert content.head == ""
    nested = SimpleNamespace(head="")
    hover.inject_hover_preview(nested, hover.HoverPreview.__new__(hover.HoverPreview))
    assert "dist/hover-preview.js" in nested.head
    hover.inject_hover_preview(content, context)
    assert "dist/hover-preview.js" in content.head
    col = runtime.mw.col
    col.get_note.return_value.card_ids.return_value = [8, 9]
    col.get_card = Mock()
    monkeypatch.setattr(hover.HoverPreview, "__init__", lambda self, owner, card, ids: setattr(self, "source", owner))
    monkeypatch.setattr(hover.HoverPreview, "open", Mock())
    hover.show_hover_preview(context, 1234567890123)
    col.get_card.assert_called_once_with(8)
    assert not col.get_card.return_value.autoplay()
    preview = hover._previews[0]
    preview._open = True
    preview.open.assert_called_once()
    preview.leave_timer = Mock()
    preview.close = Mock()
    preview.frameGeometry = Mock()
    hover.close_hover_preview(context, delayed=True)
    preview.leave_timer.start.assert_called_once()
    preview.frameGeometry.return_value.contains.return_value = True
    preview.close_if_outside()
    preview.close.assert_not_called()
    preview.frameGeometry.return_value.contains.return_value = False
    preview.close_if_outside()
    preview.close.assert_called_once()
    preview.cancel_timer = Mock()
    preview._on_close = Mock(side_effect=preview._clear_reference)
    preview._on_finished(0)
    assert not hover._previews
    preview.leave_timer.stop.assert_called_once()


def test_nested_hover_keeps_ancestors_and_discards_stale_windows(runtime, monkeypatch):
    hover = runtime.hover
    runtime.config["enableLinkHoverPreview"] = True
    runtime.mw.col.get_note.side_effect = lambda nid: SimpleNamespace(card_ids=lambda: [nid])
    runtime.mw.col.get_card = lambda nid: SimpleNamespace(nid=nid)
    closed = []

    def initialize(self, source, card, ids):
        self.source = source
        self._card = card
        self._open = True
        self.leave_timer = Mock()
        self.frameGeometry = Mock()
        self.frameGeometry.return_value.contains.return_value = False
        self.close = lambda: self._on_finished(0)

        def cleanup():
            closed.append(card.nid)
            self._clear_reference()

        self._on_close = cleanup

    monkeypatch.setattr(hover.HoverPreview, "__init__", initialize)
    monkeypatch.setattr(hover.HoverPreview, "open", Mock())
    source = hover.Reviewer()
    hover.show_hover_preview(source, 1)
    first = hover._previews[0]
    hover.show_hover_preview(first, 2)
    second = hover._previews[1]
    hover.show_hover_preview(second, 3)
    third = hover._previews[2]
    third.frameGeometry.return_value.contains.return_value = True
    first.close_if_outside()
    second.close_if_outside()
    hover.show_hover_preview(third, 1)
    assert hover._previews == [first, second, third]
    assert runtime.mw.col.get_note.call_count == 3
    third.frameGeometry.return_value.contains.return_value = False
    second.frameGeometry.return_value.contains.return_value = True
    third.close_if_outside()
    assert hover._previews == [first, second]
    hover.show_hover_preview(third, 4)
    assert runtime.mw.col.get_note.call_count == 3
    hover.show_hover_preview(first, 5)
    assert [view.card().nid for view in hover._previews] == [1, 5]
    hover.close_hover_preview()
    assert closed == [3, 2, 5, 1]
    assert not hover._previews


def test_hover_toolbar_tracks_card_and_side(runtime):
    preview = runtime.hover.HoverPreview.__new__(runtime.hover.HoverPreview)
    preview.source = runtime.Editor()
    preview.index = 0
    preview.card_ids = [11, 22]
    runtime.mw.addonManager = Mock()
    preview._restore_side()
    assert preview._state == "answer"
    preview.previous_button, preview.next_button, preview.counter = Mock(), Mock(), Mock()
    preview.render_card = Mock()
    preview.close = Mock()
    runtime.mw.col.get_card = Mock(return_value=SimpleNamespace(id=22, nid=123))
    preview._update_toolbar()
    preview.previous_button.setEnabled.assert_called_with(False)
    preview._set_back_only(False)
    runtime.mw.addonManager.writeConfig.assert_called_once_with(runtime.hover.__name__, runtime.config)
    assert runtime.config["hoverPreviewBackOnly"] is False
    reopened = runtime.hover.HoverPreview.__new__(runtime.hover.HoverPreview)
    reopened._restore_side()
    assert reopened._state == "question"
    assert preview._state == "question" and not preview._show_both_sides
    preview._move(1)
    preview._move(1)
    runtime.mw.col.get_card.assert_called_once_with(22)
    assert preview._state == "question" and not preview.card().autoplay()
    preview.next_button.setEnabled.assert_called_with(False)
    preview.counter.setText.assert_called_with("2 / 2")
    preview._set_back_only(True)
    assert runtime.config["hoverPreviewBackOnly"] is True
    assert preview._state == "answer" and preview._show_both_sides
    assert preview.render_card.call_count == 3
    action = Mock()
    preview._launch(action)
    action.assert_called_once_with(preview.source, 123, card_id=22)
    preview.close.assert_called_once()


def test_browser_navigation_targets_requested_card(runtime):
    browser = sys.modules["aqt"].dialogs.open.return_value
    browser.editor = SimpleNamespace()
    browser.form.tableView.model.return_value.get_card_row.return_value = None
    runtime.mw.col.get_note.return_value.card_ids.return_value = [11, 22]
    runtime.controller.openNoteInBrowser(None, 1234567890123, card_id=22)
    browser.search_for.assert_called_once_with("nid:1234567890123")
    browser.table.select_single_card.assert_called_once_with(22)


def test_browser_table_actions_require_single_selection(runtime):
    browser = runtime.Browser()
    browser.editor = new_editor()
    browser.card = None

    assert runtime.controller._getEditorFromContext(browser) is None
    assert runtime.controller._getNoteIDFromContext(browser) is None
    runtime.tooltip.assert_called_once_with("Please select a single note/card")
    runtime.mw.col.get_note.assert_not_called()

    browser.card = SimpleNamespace(nid=2345678901234)
    assert runtime.controller._getNoteIDFromContext(browser) == browser.card.nid


@pytest.mark.parametrize("hidden", [False, True])
def test_resolves_new_editor_note_only_when_visible(runtime, hidden):
    editor = new_editor(hidden=hidden)
    note = SimpleNamespace(id=editor.nid)
    runtime.mw.col.get_note.return_value = note
    assert runtime.controller.getEditorNote(editor) == (None if hidden else note)


def test_missing_or_deleted_note_does_not_return_cached_id(runtime):
    editor = new_editor()
    runtime.mw.col.get_note.side_effect = runtime.error
    assert runtime.controller._getNoteIDFromContext(editor) is None
    runtime.mw.col = None
    assert runtime.controller.getEditorNote(editor) is None


@pytest.mark.parametrize("handler_kind", ["window", "editor", "other"])
def test_saved_note_refreshes_new_editor_for_all_actual_handlers(runtime, handler_kind):
    editor = new_editor()
    legacy = runtime.Editor()
    legacy.note = SimpleNamespace(id=editor.nid)
    runtime.mw.col.get_note.return_value = legacy.note
    runtime.controller.editors = [editor, legacy]
    graph = Mock()
    runtime.state.globalGraph = graph
    handler = {"window": SimpleNamespace(editor=editor), "editor": editor, "other": object()}[handler_kind]
    changes = SimpleNamespace(note_text=True, study_queues=False, notetype=False)

    runtime.controller.onOperationDidExecute(changes, handler)

    runtime.controller.refreshPage.assert_called_once_with(editor, adaptScale=False, reason="note text changed")
    graph.refreshGlobalGraph.assert_called_once()


def test_unrelated_operation_does_not_refresh_panels(runtime):
    runtime.controller.editors = [new_editor()]
    runtime.controller.onOperationDidExecute(SimpleNamespace(note_text=False), object())
    runtime.controller.refreshPage.assert_not_called()
    runtime.mw.col.get_note.assert_not_called()


def test_legacy_tag_hook_refreshes_only_the_changed_visible_graph(runtime):
    note = SimpleNamespace(id=1234567890123, tags=["new"])
    editor = runtime.Editor()
    editor.note = note
    editor.localGraphTags = ("old",)
    runtime.controller.editors = [editor]
    runtime.controller._isPanelsShow = Mock(return_value=(True, True))

    runtime.controller.onEditorTagsChanged(note)
    runtime.controller.refreshPage.assert_not_called()

    runtime.config["showTagsInLocalGraph"] = True
    runtime.controller.onEditorTagsChanged(SimpleNamespace(id=note.id, tags=note.tags))
    runtime.controller.refreshPage.assert_not_called()
    runtime.controller._isPanelsShow.return_value = (True, False)
    runtime.controller.onEditorTagsChanged(note)
    runtime.controller.refreshPage.assert_not_called()

    runtime.controller._isPanelsShow.return_value = (True, True)
    runtime.controller.onEditorTagsChanged(note)
    runtime.controller.refreshPage.assert_called_once_with(
        editor, adaptScale=False, target="graphPage", reason="tags changed"
    )
    editor.localGraphTags = tuple(note.tags)
    runtime.controller.refreshPage.reset_mock()
    runtime.controller.onEditorTagsChanged(note)
    runtime.controller.refreshPage.assert_not_called()


def test_legacy_insert_uses_legacy_paste_and_selected_text(runtime):
    editor = runtime.Editor()
    editor.note = object()
    editor.web = Mock()
    editor.web.selectedText.return_value = "Title"
    editor.doPaste = Mock()
    runtime.controller.insertLinkTemplate(editor)
    editor.doPaste.assert_called_once_with("[Title|nid]", True)


def test_new_editor_shortcut_requests_frontend_selection(runtime):
    editor = new_editor()
    runtime.controller.insertLinkTemplate(editor)
    editor.web.eval.assert_called_once_with('window.AnkiNoteLinkerEditor.runAction("insertLinkTemplate");')

    editor.web.eval.reset_mock()
    runtime.controller.insertLinkTemplate(editor, "中文标题")
    editor.web.eval.assert_called_once_with(
        'window.AnkiNoteLinkerEditor.pasteHtml("[\\u4e2d\\u6587\\u6807\\u9898|nid]", true);'
    )


def test_unchanged_editor_does_not_skip_other_editors_or_global_graph(runtime):
    note = SimpleNamespace(id=1234567890123, fields=["Summary"])
    unchanged = runtime.Editor()
    unchanged.note = note
    unchanged.noteNode = SimpleNamespace(mainField="Summary", childIds=[])
    changed = runtime.Editor()
    changed.note = note
    changed.noteNode = SimpleNamespace(mainField="Old summary", childIds=[])
    runtime.controller.editors = [unchanged, changed]
    runtime.controller.getMainField = lambda note: note.fields[0]
    runtime.controller.findChildIds = lambda *args: []
    graph = Mock(searchedIds={note.id})
    runtime.state.globalGraph = graph

    runtime.controller.onEditNote(note)

    runtime.controller.refreshPage.assert_called_once_with(
        changed, adaptScale=False, reason="mainField or links of note changed"
    )
    graph.refreshGlobalGraph.assert_called_once_with(note, "mainField or links of note changed")


@pytest.mark.parametrize("callback", ["typing", "operation"])
def test_editor_refresh_survives_windows_closing_during_iteration(runtime, callback):
    note = SimpleNamespace(id=1234567890123, fields=["Summary"])
    runtime.mw.col.get_note.return_value = note
    editors = [runtime.Editor() for _ in range(3)]
    for editor in editors:
        if callback == "typing":
            editor.note = note
        else:
            editor.nid = note.id
            editor.widget = Mock()
            editor.widget.isHidden.return_value = False
    runtime.controller.editors = set(editors)
    first, closing, remaining = list(runtime.controller.editors)

    def refresh(editor, **_kwargs):
        if editor is first:
            runtime.controller.editors.discard(first)
            runtime.controller.editors.discard(closing)

    runtime.controller.refreshPage.side_effect = refresh
    if callback == "typing":
        runtime.controller.onEditNote(note)
    else:
        changes = SimpleNamespace(note_text=True, study_queues=False, notetype=False)
        runtime.controller.onOperationDidExecute(changes, object())

    assert [call.args[0] for call in runtime.controller.refreshPage.call_args_list] == [first, remaining]
