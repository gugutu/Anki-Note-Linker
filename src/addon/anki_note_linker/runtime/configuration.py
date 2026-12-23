"""
AGPL3 LICENSE
Author Wang Rui <https://github.com/gugutu>
"""

import json
import re
from typing import Any

import anki

try:
    from anki.utils import is_mac
except ImportError:
    from anki.utils import isMac as is_mac
from aqt import Qt, QVBoxLayout, QWidget, mw
from aqt.utils import restoreGeom, saveGeom
from aqt.webview import AnkiWebView

from ..config.migration import migrate_config
from ..config.schema import GRAPH_ZOOM_SETTINGS, default_config, graph_zoom_config
from . import state
from .i18n import getTr
from .lifecycle import cleanup_webview, enable_immediate_profile_close
from .state import config_html, getWebFileLink

defaultConfig = default_config(is_mac)
graphZoomConfigSpec = {
    config_key: {
        "key": setting.runtime_key,
        "default": setting.default,
        "min": setting.minimum,
        "max": setting.maximum,
    }
    for config_key, setting in GRAPH_ZOOM_SETTINGS.items()
}


def getGraphZoomConfig() -> dict[str, float]:
    return graph_zoom_config(config)


raw_config = mw.addonManager.getConfig(__name__) or {}
config = migrate_config(raw_config, defaultConfig)
if config != raw_config:
    mw.addonManager.writeConfig(__name__, config)


_PAGES = {
    "general": ("Anki-Note-Linker Config", "AnkiNoteLinkerConfig"),
    "global": ("Global Graph Settings", "AnkiNoteLinkerGraphConfig"),
    "local": ("Local Graph Settings", "AnkiNoteLinkerLocalGraphConfig"),
}


def _settings_page(key):
    if key.startswith("globalGraph-"):
        return "global"
    if key.startswith("localGraph-") or key in {
        "showGraphPageAutomatically",
        "showGraphPageInReviewerAutomatically",
        "showTagsInLocalGraph",
        "showLinkTitlesInLocalGraph",
    }:
        return "local"
    return "general"


class ConfigView(QWidget):
    _views: dict[str, "ConfigView"] = {}

    def __init__(self, settings="general"):
        super().__init__()
        self._closed = False
        self.settings = settings
        title, geometry = _PAGES[settings]
        self.setWindowTitle(getTr(title))
        restoreGeom(self, geometry, default_size=(530, 550))
        # Keep Anki's main-window actions, including macOS Quit, available.
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setMinimumWidth(530)
        outerLayout = QVBoxLayout()
        self.setLayout(outerLayout)
        self.web = AnkiWebView(self, title="AnkiNoteLinkerConfig")
        user_config = json.dumps(config).replace("<", "\\u003c")
        self.web.stdHtml(
            f'<script>document.documentElement.dataset.settings = "{settings}"</script>'
            f'<script>const ankiLanguage = "{anki.lang.current_lang}"</script>'
            f"<script>const isMac = {json.dumps(is_mac)}</script>"
            f"<script>const defaultConfig = {json.dumps(defaultConfig, default=lambda o: o.__dict__)}</script>"
            f"<script>const userConfig = {user_config}</script>"
            f'<script src="{getWebFileLink("js/translation.js")}"></script>'
            + config_html
            + f'<script src="{getWebFileLink("dist/config.js")}"></script>'
        )
        self.web.set_bridge_command(lambda s: s, self)
        outerLayout.addWidget(self.web)
        outerLayout.setContentsMargins(0, 0, 0, 0)
        enable_immediate_profile_close(self)

    @staticmethod
    def openConfigView():
        ConfigView._open("general")

    @staticmethod
    def openGraphSettings():
        ConfigView._open("global")

    @classmethod
    def _open(cls, settings):
        view = cls._views.get(settings)
        if view is None:
            view = cls._views[settings] = cls(settings)
        if view.isMinimized():
            view.showNormal()
        else:
            view.show()
        view.raise_()
        view.activateWindow()

    @classmethod
    def close_all(cls):
        for view in tuple(cls._views.values()):
            view.close()

    def closeEvent(self, event):
        if self._closed:
            event.accept()
            return
        self._closed = True
        saveGeom(self, _PAGES[self.settings][1])
        cleanup_webview(self, "web")
        if ConfigView._views.get(self.settings) is self:
            del ConfigView._views[self.settings]
        event.accept()

    @staticmethod
    def handlePycmd(handled: tuple[bool, Any], message, context: Any):
        if message == "AnkiNoteLinker-openLocalSettings" and context is not None:
            if (
                context is ConfigView._views.get("general")
                or context is getattr(mw.reviewer, "graphPage", None)
                or any(context is editor for editor in state.addon.editors)
            ):
                ConfigView._open("local")
                return True, None
            return handled
        if not message.startswith("AnkiNoteLinker-config-") and message != "AnkiNoteLinker-openGraphSettings":
            return handled
        view = next((item for item in ConfigView._views.values() if item is context), None)
        if view is None or view._closed:
            return handled
        settings = view.settings
        if settings == "general" and message == "AnkiNoteLinker-openGraphSettings":
            ConfigView.openGraphSettings()
            return True, None
        if message == "AnkiNoteLinker-config-cancel":
            view.close()
            return True, None
        elif re.match(r"AnkiNoteLinker-config-ok.*}", message):
            changes = {
                key: value
                for key, value in json.loads(message[24:]).items()
                if key in defaultConfig and _settings_page(key) == settings and config.get(key) != value
            }
            config.update(changes)
            if settings == "global":
                if not config["globalGraph-rememberSearch"]:
                    config.pop("globalGraph-lastSearch", None)
                elif state.globalGraph is None:
                    saved = config.get("globalGraph-lastSearch")
                    if isinstance(saved, dict):
                        for key in changes.keys() & saved.keys():
                            saved[key] = changes[key]
            mw.addonManager.writeConfig(__name__, config)
            view.close()
            if settings == "local" and changes:
                state.addon.refreshLocalGraphs()
            if settings == "global" and changes and state.globalGraph is not None:
                state.globalGraph.apply_settings(changes)
            return True, None
        else:
            return handled


mw.addonManager.setConfigAction(__name__, ConfigView.openConfigView)
