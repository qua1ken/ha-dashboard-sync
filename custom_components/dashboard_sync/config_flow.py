"""Einrichtung, Reauth und Optionen für Dashboard Sync (design.md D11)."""

from __future__ import annotations

from collections.abc import Mapping
import logging
import re
from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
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
    CONF_BRANCH,
    CONF_EXCLUDED,
    CONF_INCLUDED,
    CONF_QUIET_PERIOD,
    CONF_REPOSITORY,
    CONF_TOKEN,
    DEFAULT_BRANCH,
    DEFAULT_QUIET_PERIOD,
    DOMAIN,
    MAX_QUIET_PERIOD,
    MIN_QUIET_PERIOD,
)
from .dashboards import async_list_dashboards
from .github import GitHubClient, GitHubError

_LOGGER = logging.getLogger(__name__)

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

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Optionen bearbeiten."""
        if user_input is not None:
            included = user_input.get(CONF_INCLUDED, [])
            return self.async_create_entry(
                data={
                    CONF_EXCLUDED: sorted(self._offered.difference(included)),
                    CONF_QUIET_PERIOD: int(user_input[CONF_QUIET_PERIOD]),
                }
            )

        dashboards = await async_list_dashboards(self.hass)
        self._offered = frozenset(dashboards)
        options = [
            SelectOptionDict(value=info.url_path, label=f"{info.title} ({url_path})")
            for url_path, info in sorted(dashboards.items())
        ]
        current = self.config_entry.options
        excluded = current.get(CONF_EXCLUDED, [])
        suggested = {
            CONF_INCLUDED: [
                url_path for url_path in sorted(dashboards) if url_path not in excluded
            ],
            CONF_QUIET_PERIOD: current.get(CONF_QUIET_PERIOD, DEFAULT_QUIET_PERIOD),
        }
        schema = probatio.Schema(
            {
                probatio.Optional(CONF_INCLUDED): SelectSelector(
                    SelectSelectorConfig(
                        options=options,
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                probatio.Required(CONF_QUIET_PERIOD): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_QUIET_PERIOD,
                        max=MAX_QUIET_PERIOD,
                        step=1,
                        unit_of_measurement="min",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
        )
