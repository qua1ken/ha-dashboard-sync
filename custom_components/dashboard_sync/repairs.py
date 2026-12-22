"""Beheben-Abläufe für die Reparatur-Einträge (design.md D7)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.repairs import RepairsFlow, RepairsFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
import probatio

from .const import ISSUE_CONFLICT, ISSUE_DELETED, ISSUE_IMPORT_NOTICE
from .sync import Answer, DashboardSyncManager, Question, get_manager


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


class QuestionRepairFlow(RepairsFlow):
    """Auswahl zwischen der Fassung hier und der im Repository."""

    # Schritte: Fassung aus Home Assistant behalten, Stand aus GitHub übernehmen
    keep_step: str
    take_step: str

    def __init__(self, url_path: str) -> None:
        self._url_path = url_path
        self._question: Question | None = None

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Auswahl anzeigen. Die Antwort gilt nur für den jetzigen Stand."""
        manager = get_manager(self.hass)
        if manager is None:
            return self.async_abort(reason="not_loaded")
        self._question = manager.questions.get(self._url_path)
        if self._question is None:
            return self.async_abort(reason="changed")
        steps = [self.keep_step]
        if self._question.readable:
            steps.append(self.take_step)
        return self.async_show_menu(
            step_id="init",
            menu_options=steps,
            description_placeholders={
                "dashboard": self._question.title,
                "repository": manager.client.repository,
            },
        )

    async def _async_answer(self, *, keep_local: bool) -> RepairsFlowResult:
        manager = get_manager(self.hass)
        if manager is None or self._question is None:
            return self.async_abort(reason="not_loaded")
        reason = await manager.async_answer(
            Answer(self._url_path, self._question, keep_local)
        )
        if reason is None:
            return self.async_create_entry(data={})
        return self.async_abort(
            reason=reason,
            description_placeholders={"error": str(manager.last_error)},
        )


class ConflictRepairFlow(QuestionRepairFlow):
    """Beide Seiten wurden geändert."""

    keep_step = "home_assistant"
    take_step = "github"

    async def async_step_home_assistant(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Fassung aus Home Assistant ins Repository schreiben."""
        return await self._async_answer(keep_local=True)

    async def async_step_github(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Fassung aus dem Repository übernehmen."""
        return await self._async_answer(keep_local=False)


class DeletedRepairFlow(QuestionRepairFlow):
    """Im Repository gelöscht."""

    keep_step = "keep"
    take_step = "delete"

    async def async_step_keep(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Dashboard behalten und wieder sichern."""
        return await self._async_answer(keep_local=True)

    async def async_step_delete(
        self, user_input: dict[str, Any] | None = None
    ) -> RepairsFlowResult:
        """Dashboard auch hier löschen."""
        return await self._async_answer(keep_local=False)


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Ablauf passend zum Eintrag; ausstehend und fehlgeschlagen sichern sofort."""
    if issue_id == ISSUE_IMPORT_NOTICE:
        return ImportNoticeRepairFlow()
    if issue_id.startswith(ISSUE_CONFLICT):
        return ConflictRepairFlow(issue_id.removeprefix(ISSUE_CONFLICT))
    if issue_id.startswith(ISSUE_DELETED):
        return DeletedRepairFlow(issue_id.removeprefix(ISSUE_DELETED))
    return SyncNowRepairFlow()
