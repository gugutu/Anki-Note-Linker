"""Exercise panel allocation and graph cache updates without Qt or Anki."""

import importlib.util
import json
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

from anki_note_linker.config.schema import default_config


@pytest.fixture
def graph_runtime(monkeypatch):
    mw = SimpleNamespace(
        reviewer=SimpleNamespace(card=object(), state="answer"),
        state="review",
        addonManager=SimpleNamespace(
            setWebExports=Mock(), getConfig=Mock(return_value={}), writeConfig=Mock(), setConfigAction=Mock()
        ),
        mwWidget=SimpleNamespace(setParent=Mock()),
        setCentralWidget=Mock(),
        progress=SimpleNamespace(single_shot=Mock()),
    )
    state = SimpleNamespace(
        addon=SimpleNamespace(
            findChildIds=lambda note_id, fields, rangeIdSet: [],
            getMainField=lambda note: note.fields[0],
        ),
    )
    config = default_config(False)
    dependencies: dict[str, dict[str, object]] = {
        "anki": {"collection": SimpleNamespace(OpChanges=object)},
        "anki.cards": {"Card": object},
        "anki.collection": {"Collection": type("Collection", (), {}), "OpChanges": object},
        "anki.errors": {"SearchError": Exception},
        "anki.notes": {"Note": object, "NoteId": int},
        "anki.utils": {"is_mac": False},
        "aqt": {"mw": mw, "gui_hooks": object},
        "aqt.editor": {"Editor": object, "EditorMode": object},
        "aqt.main": {"MainWindowState": str},
        "aqt.reviewer": {"Reviewer": object},
        "aqt.errors": {"show_exception": Mock()},
        "aqt.operations": {"QueryOp": object},
        "aqt.utils": {"restoreGeom": Mock(), "saveGeom": Mock(), "tooltip": Mock()},
        "aqt.webview": {"AnkiWebView": object},
        "aqt.browser.previewer": {"BrowserPreviewer": object},
        "anki_note_linker.runtime.configuration": {
            "config": config,
            "ConfigView": SimpleNamespace(close_all=Mock()),
        },
        "anki_note_linker.runtime.i18n": {"getTr": lambda text: text},
        "anki_note_linker.runtime.web_pages": {
            "links_page": Mock(),
            "new_graph_page": Mock(),
        },
    }
    for symbol in (
        "QAction",
        "QCheckBox",
        "QColor",
        "QHBoxLayout",
        "QKeySequence",
        "QLabel",
        "QLineEdit",
        "QMenu",
        "QPushButton",
        "QSplitter",
        "Qt",
        "QVBoxLayout",
        "QWidget",
        "qconnect",
    ):
        dependencies["aqt"][symbol] = object
    for name, attributes in dependencies.items():
        module = ModuleType(name)
        module.__dict__.update(attributes)
        monkeypatch.setitem(sys.modules, name, module)
    package = __import__("anki_note_linker.runtime", fromlist=["runtime"])
    monkeypatch.setattr(package, "state", state, raising=False)
    runtime_root = Path(__file__).resolve().parents[3] / "src/addon/anki_note_linker/runtime"
    modules = []
    for name in ("state", "lifecycle", "global_graph", "reviewer", "editor_panels", "configuration"):
        module_name = f"anki_note_linker.runtime.{name}"
        spec = importlib.util.spec_from_file_location(module_name, runtime_root / f"{name}.py")
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, module_name, module)
        spec.loader.exec_module(module)
        if name == "state":
            monkeypatch.setattr(module, "addon", state.addon)
            monkeypatch.setattr(package, "state", module)
        modules.append(module)
    graph = modules[2].GlobalGraph.__new__(modules[2].GlobalGraph)
    graph._closed = False
    graph._pending_filters = None
    graph.needRefreshAgain = False
    graph.noteCache = {}
    graph.linkTitles = None
    graph.searchedIds = {1, 2}
    controller = modules[3].ReviewerMixin()
    for name in (
        "injectReviewerPanelsToMainWindow",
        "ensureReviewerLinksPage",
        "ensureReviewerGraphPage",
        "updateReviewerPanelVisibility",
        "refreshReviewerPanel",
    ):
        setattr(controller, name, Mock())
    controller.ensureReviewerLinksPage.side_effect = lambda: setattr(mw.reviewer, "linksPage", Mock())
    controller.ensureReviewerGraphPage.side_effect = lambda: setattr(mw.reviewer, "graphPage", Mock())
    return SimpleNamespace(
        graph=graph,
        controller=controller,
        config=config,
        reviewer=mw.reviewer,
        values=modules[0],
        module=modules[2],
        reviewer_module=modules[3],
        editor_panels=modules[4].EditorPanelsMixin(),
        config_view=modules[5].ConfigView,
        settings=modules[5].config,
        mw=mw,
    )


