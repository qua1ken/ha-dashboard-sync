"""Einrichtung, Reauth und Optionen für Dashboard Sync (design.md D11)."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
import logging
import re
from typing import Any

from homeassistant.components.frontend import async_panel_exists
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import probatio

from .const import (
    CONF_ADD,
    CONF_BRANCH,
    CONF_EXCLUDED,
    CONF_INCLUDED,
    CONF_QUIET_PERIOD,
    CONF_REPOSITORY,
    CONF_SERVER,
    CONF_TOKEN,
    DEFAULT_BRANCH,
    DEFAULT_QUIET_PERIOD,
    DOMAIN,
    MAX_QUIET_PERIOD,
    MIN_QUIET_PERIOD,
)
from .dashboards import async_list_dashboards, is_server_dashboard
from .github import GitHubClient, GitHubError
from .importer import (
    DashboardImportError,
    RepositoryDashboard,
    async_create_dashboard,
    async_filter_addable,
    async_is_path_taken,
    async_load_repository_config,
    async_read_repository,
)
from .server import ServerDashboard
from .sync import DashboardSyncManager

_LOGGER = logging.getLogger(__name__)

# Höchstdauer für das Lesen des Repositorys beim Öffnen der Optionen
REPOSITORY_TIMEOUT = 10
# Kennzeichnet Dashboards, die aus dem Repository angelegt wurden
IMPORTED_SUFFIX = " · GitHub"

REPOSITORY_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

TOKEN_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


async def _async_validate(
    hass: HomeAssistant, repository: str, branch: str, token: str
) -> str | None:
    """Prüft die Zugangsdaten. Gibt einen Fehlerschlüssel oder `None` zurück."""
    client = GitHubClient(async_get_clientsession(hass), token, repository, branch)
    try:
        await client.async_validate()
    except GitHubError as err:
        return err.reason
    except Exception:
        _LOGGER.exception("Unexpected error while validating GitHub access")
        return "unknown"
    return None


class DashboardSyncConfigFlow(ConfigFlow, domain=DOMAIN):
    """Config Flow für Dashboard Sync."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> DashboardSyncOptionsFlow:
        """Options Flow."""
        return DashboardSyncOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Repository, Branch und Token abfragen."""
        errors: dict[str, str] = {}
        if user_input is not None:
            repository = user_input[CONF_REPOSITORY].strip().strip("/")
            branch = user_input[CONF_BRANCH].strip()
            if not REPOSITORY_RE.match(repository):
                errors[CONF_REPOSITORY] = "invalid_repository"
            elif error := await _async_validate(
                self.hass, repository, branch, user_input[CONF_TOKEN]
            ):
                errors["base"] = error
            else:
                await self.async_set_unique_id(repository.lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"{repository} ({branch})",
                    data={
                        CONF_REPOSITORY: repository,
                        CONF_BRANCH: branch,
                        CONF_TOKEN: user_input[CONF_TOKEN],
                    },
                    options={
                        CONF_EXCLUDED: [],
                        CONF_QUIET_PERIOD: DEFAULT_QUIET_PERIOD,
                    },
                )

        schema = probatio.Schema(
            {
                probatio.Required(CONF_REPOSITORY): str,
                probatio.Required(CONF_BRANCH, default=DEFAULT_BRANCH): str,
                probatio.Required(CONF_TOKEN): TOKEN_SELECTOR,
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Wird gestartet, wenn GitHub das Token ablehnt."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Neues Token abfragen und prüfen."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            if error := await _async_validate(
                self.hass,
                entry.data[CONF_REPOSITORY],
                entry.data[CONF_BRANCH],
                user_input[CONF_TOKEN],
            ):
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_TOKEN: user_input[CONF_TOKEN]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=probatio.Schema(
                {probatio.Required(CONF_TOKEN): TOKEN_SELECTOR}
            ),
            description_placeholders={"repository": entry.data[CONF_REPOSITORY]},
            errors=errors,
        )


class DashboardSyncOptionsFlow(OptionsFlowWithReload):
    """Zu sichernde Dashboards und Ruhezeit.

    Das Formular zeigt die eingeschlossenen Dashboards, gespeichert wird die
    Ausschlussliste. So sind später angelegte Dashboards automatisch dabei.
    """

    # Im Formular angebotene Dashboards; nur diese können abgewählt worden sein
    _offered: frozenset[str] = frozenset()
    # Dashboards, die im Repository liegen und hier fehlen
    _addable: Mapping[str, RepositoryDashboard] = {}
    # Server-Dashboards im Repository
    _server: Mapping[str, RepositoryDashboard] = {}

    @property
    def _manager(self) -> DashboardSyncManager | None:
        entry = self.config_entry
        return entry.runtime_data if entry.state is ConfigEntryState.LOADED else None

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optionen bearbeiten."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        active: list[str] = self.config_entry.options.get(CONF_SERVER, [])
        server = active
        if user_input is not None:
            included = user_input.get(CONF_INCLUDED, [])
            server = sorted(user_input.get(CONF_SERVER, []))
            try:
                loaded = await self._async_load_server(
                    [u for u in server if u not in active]
                )
                await self._async_add_dashboards(user_input.get(CONF_ADD, []))
                if loaded and self._manager:
                    await self._manager.server.async_store(loaded)
            except _AddDashboardError as err:
                errors["base"] = err.reason
                placeholders = {"dashboard": err.dashboard, "error": str(err)}
            else:
                return self.async_create_entry(
                    data={
                        CONF_EXCLUDED: sorted(self._offered.difference(included)),
                        CONF_QUIET_PERIOD: int(user_input[CONF_QUIET_PERIOD]),
                        **({CONF_SERVER: server} if server else {}),
                    }
                )
            excluded = self._offered.difference(included)
            quiet_period = user_input[CONF_QUIET_PERIOD]
        else:
            current = self.config_entry.options
            excluded = frozenset(current.get(CONF_EXCLUDED, []))
            quiet_period = current.get(CONF_QUIET_PERIOD, DEFAULT_QUIET_PERIOD)

        try:
            await self._async_read_repository()
        except (GitHubError, TimeoutError) as err:
            if not errors:
                errors["base"] = "repository_unavailable"
                placeholders = {"error": str(err) or type(err).__name__}

        titles = await self._async_dashboard_titles()
        self._offered = frozenset(titles)
        imported = self._manager.imported if self._manager else set()
        fields: dict[Any, Any] = {
            probatio.Optional(CONF_INCLUDED): _dashboard_selector(
                {
                    url_path: f"{title} ({url_path})"
                    + (IMPORTED_SUFFIX if url_path in imported else "")
                    for url_path, title in titles.items()
                }
            )
        }
        suggested = {
            CONF_INCLUDED: [u for u in sorted(titles) if u not in excluded],
            CONF_QUIET_PERIOD: quiet_period,
        }
        if self._addable:
            fields[probatio.Optional(CONF_ADD)] = _dashboard_selector(
                {u: f"{d.title} ({u})" for u, d in self._addable.items()}
            )
            suggested[CONF_ADD] = [
                u for u in (user_input or {}).get(CONF_ADD, []) if u in self._addable
            ]
        if server_labels := self._server_labels(active):
            fields[probatio.Optional(CONF_SERVER)] = _dashboard_selector(server_labels)
            suggested[CONF_SERVER] = [u for u in server if u in server_labels]
        fields[probatio.Required(CONF_QUIET_PERIOD)] = NumberSelector(
            NumberSelectorConfig(
                min=MIN_QUIET_PERIOD,
                max=MAX_QUIET_PERIOD,
                step=1,
                unit_of_measurement="min",
                mode=NumberSelectorMode.BOX,
            )
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                probatio.Schema(fields), suggested
            ),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def _async_dashboard_titles(self) -> dict[str, str]:
        """Titel aller sicherbaren Dashboards, nach `url_path`."""
        dashboards = await async_list_dashboards(self.hass)
        titles = {
            url_path: info.title
            for url_path, info in dashboards.items()
            if not is_server_dashboard(url_path)
        }
        if manager := self._manager:
            # Gerade angelegte Dashboards schreibt HA erst nach 10 s auf die Platte
            for url_path, title in manager.import_unconfirmed.items():
                if url_path not in titles and async_panel_exists(self.hass, url_path):
                    titles[url_path] = title
        return titles

    def _server_labels(self, active: list[str]) -> dict[str, str]:
        """Server-Dashboards im Repository und bereits aktive, auch ohne GitHub."""
        titles = self._manager.server.titles if self._manager else {}
        labels = {u: f"{titles.get(u, u)} ({u})" for u in active}
        return labels | {u: f"{d.title} ({u})" for u, d in self._server.items()}

    async def _async_read_repository(self) -> None:
        """Hinzufügbare Dashboards und Server-Dashboards im Repository suchen."""
        self._addable = {}
        self._server = {}
        if manager := self._manager:
            async with asyncio.timeout(REPOSITORY_TIMEOUT):
                dashboards = await async_read_repository(manager.client)
            self._addable = await async_filter_addable(self.hass, dashboards)
            self._server = {
                u: d for u, d in dashboards.items() if is_server_dashboard(u)
            }

    async def _async_load_server(
        self, url_paths: list[str]
    ) -> dict[str, ServerDashboard]:
        """Lädt und prüft neu angehakte Server-Dashboards."""
        loaded: dict[str, ServerDashboard] = {}
        for url_path in url_paths:
            dashboard = self._server[url_path]
            try:
                if (manager := self._manager) is None:
                    raise DashboardImportError(
                        "import_failed", "Dashboard Sync is not loaded"
                    )
                if await async_is_path_taken(self.hass, url_path):
                    raise DashboardImportError("import_path_in_use")
                config = await async_load_repository_config(
                    self.hass, manager.client, dashboard
                )
            except (DashboardImportError, GitHubError) as err:
                raise _AddDashboardError.wrap(dashboard, err) from err
            loaded[url_path] = ServerDashboard(dashboard, config)
        return loaded

    async def _async_add_dashboards(self, url_paths: list[str]) -> None:
        """Legt die angehakten Dashboards an, nachdem alle geprüft wurden."""
        if not url_paths:
            return
        dashboards = [self._addable[url_path] for url_path in url_paths]
        if (manager := self._manager) is None:
            raise _AddDashboardError(
                dashboards[0].title, "import_failed", "Dashboard Sync is not loaded"
            )

        configs = []
        for dashboard in dashboards:
            try:
                configs.append(
                    await async_load_repository_config(
                        self.hass, manager.client, dashboard
                    )
                )
            except (DashboardImportError, GitHubError) as err:
                raise _AddDashboardError.wrap(dashboard, err) from err

        created: list[tuple[RepositoryDashboard, dict[str, Any]]] = []
        try:
            for dashboard, config in zip(dashboards, configs, strict=True):
                try:
                    await async_create_dashboard(self.hass, dashboard, config)
                except DashboardImportError as err:
                    raise _AddDashboardError.wrap(dashboard, err) from err
                created.append((dashboard, config))
        finally:
            manager.async_register_imported(created)


class _AddDashboardError(Exception):
    """Ein Dashboard konnte nicht angelegt werden."""

    def __init__(self, dashboard: str, reason: str, message: str) -> None:
        super().__init__(message)
        self.dashboard = dashboard
        self.reason = reason

    @classmethod
    def wrap(
        cls, dashboard: RepositoryDashboard, err: DashboardImportError | GitHubError
    ) -> _AddDashboardError:
        reason = (
            err.reason if isinstance(err, DashboardImportError) else "import_failed"
        )
        return cls(f"{dashboard.title} ({dashboard.url_path})", reason, str(err))


def _dashboard_selector(labels: Mapping[str, str]) -> SelectSelector:
    """Mehrfachauswahl von Dashboards (url_path -> Beschriftung)."""
    return SelectSelector(
        SelectSelectorConfig(
            options=[
                SelectOptionDict(value=url_path, label=label)
                for url_path, label in sorted(labels.items())
            ],
            multiple=True,
            mode=SelectSelectorMode.LIST,
        )
    )
