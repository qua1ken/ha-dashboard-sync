"""Rauchtest: Testumgebung und Integration laden."""

from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from custom_components.dashboard_sync.const import DOMAIN


async def test_integration_is_found(hass: HomeAssistant) -> None:
    """Die Integration wird von HA gefunden."""
    integration = await async_get_integration(hass, DOMAIN)
    assert integration.domain == DOMAIN
    assert integration.config_flow is True