@pytest.mark.parametrize("links,graph", [(False, False), (True, False), (False, True), (True, True)])
def test_review_creates_only_enabled_panels(graph_runtime, links, graph):
    context = graph_runtime
    context.config["showLinksPageInReviewerAutomatically"] = links
    context.config["showGraphPageInReviewerAutomatically"] = graph

    context.controller.onStateChange("review", "overview")

    assert context.controller.ensureReviewerLinksPage.call_count == int(links)
    assert context.controller.ensureReviewerGraphPage.call_count == int(graph)
    assert context.reviewer.showLinksPage == links
    assert context.reviewer.showGraphPage == graph
    context.controller.ensureReviewerLinksPage.reset_mock()
    context.controller.ensureReviewerGraphPage.reset_mock()
    context.controller.onToggleReviewerLinksPanel(False)
    context.controller.onToggleReviewerGraphPanel(False)
    context.controller.ensureReviewerLinksPage.assert_not_called()
    context.controller.ensureReviewerGraphPage.assert_not_called()


def test_reviewer_cleanup_runs_once_when_restoring_focus_reenters_cleanup(graph_runtime):
    context = graph_runtime
    splitter = Mock()
    links_page = Mock()
    graph_page = Mock()
    context.reviewer.linksPageSplitter = splitter
    context.reviewer.panelSplitter = Mock()
    context.reviewer.linksPage = links_page
    context.reviewer.graphPage = graph_page

    def restore_central_widget(_widget):
        # Restoring the central widget can synchronously enter another Anki hook.
        context.mw.setCentralWidget.side_effect = None
        context.controller.onReviewerEnd()

    context.mw.setCentralWidget.side_effect = restore_central_widget
    context.controller.onReviewerEnd()
    context.controller.onProfileWillClose()

    context.mw.setCentralWidget.assert_called_once_with(context.mw.mwWidget)
    splitter.deleteLater.assert_called_once_with()
    for page in (links_page, graph_page):
        page.cleanup.assert_called_once_with()
        page.deleteLater.assert_called_once_with()
    for attribute in ("linksPageSplitter", "panelSplitter", "linksPage", "graphPage"):
        assert not hasattr(context.reviewer, attribute)


@pytest.mark.parametrize("old_state", ["review", "resetRequired"])
def test_reviewer_cleanup_waits_until_leaving_review(graph_runtime, old_state):
    context = graph_runtime
    context.reviewer.linksPageSplitter = Mock()
    for new_state in ("resetRequired", "review"):
        context.mw.state = new_state
        context.controller.onReviewerStateWillChange(new_state, old_state)
    context.mw.setCentralWidget.assert_not_called()

    def restore_central_widget(_widget):
        assert context.mw.state == "overview"

    context.mw.setCentralWidget.side_effect = restore_central_widget
    context.mw.state = "overview"
    context.controller.onReviewerStateWillChange("overview", old_state)
    context.mw.setCentralWidget.assert_called_once_with(context.mw.mwWidget)


@pytest.mark.parametrize("actual_state,card", [("overview", object()), ("review", None)])
def test_stale_or_empty_review_does_not_create_panels(graph_runtime, actual_state, card):
    context = graph_runtime
    context.mw.state = actual_state
    context.reviewer.card = card
    context.config["showLinksPageInReviewerAutomatically"] = True
    context.config["showGraphPageInReviewerAutomatically"] = True

    context.controller.onStateChange("review", "overview")

    context.controller.injectReviewerPanelsToMainWindow.assert_not_called()


