"""Erzeugt die Dateien im Repository aus Dashboard-Daten (design.md D9)."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import asdict
import logging
from typing import Any

import yaml

from .dashboards import Metadata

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


def update_index(
    index: dict[str, dict[str, Any]],
    changed: Mapping[str, Metadata],
    paths: Collection[str],
) -> str | None:
    """Neuer Index mit den eigenen Änderungen, `None` ohne Unterschied.

    Alle anderen Einträge bleiben, wie sie sind, solange ihre Datei in `paths`
    liegt: Sie gehören anderen Instanzen oder nur im Repository vorhandenen
    Dashboards.
    """
    entries = {
        url_path: entry
        for url_path, entry in index.items()
        if dashboard_path(url_path) in paths
    }
    for url_path, meta in changed.items():
        if dashboard_path(url_path) in paths:
            entries[url_path] = {
                **entries.get(url_path, {}),
                "url_path": url_path,
                **asdict(meta),
            }
    if entries == index:
        return None
    return dump_yaml({"dashboards": [entries[key] for key in sorted(entries)]})
