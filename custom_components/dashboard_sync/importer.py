"""Überträgt Dashboards aus dem Repository nach Home Assistant.

Home Assistant bietet dafür keine Python-Schnittstelle. Genutzt werden deshalb
die WebSocket-Befehle, mit denen auch die Oberfläche Dashboards anlegt, ändert
und löscht. Alle Zugriffe darauf sind hier gekapselt.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
import json
import logging
import re
from types import SimpleNamespace
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.components.frontend import async_panel_exists
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
import yaml

from .const import DEFAULT_DASHBOARD, SERVER_SUFFIX
from .dashboards import (
    DashboardInfo,
    Metadata,
    async_list_dashboards,
    is_server_dashboard,
)
from .export import DASHBOARD_DIR
from .github import GitHubClient
from .repository import async_load_repository

_LOGGER = logging.getLogger(__name__)

COMMAND_TIMEOUT = 10
FILE_RE = re.compile(rf"{DASHBOARD_DIR}/([a-z0-9_-]+)\.yaml")


class DashboardImportError(Exception):
    """Anlegen fehlgeschlagen. `reason` ist ein Übersetzungsschlüssel."""

    def __init__(self, reason: str, message: str = "") -> None:
        super().__init__(message or reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class RepositoryDashboard:
    """Ein Dashboard im Repository mit seinen Metadaten."""

    url_path: str
    blob_sha: str
    title: str
    icon: str | None = None
    show_in_sidebar: bool = True
    require_admin: bool = False

    @property
    def meta(self) -> Metadata:
        """Metadaten, wie sie in `dashboards.yaml` stehen."""
        return Metadata(self.title, self.icon, self.show_in_sidebar, self.require_admin)


def metadata_from_entry(entry: dict[str, Any], default: Metadata) -> Metadata:
    """Metadaten eines Eintrags; Fehlendes und Ungültiges aus `default`."""
    title = entry.get("title")
    icon = entry.get("icon", default.icon)
    show_in_sidebar = entry.get("show_in_sidebar")
    require_admin = entry.get("require_admin")
    return Metadata(
        title=title if isinstance(title, str) and title else default.title,
        icon=icon
        if icon is None or (isinstance(icon, str) and ":" in icon)
        else default.icon,
        show_in_sidebar=show_in_sidebar
        if isinstance(show_in_sidebar, bool)
        else default.show_in_sidebar,
        require_admin=require_admin
        if isinstance(require_admin, bool)
        else default.require_admin,
    )


def dashboard_from_index(
    url_path: str, blob_sha: str, entry: dict[str, Any]
) -> RepositoryDashboard:
    """Metadaten übernehmen; Fehlendes und Ungültiges durch Vorgaben ersetzen."""
    fallback = (
        url_path.removeprefix("dashboard-").removesuffix(SERVER_SUFFIX) or url_path
    )
    title = re.sub(r"[-_]+", " ", fallback).strip().title() or url_path
    meta = metadata_from_entry(entry, Metadata(title))
    return RepositoryDashboard(url_path, blob_sha, **asdict(meta))


async def async_is_path_taken(hass: HomeAssistant, url_path: str) -> bool:
    """Ob der Pfad in Home Assistant schon belegt ist."""
    if url_path in await async_list_dashboards(hass):
        return True
    if url_path == DEFAULT_DASHBOARD:
        # Die Seite `lovelace` ist immer registriert, auch ohne Dashboard
        return url_path in hass.data[LOVELACE_DATA].dashboards
    return async_panel_exists(hass, url_path)


async def async_read_repository(client: GitHubClient) -> dict[str, RepositoryDashboard]:
    """Alle Dashboards im Repository, nach `url_path`."""
    repository = await async_load_repository(client)
    return {
        match[1]: dashboard_from_index(
            match[1], sha, repository.index.get(match[1], {})
        )
        for path, sha in sorted(repository.files.items())
        if (match := FILE_RE.fullmatch(path))
    }


async def async_filter_addable(
    hass: HomeAssistant, dashboards: dict[str, RepositoryDashboard]
) -> dict[str, RepositoryDashboard]:
    """Dashboards, die in Home Assistant fehlen und dort bearbeitbar wären."""
    return {
        url_path: dashboard
        for url_path, dashboard in dashboards.items()
        if not is_server_dashboard(url_path)
        and not await async_is_path_taken(hass, url_path)
    }


def _parse_config(content: bytes) -> dict[str, Any]:
    """Prüft den Inhalt einer Datei. Wirft DashboardImportError."""
    try:
        config = yaml.safe_load(content)
        # Nur, was HA auch speichern kann; Schlüssel werden dabei zu Text
        config = json.loads(json.dumps(config, allow_nan=False))
    except (yaml.YAMLError, ValueError, TypeError, RecursionError) as err:
        raise DashboardImportError("import_invalid_file", str(err)) from err
    if not isinstance(config, dict) or not (
        isinstance(config.get("views"), list)
        or isinstance(config.get("strategy"), dict)
    ):
        raise DashboardImportError("import_invalid_file", "no views or strategy")
    return config


async def async_load_repository_config(
    hass: HomeAssistant, client: GitHubClient, dashboard: RepositoryDashboard
) -> dict[str, Any]:
    """Lädt und prüft die Konfiguration eines Dashboards aus dem Repository."""
    return await async_load_config(hass, client, dashboard.blob_sha)


async def async_load_config(
    hass: HomeAssistant, client: GitHubClient, blob_sha: str
) -> dict[str, Any]:
    """Lädt und prüft eine Datei. Wirft DashboardImportError oder GitHubError."""
    content = await client.async_read_blob(blob_sha)
    return await hass.async_add_executor_job(_parse_config, content)


async def async_create_dashboard(
    hass: HomeAssistant, dashboard: RepositoryDashboard, config: dict[str, Any]
) -> None:
    """Legt ein Dashboard an. Überschreibt nie ein vorhandenes."""
    url_path = dashboard.url_path
    if await async_is_path_taken(hass, url_path):
        raise DashboardImportError("import_path_in_use")

    if url_path == DEFAULT_DASHBOARD:
        # HA macht daraus beim nächsten Start selbst einen Eintrag in der Liste
        await _async_call(hass, "lovelace/config/save", url_path=None, config=config)
        return

    data: dict[str, Any] = {
        "url_path": url_path,
        "title": dashboard.title,
        "show_in_sidebar": dashboard.show_in_sidebar,
        "require_admin": dashboard.require_admin,
    }
    if dashboard.icon:
        data["icon"] = dashboard.icon
    if "-" not in url_path:
        data["allow_single_word"] = True
    await _async_call(hass, "lovelace/dashboards/create", **data)
    await _async_call(hass, "lovelace/config/save", url_path=url_path, config=config)


async def async_update_dashboard(
    hass: HomeAssistant,
    info: DashboardInfo,
    config: dict[str, Any] | None,
    meta: Metadata | None,
) -> None:
    """Ersetzt Inhalt und Metadaten eines vorhandenen Dashboards.

    `None` lässt den jeweiligen Teil unverändert.
    """
    if config is not None:
        await _async_call(
            hass,
            "lovelace/config/save",
            url_path=None if info.is_legacy else info.url_path,
            config=config,
        )
    if meta is not None and not info.is_legacy:
        await _async_call(
            hass,
            "lovelace/dashboards/update",
            dashboard_id=info.item_id,
            **asdict(meta),
        )


async def async_delete_dashboard(hass: HomeAssistant, info: DashboardInfo) -> None:
    """Löscht ein vorhandenes Dashboard."""
    if info.is_legacy:
        await _async_call(hass, "lovelace/config/delete", url_path=None)
    else:
        await _async_call(hass, "lovelace/dashboards/delete", dashboard_id=info.item_id)


class _Connection:
    """Nimmt die Antwort eines WebSocket-Befehls entgegen.

    Bewusst nicht `ActiveConnection`: Deren Konstruktor ändert sich zwischen
    HA-Versionen. Der Options Flow ist nur für Administratoren erreichbar.
    """

    def __init__(self, result: asyncio.Future[Any]) -> None:
        self.user = SimpleNamespace(is_admin=True)
        self._result = result

    @callback
    def send_result(self, msg_id: int, result: Any = None) -> None:
        if not self._result.done():
            self._result.set_result(result)

    @callback
    def send_error(self, msg_id: int, code: str, message: str, **_: Any) -> None:
        self.async_handle_exception({}, HomeAssistantError(f"{code}: {message}"))

    @callback
    def async_handle_exception(self, msg: dict[str, Any], err: Exception) -> None:
        if not self._result.done():
            self._result.set_exception(err)


async def _async_call(hass: HomeAssistant, command: str, **data: Any) -> Any:
    """Führt einen WebSocket-Befehl von Home Assistant direkt aus."""
    try:
        handler, schema = hass.data[websocket_api.DOMAIN][command]
        msg = {"id": 1, "type": command, **data}
        result: asyncio.Future[Any] = hass.loop.create_future()
        async with asyncio.timeout(COMMAND_TIMEOUT):
            handler(hass, _Connection(result), schema(msg) if schema else msg)
            return await result
    except Exception as err:
        # Interne Schnittstelle: Nach einem HA-Update ist jeder Fehler denkbar
        _LOGGER.warning("Home Assistant command %s failed: %r", command, err)
        raise DashboardImportError(
            "import_failed", str(err) or type(err).__name__
        ) from err
