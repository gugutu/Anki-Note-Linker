"""Presentation-only cleanup of note links in Anki's browser table."""

from ..core.links import replace_note_links_with_titles
from .configuration import config

_NOTE_TEXT_COLUMNS = frozenset(("noteFld", "question", "answer"))


def on_browser_did_fetch_row(_item_id, _is_note, row, columns) -> None:
    """Remove link markup from displayed note text without changing the collection."""
    if not config.get("hideNoteLinkIdsInBrowser", True) or row.is_disabled:
        return

    for column, cell in zip(columns, row.cells):
        if column in _NOTE_TEXT_COLUMNS and "|nid" in cell.text:
            cell.text = replace_note_links_with_titles(cell.text)
