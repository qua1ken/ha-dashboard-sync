"""Beheben-Abläufe für die Reparatur-Einträge (design.md D7)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
import probatio

from .sync import get_manager


class SyncNowRepairFlow(RepairsFlow):
    """Bestätigen und sofort synchronisieren."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Erster Schritt."""
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Nach Bestätigung sofort sichern."""
        if user_input is not None:
            manager = get_manager(self.hass)
            if manager is None:
                return self.async_abort(reason="not_loaded")
            if await manager.async_sync():
                return self.async_create_entry(data={})
            return self.async_abort(
                reason="sync_failed",
                description_placeholders={"error": str(manager.last_error)},
            )

        placeholders = None
        if issue := ir.async_get(self.hass).async_get_issue(
            self.handler, self.issue_id
        ):
            placeholders = issue.translation_placeholders
        return self.async_show_form(
            step_id="confirm",
            data_schema=probatio.Schema({}),
            description_placeholders=placeholders,
        )


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Beide Einträge (ausstehend, fehlgeschlagen) lösen eine Sofort-Sicherung aus."""
    return SyncNowRepairFlow()
