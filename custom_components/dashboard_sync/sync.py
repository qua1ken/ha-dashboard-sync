"""Laufzeit von Dashboard Sync: Änderungen erkennen, abgleichen, nachfragen.

Siehe design.md der Changes add-dashboard-sync (D4-D8, D10) und
sync-dashboards-both-ways.
"""

from __future__ import annotations

import asyncio
from collections.abc import Collection, Iterable
from dataclasses import asdict, dataclass, replace
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_PANELS_UPDATED
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import slugify

from .const import (
    CONF_BRANCH,
    CONF_EXCLUDED,
    CONF_QUIET_PERIOD,
    CONF_REPOSITORY,
    CONF_TOKEN,
    DEFAULT_AUTHOR,
    DEFAULT_DASHBOARD,
    DEFAULT_QUIET_PERIOD,
    DOMAIN,
    ISSUE_CONFLICT,
    ISSUE_DASHBOARD_INVALID,
    ISSUE_DELETED,
    ISSUE_IMPORT_NOTICE,
    ISSUE_RESERVED_SUFFIX,
    ISSUE_SYNC_FAILED,
    ISSUE_SYNC_PENDING,
)
from .dashboards import (
    DashboardInfo,
    Metadata,
    async_list_dashboards,
    async_load_dashboard_config,
    is_server_dashboard,
    normalize_url_path,
)
from .export import INDEX_PATH, dashboard_path, render_dashboard, update_index
from .github import (
    Author,
    GitHubAuthError,
    GitHubClient,
    GitHubConflictError,
    GitHubError,
    git_blob_sha,
)
from .importer import (
    DashboardImportError,
    RepositoryDashboard,
    async_delete_dashboard,
    async_load_config,
    async_update_dashboard,
    metadata_from_entry,
)
from .reconcile import (
    Action,
    Base,
    Decision,
    Kind,
    Local,
    Remote,
    decide,
    needs_config,
)
from .repository import RepositoryState, async_load_repository
from .server import ServerDashboards

_LOGGER = logging.getLogger(__name__)

EVENT_LOVELACE_UPDATED = "lovelace_updated"
STATE_VERSION = 1
STATE_KEY = f"{DOMAIN}.state"
STATE_SAVE_DELAY = 1

REFRESH_INTERVAL = timedelta(minutes=5)
# Versuche, wenn während des Abgleichs jemand anderes ins Repository schreibt
SYNC_ATTEMPTS = 3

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


@dataclass(frozen=True, slots=True)
class Question:
    """Entscheidung, die nur der Nutzer treffen kann."""

    kind: Kind  # CONFLICT oder REMOTE_DELETED
    title: str
    # Stand im Repository, auf den sich die Frage bezieht
    remote: tuple[str, Metadata | None] | None
    readable: bool = True

    @property
    def issue_prefix(self) -> str:
        """Anfang der Kennung des Reparatur-Eintrags."""
        return ISSUE_CONFLICT if self.kind is Kind.CONFLICT else ISSUE_DELETED


@dataclass(frozen=True, slots=True)
class Answer:
    """Antwort auf eine Question."""

    url_path: str
    question: Question
    # Fassung aus Home Assistant behalten, sonst die aus dem Repository
    keep_local: bool


@dataclass(slots=True)
class _Item:
    """Ein Dashboard während eines Abgleichs."""

    info: DashboardInfo | None
    local: Local | None
    remote: Remote | None
    decision: Decision
    delete_here: bool = False


