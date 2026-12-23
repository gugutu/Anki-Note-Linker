"""Shared runtime paths, graph value objects, and preview state."""

import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Union

import anki
from anki.notes import NoteId
from aqt import gui_hooks, mw
from aqt.browser.previewer import BrowserPreviewer

from ..config.schema import local_graph_colors
from .lifecycle import remove_hook_safely


def log(*args):
    debug = 0
    if debug:
        print(*args)


mw.addonManager.setWebExports(__name__, "web/.*")
_ADDON_ROOT = Path(__file__).resolve().parents[2]
addon_path = str(_ADDON_ROOT)
addon_folder = _ADDON_ROOT.name
links_html = (_ADDON_ROOT / "web" / "links.html").read_text(encoding="utf-8")
graph_html = (_ADDON_ROOT / "web" / "graph.html").read_text(encoding="utf-8")
newGraph_html = (_ADDON_ROOT / "web" / "newGraph.html").read_text(encoding="utf-8")
config_html = (_ADDON_ROOT / "web" / "config.html").read_text(encoding="utf-8")


def getWebFileLink(fileName: str):
    return f"http://127.0.0.1:{mw.mediaServer.getPort()}/_addons/{addon_folder}/web/{fileName}"


globalGraph = None
addon = None


class Connection:
    __slots__ = ("source", "target")

    def __init__(self, source_id, target_id):
        self.source = source_id
        self.target = target_id

    def to_dict(self):
        return {"source": self.source, "target": self.target}


class TitledConnection(Connection):
    __slots__ = ("title",)

    def __init__(self, source_id, target_id, title: str):
        super().__init__(source_id, target_id)
        self.title = title

    def to_dict(self):
        return {**super().to_dict(), "title": self.title}


class NoteNode:
    __slots__ = ("id", "childIds", "parentIds", "mainField", "isTag")

    def __init__(
        self, nid: NoteId, childIds: list[NoteId], parentIds: set[NoteId], mainField: str, isTag: bool = False
    ):
        self.id = nid
        self.childIds: list[NoteId] = childIds
        self.parentIds: set[NoteId] = parentIds
        self.mainField: str = mainField
        self.isTag: bool = isTag

    def toJsNoteNode(self, type):
        return JsNoteNode(self.id, self.mainField, "tag" if self.isTag else type)


class JsNoteNode:
    __slots__ = ("id", "mainField", "type", "linkTitle")

    def __init__(self, nid: Union[int, str], mainField: str, type: str, linkTitle: Optional[str] = None):
        self.id = nid
        self.mainField = mainField
        self.type = type
        self.linkTitle = linkTitle

    def to_dict(self):
        return {"id": self.id, "mainField": self.mainField, "type": self.type, "linkTitle": self.linkTitle}


def append_local_tag_nodes(
    note_id: NoteId, tags: Iterable[str], nodes: list[JsNoteNode], connections: list[Connection]
) -> None:
    """Add only the current note's tags to its local graph snapshot."""
    for tag in dict.fromkeys(tags):
        if tag:
            nodes.append(JsNoteNode(tag, tag, "tag"))
            connections.append(Connection(tag, note_id))


def local_graph_connections(
    nodes: Iterable[NoteNode], titles: Mapping[NoteId, Mapping[NoteId, str]]
) -> list[Connection]:
    """Build one directed edge per visible note pair, with optional titles."""
    by_id = {node.id: node for node in nodes}
    connections: list[Connection] = []
    for node in by_id.values():
        node_titles = titles.get(node.id, {})
        for child_id in node.childIds:
            if child_id in by_id:
                title = node_titles.get(child_id)
                connections.append(
                    TitledConnection(node.id, child_id, title) if title else Connection(node.id, child_id)
                )
    return connections


def local_graph_script(
    nodes: list[JsNoteNode],
    connections: list[Connection],
    reset_center: bool,
    adapt_scale: bool,
    config: Mapping[str, Any],
) -> str:
    """Serialize a local graph with its own palette for either renderer."""
    colors = local_graph_colors(config)

    def rgb(key: str) -> str:
        return "rgb({},{},{})".format(*colors[key])

    arguments = (
        nodes,
        connections,
        reset_center,
        adapt_scale,
        None,
        None,
        rgb("localGraph-tagNodeColor"),
        colors["localGraph-backgroundColor"],
        "none",
        {
            "current": colors["localGraph-currentNodeColor"],
            "forward": rgb("localGraph-forwardNodeColor"),
            "backlink": rgb("localGraph-backlinkNodeColor"),
        },
    )
    return "reloadPage(" + ",".join(json.dumps(value, default=lambda obj: obj.to_dict()) for value in arguments) + ")"


class PreviewState:
    def __init__(self, cards):
        self.previewer: Optional[BrowserPreviewer] = None
        self.cards = cards
        self.index = 0
        self.card = cards[self.index]
        self.singleCard = True
        self._close_pending = False
        gui_hooks.operation_did_execute.append(self.onOp)

    def onOp(self, changes: anki.collection.OpChanges, handler):
        previewer = self.previewer
        if (changes.note_text or changes.card) and previewer is not None and not self._close_pending:
            try:
                previewer.render_card()
            except anki.errors.NotFoundError:
                # Closing removes this callback from Anki's live hook list.
                self._close_pending = True

                def close_missing_preview():
                    self._close_pending = False
                    if self.previewer is previewer:
                        previewer.close()

                mw.progress.single_shot(0, close_missing_preview, False)

    def onNextCard(self):
        if self.has_next_card() and self.previewer is not None:
            self.index += 1
            try:
                self.card = self.cards[self.index]
                self.previewer.render_card()
            except anki.errors.NotFoundError:
                self.index -= 1
                self.card = self.cards[self.index]
            except IndexError:
                self.index -= 1

    def onPreviousCard(self):
        if self.has_previous_card() and self.previewer is not None:
            self.index -= 1
            try:
                self.card = self.cards[self.index]
                self.previewer.render_card()
            except anki.errors.NotFoundError:
                self.index += 1
                self.card = self.cards[self.index]
            except IndexError:
                self.index += 1

    def has_previous_card(self):
        return self.index > 0

    def has_next_card(self):
        return self.index < len(self.cards) - 1

    def setPreviewer(self, previewer):
        self.previewer = previewer

    def cleanUpState(self):
        remove_hook_safely(gui_hooks.operation_did_execute, self.onOp)
        self.previewer = None
