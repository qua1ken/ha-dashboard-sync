"""Laufzeit von Dashboard Sync: Ausstehend-Zustand, Ruhezeit, Sicherung.

Siehe design.md D4-D8 und D10.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping
from functools import partial
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_PANELS_UPDATED
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import slugify

from .const import (
    CONF_BRANCH,
    CONF_EXCLUDED,
    CONF_QUIET_PERIOD,
    CONF_REPOSITORY,
    CONF_TOKEN,
    DEFAULT_AUTHOR,
    DEFAULT_QUIET_PERIOD,
    DOMAIN,
    ISSUE_IMPORT_NOTICE,
    ISSUE_RESERVED_SUFFIX,
    ISSUE_SYNC_FAILED,
    ISSUE_SYNC_PENDING,
)
from .dashboards import (
    DashboardInfo,
    async_list_dashboards,
    async_load_dashboard_config,
    is_server_dashboard,
    normalize_url_path,
)
from .export import INDEX_PATH, dashboard_path, merge_index, render_dashboard
from .github import Author, GitHubAuthError, GitHubClient, GitHubError
from .server import ServerDashboards

_LOGGER = logging.getLogger(__name__)

EVENT_LOVELACE_UPDATED = "lovelace_updated"
STATE_VERSION = 1
STATE_KEY = f"{DOMAIN}.state"
STATE_SAVE_DELAY = 1

# HA schreibt `lovelace_dashboards` erst 10 s nach einer Änderung auf die Platte.
# Vorher gelesene Daten wären veraltet; deshalb wartet jeder Sync und jeder
# Abgleich der Dashboard-Liste mindestens so lange nach der letzten Änderung.
SETTLE_SECONDS = 15.0

type DashboardSyncConfigEntry = ConfigEntry[DashboardSyncManager]


def commit_author(hass: HomeAssistant) -> Author:
    """Name der HA-Instanz als Commit-Autor (design.md D10)."""
    name = (hass.config.location_name or "").strip() or DEFAULT_AUTHOR
    local = slugify(name, separator="-") or "home-assistant"
    return Author(name=name, email=f"{local}@homeassistant.local")


def commit_message(updated: Iterable[str], removed: Iterable[str]) -> str:
    """Commit-Nachricht, die die betroffenen Dashboards nennt."""
    parts = []
    if updated := sorted(updated):
        parts.append(f"Dashboards aktualisiert: {', '.join(updated)}")
    if removed := sorted(removed):
        parts.append(f"Dashboards entfernt: {', '.join(removed)}")
    return "; ".join(parts) or "Dashboards abgeglichen"


def _editable(url_paths: Iterable[str]) -> set[str]:
    """Pfade ohne Server-Dashboards, die nie gesichert werden."""
    return {url_path for url_path in url_paths if not is_server_dashboard(url_path)}


class DashboardSyncManager:
    """Verwaltet ausstehende Änderungen und führt Sicherungen aus."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: DashboardSyncConfigEntry,
        client: GitHubClient | None = None,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.client = client or GitHubClient(
            async_get_clientsession(hass),
            entry.data[CONF_TOKEN],
            entry.data[CONF_REPOSITORY],
            entry.data[CONF_BRANCH],
        )
        self.server = ServerDashboards(hass, entry, self.client)
        self.pending: set[str] = set()
        # Aus dem Repository angelegte Dashboards und davon die, deren Hinweis
        # noch nicht bestätigt ist (url_path -> Titel)
        self.imported: set[str] = set()
        self.import_unconfirmed: dict[str, str] = {}
        self.last_error: GitHubError | None = None
        self._store: Store[dict[str, Any]] = Store(hass, STATE_VERSION, STATE_KEY)
        self._initialized = False
        self._lock = asyncio.Lock()
        self._last_change = 0.0
        self._known: dict[str, DashboardInfo] = {}
        self._titles: dict[str, str] = {}
        self._cancel_timer: CALLBACK_TYPE | None = None
        self._cancel_list_check: CALLBACK_TYPE | None = None

    # --- Konfiguration -----------------------------------------------------

    @property
    def excluded(self) -> set[str]:
        """Ausgeschlossene Dashboards."""
        return set(self.entry.options.get(CONF_EXCLUDED, []))

    @property
    def quiet_period(self) -> float:
        """Ruhezeit in Sekunden."""
        minutes = self.entry.options.get(CONF_QUIET_PERIOD, DEFAULT_QUIET_PERIOD)
        return float(minutes) * 60

    # --- Lebenszyklus ------------------------------------------------------

    async def async_setup(self) -> None:
        """Zustand laden, Listener registrieren, ggf. Erst-Sicherung vormerken."""
        state = await self._store.async_load() or {}
        # Vor der Einführung der Server-Dashboards können sie vorgemerkt sein
        self.pending = _editable(state.get("pending", []))
        self.imported = _editable(state.get("imported", []))
        self.import_unconfirmed = {
            url_path: title
            for url_path, title in state.get("import_unconfirmed", {}).items()
            if url_path in self.imported
        }
        self._initialized = state.get("initialized", False)
        if self.pending:
            # Direkt nach einem Neuladen kann die Liste auf der Platte veraltet
            # sein. Ohne Wartezeit gälte ein neues Dashboard als gelöscht.
            self._last_change = time.monotonic()
        self._known = await async_list_dashboards(self.hass)
        self._titles = self.import_unconfirmed | {
            u: i.title for u, i in self._known.items()
        }

        if not self._initialized:
            # Erste Sicherung nach der Einrichtung: alles einmal abgleichen (D6)
            self.pending |= _editable(self._known) - self.excluded
            self._initialized = True
            self._async_save_state()

        await self.server.async_setup()
        self._async_update_reserved_issue()

        self.entry.async_on_unload(
            self.hass.bus.async_listen(
                EVENT_LOVELACE_UPDATED, self._async_handle_lovelace_updated
            )
        )
        self.entry.async_on_unload(
            self.hass.bus.async_listen(
                EVENT_PANELS_UPDATED, self._async_handle_panels_updated
            )
        )
        self.entry.async_on_unload(self._async_cancel_timers)

        self._async_update_import_notice()
        if self.pending:
            self._async_update_pending_issue()
            self._async_restart_timer()

    @callback
    def _async_cancel_timers(self) -> None:
        for attr in ("_cancel_timer", "_cancel_list_check"):
            if cancel := getattr(self, attr):
                cancel()
                setattr(self, attr, None)

    def _state(self) -> dict[str, Any]:
        return {
            "pending": sorted(self.pending),
            "initialized": self._initialized,
            "imported": sorted(self.imported),
            "import_unconfirmed": self.import_unconfirmed,
        }

    @callback
    def _async_save_state(self) -> None:
        self._store.async_delay_save(self._state, STATE_SAVE_DELAY)

    async def async_unload(self) -> None:
        """Zustand sofort schreiben, damit ein Neuladen nichts verliert."""
        self._async_cancel_timers()
        self.server.async_unload()
        await self._store.async_save(self._state())

    async def async_remove(self) -> None:
        """Aufräumen, wenn die Integration entfernt wird."""
        self._async_cancel_timers()
        ir.async_delete_issue(self.hass, DOMAIN, ISSUE_SYNC_PENDING)
        ir.async_delete_issue(self.hass, DOMAIN, ISSUE_SYNC_FAILED)
        ir.async_delete_issue(self.hass, DOMAIN, ISSUE_IMPORT_NOTICE)
        ir.async_delete_issue(self.hass, DOMAIN, ISSUE_RESERVED_SUFFIX)
        await self.server.async_remove()
        await self._store.async_remove()

    # --- Änderungen erkennen -----------------------------------------------

    @callback
    def _async_handle_lovelace_updated(self, event: Event) -> None:
        self.async_mark_pending([normalize_url_path(event.data.get("url_path"))])

    @callback
    def _async_handle_panels_updated(self, event: Event) -> None:
        # Titel, Icon, neue und gelöschte Dashboards: Liste nach dem
        # verzögerten Speichern von HA neu einlesen und vergleichen.
        self._last_change = time.monotonic()
        if self._cancel_list_check:
            self._cancel_list_check()
        self._cancel_list_check = async_call_later(
            self.hass, SETTLE_SECONDS, self._async_list_check_due
        )

    @callback
    def _async_list_check_due(self, _now: Any) -> None:
        self._cancel_list_check = None
        self.entry.async_create_background_task(
            self.hass, self.async_check_dashboard_list(), "dashboard_sync_list_check"
        )

    async def async_check_dashboard_list(self) -> None:
        """Vergleicht die Dashboard-Liste mit dem zuletzt bekannten Stand."""
        current = await async_list_dashboards(self.hass)
        changed = {
            url_path
            for url_path in current.keys() | self._known.keys()
            if current.get(url_path) != self._known.get(url_path)
        }
        self._known = current
        self._titles.update({u: i.title for u, i in current.items()})
        self._async_update_reserved_issue()
        if changed:
            self.async_mark_pending(changed)
            # Gelöschte ausgeschlossene Dashboards durchlaufen keine Sicherung
            self._async_forget_imported((changed - current.keys()) & self.excluded)

    @callback
    def async_mark_pending(self, url_paths: Iterable[str]) -> None:
        """Merkt Dashboards als ausstehend vor und startet die Ruhezeit neu."""
        # Auch das Aktualisieren eines Server-Dashboards meldet Lovelace. Ohne den
        # Filter gälte es als gelöscht und seine Datei würde entfernt.
        new = _editable(url_paths) - self.excluded
        if not new:
            return
        self._last_change = time.monotonic()
        self.pending |= new
        self._async_save_state()
        self._async_update_pending_issue()
        self._async_restart_timer()

    # --- Ruhezeit ----------------------------------------------------------

    @callback
    def _async_restart_timer(self) -> None:
        if self._cancel_timer:
            self._cancel_timer()
        self._cancel_timer = async_call_later(
            self.hass, self.quiet_period, self._async_timer_due
        )

    @callback
    def _async_timer_due(self, _now: Any) -> None:
        self._cancel_timer = None
        self.entry.async_create_background_task(
            self.hass, self.async_sync(), "dashboard_sync_sync"
        )

    # --- Sicherung ---------------------------------------------------------

    async def async_sync(self, full: bool = False) -> bool:
        """Sichert ausstehende Änderungen sofort. `True` bei Erfolg.

        Mit `full=True` werden alle eingeschlossenen Dashboards abgeglichen,
        auch wenn nichts als ausstehend markiert ist.
        """
        async with self._lock:
            if self._cancel_timer:
                self._cancel_timer()
                self._cancel_timer = None
            wait = self._last_change + SETTLE_SECONDS - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)

            dashboards = await async_list_dashboards(self.hass)
            self._known = dashboards
            self._titles.update({u: i.title for u, i in dashboards.items()})
            self._async_update_reserved_issue()
            batch = set(self.pending)
            if full:
                batch |= _editable(dashboards) - self.excluded
            if not batch:
                return True

            try:
                await self._async_commit(batch, dashboards)
            except GitHubError as err:
                self._async_handle_failure(err)
                return False

            self.pending -= batch
            self._async_forget_imported(batch - dashboards.keys())
            self.last_error = None
            self._async_save_state()
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_SYNC_FAILED)
            self._async_update_pending_issue()
            if self.pending:
                # während des Syncs hinzugekommen
                self._async_restart_timer()
            return True

    async def _async_commit(
        self, batch: set[str], dashboards: dict[str, DashboardInfo]
    ) -> None:
        excluded = self.excluded
        included = {u: dashboards[u] for u in _editable(dashboards) - excluded}
        files: dict[str, str | None] = {}
        updated: list[str] = []
        removed: list[str] = []

        # _editable: letzte Sperre, Server-Dateien werden nie angefasst
        for url_path in sorted(_editable(batch)):
            if url_path not in dashboards:
                # in HA gelöscht: Datei entfernen
                files[dashboard_path(url_path)] = None
                removed.append(self._titles.get(url_path, url_path))
            elif url_path in excluded:
                # ausgeschlossen: Datei im Repository unverändert lassen
                continue
            else:
                info = dashboards[url_path]
                updated.append(info.title)
                config = await async_load_dashboard_config(self.hass, info)
                if config is not None:
                    files[dashboard_path(url_path)] = render_dashboard(config)

        sha = await self.client.async_commit_files(
            files,
            commit_message(updated, removed),
            commit_author(self.hass),
            rendered={INDEX_PATH: partial(merge_index, included.values())},
        )
        if sha:
            _LOGGER.info("Backed up dashboards to %s (%s)", self.client.repository, sha)
        else:
            _LOGGER.debug("Dashboards unchanged, nothing to commit")

    @callback
    def _async_handle_failure(self, err: GitHubError) -> None:
        _LOGGER.warning("Dashboard backup failed: %s", err)
        self.last_error = err
        auth = isinstance(err, GitHubAuthError)
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_SYNC_FAILED,
            is_fixable=True,
            is_persistent=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="sync_failed_auth" if auth else "sync_failed",
            translation_placeholders={
                "repository": self.client.repository,
                "error": str(err),
            },
        )
        if auth:
            self.entry.async_start_reauth(self.hass)

    # --- Reparatur-Hinweis -------------------------------------------------

    @callback
    def _async_update_pending_issue(self) -> None:
        if not self.pending:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_SYNC_PENDING)
            return
        names = sorted(self._titles.get(u, u) for u in self.pending)
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_SYNC_PENDING,
            is_fixable=True,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_SYNC_PENDING,
            translation_placeholders={
                "dashboards": ", ".join(names),
                "repository": self.client.repository,
            },
        )

    @callback
    def _async_update_reserved_issue(self) -> None:
        """Hinweis auf UI-Dashboards, die wegen ihrer Endung nicht gesichert werden."""
        names = [
            f"{info.title} ({url_path})"
            for url_path, info in sorted(self._known.items())
            if is_server_dashboard(url_path)
        ]
        if not names:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_RESERVED_SUFFIX)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_RESERVED_SUFFIX,
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_RESERVED_SUFFIX,
            translation_placeholders={"dashboards": ", ".join(names)},
        )

    # --- Aus dem Repository angelegte Dashboards ------------------------------

    @callback
    def async_register_imported(self, dashboards: Mapping[str, str]) -> None:
        """Merkt sich die Herkunft (url_path -> Titel) und zeigt den Hinweis an."""
        if not dashboards:
            return
        self.imported |= dashboards.keys()
        self.import_unconfirmed |= dashboards
        self._titles.update(dashboards)
        self._async_save_state()
        self._async_update_import_notice()

    @callback
    def async_confirm_import(self) -> None:
        """Hinweis auf die Rücksicherung bestätigt."""
        self.import_unconfirmed = {}
        self._async_save_state()
        self._async_update_import_notice()

    @callback
    def _async_forget_imported(self, url_paths: set[str]) -> None:
        """Herkunft vergessen, wenn das Dashboard gelöscht wurde."""
        if not url_paths & self.imported:
            return
        self.imported -= url_paths
        self.import_unconfirmed = {
            u: t for u, t in self.import_unconfirmed.items() if u not in url_paths
        }
        self._async_save_state()
        self._async_update_import_notice()

    @callback
    def _async_update_import_notice(self) -> None:
        if not self.import_unconfirmed:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_IMPORT_NOTICE)
            return
        names = sorted(
            self._titles.get(u, t) for u, t in self.import_unconfirmed.items()
        )
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_IMPORT_NOTICE,
            is_fixable=True,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_IMPORT_NOTICE,
            translation_placeholders={
                "dashboards": ", ".join(names),
                "repository": self.client.repository,
            },
        )


def get_manager(hass: HomeAssistant) -> DashboardSyncManager | None:
    """Der Manager des geladenen Config Entries, falls vorhanden."""
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    return None
