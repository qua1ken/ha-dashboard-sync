"""Dashboard Sync: sichert UI-Dashboards in ein GitHub-Repository."""

from __future__ import annotations

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN, SERVICE_SYNC_NOW
from .github import GitHubError
from .sync import DashboardSyncConfigEntry, DashboardSyncManager, get_manager

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Dienst registrieren."""

    async def async_sync_now(call: ServiceCall) -> None:
        manager = get_manager(hass)
        if manager is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="not_loaded"
            )
        error: GitHubError | None = None
        try:
            await manager.server.async_refresh()
        except GitHubError as err:
            error = err
        if not await manager.async_sync(full=True):
            error = manager.last_error
        if error is not None:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="sync_failed",
                translation_placeholders={"error": str(error)},
            )

    hass.services.async_register(DOMAIN, SERVICE_SYNC_NOW, async_sync_now)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: DashboardSyncConfigEntry
) -> bool:
    """Richtet Dashboard Sync für einen Config Entry ein."""
    manager = DashboardSyncManager(hass, entry)
    entry.runtime_data = manager
    await manager.async_setup()
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: DashboardSyncConfigEntry
) -> bool:
    """Entlädt Dashboard Sync. Listener räumt async_on_unload ab."""
    await entry.runtime_data.async_unload()
    return True


async def async_remove_entry(
    hass: HomeAssistant, entry: DashboardSyncConfigEntry
) -> None:
    """Store und Reparatur-Einträge entfernen, wenn die Integration gelöscht wird."""
    await DashboardSyncManager(hass, entry).async_remove()