class DashboardSyncManager:
    """Gleicht Dashboards zwischen Home Assistant und dem Repository ab."""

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
        # Offene Entscheidungen und nicht übernehmbare Dateien, nach url_path.
        # Beide ergeben sich bei jedem Abgleich neu und werden nicht gespeichert.
        self.questions: dict[str, Question] = {}
        self._problems: dict[str, str] = {}
        self.last_error: GitHubError | None = None
        self._store: Store[dict[str, Any]] = Store(hass, STATE_VERSION, STATE_KEY)
        self._initialized = False
        self._lock = asyncio.Lock()
        self._last_change = 0.0
        self._known: dict[str, DashboardInfo] = {}
        self._titles: dict[str, str] = {}
        self._cancel_timer: CALLBACK_TYPE | None = None
        self._cancel_list_check: CALLBACK_TYPE | None = None
        self._cancel_settle: CALLBACK_TYPE | None = None
        self._base: dict[str, Base] = {}
        # Gerade übernommene Dashboards, die HA vielleicht noch nicht auf die
        # Platte geschrieben hat, mit ihrem vorigen gemeinsamen Stand. Nur der
        # wird gespeichert (design.md D3).
        self._unsettled: dict[str, Base | None] = {}
        # Zählt Änderungen, die nicht von uns stammen
        self._changes = 0
        self._applying: str | None = None
        self._repository: RepositoryState | None = None
        self._configs: dict[str, dict[str, Any] | DashboardImportError] = {}
        # Bis zu diesem Commit ist alles abgeglichen, None: noch etwas offen
        self._done_commit: str | None = None
        self._failure_logged = False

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
        """Zustand laden, Listener registrieren, ersten Abgleich starten."""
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
        self._base = {
            url_path: _base_from_dict(data)
            for url_path, data in state.get("base", {}).items()
        }
        # Direkt nach einem Neuladen kann die Liste auf der Platte veraltet sein.
        # Ohne Wartezeit gälte ein neues Dashboard als gelöscht.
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
        self._async_update_problem_issue()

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
        self.entry.async_on_unload(
            async_track_time_interval(
                self.hass, self._async_refresh_due, REFRESH_INTERVAL
            )
        )

        self._async_update_import_notice()
        if self.pending:
            self._async_update_pending_issue()
            self._async_restart_timer()
        self._async_refresh_due()

    @callback
    def _async_cancel_timers(self) -> None:
        for attr in ("_cancel_timer", "_cancel_list_check", "_cancel_settle"):
            if cancel := getattr(self, attr):
                cancel()
                setattr(self, attr, None)

    def _state(self) -> dict[str, Any]:
        base: dict[str, Base | None] = {**self._base, **self._unsettled}
        return {
            "pending": sorted(self.pending),
            "initialized": self._initialized,
            "imported": sorted(self.imported),
            "import_unconfirmed": self.import_unconfirmed,
            "base": {
                url_path: asdict(value)
                for url_path, value in sorted(base.items())
                if value is not None
            },
        }

    @callback
    def _async_save_state(self) -> None:
        self._store.async_delay_save(self._state, STATE_SAVE_DELAY)

    async def async_unload(self) -> None:
        """Zustand sofort schreiben, damit ein Neuladen nichts verliert."""
        self._async_cancel_timers()
        self.server.async_unload()
        # Nach dem Laden entstehen sie neu; ausgeschlossene sollen verschwinden
        self._async_set_questions({})
        await self._store.async_save(self._state())

    async def async_remove(self) -> None:
        """Aufräumen, wenn die Integration entfernt wird."""
        self._async_cancel_timers()
        for issue_id in (
            ISSUE_SYNC_PENDING,
            ISSUE_SYNC_FAILED,
            ISSUE_IMPORT_NOTICE,
            ISSUE_RESERVED_SUFFIX,
            ISSUE_DASHBOARD_INVALID,
        ):
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        await self.server.async_remove()
        await self._store.async_remove()

    # --- Änderungen erkennen -----------------------------------------------

    @callback
    def _async_handle_lovelace_updated(self, event: Event) -> None:
        url_path = normalize_url_path(event.data.get("url_path"))
        if url_path != self._applying:  # nicht unser eigener Schreibvorgang
            self.async_mark_pending([url_path])

    @callback
    def _async_handle_panels_updated(self, event: Event) -> None:
        # Titel, Icon, neue und gelöschte Dashboards: Liste nach dem
        # verzögerten Speichern von HA neu einlesen und vergleichen.
        self._last_change = time.monotonic()
        if self._applying is None:
            self._changes += 1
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
            # Gelöschte ausgeschlossene Dashboards durchlaufen keinen Abgleich
            self._async_forget_deleted((changed - current.keys()) & self.excluded)

    @callback
    def async_mark_pending(self, url_paths: Iterable[str]) -> None:
        """Merkt Dashboards als ausstehend vor und startet die Ruhezeit neu."""
        # Auch das Aktualisieren eines Server-Dashboards meldet Lovelace. Ohne den
        # Filter gälte es als gelöscht und seine Datei würde entfernt.
        new = _editable(url_paths) - self.excluded
        if not new:
            return
        self._last_change = time.monotonic()
        self._changes += 1
        # Bei offenen Fragen entscheidet der Nutzer, nicht die Ruhezeit
        if self._async_queue(new - self.questions.keys()):
            self._async_restart_timer()

    @callback
    def _async_queue(self, url_paths: set[str]) -> bool:
        """Merkt Dashboards vor, ohne die Ruhezeit neu zu starten."""
        if not url_paths:
            return False
        self.pending |= url_paths
        self._async_save_state()
        self._async_update_pending_issue()
        return True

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

    # --- Abgleich ----------------------------------------------------------

    @callback
    def _async_refresh_due(self, _now: Any = None) -> None:
        self.entry.async_create_background_task(
            self.hass, self._async_poll(), "dashboard_sync_refresh"
        )

    async def _async_poll(self) -> None:
        """Änderungen aus dem Repository holen; geschrieben wird dorthin nichts."""
        async with self._lock:
            try:
                head = await self.client.async_get_head_commit()
                if head != self._done_commit:
                    await self._async_reconcile(push=(), head=head)
            except GitHubError as err:
                if not self._failure_logged:
                    self._failure_logged = True
                    _LOGGER.warning("Could not check the repository: %s", err)
                if isinstance(err, GitHubAuthError):
                    self.entry.async_start_reauth(self.hass)
            else:
                self._failure_logged = False

    async def async_sync(self) -> bool:
        """Gleicht alle Dashboards sofort in beide Richtungen ab. `True` bei Erfolg."""
        async with self._lock:
            if self._cancel_timer:
                self._cancel_timer()
                self._cancel_timer = None
            return await self._async_sync(push=None)

    async def async_answer(self, answer: Answer) -> str | None:
        """Setzt eine Entscheidung um. Gibt den Grund zurück, falls es nicht ging."""
        async with self._lock:
            if self.questions.get(answer.url_path) != answer.question:
                return "changed"
            if not await self._async_sync(push=(answer.url_path,), answer=answer):
                return "sync_failed"
            if answer.url_path in self.questions:
                return "changed"
            if answer.url_path in self._problems:
                return "not_applied"
            return None

    async def _async_sync(
        self, push: Collection[str] | None, answer: Answer | None = None
    ) -> bool:
        # Was während des Abgleichs hinzukommt, bleibt so vorgemerkt
        taken = self.pending if push is None else self.pending.intersection(push)
        self.pending = self.pending - taken
        try:
            await self._async_reconcile(push, answer=answer)
        except GitHubError as err:
            self.pending |= taken
            self._async_handle_failure(err)
            return False
        except BaseException:
            self.pending |= taken
            raise
        self.last_error = None
        self._async_save_state()
        ir.async_delete_issue(self.hass, DOMAIN, ISSUE_SYNC_FAILED)
        self._async_update_pending_issue()
        if self.pending and not self._cancel_timer:
            self._async_restart_timer()
        return True

    async def _async_reconcile(
        self,
        push: Collection[str] | None,
        *,
        head: str | None = None,
        answer: Answer | None = None,
    ) -> None:
        """Ein vollständiger Abgleich. Wirft GitHubError.

        Ins Repository geschrieben werden nur die Dashboards in `push`, bei
        `None` alle. Übrige lokale Änderungen werden vorgemerkt.
        """
        wait = self._last_change + SETTLE_SECONDS - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        self._async_settled()

        for attempt in range(1, SYNC_ATTEMPTS + 1):
            repository = await self._async_load_repository(head)
            await self.server.async_apply(repository)
            changes = self._changes
            skipped = set(self._unsettled)
            dashboards = await async_list_dashboards(self.hass)
            items = await self._async_decide(repository, dashboards)
            if answer:
                await self._async_apply_answer(items.get(answer.url_path), answer)
            try:
                commit = await self._async_commit(repository, items, push)
            except GitHubConflictError:
                # Jemand war schneller: mit dessen Stand neu entscheiden (D2)
                if attempt == SYNC_ATTEMPTS:
                    raise
                head = None
                continue
            break

        self._known = dashboards
        self._titles.update({u: i.title for u, i in dashboards.items()})
        self._problems = {}
        complete = await self._async_finish(items, push, changes)
        self._async_set_questions(
            {
                url_path: self._question(url_path, item)
                for url_path, item in items.items()
                if item.decision.kind in (Kind.CONFLICT, Kind.REMOTE_DELETED)
            }
        )
        self._async_update_problem_issue()
        self._async_update_reserved_issue()

        waiting = {
            url_path
            for url_path, item in items.items()
            if _writes(item.decision) and not _allowed(url_path, push)
        }
        waiting |= skipped
        self.pending -= self.questions.keys()
        if self._async_queue(waiting - self.pending) and not self._cancel_timer:
            self._async_restart_timer()
        self._async_update_pending_issue()
        self._async_save_state()

        if (
            self.questions
            or self._problems
            or self.server.problems
            or skipped
            or not complete
        ):
            self._done_commit = None
        else:
            self._done_commit = commit or repository.tree.commit

    async def _async_load_repository(self, head: str | None) -> RepositoryState:
        head = head or await self.client.async_get_head_commit()
        if self._repository is None or self._repository.tree.commit != head:
            self._repository = await async_load_repository(self.client, head)
        return self._repository

    async def _async_decide(
        self, repository: RepositoryState, dashboards: dict[str, DashboardInfo]
    ) -> dict[str, _Item]:
        """Vergleicht alle eingeschlossenen Dashboards mit dem Repository."""
        excluded = self.excluded
        # Während des Abgleichs angelegt: fehlt vielleicht noch in der Liste und
        # sähe aus wie gelöscht. Kommt beim nächsten Mal dran.
        skipped = self._unsettled.keys()
        self._async_forget_deleted(excluded - dashboards.keys() - skipped)
        self._async_forget_imported(self.imported - dashboards.keys() - skipped)
        items: dict[str, _Item] = {}
        configs: dict[str, dict[str, Any] | DashboardImportError] = {}
        # _editable: Server-Dateien werden nie angefasst
        for url_path in sorted(
            _editable(dashboards.keys() | self._base.keys()) - excluded - skipped
        ):
            info = dashboards.get(url_path)
            base = self._base.get(url_path)
            local = await self._async_read_local(info) if info else None
            remote = None
            if sha := repository.files.get(dashboard_path(url_path)):
                remote = Remote(sha, _remote_meta(repository, url_path, info, base))
                if needs_config(base, local, sha):
                    config = await self._async_read_config(sha)
                    configs[sha] = config
                    if isinstance(config, DashboardImportError):
                        remote = replace(remote, error=str(config))
                    else:
                        remote = replace(remote, config=config)
            items[url_path] = _Item(info, local, remote, decide(base, local, remote))
        self._configs = configs  # offene Konflikte nicht jedes Mal neu laden
        return items

    async def _async_apply_answer(self, item: _Item | None, answer: Answer) -> None:
        """Ersetzt die offene Frage durch die Entscheidung des Nutzers.

        Hat sich der Stand im Repository seit der Frage geändert, bleibt sie offen.
        """
        question = answer.question
        if item is None or item.decision.kind is not question.kind:
            return
        keep = Decision(Kind.SYNC, Action.PUSH, Action.PUSH)
        if question.kind is Kind.REMOTE_DELETED:
            if answer.keep_local and item.local.config is not None:
                item.decision = keep
            else:
                # Ein leeres Dashboard hat nichts, was gesichert werden könnte
                item.decision = Decision(Kind.FORGET)
                item.delete_here = not answer.keep_local
            return
        if (item.remote.sha, item.remote.meta) != question.remote:
            return
        if answer.keep_local:
            item.decision = keep
            return
        # Bei einem Konflikt nur in den Metadaten ist der Inhalt nicht geladen
        config = item.remote.config or await self._async_read_config(item.remote.sha)
        if isinstance(config, DashboardImportError):
            return
        item.remote = replace(item.remote, config=config)
        item.decision = Decision(
            Kind.SYNC,
            Action.NONE if config == item.local.config else Action.PULL,
            Action.PUSH if item.remote.meta is None else Action.PULL,
        )

    async def _async_read_local(self, info: DashboardInfo) -> Local:
        config = await async_load_dashboard_config(self.hass, info)
        return Local(_digest(config), config, info.meta)

    async def _async_read_config(
        self, sha: str
    ) -> dict[str, Any] | DashboardImportError:
        if sha in self._configs:
            return self._configs[sha]
        try:
            return await async_load_config(self.hass, self.client, sha)
        except DashboardImportError as err:
            return err

    async def _async_commit(
        self,
        repository: RepositoryState,
        items: dict[str, _Item],
        push: Collection[str] | None,
    ) -> str | None:
        """Schreibt die erlaubten lokalen Änderungen in einem Commit."""
        files: dict[str, str | None] = {}
        metas: dict[str, Metadata] = {}
        updated: list[str] = []
        removed: list[str] = []
        for url_path, item in items.items():
            if not _writes(item.decision) or not _allowed(url_path, push):
                continue
            path = dashboard_path(url_path)
            if item.local is None:
                files[path] = None
                removed.append(self._titles.get(url_path, url_path))
                continue
            updated.append(item.local.meta.title)
            if item.decision.content is Action.PUSH and item.local.config is not None:
                files[path] = render_dashboard(item.local.config)
            if item.decision.meta is Action.PUSH:
                metas[url_path] = item.local.meta
        if not files and not metas:
            return None

        paths = (repository.files.keys() | files.keys()) - {
            path for path, content in files.items() if content is None
        }
        index = update_index(repository.index, metas, paths)
        if index is not None:
            files[INDEX_PATH] = index
        sha = await self.client.async_commit_files(
            repository.tree,
            files,
            commit_message(updated, removed),
            commit_author(self.hass),
        )
        if sha:
            _LOGGER.info("Backed up dashboards to %s (%s)", self.client.repository, sha)
        return sha

    async def _async_finish(
        self, items: dict[str, _Item], push: Collection[str] | None, changes: int
    ) -> bool:
        """Übernimmt Änderungen aus dem Repository und merkt sich den neuen Stand.

        `False`, wenn etwas aufgeschoben wurde, weil gerade jemand bearbeitet.
        """
        complete = True
        for url_path, item in items.items():
            decision = item.decision
            allowed = _allowed(url_path, push)
            if item.delete_here:
                await self._async_apply(url_path, item)
            elif decision.kind is Kind.FORGET or (
                decision.kind is Kind.LOCAL_DELETED and allowed
            ):
                self._async_forget_deleted({url_path})
            elif decision.kind is Kind.INVALID:
                self._problems[url_path] = item.remote.error
            elif decision.kind is Kind.SYNC:
                if Action.PULL in (decision.content, decision.meta):
                    if changes != self._changes:
                        complete = False
                        continue
                    if not await self._async_apply(url_path, item):
                        continue
                self._async_remember(url_path, item, allowed)
        return complete

    async def _async_apply(self, url_path: str, item: _Item) -> bool:
        """Ändert oder löscht ein Dashboard in Home Assistant."""
        config = item.remote.config if item.decision.content is Action.PULL else None
        meta = item.remote.meta if item.decision.meta is Action.PULL else None
        self._applying = url_path
        previous = self._base.get(url_path)
        try:
            if item.delete_here:
                await async_delete_dashboard(self.hass, item.info)
            else:
                await async_update_dashboard(self.hass, item.info, config, meta)
        except DashboardImportError as err:
            self._problems[url_path] = str(err)
            return False
        finally:
            self._applying = None
            self._async_unsettle(url_path, previous)
        if item.delete_here:
            self._known.pop(url_path, None)
            self._async_forget_deleted({url_path})
        elif meta is not None:
            self._known[url_path] = replace(item.info, **asdict(meta))
            self._titles[url_path] = meta.title
        return True

    @callback
    def _async_remember(self, url_path: str, item: _Item, allowed: bool) -> None:
        """Gemeinsamen Stand fortschreiben, soweit beide Seiten ihn haben."""
        content, meta = item.decision.content, item.decision.meta
        old = self._base.get(url_path)
        if content is not Action.PUSH or allowed:
            digest = item.local.digest
            remote = item.remote.sha if item.remote else digest
            if content is Action.PUSH and digest:
                remote = digest
            elif content is Action.PULL:
                digest = _digest(item.remote.config)
        elif old is not None:
            remote, digest = old.remote, old.local
        else:
            return
        if item.info.is_legacy:
            shared = None
        elif meta is Action.PULL:
            shared = item.remote.meta
        elif meta is Action.PUSH and not allowed:
            shared = old.meta if old else None
        else:
            shared = item.local.meta
        self._base[url_path] = Base(remote, digest, shared)

    @callback
    def _async_unsettle(self, url_path: str, previous: Base | None) -> None:
        """Der Stand gilt erst dauerhaft, wenn HA alles gespeichert hat (D3)."""
        self._unsettled.setdefault(url_path, previous)
        self._last_change = time.monotonic()
        if self._cancel_settle:
            self._cancel_settle()
        self._cancel_settle = async_call_later(
            self.hass, SETTLE_SECONDS, self._async_settled
        )

    @callback
    def _async_settled(self, _now: Any = None) -> None:
        """HA hat übernommene Dashboards gespeichert, ihr Stand gilt nun dauerhaft."""
        if self._cancel_settle:
            self._cancel_settle()
            self._cancel_settle = None
        if self._unsettled:
            self._unsettled = {}
            self._async_save_state()

    @callback
    def _async_forget_deleted(self, url_paths: set[str]) -> None:
        """In Home Assistant gelöschte Dashboards vergessen."""
        for url_path in url_paths:
            self._base.pop(url_path, None)
        self._async_forget_imported(url_paths)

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

    # --- Reparatur-Hinweise ------------------------------------------------

    def _question(self, url_path: str, item: _Item) -> Question:
        remote = item.remote
        return Question(
            kind=item.decision.kind,
            title=self._titles.get(url_path, url_path),
            remote=(remote.sha, remote.meta) if remote else None,
            readable=remote is None or remote.error is None,
        )

    @callback
    def _async_set_questions(self, questions: dict[str, Question]) -> None:
        """Ein Eintrag je offener Entscheidung; erledigte verschwinden."""
        for url_path, question in self.questions.items():
            new = questions.get(url_path)
            if new is None or new.kind is not question.kind:
                ir.async_delete_issue(
                    self.hass, DOMAIN, question.issue_prefix + url_path
                )
        self.questions = questions
        for url_path, question in questions.items():
            key = question.issue_prefix.rstrip("_")
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                question.issue_prefix + url_path,
                is_fixable=True,
                is_persistent=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=key if question.readable else f"{key}_invalid",
                translation_placeholders={
                    "dashboard": question.title,
                    "repository": self.client.repository,
                },
            )

    @callback
    def _async_update_problem_issue(self) -> None:
        """Dateien im Repository, die sich nicht übernehmen lassen."""
        problems = self._problems | self.server.problems
        if not problems:
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_DASHBOARD_INVALID)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_DASHBOARD_INVALID,
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_DASHBOARD_INVALID,
            translation_placeholders={
                "repository": self.client.repository,
                "problems": "\n".join(
                    f"- {dashboard_path(url_path)}: {' '.join(reason.split())}"
                    for url_path, reason in sorted(problems.items())
                ),
            },
        )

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
    def async_register_imported(
        self, dashboards: Iterable[tuple[RepositoryDashboard, dict[str, Any]]]
    ) -> None:
        """Merkt sich Herkunft und Stand angelegter Dashboards, zeigt den Hinweis."""
        titles: dict[str, str] = {}
        for dashboard, config in dashboards:
            url_path = dashboard.url_path
            titles[url_path] = dashboard.title
            # Ohne gemeinsamen Stand gälte die erste Bearbeitung als Konflikt
            self._base[url_path] = Base(
                dashboard.blob_sha,
                _digest(config),
                None if url_path == DEFAULT_DASHBOARD else dashboard.meta,
            )
            self._async_unsettle(url_path, None)
        if not titles:
            return
        self.imported |= titles.keys()
        self.import_unconfirmed |= titles
        self._titles.update(titles)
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