@pytest.mark.parametrize("interrupt_at", ["reparent", "install", "create_page"])
def test_review_exit_during_panel_creation_restores_main_window(graph_runtime, monkeypatch, interrupt_at):
    context = graph_runtime
    controller = context.controller
    controller.injectReviewerPanelsToMainWindow = type(controller).injectReviewerPanelsToMainWindow.__get__(controller)
    original_widget = Mock()
    outer_splitter, inner_splitter = Mock(), Mock()
    context.mw.centralWidget = Mock(return_value=original_widget)
    monkeypatch.setattr(context.reviewer_module, "QSplitter", Mock(side_effect=[outer_splitter, inner_splitter]))
    monkeypatch.setattr(context.reviewer_module, "Qt", SimpleNamespace(Orientation=Mock()))
    monkeypatch.setattr(context.reviewer_module, "QWidget", Mock())
    monkeypatch.setattr(context.reviewer_module, "QVBoxLayout", Mock())
    context.config["showLinksPageInReviewerAutomatically"] = True
    context.config["showGraphPageInReviewerAutomatically"] = True
    page = Mock()

    def leave_review():
        context.mw.state = "overview"
        context.reviewer.card = None
        controller.onReviewerStateWillChange("overview", "review")

    def set_parent(parent):
        if interrupt_at == "reparent" and parent is not context.mw:
            leave_review()

    def set_central_widget(widget):
        if interrupt_at == "install" and widget is outer_splitter:
            leave_review()

    def create_links_page():
        context.reviewer.linksPage = page
        leave_review()

    original_widget.setParent.side_effect = set_parent
    context.mw.setCentralWidget.side_effect = set_central_widget
    if interrupt_at == "create_page":
        controller.ensureReviewerLinksPage.side_effect = create_links_page

    controller.onStateChange("review", "overview")

    assert [call.args[0] for call in context.mw.setCentralWidget.call_args_list] == [outer_splitter, original_widget]
    outer_splitter.deleteLater.assert_called_once_with()
    assert not context.reviewer.showLinksPage
    assert not context.reviewer.showGraphPage
    for attribute in ("linksPageSplitter", "panelSplitter", "linksPage", "graphPage"):
        assert not hasattr(context.reviewer, attribute)
    controller.ensureReviewerGraphPage.assert_not_called()
    controller.refreshReviewerPanel.assert_not_called()
    if interrupt_at == "create_page":
        page.cleanup.assert_called_once_with()
        page.deleteLater.assert_called_once_with()
    else:
        controller.ensureReviewerLinksPage.assert_not_called()


@pytest.mark.parametrize("closed_before_callback", [False, True])
def test_preview_close_does_not_skip_later_operation_hooks(graph_runtime, monkeypatch, closed_before_callback):
    context = graph_runtime
    callbacks: list[Callable[[SimpleNamespace, None], None]] = []
    monkeypatch.setattr(context.values, "gui_hooks", SimpleNamespace(operation_did_execute=callbacks))
    monkeypatch.setattr(context.values.anki, "errors", SimpleNamespace(NotFoundError=LookupError), raising=False)
    preview = context.values.PreviewState([object()])
    previewer = Mock()
    previewer.render_card.side_effect = LookupError()
    previewer.close.side_effect = preview.cleanUpState
    preview.setPreviewer(previewer)
    next_hook = Mock()
    callbacks.append(next_hook)
    changes = SimpleNamespace(note_text=True, card=False)

    for callback in callbacks:
        callback(changes, None)

    next_hook.assert_called_once_with(changes, None)
    previewer.close.assert_not_called()
    preview.onOp(changes, None)
    context.mw.progress.single_shot.assert_called_once()
    if closed_before_callback:
        preview.cleanUpState()
    context.mw.progress.single_shot.call_args.args[1]()
    assert previewer.close.call_count == int(not closed_before_callback)
    assert callbacks == [next_hook]


def test_config_windows_are_independent_and_close_together(graph_runtime, monkeypatch):
    cls = graph_runtime.config_view

    module = sys.modules[cls.__module__]
    non_modal = object()
    monkeypatch.setattr(module, "Qt", SimpleNamespace(WindowModality=SimpleNamespace(NonModal=non_modal)))
    monkeypatch.setattr(module.anki, "lang", SimpleNamespace(current_lang="en"), raising=False)
    monkeypatch.setattr(module, "getWebFileLink", lambda path: path)
    monkeypatch.setattr(module, "QVBoxLayout", Mock())
    monkeypatch.setattr(module, "AnkiWebView", Mock(side_effect=lambda *args, **kwargs: Mock()))
    for name in ("setWindowTitle", "setMinimumWidth", "setLayout", "show", "raise_", "setWindowModality"):
        monkeypatch.setattr(cls, name, Mock(), raising=False)
    monkeypatch.setattr(cls, "isMinimized", lambda self: False, raising=False)
    monkeypatch.setattr(cls, "close", lambda self: self.closeEvent(Mock()), raising=False)
    monkeypatch.setattr(cls, "activateWindow", Mock(), raising=False)
    cls.openConfigView()
    cls._open("local")
    cls.openGraphSettings()
    local = cls._views["local"]
    cls._open("local")
    assert cls._views["local"] is local
    assert cls.setWindowModality.call_count == 3
    cls.setWindowModality.assert_called_with(non_modal)
    windows = tuple(cls._views.values())
    assert len(windows) == 3
    cls.close_all()
    assert not cls._views
    assert all(window._closed and window.web is None for window in windows)


