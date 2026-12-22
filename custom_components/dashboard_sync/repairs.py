"""Beheben-Abläufe für die Reparatur-Einträge (design.md D7)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
import probatio

from .const import ISSUE_IMPORT_NOTICE
from .sync import DashboardSyncManager, get_manager


class _ConfirmRepairFlow(RepairsFlow):
    """Ein Bestätigungsschritt mit den Platzhaltern des Eintrags."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Erster Schritt."""
        return await self.async_step_confirm()

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Nach Bestätigung die Aktion ausführen."""
        if user_input is not None:
            manager = get_manager(self.hass)
            if manager is None:
                return self.async_abort(reason="not_loaded")
            return await self._async_confirmed(manager)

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

    async def _async_confirmed(
        self, manager: DashboardSyncManager
    ) -> RepairsFlowResult:
        raise NotImplementedError


class SyncNowRepairFlow(_ConfirmRepairFlow):
    """Bestätigen und sofort synchronisieren."""

    async def _async_confirmed(
        self, manager: DashboardSyncManager
    ) -> RepairsFlowResult:
        if await manager.async_sync():
            return self.async_create_entry(data={})
        return self.async_abort(
            reason="sync_failed",
            description_placeholders={"error": str(manager.last_error)},
        )


class ImportNoticeRepairFlow(_ConfirmRepairFlow):
    """Hinweis auf die Rücksicherung zur Kenntnis nehmen."""

    async def _async_confirmed(
        self, manager: DashboardSyncManager
    ) -> RepairsFlowResult:
        manager.async_confirm_import()
        return self.async_create_entry(data={})


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Ablauf passend zum Eintrag; ausstehend und fehlgeschlagen sichern sofort."""
    if issue_id == ISSUE_IMPORT_NOTICE:
        return ImportNoticeRepairFlow()
    return SyncNowRepairFlow()
