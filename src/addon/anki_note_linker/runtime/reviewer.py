"""Reviewer panel lifecycle, layout, and data refresh behavior."""

import json
from typing import Optional

from anki.cards import Card
from anki.notes import NoteId
from aqt import QAction, QMenu, QSplitter, Qt, QVBoxLayout, QWidget, mw, qconnect
from aqt.main import MainWindowState
from aqt.reviewer import Reviewer
from aqt.webview import AnkiWebView

from . import state
from .configuration import ConfigView, config
from .i18n import getTr
from .lifecycle import cleanup_webview
from .state import JsNoteNode, NoteNode, append_local_tag_nodes, local_graph_connections, local_graph_script, log
from .web_pages import links_page, new_graph_page


class ReviewerMixin:
    _reviewer_cleanup_in_progress = False
    _reviewer_panel_update_in_progress = False
    _reviewer_cleanup_pending = False

    def onStateChange(self, newState: MainWindowState, oldState: MainWindowState):
        if newState == "review":
            self._updateReviewerPanels(
                config["showLinksPageInReviewerAutomatically"],
                config["showGraphPageInReviewerAutomatically"],
            )

    def onReviewerStateWillChange(self, newState: MainWindowState, oldState: MainWindowState):
        # Anki sets mw.state before this hook, so restoring focus won't refresh the review queue.
        if oldState in ("review", "resetRequired") and newState not in ("review", "resetRequired"):
            self.onReviewerEnd()

    def onProfileWillClose(self):
        if state.globalGraph is not None:
            state.globalGraph.close()
        ConfigView.close_all()
        self.onReviewerEnd()

    def onReviewerEnd(self):
        if self._reviewer_cleanup_in_progress:
            return
        if self._reviewer_panel_update_in_progress:
            # Qt can deliver a focus change while the central widget is being reparented.
            self._reviewer_cleanup_pending = True
            return
        self._reviewer_cleanup_in_progress = True
        try:
            reviewer = mw.reviewer
            reviewer.showLinksPage = False
            reviewer.showGraphPage = False
            if hasattr(reviewer, "linksPageSplitter"):
                linksPageSplitter = reviewer.linksPageSplitter
                mw.setCentralWidget(mw.mwWidget)
                mw.mwWidget.setParent(mw)
                linksPageSplitter.deleteLater()
                del reviewer.linksPageSplitter
            for attribute in ("linksPage", "graphPage"):
                cleanup_webview(reviewer, attribute)
                if hasattr(reviewer, attribute):
                    delattr(reviewer, attribute)
            if hasattr(reviewer, "panelSplitter"):
                del reviewer.panelSplitter
        finally:
            self._reviewer_cleanup_in_progress = False

    def onToggleReviewerLinksPanel(self, checked: bool):
        self._updateReviewerPanels(checked, getattr(mw.reviewer, "showGraphPage", False))

    def onToggleReviewerGraphPanel(self, checked: bool):
        self._updateReviewerPanels(getattr(mw.reviewer, "showLinksPage", False), checked)

    def _updateReviewerPanels(self, show_links: bool, show_graph: bool):
        if self._reviewer_cleanup_in_progress or self._reviewer_panel_update_in_progress:
            return
        reviewer = mw.reviewer
        if mw.state != "review" or reviewer.card is None:
            return

        self._reviewer_panel_update_in_progress = True
        try:
            reviewer.showLinksPage = show_links
            reviewer.showGraphPage = show_graph
            if show_links or show_graph:
                self.injectReviewerPanelsToMainWindow()
            if self._reviewer_cleanup_pending:
                return
            if show_links and not hasattr(reviewer, "linksPage"):
                self.ensureReviewerLinksPage()
            if self._reviewer_cleanup_pending:
                return
            if show_graph and not hasattr(reviewer, "graphPage"):
                self.ensureReviewerGraphPage()
            if self._reviewer_cleanup_pending:
                return
            self.updateReviewerPanelVisibility()
            if (show_links or show_graph) and not self._reviewer_cleanup_pending:
                self.refreshReviewerPanel(reviewer.card, waitingForShowAnswer=reviewer.state != "answer")
        finally:
            self._reviewer_panel_update_in_progress = False
            if self._reviewer_cleanup_pending:
                self._reviewer_cleanup_pending = False
                self.onReviewerEnd()

    def injectContextMenuToReviewer(self, reviewer: Reviewer, menu: QMenu):
        toggleLinksAction = QAction(menu)
        toggleLinksAction.setText(getTr("Show Links Panel"))
        toggleLinksAction.setCheckable(True)
        toggleLinksAction.setChecked(getattr(reviewer, "showLinksPage", False))

        toggleGraphAction = QAction(menu)
        toggleGraphAction.setText(getTr("Show Graph Panel"))
        toggleGraphAction.setCheckable(True)
        toggleGraphAction.setChecked(getattr(reviewer, "showGraphPage", False))

        qconnect(toggleLinksAction.triggered, self.onToggleReviewerLinksPanel)
        qconnect(toggleGraphAction.triggered, self.onToggleReviewerGraphPanel)
        menu.addSeparator()
        menu.addAction(toggleLinksAction)
        menu.addAction(toggleGraphAction)
        menu.addSeparator()

    def refreshReviewerPanel(self, card: Optional[Card], waitingForShowAnswer=False, *, graph_only=False):
        if card is None or self._reviewer_cleanup_pending:
            return
        if not hasattr(mw.reviewer, "linksPage") and not hasattr(mw.reviewer, "graphPage"):
            return
        links_show = not graph_only and getattr(mw.reviewer, "showLinksPage", False)
        graph_show = getattr(mw.reviewer, "showGraphPage", False)
        if links_show or graph_show:
            log("-----refresh reviewer panel")
            if waitingForShowAnswer:
                if links_show and hasattr(mw.reviewer, "linksPage"):
                    mw.reviewer.linksPage.eval(
                        f"reloadPage([], [], waitingForShowAnswer = true, {json.dumps(config['showForwardLinkTitleInLinksPage'])})"
                    )
                if graph_show and hasattr(mw.reviewer, "graphPage"):
                    mw.reviewer.graphPage.eval(local_graph_script([], [], False, False, config))
                return

            note = card.note()
            graphTitles = {} if graph_show and config["showLinkTitlesInLocalGraph"] else None
            currentNode = self.noteToNoteNode(note, graphTitles)
            showForwardLinkTitle = config["showForwardLinkTitleInLinksPage"]
            childLinkTitles = (
                graphTitles.get(currentNode.id, {})
                if graphTitles is not None
                else self.findChildLinkTitles(currentNode.id, " ".join(note.fields))
                if showForwardLinkTitle
                else {}
            )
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

            if links_show and hasattr(mw.reviewer, "linksPage"):
                mw.reviewer.linksPage.eval(
                    f"""reloadPage(
                                {json.dumps(parentJsNodes, default=lambda o: o.to_dict())},
                                {json.dumps(childJsNodes, default=lambda o: o.to_dict())},
                                false,
                                {json.dumps(config["showForwardLinkTitleInLinksPage"])}
                            )"""
                )

            if graph_show and hasattr(mw.reviewer, "graphPage"):
                allNodes = parentNodes | set(childNodes) | {currentNode}
                allJsNodes = (
                    childJsNodes
                    + [x for x in parentJsNodes if x.id not in duplicatedJsNodeIds]
                    + [currentNode.toJsNoteNode("me")]
                )
                allConnections = local_graph_connections(allNodes, graphTitles or {})
                if config["showTagsInLocalGraph"]:
                    append_local_tag_nodes(currentNode.id, note.tags, allJsNodes, allConnections)
                mw.reviewer.graphPage.eval(
                    local_graph_script(allJsNodes, allConnections, not graph_only, not graph_only, config)
                )
            try:
                if not graph_only and state.globalGraph is not None:
                    state.globalGraph.centerOnNote(card.note().id)
            except (AttributeError, RuntimeError) as error:
                log("Unable to center the closing global graph window:", error)

    def injectReviewerPanelsToMainWindow(self):
        if hasattr(mw.reviewer, "linksPageSplitter"):
            return
        mw.reviewer.linksPageSplitter = QSplitter()
        mw.reviewer.panelSplitter = QSplitter()
        mw.reviewer.panelSplitter.setOrientation(Qt.Orientation.Vertical)
        mw.mwWidget = mw.centralWidget()
        wrappedMwWidget = QWidget()
        wrappedMwLayout = QVBoxLayout(wrappedMwWidget)
        wrappedMwLayout.setContentsMargins(0, 0, 0, 0)
        wrappedMwLayout.setSpacing(0)
        wrappedMwWidget.setLayout(wrappedMwLayout)
        wrappedMwLayout.addWidget(mw.mwWidget)
        mw.mwWidget.setParent(wrappedMwWidget)

        mwR, panelR = [int(r) * 10000 for r in config["splitRatioBetweenReviewerAndPanel"].split(":")]
        location = config["positionRelativeToReviewer"]

        if location == "left":
            mw.reviewer.panelSplitter.setContentsMargins(10, 0, 0, 0)
            mw.reviewer.linksPageSplitter.setOrientation(Qt.Orientation.Horizontal)
            mw.reviewer.linksPageSplitter.addWidget(mw.reviewer.panelSplitter)
            mw.reviewer.linksPageSplitter.addWidget(wrappedMwWidget)
            sizes = [panelR, mwR]
        elif location == "right":
            mw.reviewer.panelSplitter.setContentsMargins(0, 0, 10, 0)
            mw.reviewer.linksPageSplitter.setOrientation(Qt.Orientation.Horizontal)
            mw.reviewer.linksPageSplitter.addWidget(wrappedMwWidget)
            mw.reviewer.linksPageSplitter.addWidget(mw.reviewer.panelSplitter)
            sizes = [mwR, panelR]
        else:
            raise ValueError("Invalid value for config key location")

        mw.reviewer.linksPageSplitter.setSizes(sizes)
        mw.setCentralWidget(mw.reviewer.linksPageSplitter)

    def ensureReviewerLinksPage(self):
        if hasattr(mw.reviewer, "linksPage"):
            return
        mw.reviewer.linksPage = AnkiWebView(parent=mw.reviewer.panelSplitter, title="links_page")
        mw.reviewer.linksPage.set_bridge_command(lambda s: s, mw.reviewer.linksPage)
        mw.reviewer.linksPage.stdHtml(links_page("REVIEWER"))
        mw.reviewer.panelSplitter.addWidget(mw.reviewer.linksPage)

    def ensureReviewerGraphPage(self):
        if hasattr(mw.reviewer, "graphPage"):
            return
        mw.reviewer.graphPage = AnkiWebView(parent=mw.reviewer.panelSplitter, title="graph_page")
        mw.reviewer.graphPage.set_bridge_command(lambda s: s, mw.reviewer.graphPage)
        mw.reviewer.graphPage.stdHtml(new_graph_page("REVIEWER"))
        mw.reviewer.panelSplitter.addWidget(mw.reviewer.graphPage)

    def updateReviewerPanelVisibility(self):
        if not hasattr(mw.reviewer, "panelSplitter"):
            return
        linksShow = getattr(mw.reviewer, "showLinksPage", False)
        graphShow = getattr(mw.reviewer, "showGraphPage", False)
        if linksShow and hasattr(mw.reviewer, "linksPage"):
            mw.reviewer.linksPage.show()
        elif hasattr(mw.reviewer, "linksPage"):
            mw.reviewer.linksPage.hide()
        if graphShow and hasattr(mw.reviewer, "graphPage"):
            mw.reviewer.graphPage.show()
        elif hasattr(mw.reviewer, "graphPage"):
            mw.reviewer.graphPage.hide()

        if linksShow and graphShow and hasattr(mw.reviewer, "linksPage") and hasattr(mw.reviewer, "graphPage"):
            topR, bottomR = [int(r) * 10000 for r in config["splitRatioBetweenLinksPageAndGraphPage"].split(":")]
            mw.reviewer.panelSplitter.setSizes([topR, bottomR])

        if linksShow or graphShow:
            mw.reviewer.panelSplitter.show()
        else:
            mw.reviewer.panelSplitter.hide()