def test_config_message_handler_survives_closing_and_reopening_window(graph_runtime):
    config_view = graph_runtime.config_view
    old_view = SimpleNamespace(settings="general", _closed=False, web=Mock())
    old_view.close = lambda: config_view.closeEvent(old_view, Mock())
    config_view._views["general"] = old_view
    handled = (False, None)

    assert config_view.handlePycmd(handled, "AnkiNoteLinker-config-cancel", old_view) == (True, None)
    assert old_view._closed
    assert not config_view._views
    new_view = SimpleNamespace(settings="general", _closed=False, close=Mock())
    config_view._views["general"] = new_view
    assert config_view.handlePycmd(handled, "AnkiNoteLinker-config-cancel", old_view) == handled
    new_view.close.assert_not_called()
    assert config_view.handlePycmd(handled, "AnkiNoteLinker-config-cancel", new_view) == (True, None)
    new_view.close.assert_called_once_with()


def test_editor_refresh_skips_graph_if_links_page_callback_closes_editor(graph_runtime):
    panels = graph_runtime.editor_panels
    editor = Mock(addMode=False, linksPage=Mock(), graphPage=Mock())
    graph_page = editor.graphPage
    editor.linksPage.isHidden.return_value = False
    graph_page.isHidden.return_value = False
    note = SimpleNamespace(id=1)
    panels.getEditorNote = Mock(return_value=note)
    panels.noteToNoteNode = Mock(return_value=graph_runtime.values.NoteNode(1, [], set(), "Summary"))
    panels.editors = set()
    editor.linksPage.eval.side_effect = lambda _script: panels._cleanupEditor(lambda: editor)

    panels.refreshPage(editor)

    graph_page.cleanup.assert_called_once_with()
    graph_page.eval.assert_not_called()
    assert panels._isPanelsShow(editor) == (False, False)


def graph_payload(page):
    return json.loads("[" + page.eval.call_args.args[0].split("reloadPage(", 1)[1].rsplit(")", 1)[0] + "]")


