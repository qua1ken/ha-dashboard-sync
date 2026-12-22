"""Liest UI-verwaltete Dashboards aus dem Lovelace-Storage (design.md D3).

Alle Zugriffe auf Storage-Keys und -Format von Lovelace sind hier gekapselt,
damit Formatänderungen in Home Assistant nur dieses Modul betreffen.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DEFAULT_DASHBOARD, SERVER_SUFFIX

STORAGE_VERSION = 1
DASHBOARDS_KEY = "lovelace_dashboards"
LEGACY_DEFAULT_KEY = "lovelace"
DASHBOARD_KEY = "lovelace.{}"
MODE_STORAGE = "storage"


@dataclass(frozen=True, slots=True)
class Metadata:
    """Was `dashboards.yaml` über ein Dashboard festhält."""

    title: str
    icon: str | None = None
    show_in_sidebar: bool = True
    require_admin: bool = False


@dataclass(frozen=True, slots=True)
class DashboardInfo:
    """Metadaten eines UI-verwalteten Dashboards."""

    url_path: str
    storage_key: str
    title: str
    icon: str | None = None
    show_in_sidebar: bool = True
    require_admin: bool = False

    @property
    def meta(self) -> Metadata:
        """Metadaten, wie sie in `dashboards.yaml` stehen."""
        return Metadata(self.title, self.icon, self.show_in_sidebar, self.require_admin)

    @property
    def item_id(self) -> str:
        """Kennung in der Dashboard-Liste von HA."""
        return self.storage_key.removeprefix(DASHBOARD_KEY.format(""))

    @property
    def is_legacy(self) -> bool:
        """Altes Standard-Dashboard ohne Listeneintrag; HA vergibt die Metadaten."""
        return self.storage_key == LEGACY_DEFAULT_KEY


def normalize_url_path(url_path: str | None) -> str:
    """`lovelace_updated` meldet das alte Standard-Dashboard mit `None`."""
    return url_path or DEFAULT_DASHBOARD


def is_server_dashboard(url_path: str) -> bool:
    """Ob das Dashboard im Repository gepflegt wird und hier schreibgeschützt ist.

    Dateien solcher Dashboards darf diese Integration nie schreiben oder löschen.
    """
    return url_path.endswith(SERVER_SUFFIX)


def _store(hass: HomeAssistant, key: str) -> Store[dict[str, Any]]:
    # read_only: Angelegt wird nur über Home Assistant selbst (importer.py)
    return Store(hass, STORAGE_VERSION, key, read_only=True)


async def async_list_dashboards(hass: HomeAssistant) -> dict[str, DashboardInfo]:
    """Alle UI-verwalteten Dashboards, nach `url_path`.

    Dashboards im YAML-Modus stehen nicht in `lovelace_dashboards` und sind
    daher nie enthalten.
    """
    data = await _store(hass, DASHBOARDS_KEY).async_load() or {}
    result: dict[str, DashboardInfo] = {}
    for item in data.get("items", []):
        url_path = item.get("url_path")
        if not url_path or item.get("mode", MODE_STORAGE) != MODE_STORAGE:
            continue
        result[url_path] = DashboardInfo(
            url_path=url_path,
            storage_key=DASHBOARD_KEY.format(item["id"]),
            title=item.get("title") or url_path,
            icon=item.get("icon"),
            show_in_sidebar=item.get("show_in_sidebar", True),
            require_admin=item.get("require_admin", False),
        )

    # Vor der Migration in HA lag das Standard-Dashboard in `.storage/lovelace`
    if DEFAULT_DASHBOARD not in result:
        legacy = await _store(hass, LEGACY_DEFAULT_KEY).async_load()
        if legacy and legacy.get("config") is not None:
            result[DEFAULT_DASHBOARD] = DashboardInfo(
                url_path=DEFAULT_DASHBOARD,
                storage_key=LEGACY_DEFAULT_KEY,
                title="Overview",
                icon="mdi:view-dashboard",
            )
    return result


async def async_load_dashboard_config(
    hass: HomeAssistant, info: DashboardInfo
) -> dict[str, Any] | None:
    """Gespeicherte Konfiguration eines Dashboards, `None` wenn noch leer."""
    data = await _store(hass, info.storage_key).async_load()
    if not data:
        return None
    return data.get("config")