def _digest(config: dict[str, Any] | None) -> str:
    return git_blob_sha(render_dashboard(config)) if config is not None else ""


def _base_from_dict(data: dict[str, Any]) -> Base:
    meta = data["meta"]
    return Base(data["remote"], data["local"], Metadata(**meta) if meta else None)


def _remote_meta(
    repository: RepositoryState,
    url_path: str,
    info: DashboardInfo | None,
    base: Base | None,
) -> Metadata | None:
    """Metadaten aus dem Index, `None` ohne Eintrag."""
    entry = repository.index.get(url_path)
    if entry is None:
        return None
    if info is None:
        return metadata_from_entry(entry, base.meta) if base and base.meta else None
    if info.is_legacy:
        return info.meta  # nicht änderbar, daher nie ein Unterschied
    return metadata_from_entry(entry, info.meta)


def _writes(decision: Decision) -> bool:
    """Ob die Entscheidung etwas ins Repository schreibt."""
    return decision.kind is Kind.LOCAL_DELETED or (
        decision.kind is Kind.SYNC and Action.PUSH in (decision.content, decision.meta)
    )


def _allowed(url_path: str, push: Collection[str] | None) -> bool:
    return push is None or url_path in push


def get_manager(hass: HomeAssistant) -> DashboardSyncManager | None:
    """Der Manager des geladenen Config Entries, falls vorhanden."""
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    return None