@pytest.mark.parametrize("panel", ["editor", "reviewer"])
def test_local_graph_tags_are_optional_and_replaced_on_refresh(graph_runtime, panel):
    context = graph_runtime
    note = SimpleNamespace(id=1, fields=["Summary"], tags=["topic::nested", "1234567890123", "topic::nested", ""])
    linked_note = context.values.NoteNode(2, [], {1}, "Linked note")
    controller = context.editor_panels if panel == "editor" else context.reviewer_module.ReviewerMixin()
    controller.noteToNoteNode = Mock(return_value=context.values.NoteNode(1, [2], set(), "Summary"))
    controller.idToNoteNode = Mock(return_value=linked_note)
    if panel == "editor":
        owner = SimpleNamespace(addMode=False, linksPage=Mock(), graphPage=Mock())
        owner.linksPage.isHidden.return_value = False
        owner.graphPage.isHidden.return_value = False
        controller.getEditorNote = Mock(return_value=note)
    else:
        owner = context.reviewer
        owner.showLinksPage = owner.showGraphPage = True
        owner.linksPage, owner.graphPage = Mock(), Mock()
        owner.card = SimpleNamespace(note=lambda: note)

    def refresh():
        if panel == "editor":
            controller.refreshPage(owner)
        else:
            controller.refreshReviewerPanel(owner.card)

    refresh()
    nodes, edges, *_ = graph_payload(owner.graphPage)
    assert {node["id"] for node in nodes} == {1, 2}
    assert edges == [{"source": 1, "target": 2}]

    context.config["showTagsInLocalGraph"] = True
    context.config["localGraph-tagNodeColor"] = [10, 20, 30]
    context.config["localGraph-backgroundColor"] = [230, 240, 250]
    context.config["localGraph-currentNodeColor"] = [15, 25, 35]
    context.config["globalGraph-tagNodeColor"] = [100, 200, 50]
    refresh()
    nodes, edges, *_ = graph_payload(owner.graphPage)
    assert graph_payload(owner.graphPage)[6:] == [
        "rgb(10,20,30)",
        [230, 240, 250],
        "none",
        {"current": [15, 25, 35], "forward": "rgb(226,153,2)", "backlink": "rgb(236,61,57)"},
    ]
    tags = [node for node in nodes if node["type"] == "tag"]
    assert [node["mainField"] for node in tags] == ["topic::nested", "1234567890123"]
    assert {node["id"] for node in nodes} == {1, 2, "topic::nested", "1234567890123"}
    assert edges == [
        {"source": 1, "target": 2},
        {"source": "topic::nested", "target": 1},
        {"source": "1234567890123", "target": 1},
    ]
    assert graph_payload(owner.linksPage)[0] == []
    assert [node["id"] for node in graph_payload(owner.linksPage)[1]] == [2]

    note.tags = ["replacement"]
    refresh()
    nodes, edges, *_ = graph_payload(owner.graphPage)
    assert {node["id"] for node in nodes} == {1, 2, "replacement"}
    assert edges[-1] == {"source": "replacement", "target": 1}
    if panel == "reviewer":
        controller.refreshReviewerPanel(owner.card, waitingForShowAnswer=True)
        assert graph_payload(owner.graphPage)[:2] == [[], []]
        assert graph_payload(owner.graphPage)[7] == [230, 240, 250]

    context.config["showTagsInLocalGraph"] = False
    refresh()
    assert {node["id"] for node in graph_payload(owner.graphPage)[0]} == {1, 2}


def test_local_graph_titles_follow_each_direction_and_skip_hidden_targets(graph_runtime):
    values = graph_runtime.values
    nodes = [
        values.NoteNode(1, [2, 3, 4], {2}, "Current"),
        values.NoteNode(2, [1], {1}, "Both"),
        values.NoteNode(2, [1], {1}, "Both"),
        values.NoteNode(3, [], {1}, "Untitled"),
    ]
    titles = {1: {2: "Forward", 3: "", 4: "Hidden"}, 2: {1: "Back"}}
    edges = values.local_graph_connections(nodes, titles)
    assert [edge.to_dict() for edge in edges] == [
        {"source": 1, "target": 2, "title": "Forward"},
        {"source": 1, "target": 3},
        {"source": 2, "target": 1, "title": "Back"},
    ]
    assert all("title" not in edge.to_dict() for edge in values.local_graph_connections(nodes, {}))


def test_repeated_tagged_note_updates_do_not_accumulate_edges(graph_runtime):
    graph = graph_runtime.graph
    note = SimpleNamespace(id=1, fields=["Summary"], tags=["same-tag", "same-tag"])

    for _ in range(20):
        graph.updateNodeCache(note, showTags=True)

    assert graph.noteCache["same-tag"].childIds == [1]
    assert graph.noteCache[1].parentIds == {"same-tag"}
    assert len(graph.noteCache) == 2


def test_tag_changes_remove_old_membership_without_affecting_other_notes(graph_runtime):
    graph = graph_runtime.graph
    first = SimpleNamespace(id=1, fields=["First"], tags=["shared", "orphan"])
    second = SimpleNamespace(id=2, fields=["Second"], tags=["shared"])
    graph.updateNodeCache(first, showTags=True)
    graph.updateNodeCache(second, showTags=True)
    first.tags = ["new-tag"]

    graph.updateNodeCache(first, showTags=True)

    assert "orphan" not in graph.noteCache
    assert graph.noteCache["shared"].childIds == [2]
    assert graph.noteCache["new-tag"].childIds == [1]
    assert graph.noteCache[1].parentIds == {"new-tag"}
    assert graph.noteCache[2].parentIds == {"shared"}


def test_disabling_tags_removes_unused_tag_nodes(graph_runtime):
    graph = graph_runtime.graph
    note = SimpleNamespace(id=1, fields=["Summary"], tags=["old-tag"])
    graph.updateNodeCache(note, showTags=True)

    graph.updateNodeCache(note, showTags=False)

    assert set(graph.noteCache) == {1}
    assert graph.noteCache[1].parentIds == set()


