"""Erzeugt die Dateien im Repository aus Dashboard-Daten (design.md D9)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import yaml

from .dashboards import DashboardInfo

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


def render_index(dashboards: Iterable[DashboardInfo]) -> str:
    """Inhalt von `dashboards.yaml`: Metadaten der gesicherten Dashboards."""
    entries = [
        {
            "url_path": info.url_path,
            "title": info.title,
            "icon": info.icon,
            "show_in_sidebar": info.show_in_sidebar,
            "require_admin": info.require_admin,
        }
        for info in sorted(dashboards, key=lambda info: info.url_path)
    ]
    return dump_yaml({"dashboards": entries})
