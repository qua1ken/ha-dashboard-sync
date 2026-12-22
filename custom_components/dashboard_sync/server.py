"""Server-Dashboards: im Repository gepflegt, in Home Assistant schreibgeschützt.

Siehe Change add-server-dashboards. Home Assistant bietet keine Schnittstelle, um
Dashboards aus einer Integration bereitzustellen; alle Zugriffe auf die dafür
genutzten Interna von Lovelace sind hier gekapselt.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
import logging
from typing import Any, override

from homeassistant.components import frontend
from homeassistant.components.lovelace.const import (
    DEFAULT_ICON,
    LOVELACE_DATA,
    MODE_YAML,
)
from homeassistant.components.lovelace.dashboard import LovelaceConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.json import cached_json_fragment, json_fragment
from homeassistant.helpers.storage import Store

from .const import CONF_SERVER, DOMAIN
from .export import dashboard_path
from .github import GitHubClient
from .importer import (
    DashboardImportError,
    RepositoryDashboard,
    async_load_repository_config,
    dashboard_from_index,
)
from .repository import RepositoryState

_LOGGER = logging.getLogger(__name__)

STORE_VERSION = 1
STORE_KEY = f"{DOMAIN}.server"


@dataclass(frozen=True, slots=True)
class ServerDashboard:
    """Letzter gültiger Stand eines Server-Dashboards."""

    info: RepositoryDashboard
    config: dict[str, Any]


class ReadOnlyDashboard(LovelaceConfig):
    """Dashboard im Speicher. Speichern und Löschen lehnt die Basisklasse ab."""

    def __init__(self, hass: HomeAssistant, dashboard: ServerDashboard) -> None:
        super().__init__(hass, dashboard.info.url_path, self._metadata(dashboard.info))
        self._dashboard = dashboard

    @staticmethod
    def _metadata(info: RepositoryDashboard) -> dict[str, Any]:
        return {
            "mode": MODE_YAML,
            "title": info.title,
            "icon": info.icon or DEFAULT_ICON,
            "show_in_sidebar": info.show_in_sidebar,
            "require_admin": info.require_admin,
            "filename": dashboard_path(info.url_path),
            "url_path": info.url_path,
        }

    @callback
    def async_update(self, dashboard: ServerDashboard) -> None:
        """Neuen Stand übernehmen und geöffnete Ansichten benachrichtigen."""
        changed = dashboard.config != self._dashboard.config
        self._dashboard = dashboard
        self.config = self._metadata(dashboard.info)
        if changed:
            self._config_updated()

    @property
    @override
    def mode(self) -> str:
        return MODE_YAML

    @override
    async def async_get_info(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "views": len(self._dashboard.config.get("views", [])),
        }

    @override
    async def async_load(self, force: bool) -> dict[str, Any]:
        return self._dashboard.config

    @override
    async def async_json(self, force: bool) -> json_fragment:
        return cached_json_fragment(self._dashboard.config)


class ServerDashboards:
    """Stellt aktive Server-Dashboards bereit; den Abruf steuert sync.py."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, client: GitHubClient
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.client = client
        self._store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, STORE_KEY)
        self._states: dict[str, ServerDashboard] = {}
        self._shown: dict[str, ReadOnlyDashboard] = {}
        # Nicht aktualisierbare Dashboards (url_path -> Grund)
        self.problems: dict[str, str] = {}
        self._commit: str | None = None
        self._unloaded = False

    @property
    def active(self) -> list[str]:
        """Pfade der Dashboards, die der Nutzer aktiviert hat."""
        return self.entry.options.get(CONF_SERVER, [])

    @property
    def titles(self) -> dict[str, str]:
        """Zuletzt bekannte Titel, nach `url_path`."""
        return {url_path: state.info.title for url_path, state in self._states.items()}

    # --- Lebenszyklus ------------------------------------------------------

    async def async_setup(self) -> None:
        """Gespeicherten Stand sofort bereitstellen."""
        stored = (await self._store.async_load() or {}).get("dashboards", {})
        self._states = {
            url_path: ServerDashboard(
                RepositoryDashboard(**data["info"]), data["config"]
            )
            for url_path, data in stored.items()
            if url_path in self.active
        }
        if self._states.keys() != stored.keys():
            await self._async_save()  # Abgewählte vergessen
        for url_path in self._states:
            self._async_show(url_path)

    @callback
    def async_unload(self) -> None:
        """Alle Dashboards aus Home Assistant nehmen; der Stand bleibt gespeichert."""
        self._unloaded = True
        for url_path in list(self._shown):
            self._async_hide(url_path)

    async def async_remove(self) -> None:
        """Aufräumen, wenn die Integration entfernt wird."""
        await self._store.async_remove()

    async def async_store(self, dashboards: Mapping[str, ServerDashboard]) -> None:
        """Geprüften Stand ablegen, bevor die Dashboards aktiviert werden.

        Bereitgestellt werden sie, wenn die geänderten Optionen die Integration
        neu laden.
        """
        self._states.update(dashboards)
        await self._async_save()

    async def _async_save(self) -> None:
        if self._unloaded:
            return
        await self._store.async_save(
            {
                "dashboards": {
                    url_path: {"info": asdict(state.info), "config": state.config}
                    for url_path, state in self._states.items()
                }
            }
        )

    # --- Bereitstellen -----------------------------------------------------

    @callback
    def _async_show(self, url_path: str) -> None:
        """Dashboard anzeigen oder aktualisieren; Vorhandenes nie ersetzen."""
        if self._unloaded:
            return
        try:
            self._async_show_or_raise(self._states[url_path])
        except DashboardImportError as err:
            self.problems[url_path] = str(err)
        except Exception as err:
            # Interna von Lovelace: Die Sicherung soll trotzdem weiterlaufen
            _LOGGER.exception("Could not show dashboard %s", url_path)
            self.problems[url_path] = str(err) or type(err).__name__

    @callback
    def _async_show_or_raise(self, state: ServerDashboard) -> None:
        info = state.info
        url_path = info.url_path
        dashboards = self.hass.data[LOVELACE_DATA].dashboards
        shown = self._shown.get(url_path)
        if shown is None:
            if url_path in dashboards or frontend.async_panel_exists(
                self.hass, url_path
            ):
                raise DashboardImportError(
                    "import_path_in_use", "path is already in use in Home Assistant"
                )
            shown = ReadOnlyDashboard(self.hass, state)
            self._async_register_panel(info, update=False)
            dashboards[url_path] = self._shown[url_path] = shown
            return
        before = shown.config
        shown.async_update(state)
        if shown.config != before:
            self._async_register_panel(info, update=True)

    @callback
    def _async_register_panel(self, info: RepositoryDashboard, *, update: bool) -> None:
        frontend.async_register_built_in_panel(
            self.hass,
            "lovelace",
            frontend_url_path=info.url_path,
            sidebar_title=info.title,
            sidebar_icon=info.icon or DEFAULT_ICON,
            show_in_sidebar=info.show_in_sidebar,
            require_admin=info.require_admin,
            config={"mode": MODE_YAML},
            update=update,
        )

    @callback
    def _async_hide(self, url_path: str) -> None:
        if self._shown.pop(url_path, None) is None:
            return
        frontend.async_remove_panel(self.hass, url_path)
        self.hass.data[LOVELACE_DATA].dashboards.pop(url_path, None)

    # --- Aktualisieren ------------------------------------------------------

    async def async_apply(self, repository: RepositoryState) -> None:
        """Aktive Dashboards auf den Stand bringen. Wirft GitHubError."""
        commit = repository.tree.commit
        if not self.active or self._commit == commit:
            return
        try:
            await self._async_apply(repository)
        finally:
            await self._async_save()

    async def _async_apply(self, repository: RepositoryState) -> None:
        files, index = repository.files, repository.index
        retry = False
        for url_path in self.active:
            sha = files.get(dashboard_path(url_path))
            if sha is None:
                self.problems.pop(url_path, None)
                self._states.pop(url_path, None)
                self._async_hide(url_path)
                continue

            info = dashboard_from_index(url_path, sha, index.get(url_path, {}))
            state = self._states.get(url_path)
            if state is not None and state.info.blob_sha == sha:
                config = state.config
            else:
                try:
                    config = await async_load_repository_config(
                        self.hass, self.client, info
                    )
                except DashboardImportError as err:
                    self.problems[url_path] = str(err)
                    continue
            self.problems.pop(url_path, None)
            self._states[url_path] = ServerDashboard(info, config)
            self._async_show(url_path)
            # Ein belegter Pfad kann ohne neuen Commit wieder frei werden
            retry |= url_path in self.problems
        self._commit = None if retry else repository.tree.commit