def test_compact_graph_objects_preserve_serialized_fields(graph_runtime):
    values = graph_runtime.values
    note = values.NoteNode(1, [2], {3}, "<b>Summary</b>")
    child = note.toJsNoteNode("child")
    child.linkTitle = "Custom title"
    child.type = "parent child"
    connection = values.Connection(1, "tag")

    assert all(not hasattr(value, "__dict__") for value in (note, child, connection))
    assert json.loads(json.dumps([child, connection], default=lambda value: value.to_dict())) == [
        {"id": 1, "mainField": "<b>Summary</b>", "type": "parent child", "linkTitle": "Custom title"},
        {"source": 1, "target": "tag"},
    ]
    tag = values.NoteNode("tag", [1], set(), "tag", isTag=True)
    assert tag.toJsNoteNode("highlight").to_dict() == {
        "id": "tag",
        "mainField": "tag",
        "type": "tag",
        "linkTitle": None,
    }


@pytest.mark.parametrize("remember", [False, True])
def test_graph_remembers_only_successful_submitted_filters(graph_runtime, monkeypatch, remember):
    graph_runtime.config["globalGraph-rememberSearch"] = remember
    defaults = graph_runtime.config.copy()
    graph = graph_runtime.graph
    module = graph_runtime.module
    manager = Mock()
    monkeypatch.setattr(module.mw, "addonManager", manager, raising=False)
    monkeypatch.setattr(module, "QColor", SimpleNamespace(fromRgb=lambda *args: args))
    query = Mock()
    monkeypatch.setattr(module, "QueryOp", query)
    graph.qColorToString = lambda color: "rgb(0,0,0)"
    graph.web = Mock()
    graph.inRefreshProcess = False
    graph.lineEdit = Mock()
    graph.lineEdit.text.return_value = "deck:current"
    graph.lineEdit2 = SimpleNamespace(text=lambda: "")
    graph.showSingleNodesCheckBox = SimpleNamespace(isChecked=lambda: True)
    graph.showTagNodesCheckBox = SimpleNamespace(isChecked=lambda: True)
    graph.showSuspendedNotesCheckBox = SimpleNamespace(isChecked=lambda: True)
    graph._applied_filters = graph._read_filters()
    graph.lineEdit.text.return_value = "tag:中文"
    graph._search()
    graph.lineEdit.text.return_value = "draft"
    manager.writeConfig.assert_not_called()
    query.call_args.kwargs["success"](([], []))
    assert manager.writeConfig.call_count == int(remember)
    assert graph_runtime.config == (
        dict(defaults, **{"globalGraph-lastSearch": graph._applied_filters}) if remember else defaults
    )
    if remember:
        saved = graph_runtime.config["globalGraph-lastSearch"]
        assert saved["globalGraph-defaultSearchText"] == "tag:中文"
        assert saved["globalGraph-defaultHighlightFilter"] == ""
        for name in ("SingleNode", "Tags", "Suspended"):
            assert saved["globalGraph-defaultShow" + name] is True
    graph._search()
    query.return_value.failure.call_args.args[0](RuntimeError("invalid query"))
    graph.refreshGlobalGraph(reason="background")
    query.call_args.kwargs["success"](([], []))
    assert graph.lastSearchState[0] == "tag:中文"
    assert manager.writeConfig.call_count == int(remember)


def test_local_settings_refresh_only_visible_graphs(graph_runtime, monkeypatch):
    panels = graph_runtime.editor_panels
    editor = Mock()
    editor.graphPage.isHidden.return_value = False
    panels.editors = {editor}
    panels.refreshPage = Mock()
    panels.refreshReviewerPanel = Mock()
    monkeypatch.setattr(graph_runtime.values, "addon", panels)
    graph_runtime.mw.state = "review"
    graph_runtime.reviewer.showGraphPage = True
    graph_runtime.reviewer.state = "question"
    graph_runtime.reviewer.card = Mock()
    view = graph_runtime.config_view
    view._views["local"] = Mock(settings="local", _closed=False)
    command = 'AnkiNoteLinker-config-ok{"showTagsInLocalGraph":true,"globalGraph-rememberSearch":true}'
    view.handlePycmd((False, None), command, view._views["local"])
    assert graph_runtime.settings["showTagsInLocalGraph"] is True
    assert graph_runtime.settings["globalGraph-rememberSearch"] is False
    panels.refreshPage.assert_called_once_with(
        editor, adaptScale=False, target="graphPage", reason="settings", center_global=False
    )
    panels.refreshReviewerPanel.assert_called_once_with(
        graph_runtime.reviewer.card, waitingForShowAnswer=True, graph_only=True
    )


