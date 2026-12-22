"""Tests für Lesen (3.1) und YAML-Export (3.2) der Dashboards."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from custom_components.dashboard_sync.dashboards import (
    DashboardInfo,
    Metadata,
    async_list_dashboards,
    async_load_dashboard_config,
    normalize_url_path,
)
from custom_components.dashboard_sync.export import (
    dashboard_path,
    parse_index,
    render_dashboard,
    update_index,
)


def dashboards_storage(*items: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": 1,
        "minor_version": 1,
        "key": "lovelace_dashboards",
        "data": {"items": list(items)},
    }


def dashboard_storage(key: str, config: dict[str, Any] | None) -> dict[str, Any]:
    return {"version": 1, "minor_version": 1, "key": key, "data": {"config": config}}


ENERGIE = {
    "id": "dashboard_energie",
    "url_path": "dashboard-energie",
    "title": "Energie",
    "icon": "mdi:flash",
    "show_in_sidebar": True,
    "require_admin": False,
    "mode": "storage",
}
LOVELACE = {
    "id": "lovelace",
    "url_path": "lovelace",
    "title": "Übersicht",
    "icon": "mdi:view-dashboard",
    "show_in_sidebar": True,
    "require_admin": False,
    "mode": "storage",
}


# --- 3.1 Lesen ---------------------------------------------------------------


async def test_lists_storage_dashboards(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    hass_storage["lovelace_dashboards"] = dashboards_storage(LOVELACE, ENERGIE)
    result = await async_list_dashboards(hass)
    assert set(result) == {"lovelace", "dashboard-energie"}
    assert result["dashboard-energie"] == DashboardInfo(
        url_path="dashboard-energie",
        storage_key="lovelace.dashboard_energie",
        title="Energie",
        icon="mdi:flash",
    )


async def test_ignores_non_storage_items(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    hass_storage["lovelace_dashboards"] = dashboards_storage(
        ENERGIE, {**ENERGIE, "id": "x", "url_path": "yaml-dash", "mode": "yaml"}
    )
    assert set(await async_list_dashboards(hass)) == {"dashboard-energie"}


async def test_no_dashboards(hass: HomeAssistant) -> None:
    assert await async_list_dashboards(hass) == {}


async def test_legacy_default_dashboard(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    hass_storage["lovelace"] = dashboard_storage("lovelace", {"views": []})
    result = await async_list_dashboards(hass)
    assert result["lovelace"].storage_key == "lovelace"


async def test_legacy_default_without_config_is_ignored(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    hass_storage["lovelace"] = dashboard_storage("lovelace", None)
    assert await async_list_dashboards(hass) == {}


async def test_migrated_default_wins_over_legacy(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    hass_storage["lovelace_dashboards"] = dashboards_storage(LOVELACE)
    hass_storage["lovelace"] = dashboard_storage("lovelace", {"views": []})
    result = await async_list_dashboards(hass)
    assert result["lovelace"].storage_key == "lovelace.lovelace"


async def test_load_dashboard_config(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    config = {"views": [{"title": "Haus", "cards": []}]}
    hass_storage["lovelace.dashboard_energie"] = dashboard_storage(
        "lovelace.dashboard_energie", config
    )
    info = DashboardInfo("dashboard-energie", "lovelace.dashboard_energie", "Energie")
    assert await async_load_dashboard_config(hass, info) == config


async def test_load_missing_dashboard_config(hass: HomeAssistant) -> None:
    info = DashboardInfo("neu", "lovelace.neu", "Neu")
    assert await async_load_dashboard_config(hass, info) is None


def test_normalize_url_path() -> None:
    assert normalize_url_path(None) == "lovelace"
    assert normalize_url_path("dashboard-energie") == "dashboard-energie"


# --- 3.2 Export --------------------------------------------------------------


def test_dashboard_path() -> None:
    assert dashboard_path("lovelace") == "dashboards/lovelace.yaml"
    assert dashboard_path("dashboard-energie") == "dashboards/dashboard-energie.yaml"


def test_render_dashboard_snapshot() -> None:
    config = {
        "views": [
            {
                "title": "Küche",
                "path": "kueche",
                "cards": [
                    {"type": "markdown", "content": "## Grüße\nZeile zwei\n"},
                    {"type": "entities", "entities": ["light.kueche", "switch.kaffee"]},
                ],
            }
        ],
        "title": "Zuhause",
    }
    assert render_dashboard(config) == (
        "views:\n"
        "  - title: Küche\n"
        "    path: kueche\n"
        "    cards:\n"
        "      - type: markdown\n"
        "        content: |\n"
        "          ## Grüße\n"
        "          Zeile zwei\n"
        "      - type: entities\n"
        "        entities:\n"
        "          - light.kueche\n"
        "          - switch.kaffee\n"
        "title: Zuhause\n"
    )


def test_render_keeps_key_order() -> None:
    assert render_dashboard({"z": 1, "a": 2}) == "z: 1\na: 2\n"


def test_update_index_snapshot() -> None:
    changed = {
        "lovelace": Metadata("Übersicht", "mdi:home"),
        "dashboard-admin": Metadata("Admin", None, False, True),
        "ohne-datei": Metadata("Leer"),
    }
    paths = {"dashboards/lovelace.yaml", "dashboards/dashboard-admin.yaml"}
    assert update_index({}, changed, paths) == (
        "dashboards:\n"
        "  - url_path: dashboard-admin\n"
        "    title: Admin\n"
        "    icon: null\n"
        "    show_in_sidebar: false\n"
        "    require_admin: true\n"
        "  - url_path: lovelace\n"
        "    title: Übersicht\n"
        "    icon: mdi:home\n"
        "    show_in_sidebar: true\n"
        "    require_admin: false\n"
    )


def test_update_index_keeps_foreign_entries() -> None:
    index = {
        "a": {"url_path": "a", "title": "Fremd", "notiz": "bleibt"},
        "b": {"url_path": "b", "title": "Alt", "notiz": "bleibt"},
        "weg": {"url_path": "weg", "title": "Ohne Datei"},
    }
    paths = {"dashboards/a.yaml", "dashboards/b.yaml"}
    result = parse_index(update_index(index, {"b": Metadata("Neu")}, paths).encode())
    assert result["a"] == index["a"]
    assert (result["b"]["title"], result["b"]["notiz"]) == ("Neu", "bleibt")
    assert set(result) == {"a", "b"}
    assert update_index(result, {"b": Metadata("Neu")}, paths) is None
