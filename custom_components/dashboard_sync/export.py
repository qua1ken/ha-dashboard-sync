"""Erzeugt die Dateien im Repository aus Dashboard-Daten (design.md D9)."""

from __future__ import annotations

from collections.abc import Iterable
import logging
from typing import Any

import yaml

from .dashboards import DashboardInfo

_LOGGER = logging.getLogger(__name__)

DASHBOARD_DIR = "dashboards"
INDEX_PATH = "dashboards.yaml"


def dashboard_path(url_path: str) -> str:
    """Pfad der Datei eines Dashboards im Repository."""
    return f"{DASHBOARD_DIR}/{url_path}.yaml"


class _Dumper(yaml.SafeDumper):
    """Listen unter Schlüsseln einrücken, wie es HA-Nutzer gewohnt sind."""

    def increase_indent(self, flow: bool = False, indentless: bool = False) -> None:
        super().increase_indent(flow, False)


def _represent_str(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    # Mehrzeilige Texte (z. B. Markdown-Karten) als Block, damit Diffs lesbar sind
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_str)


def dump_yaml(data: Any) -> str:
    """YAML in UI-Reihenfolge, mit Umlauten und im Blockstil."""
    return yaml.dump(
        data,
        Dumper=_Dumper,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=1000,
    )


def render_dashboard(config: dict[str, Any]) -> str:
    """Inhalt von `dashboards/<url_path>.yaml`."""
    return dump_yaml(config)


def parse_index(content: bytes | None) -> dict[str, dict[str, Any]]:
    """Einträge aus `dashboards.yaml`, nach `url_path`.

    Ein fehlender oder unlesbarer Index ergibt keine Einträge.
    """
    if content is None:
        return {}
    try:
        data = yaml.safe_load(content)
    except (yaml.YAMLError, ValueError) as err:
        _LOGGER.warning("Ignoring unreadable %s: %s", INDEX_PATH, err)
        return {}
    entries = data.get("dashboards") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        _LOGGER.warning("Ignoring %s: no list of dashboards found", INDEX_PATH)
        return {}
    return {
        entry["url_path"]: entry
        for entry in entries
        if isinstance(entry, dict) and isinstance(entry.get("url_path"), str)
    }


def merge_index(
    dashboards: Iterable[DashboardInfo], current: bytes | None, paths: set[str]
) -> str:
    """Neuer Index, der Einträge nicht gesicherter Dashboards behält.

    Behalten werden Einträge, deren Datei in `paths` liegt: So bleiben Titel und
    Icon von Dashboards erhalten, die nur noch im Repository existieren.
    """
    dashboards = list(dashboards)
    included = {info.url_path for info in dashboards}
    keep = [
        entry
        for url_path, entry in parse_index(current).items()
        if url_path not in included and dashboard_path(url_path) in paths
    ]
    return render_index(dashboards, keep)


def render_index(
    dashboards: Iterable[DashboardInfo], keep: Iterable[dict[str, Any]] = ()
) -> str:
    """Inhalt von `dashboards.yaml`: Metadaten der Dashboards im Repository."""
    entries = [
        {
            "url_path": info.url_path,
            "title": info.title,
            "icon": info.icon,
            "show_in_sidebar": info.show_in_sidebar,
            "require_admin": info.require_admin,
        }
        for info in dashboards
    ]
    entries = sorted([*entries, *keep], key=lambda entry: entry["url_path"])
    return dump_yaml({"dashboards": entries})