def test_global_settings_are_independent_and_apply_live(graph_runtime):
    view = graph_runtime.config_view
    view._views["general"] = Mock(settings="general", _closed=False)
    view._views["global"] = Mock(settings="global", _closed=False)
    graph = graph_runtime.values.globalGraph = Mock()
    settings = graph_runtime.settings
    settings["globalGraph-rememberSearch"] = True
    settings["globalGraph-lastSearch"] = {"globalGraph-defaultSearchText": "tag:old"}
    prefix = "AnkiNoteLinker-config-ok"
    view.handlePycmd(
        (False, None), prefix + '{"globalGraph-rememberSearch":false,"location":"invalid"}', view._views["global"]
    )
    graph.apply_settings.assert_called_once_with({"globalGraph-rememberSearch": False})
    assert "globalGraph-lastSearch" not in settings
    assert settings["location"] != "invalid"
    view.handlePycmd((False, None), prefix + '{"globalGraph-rememberSearch":true}', view._views["general"])
    assert settings["globalGraph-rememberSearch"] is False


def test_global_settings_preserve_unsubmitted_search(graph_runtime):
    graph = graph_runtime.graph
    graph.refreshGlobalGraph = Mock()
    graph.lineEdit = Mock()
    graph.lineEdit2 = Mock()
    graph.showSingleNodesCheckBox = Mock()
    graph.showTagNodesCheckBox = Mock()
    graph.showSuspendedNotesCheckBox = Mock()
    graph.lineEdit.text.return_value = "tag:original"
    graph._applied_filters = graph._read_filters()
    graph.lineEdit.text.return_value = "draft"
    graph.lastSearchState = ("tag:original", "", False, False, False)
    graph._remember_filters = Mock()
    graph.apply_settings({"globalGraph-rememberSearch": True, "globalGraph-nodeColor": [1, 2, 3]})
    graph._remember_filters.assert_called_once_with(graph._applied_filters)
    graph.refreshGlobalGraph.reset_mock()
    graph.apply_settings({"globalGraph-defaultShowTags": True})
    graph.showTagNodesCheckBox.setChecked.assert_called_once_with(True)
    graph.lineEdit.setText.assert_not_called()
    assert graph._pending_filters["globalGraph-defaultSearchText"] == "tag:original"
    graph.refreshGlobalGraph.assert_called_once()
    graph_runtime.config["globalGraph-lastSearch"] = {"globalGraph-defaultSearchText": "tag:saved"}
    graph._restore_filters()
    graph.lineEdit.setText.assert_called_with(graph_runtime.config["globalGraph-defaultSearchText"])
    graph_runtime.config["globalGraph-rememberSearch"] = True
    graph._restore_filters()
    graph.lineEdit.setText.assert_called_with("tag:saved")


@pytest.mark.parametrize("interrupted", [False, True])
def test_pending_graph_refresh_rebuilds_all_notes(graph_runtime, monkeypatch, interrupted):
    context = graph_runtime
    graph = context.graph
    graph.inRefreshProcess = False
    graph.lastSearchState = ("", "", False, True, False)
    graph.lineEdit = SimpleNamespace(text=lambda: "")
    graph.lineEdit2 = SimpleNamespace(text=lambda: "")
    graph.showSingleNodesCheckBox = SimpleNamespace(isChecked=lambda: True)
    graph.showTagNodesCheckBox = SimpleNamespace(isChecked=lambda: False)
    graph.showSuspendedNotesCheckBox = SimpleNamespace(isChecked=lambda: True)
    graph.web = Mock()
    queued: list[dict[str, Callable[..., object]]] = []
    mock_query = Mock()
    mock_query.failure.return_value = mock_query

    def queue_query(**callbacks):
        queued.append(callbacks)
        return mock_query

    monkeypatch.setattr(context.module, "QueryOp", queue_query)
    first, second = SimpleNamespace(id=1), SimpleNamespace(id=2)
    graph._applied_filters = graph._read_filters()
    graph.refreshGlobalGraph(first)
    graph.refreshGlobalGraph(second)
    if interrupted:
        mock_query.failure.call_args.args[0](RuntimeError("interrupted rebuild"))
    else:
        queued[0]["success"](([], []))

    graph.rebuildCache = Mock()
    graph.updateNodeCache = Mock()
    graph.searchedIds = {first.id, second.id}
    collection = Mock()
    collection.find_notes.return_value = [first.id]
    queued[1]["op"](collection)
    graph.rebuildCache.assert_called_once()
    graph.updateNodeCache.assert_not_called()
    mock_query.failure.call_args.args[0](RuntimeError("failed rebuild"))
    assert graph.lastSearchState is None


