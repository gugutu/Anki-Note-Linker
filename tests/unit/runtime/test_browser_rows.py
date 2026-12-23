"""Test browser display changes without starting Anki or loading a collection."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest


@pytest.fixture
def browser_rows(monkeypatch):
    configuration = ModuleType("anki_note_linker.runtime.configuration")
    configuration.__dict__["config"] = {"hideNoteLinkIdsInBrowser": True}
    monkeypatch.setitem(sys.modules, configuration.__name__, configuration)
    path = Path(__file__).resolve().parents[3] / "src/addon/anki_note_linker/runtime/browser_rows.py"
    spec = importlib.util.spec_from_file_location("anki_note_linker.runtime.browser_rows", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("notes_mode", [False, True])
def test_cleans_only_note_text_columns(browser_rows, notes_mode):
    text = r"Before [one \[nested|nid1234567890123] [two|nid2345678901234] after"
    columns = ["noteFld", "question", "answer", "deck", "noteTags", "note", "custom"]
    row = SimpleNamespace(is_disabled=False, cells=[SimpleNamespace(text=text, is_rtl=True) for _ in columns])

    browser_rows.on_browser_did_fetch_row(1, notes_mode, row, columns)

    assert [cell.text for cell in row.cells] == ["Before one [nested two after"] * 3 + [text] * 4
    assert all(cell.is_rtl for cell in row.cells)


@pytest.mark.parametrize("enabled,disabled_row", [(False, False), (True, True)])
def test_disabled_setting_and_disabled_rows_are_unchanged(browser_rows, enabled, disabled_row):
    browser_rows.config["hideNoteLinkIdsInBrowser"] = enabled
    text = "[Title|nid1234567890123]"
    row = SimpleNamespace(is_disabled=disabled_row, cells=[SimpleNamespace(text=text)])
    browser_rows.on_browser_did_fetch_row(1, False, row, ["noteFld"])
    assert row.cells[0].text == text


def test_nonlinks_and_incomplete_links_are_preserved(browser_rows):
    text = "[unfinished|nid] [short|nid123] plain nid1234567890123 [new|new12345678] |nid1234567890123"
    row = SimpleNamespace(is_disabled=False, cells=[SimpleNamespace(text=text)])
    browser_rows.on_browser_did_fetch_row(1, False, row, ["noteFld"])
    assert row.cells[0].text == text
