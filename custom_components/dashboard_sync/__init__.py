"""Dashboard Sync: sichert UI-Dashboards in ein GitHub-Repository."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Richtet Dashboard Sync für einen Config Entry ein."""
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Entlädt Dashboard Sync."""
    return True