def test_global_titles_are_replaced_on_edit_and_released_on_disable(graph_runtime):
    graph = graph_runtime.graph
    note = SimpleNamespace(id=1, fields=["Old"])
    other = SimpleNamespace(id=2, fields=[""])
    col = SimpleNamespace(find_notes=lambda _: [1, 2], get_note=lambda nid: note if nid == 1 else other)
    graph_runtime.values.addon.findChildLinkTitles = lambda nid, fields, rangeIdSet: {2: fields} if fields else {}
    graph.rebuildCache(col, "", "", False, True, showLinkTitles=True)
    assert graph.linkTitles == {1: {2: "Old"}}
    note.fields = ["New"]
    graph.updateNodeCache(note)
    assert graph.linkTitles == {1: {2: "New"}}
    note.fields = [""]
    graph.updateNodeCache(note)
    assert graph.linkTitles == {}
    assert graph.noteCache[2].parentIds == set()
    graph.rebuildCache(col, "", "", False, True, showLinkTitles=False)
    assert graph.linkTitles is None


@pytest.mark.parametrize("show_single", [False, True])
@pytest.mark.parametrize("show_titles", [False, True])
def test_global_graph_refresh_does_not_retain_transport_lists(graph_runtime, monkeypatch, show_single, show_titles):
    graph = graph_runtime.graph
    values = graph_runtime.values
    graph.noteCache = {
        1: values.NoteNode(1, [2], set(), "First"),
        2: values.NoteNode(2, [], {1}, "Second"),
        3: values.NoteNode(3, [], set(), "Single"),
    }
    graph.inRefreshProcess = False
    graph.lastSearchState = None
    graph.hlIds = {2}
    graph.lineEdit = SimpleNamespace(text=lambda: "")
    graph.lineEdit2 = SimpleNamespace(text=lambda: "")
    graph.showSingleNodesCheckBox = SimpleNamespace(isChecked=lambda: show_single)
    graph_runtime.config["globalGraph-defaultShowLinkTitles"] = show_titles
    graph.linkTitles = {1: {2: "Related"}} if show_titles else None
    graph.showTagNodesCheckBox = SimpleNamespace(isChecked=lambda: False)
    graph.showSuspendedNotesCheckBox = SimpleNamespace(isChecked=lambda: False)
    graph.rebuildCache = Mock()
    graph.web = SimpleNamespace(eval=Mock())
    graph.qColorToString = lambda color: "rgb(0,0,0)"
    monkeypatch.setattr(graph_runtime.module, "QColor", SimpleNamespace(fromRgb=lambda *args: args))

    class Query:
        def __init__(self, parent, op, success):
            self.op = op
            self.success = success

        def failure(self, callback):
            return self

        def run_in_background(self):
            self.success(self.op(object()))

    monkeypatch.setattr(graph_runtime.module, "QueryOp", Query)
    graph._applied_filters = graph._read_filters()
    graph.refreshGlobalGraph()

    script = graph.web.eval.call_args.args[0]
    decoder = json.JSONDecoder()
    nodes, offset = decoder.raw_decode(script.split("reloadPage(", 1)[1].lstrip())
    arguments = script.split("reloadPage(", 1)[1].lstrip()
    connections, _ = decoder.raw_decode(arguments[offset:].lstrip().removeprefix(",").lstrip())
    assert [node["id"] for node in nodes] == ([1, 2, 3] if show_single else [1, 2])
    assert nodes[1]["type"] == "highlight"
    assert connections == [{"source": 1, "target": 2, **({"title": "Related"} if show_titles else {})}]
    assert not hasattr(graph, "noteCacheList")
    assert not hasattr(graph, "linkCache")
    assert graph.inRefreshProcess is False
    assert len(graph.noteCache) == 3
