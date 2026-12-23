"""Editor panel creation, layout, refresh, and renderer switching."""

import json
import os
import weakref

from anki.notes import NoteId
from aqt import QHBoxLayout, QKeySequence, QSplitter, Qt, QVBoxLayout, QWidget, mw
from aqt.editor import Editor, EditorMode
from aqt.utils import tooltip
from aqt.webview import AnkiWebView

from . import state
from .configuration import config
from .i18n import getTr
from .lifecycle import cleanup_webview
from .state import (
    JsNoteNode,
    NoteNode,
    addon_path,
    append_local_tag_nodes,
    getWebFileLink,
    local_graph_connections,
    local_graph_script,
    log,
)
from .web_pages import legacy_graph_page, links_page, new_graph_page


class EditorPanelsMixin:
    def injectLinksPage(self, editor: Editor):
        editor.linksPage = AnkiWebView(parent=editor.innerSplitter, title="links_page")
        editor.linksPage.set_bridge_command(lambda s: s, editor)
        context = (
            "BROWSER"
            if editor.editorMode == EditorMode.BROWSER
            else "EDIT_CURRENT"
            if editor.editorMode == EditorMode.EDIT_CURRENT
            else "ADD_CARDS"
        )
        editor.linksPage.stdHtml(links_page(context))

    def injectGraphPage(self, editor: Editor):
        editor.graphPage = AnkiWebView(parent=editor.innerSplitter, title="graph_page")
        editor.graphPage.set_bridge_command(lambda s: s, editor)
        context = (
            "BROWSER"
            if editor.editorMode == EditorMode.BROWSER
            else "EDIT_CURRENT"
            if editor.editorMode == EditorMode.EDIT_CURRENT
            else "ADD_CARDS"
        )
        editor.graphPage.stdHtml(new_graph_page(context))

    def switchToOldRenderer(self, e):
        graph_page = getattr(e, "graphPage", None)
        if graph_page is None:
            return
        context = (
            "BROWSER"
            if e.editorMode == EditorMode.BROWSER
            else "EDIT_CURRENT"
            if e.editorMode == EditorMode.EDIT_CURRENT
            else "ADD_CARDS"
        )
        graph_page.stdHtml(legacy_graph_page(context))
        self.refreshPage(e, resetCenter=True, reason="Switch To Old Renderer")

    def switchReviewerGraphToOldRenderer(self):
        graph_page = getattr(mw.reviewer, "graphPage", None)
        if graph_page is None:
            return
        graph_page.stdHtml(legacy_graph_page("REVIEWER"))
        self.refreshReviewerPanel(mw.reviewer.card, waitingForShowAnswer=mw.reviewer.state != "answer")
        tooltip(
            getTr(
                'For better performance, select a display driver other than "Software" to enable the new renderer. The old renderer is no longer maintained.'
            ),
            10000,
        )

    def injectPage(self, editor: Editor):
        editor_reference = weakref.ref(editor)
        editor.web.destroyed.connect(lambda _object=None, reference=editor_reference: self._cleanupEditor(reference))
        self.injectShortcuts(editor.web)
        if not hasattr(editor, "note"):
            self.injectNewEditorScripts(editor)
        if editor.addMode:
            return

        editor.innerSplitter = QSplitter()
        editor.innerSplitter.setOrientation(Qt.Orientation.Vertical)
        if not config["showLinksPageAutomatically"] and not config["showGraphPageAutomatically"]:
            editor.innerSplitter.hide()
        else:
            if config["showLinksPageAutomatically"]:
                self.injectLinksPage(editor)
                editor.innerSplitter.addWidget(editor.linksPage)
            if config["showGraphPageAutomatically"]:
                self.injectGraphPage(editor)
                editor.innerSplitter.addWidget(editor.graphPage)

        editor.innerSplitter.setSizes(
            [int(r) * 10000 for r in config["splitRatioBetweenLinksPageAndGraphPage"].split(":")]
        )

        layout = editor.web.parentWidget().layout()
        if layout is None:
            layout = QVBoxLayout()
            editor.web.parentWidget().setLayout(layout)

        web_index = layout.indexOf(editor.web)
        layout.removeWidget(editor.web)

        wrappedWeb = QWidget()
        wrapLayout = QHBoxLayout()
        wrapLayout.setContentsMargins(0, 0, 0, 0)
        wrapLayout.setSpacing(0)
        wrappedWeb.setLayout(wrapLayout)
        wrapLayout.addWidget(editor.web)  # Wrap the web view layer by layer to improve compatibility with other plugins

        mainR, editorR = [int(r) * 10000 for r in config["splitRatio"].split(":")]
        location = config["location"]
        outerSplitter = QSplitter()

        if location == "left":
            outerSplitter.setOrientation(Qt.Orientation.Horizontal)
            outerSplitter.addWidget(editor.innerSplitter)
            outerSplitter.addWidget(wrappedWeb)
            sizes = [editorR, mainR]
        elif location == "right":
            outerSplitter.setOrientation(Qt.Orientation.Horizontal)
            outerSplitter.addWidget(wrappedWeb)
            outerSplitter.addWidget(editor.innerSplitter)
            sizes = [mainR, editorR]
        else:
            raise ValueError("Invalid value for config key location")

        outerSplitter.setSizes(sizes)
        layout.insertWidget(web_index, outerSplitter)

    def _cleanupEditor(self, editor_reference):
        editor = editor_reference()
        if editor is None:
            return
        self.editors.discard(editor)
        cleanup_webview(editor, "linksPage")
        cleanup_webview(editor, "graphPage")

    def injectButton(self, buttons: list[str], editor: Editor):
        if editor.addMode:
            return

        def toggleLinksPage(e: Editor):
            if hasattr(e, "linksPage"):
                if e.linksPage.isHidden():
                    e.innerSplitter.show()
                    e.linksPage.show()
                    self.refreshPage(e, target="linksPage", reason="toggleLinksPage")
                else:
                    e.linksPage.hide()
                    if not hasattr(e, "graphPage") or e.graphPage.isHidden():
                        e.innerSplitter.hide()
            else:
                self.injectLinksPage(e)
                e.innerSplitter.insertWidget(0, e.linksPage)
                editor.innerSplitter.setSizes(
                    [int(r) * 10000 for r in config["splitRatioBetweenLinksPageAndGraphPage"].split(":")]
                )
                e.innerSplitter.show()
                self.refreshPage(e, target="linksPage", reason="toggleLinksPage")

        def toggleGraphPage(e: Editor):
            if hasattr(e, "graphPage"):
                if e.graphPage.isHidden():
                    e.innerSplitter.show()
                    e.graphPage.show()
                    self.refreshPage(e, target="graphPage", reason="toggleGraphPage")
                else:
                    e.graphPage.hide()
                    if not hasattr(e, "linksPage") or e.linksPage.isHidden():
                        e.innerSplitter.hide()
            else:
                self.injectGraphPage(e)
                e.innerSplitter.addWidget(e.graphPage)
                editor.innerSplitter.setSizes(
                    [int(r) * 10000 for r in config["splitRatioBetweenLinksPageAndGraphPage"].split(":")]
                )
                e.innerSplitter.show()
                self.refreshPage(e, target="graphPage", reason="toggleGraphPage")

        icons_dir = os.path.join(addon_path, "icons")
        toggleLinksPageButton = editor.addButton(
            icon=os.path.join(icons_dir, "showLinksPage.svg"),
            cmd="_editor_toggle_links",
            tip=getTr("Toggle Links Panel"),
            func=toggleLinksPage,
            disables=False,
        )
        toggleGraphPageButton = editor.addButton(
            icon=os.path.join(icons_dir, "showGraphPage.svg"),
            cmd="_editor_toggle_graph",
            tip=getTr("Toggle Graph Panel"),
            func=toggleGraphPage,
            disables=False,
        )
        buttons.append(toggleLinksPageButton)
        buttons.append(toggleGraphPageButton)

    def _isPanelsShow(self, e: Editor):
        links_page = getattr(e, "linksPage", None)
        graph_page = getattr(e, "graphPage", None)
        return (
            links_page is not None and not links_page.isHidden(),
            graph_page is not None and not graph_page.isHidden(),
        )

    def refreshPage(
        self, editor: Editor, resetCenter: bool = False, adaptScale: bool = True, target="all", reason: str = ""
    ):
        note = self.getEditorNote(editor)
        if note is None or editor.addMode:
            return
        panelShows = self._isPanelsShow(editor)
        if not panelShows[0] and not panelShows[1]:
            return

        log(f"-----refresh page: {reason}, at", editor)

        currentId = note.id
        showGraphLinkTitles = config["showLinkTitlesInLocalGraph"]
        graphTitles = {} if panelShows[1] and target != "linksPage" and showGraphLinkTitles else None
        currentNode = self.noteToNoteNode(note, graphTitles)
        showForwardLinkTitle = config["showForwardLinkTitleInLinksPage"]
        childLinkTitles = (
            graphTitles.get(currentId, {})
            if graphTitles is not None
            else self.findChildLinkTitles(currentId, " ".join(note.fields))
            if showForwardLinkTitle or showGraphLinkTitles
            else {}
        )
        editor.noteNode = currentNode
        editor.childLinkTitles = childLinkTitles

        parentNodes: set[NoteNode] = set()
        parentNodeIds: set[NoteId] = set()
        childNodes: list[NoteNode] = []
        parentJsNodes: list[JsNoteNode] = []
        childJsNodes: list[JsNoteNode] = []
        duplicatedJsNodeIds: set[int] = set()

        for parentId in currentNode.parentIds:
            parentNode = self.idToNoteNode(parentId, graphTitles)
            parentNodes.add(parentNode)
            parentNodeIds.add(parentId)
            parentJsNodes.append(parentNode.toJsNoteNode("parent"))

        for childId in currentNode.childIds:
            childNode = self.idToNoteNode(childId, graphTitles)
            childNodes.append(childNode)
            jsNode = childNode.toJsNoteNode("child")
            if showForwardLinkTitle:
                jsNode.linkTitle = childLinkTitles.get(childId, None)
            childJsNodes.append(jsNode)
            if childNode.id in parentNodeIds:  # When a node is both a parent node and a child node
                jsNode.type = "parent child"
                duplicatedJsNodeIds.add(jsNode.id)

        allNodes = parentNodes | set(childNodes) | {currentNode}
        allJsNodes = (
            childJsNodes
            + [x for x in parentJsNodes if x.id not in duplicatedJsNodeIds]
            + [currentNode.toJsNoteNode("me")]
        )

        links_page = getattr(editor, "linksPage", None)
        if target != "graphPage" and panelShows[0] and links_page is not None:
            links_page.eval(
                f"""reloadPage(
                    {json.dumps(parentJsNodes, default=lambda o: o.to_dict())},
                    {json.dumps(childJsNodes, default=lambda o: o.to_dict())},
                    false,
                    {json.dumps(config["showForwardLinkTitleInLinksPage"])}
                )"""
            )
        graph_page = getattr(editor, "graphPage", None)
        if target != "linksPage" and panelShows[1] and graph_page is not None:
            allConnections = local_graph_connections(allNodes, graphTitles or {})
            editor.localGraphTags = tuple(note.tags) if config["showTagsInLocalGraph"] else ()
            append_local_tag_nodes(currentId, editor.localGraphTags, allJsNodes, allConnections)
            graph_page.eval(local_graph_script(allJsNodes, allConnections, resetCenter, adaptScale, config))
            try:
                if state.globalGraph is not None:
                    state.globalGraph.centerOnNote(currentId)
            except (AttributeError, RuntimeError) as error:
                log("Unable to center the closing global graph window:", error)

    def appendJsToEditor(self, web_content, context):
        """Enable the editor to support shortcut keys and double-click nid trigger operations"""
        if not isinstance(context, Editor):
            return
        web_content.head += f'<script src="{getWebFileLink("dist/editor.js")}"></script>'

    def injectNewEditorScripts(self, editor):
        """Install listeners after Svelte has mounted; stdHtml hooks do not run here."""
        actions = (
            (
                "insertLinkWithClipboardID",
                "Insert link with copied note ID",
                "shortcuts-insertLinkWithClipboardID",
                True,
            ),
            ("insertNewLink", "Insert new link", "shortcuts-insertNewLink", True),
            ("insertLinkTemplate", "Insert link template", "shortcuts-insertLinkTemplate", True),
            ("copyNoteID", "Copy current note ID", "shortcuts-copyNoteID", False),
            ("copyNoteLink", "Copy current note link", "shortcuts-copyNoteLink", False),
            ("openNoteInNewEditor", "Open current note in new window", "shortcuts-openNoteInNewWindow", False),
        )
        settings = {
            "addMode": editor.addMode,
            "menuItems": [
                {
                    "action": action,
                    "label": getTr(label),
                    "shortcut": QKeySequence(config[key]).toString(QKeySequence.SequenceFormat.NativeText),
                    "requiresField": requiresField,
                }
                for action, label, key, requiresField in actions
            ],
        }
        editor.web.eval(
            f"""(() => {{
                const initialize = () => window.AnkiNoteLinkerEditor.initialize({json.dumps(settings)});
                if (window.AnkiNoteLinkerEditor) {{
                    initialize();
                    return;
                }}
                const script = document.createElement('script');
                script.src = {json.dumps(getWebFileLink("dist/editor.js"))};
                script.addEventListener('load', initialize, {{ once: true }});
                document.head.appendChild(script);
            }})()"""
        )
