"""Abgleich in beide Richtungen (Change sync-dashboards-both-ways).

Läuft gegen die echte Lovelace-Integration, am Ende mit zwei Instanzen.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
import logging
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.loader import DATA_CUSTOM_COMPONENTS
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_test_home_assistant,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)
import yaml

from custom_components.dashboard_sync import importer, sync as sync_module
from custom_components.dashboard_sync.const import (
    CONF_ADD,
    CONF_EXCLUDED,
    CONF_INCLUDED,
    CONF_QUIET_PERIOD,
    DOMAIN,
    ISSUE_DASHBOARD_INVALID,
    ISSUE_SYNC_FAILED,
    ISSUE_SYNC_PENDING,
)

from .fake_github import REPO, FakeGitHub
from .test_config_flow import USER_INPUT
from .test_dashboards_export import (
    ENERGIE,
    LOVELACE,
    dashboard_storage,
    dashboards_storage,
)
from .test_import import (
    advance,
    delete,
    edit,
    ha_config,
    index,
    labels,
    open_options,
    submit,
    to_yaml,
)
from .test_sync import _fix

PATH = "dashboard-energie"
FILE = "dashboards/dashboard-energie.yaml"
CONFLICT = f"conflict_{PATH}"
DELETED = f"deleted_{PATH}"
START = {"views": []}
HIER = {"views": [{"title": "Hier"}]}
DORT = {"views": [{"title": "Dort"}]}


@pytest.fixture(autouse=True)
def no_settle() -> Any:
    with patch.object(sync_module, "SETTLE_SECONDS", 0):
        yield


@pytest.fixture
def github(
    aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> FakeGitHub:
    """`freezer`: Die Uhr muss vor den Timern der Integration stehen."""
    fake = FakeGitHub()
    fake.register(aioclient_mock)
    return fake


def fill(storage: dict[str, Any], prefix: str = "") -> None:
    storage[f"{prefix}lovelace_dashboards"] = dashboards_storage(LOVELACE, ENERGIE)
    for key in ("lovelace", "dashboard_energie"):
        storage[f"{prefix}lovelace.{key}"] = dashboard_storage(f"lovelace.{key}", START)


@pytest.fixture
def storage(hass_storage: dict[str, Any]) -> dict[str, Any]:
    fill(hass_storage)
    return hass_storage


async def settle(hass: HomeAssistant) -> None:
    await hass.async_block_till_done(wait_background_tasks=True)


async def setup(hass: HomeAssistant, **options: Any) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=REPO,
        data=USER_INPUT,
        options={CONF_EXCLUDED: [], CONF_QUIET_PERIOD: 5, **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    return entry


@pytest.fixture
async def entry(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> AsyncGenerator[MockConfigEntry]:
    """Eingerichtet und einmal abgeglichen."""
    entry = await setup(hass)
    assert await entry.runtime_data.async_sync()
    await settle(hass)
    return entry


async def poll(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await advance(hass, freezer, minutes=5, seconds=1)
    await settle(hass)


async def reload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)


def remote_edit(github: FakeGitHub, config: Any, path: str = FILE) -> None:
    """Datei von außen ändern, `None` löscht sie."""
    files = {k: v for k, v in github.files.items() if k != path}
    if config is not None:
        files[path] = config if isinstance(config, str) else to_yaml(config)
    github.push_commit(files, "extern")


def remote_meta(github: FakeGitHub, url_path: str, **meta: Any) -> None:
    entries = index(github)
    entries[url_path].update(meta)
    remote_edit(github, {"dashboards": list(entries.values())}, "dashboards.yaml")


def remote_config(github: FakeGitHub, path: str = FILE) -> Any:
    return yaml.safe_load(github.files[path])


def issue(hass: HomeAssistant, issue_id: str) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, issue_id)


async def open_question(hass: HomeAssistant, issue_id: str) -> dict[str, Any]:
    assert await async_setup_component(hass, "repairs", {})
    return await repairs_flow_manager(hass).async_init(
        DOMAIN, data={"issue_id": issue_id}
    )


async def answer(
    hass: HomeAssistant, question: str | dict[str, Any], choice: str
) -> dict[str, Any]:
    if isinstance(question, str):
        question = await open_question(hass, question)
    assert question["type"] is FlowResultType.MENU
    result = await repairs_flow_manager(hass).async_configure(
        question["flow_id"], {"next_step_id": choice}
    )
    await settle(hass)
    return result


# --- 2.3 / 2.4 Übernehmen ----------------------------------------------------


async def test_remote_change_is_applied_quietly(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    remote_edit(github, DORT)
    remote_meta(
        github,
        PATH,
        title="Strom",
        icon=None,
        show_in_sidebar=False,
        require_admin=True,
    )
    remote_edit(github, DORT, "dashboards/lovelace.yaml")
    commits = github.commit_count
    await poll(hass, freezer)

    assert await ha_config(hass, PATH) == DORT
    assert await ha_config(hass, "lovelace") == DORT
    panel = hass.data[DATA_PANELS][PATH]
    assert panel.sidebar_title == "Strom"
    assert (panel.show_in_sidebar, panel.require_admin) == (False, True)
    assert "icon" not in hass.data[LOVELACE_DATA].dashboards[PATH].config

    # Kein Hinweis und auch später kein Commit zurück
    assert entry.runtime_data.pending == set()
    assert issue(hass, ISSUE_SYNC_PENDING) is None
    for _ in range(3):
        await poll(hass, freezer)
    assert await entry.runtime_data.async_sync()
    assert github.commit_count == commits
    assert await ha_config(hass, PATH) == DORT


async def test_title_here_and_content_there(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    await importer._async_call(
        hass, "lovelace/dashboards/update", dashboard_id="dashboard_energie", title="X"
    )
    await advance(hass, freezer, seconds=11)
    remote_edit(github, DORT)
    assert await entry.runtime_data.async_sync()
    assert index(github)[PATH]["title"] == "X"
    assert remote_config(github) == DORT
    assert await ha_config(hass, PATH) == DORT
    assert entry.runtime_data.questions == {}


async def test_comments_survive_until_changed_here(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    remote_edit(github, "# Kommentar\nviews: []\n")
    await poll(hass, freezer)
    assert await entry.runtime_data.async_sync()
    assert github.files[FILE].startswith("# Kommentar")

    await edit(hass, PATH, HIER)
    assert await entry.runtime_data.async_sync()
    assert github.files[FILE] == to_yaml(HIER).replace("- title", "  - title")


async def test_foreign_title_survives_our_backup(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    """Fremder Titel eines hier ausgeschlossenen oder unveränderten Dashboards."""
    remote_meta(github, PATH, title="Fremd")
    await edit(hass, "lovelace", HIER)
    assert await entry.runtime_data.async_sync()
    assert index(github)[PATH]["title"] == "Fremd"
    assert remote_config(github, "dashboards/lovelace.yaml") == HIER


async def test_change_while_applying_is_kept(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Wer während des Abgleichs speichert, verliert seine Änderung nicht."""
    remote_edit(github, DORT)
    manager = entry.runtime_data
    original = manager._async_commit

    async def edit_meanwhile(*args: Any) -> Any:
        await hass.data[LOVELACE_DATA].dashboards[PATH].async_save(HIER)
        return await original(*args)

    with patch.object(manager, "_async_commit", edit_meanwhile):
        await poll(hass, freezer)
    assert await ha_config(hass, PATH) == HIER
    assert remote_config(github) == DORT

    await poll(hass, freezer)
    assert issue(hass, CONFLICT)


async def test_crash_before_metadata_is_written(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Der alte Titel auf der Platte darf nicht als neue Änderung gelten (D3)."""
    old_list = storage["lovelace_dashboards"]
    remote_meta(github, PATH, title="Fremd")
    with patch.object(sync_module, "SETTLE_SECONDS", 15):
        entry.runtime_data._last_change -= 100
        await poll(hass, freezer)
        assert hass.data[DATA_PANELS][PATH].sidebar_title == "Fremd"
        await hass.config_entries.async_unload(entry.entry_id)
    # Absturz: HA kam nicht mehr dazu, die Liste zu schreiben
    storage["lovelace_dashboards"] = old_list
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    manager = entry.runtime_data
    assert manager.pending == set()
    assert manager.questions == {}
    await advance(hass, freezer, seconds=11)
    assert await manager.async_sync()
    assert index(github)[PATH]["title"] == "Fremd"


async def test_excluded_is_left_alone_and_catches_up(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    def exclude(*paths: str) -> None:
        hass.config_entries.async_update_entry(
            entry, options={CONF_EXCLUDED: list(paths), CONF_QUIET_PERIOD: 5}
        )

    exclude(PATH)
    await reload(hass, entry)
    remote_edit(github, DORT)
    await poll(hass, freezer)
    assert await ha_config(hass, PATH) == START
    remote_edit(github, None)
    await poll(hass, freezer)
    assert issue(hass, DELETED) is None
    remote_edit(github, DORT)

    exclude()
    await reload(hass, entry)
    assert await ha_config(hass, PATH) == DORT


async def test_deleted_while_excluded_keeps_file(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    hass.config_entries.async_update_entry(
        entry, options={CONF_EXCLUDED: [PATH], CONF_QUIET_PERIOD: 5}
    )
    await reload(hass, entry)
    with patch.object(sync_module, "SETTLE_SECONDS", 15):
        await delete(hass, "dashboard_energie")
    await advance(hass, freezer, seconds=11)
    await advance(hass, freezer, seconds=5)
    # Speichern der Optionen entfernt das gelöschte Dashboard aus der Liste
    await submit(hass, await open_options(hass, entry), [])
    await settle(hass)
    assert entry.options[CONF_EXCLUDED] == []
    assert await entry.runtime_data.async_sync()
    assert FILE in github.files


# --- 1.2 Gespeicherter Stand -------------------------------------------------


async def test_base_survives_restart(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    storage: dict[str, Any],
    github: FakeGitHub,
) -> None:
    await hass.config_entries.async_unload(entry.entry_id)
    assert set(storage["dashboard_sync.state"]["data"]["base"]) == {PATH, "lovelace"}
    remote_edit(github, DORT)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    assert await ha_config(hass, PATH) == DORT


async def test_update_from_0_3_0(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    storage: dict[str, Any],
    github: FakeGitHub,
) -> None:
    """Gleiche Dashboards still übernehmen, abweichende nachfragen."""
    await hass.config_entries.async_unload(entry.entry_id)
    del storage["dashboard_sync.state"]["data"]["base"]
    remote_edit(github, DORT)
    commits = github.commit_count
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    assert set(entry.runtime_data.questions) == {PATH}
    assert set(entry.runtime_data._base) == {"lovelace"}
    assert await ha_config(hass, PATH) == START
    assert github.commit_count == commits


async def test_edit_right_after_adding_is_no_conflict(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    path = "dashboards/dashboard-neu.yaml"
    remote_edit(github, "# von Hand\nviews: []\n", path)
    await poll(hass, freezer)
    assert "dashboard-neu" not in hass.data[LOVELACE_DATA].dashboards
    result = await open_options(hass, entry)
    assert set(labels(result, CONF_ADD)) == {"dashboard-neu"}
    await submit(hass, result, ["dashboard-neu"])
    await edit(hass, "dashboard-neu", HIER)
    await advance(hass, freezer, seconds=11)
    assert await entry.runtime_data.async_sync()
    assert entry.runtime_data.questions == {}
    assert remote_config(github, path) == HIER


async def test_adding_during_sync_keeps_file(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    """HA hat das neue Dashboard noch nicht gespeichert: nicht als gelöscht werten."""
    path = "dashboards/dashboard-neu.yaml"
    remote_edit(github, DORT, path)
    form = await open_options(hass, entry)
    manager = entry.runtime_data
    original = manager._async_load_repository

    async def add_meanwhile(head: str | None) -> Any:
        with patch.object(sync_module, "SETTLE_SECONDS", 15):
            await hass.config_entries.options.async_configure(
                form["flow_id"],
                {
                    CONF_INCLUDED: [PATH, "lovelace"],
                    CONF_ADD: ["dashboard-neu"],
                    CONF_QUIET_PERIOD: 5,
                },
            )
        return await original(head)

    with patch.object(manager, "_async_load_repository", add_meanwhile):
        assert await manager.async_sync()
    assert remote_config(github, path) == DORT
    assert manager.imported == {"dashboard-neu"}

    await advance(hass, freezer, seconds=11)
    await poll(hass, freezer)
    assert remote_config(github, path) == DORT
    assert manager.questions == {}


# --- 2.1 Gleichzeitige Sicherung ---------------------------------------------


async def test_parallel_push_of_other_dashboard(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    await edit(hass, PATH, HIER)
    github.before_ref_update = lambda g: remote_edit(
        g, DORT, "dashboards/lovelace.yaml"
    )
    assert await entry.runtime_data.async_sync()
    assert remote_config(github) == HIER
    assert remote_config(github, "dashboards/lovelace.yaml") == DORT
    assert await ha_config(hass, "lovelace") == DORT


async def test_parallel_push_of_same_dashboard(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    await edit(hass, PATH, HIER)
    github.before_ref_update = lambda g: remote_edit(g, DORT)
    assert await entry.runtime_data.async_sync()
    assert remote_config(github) == DORT
    assert await ha_config(hass, PATH) == HIER
    assert issue(hass, CONFLICT)


async def test_gives_up_after_three_attempts(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    await edit(hass, PATH, HIER)
    attempts = 0

    def push_again(fake: FakeGitHub) -> None:
        nonlocal attempts
        attempts += 1
        fake.push_commit({**fake.files, "x": str(attempts)}, "extern")
        fake.before_ref_update = push_again

    github.before_ref_update = push_again
    assert not await entry.runtime_data.async_sync()
    assert attempts == 3
    assert issue(hass, ISSUE_SYNC_FAILED)
    assert entry.runtime_data.pending == {PATH}
    assert remote_config(github) == START


# --- 2.5 Abruf ---------------------------------------------------------------


async def test_one_request_without_changes(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    await poll(hass, freezer)
    aioclient_mock.mock_calls.clear()
    await poll(hass, freezer)
    assert len(aioclient_mock.mock_calls) == 1


async def test_local_change_found_on_load_waits_for_quiet_period(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    await hass.config_entries.async_unload(entry.entry_id)
    storage["lovelace.dashboard_energie"] = dashboard_storage("x", HIER)
    commits = github.commit_count
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    assert entry.runtime_data.pending == {PATH}
    assert issue(hass, ISSUE_SYNC_PENDING)
    assert github.commit_count == commits
    await poll(hass, freezer)
    assert remote_config(github) == HIER


async def test_fix_and_service_work_both_ways(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    await edit(hass, PATH, HIER)
    remote_edit(github, DORT, "dashboards/lovelace.yaml")
    result = await _fix(hass, ISSUE_SYNC_PENDING)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert remote_config(github) == HIER
    assert await ha_config(hass, "lovelace") == DORT

    remote_edit(github, HIER, "dashboards/lovelace.yaml")
    await hass.services.async_call(DOMAIN, "sync_now", blocking=True)
    assert await ha_config(hass, "lovelace") == HIER


async def test_unreachable_changes_nothing(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    remote_edit(github, DORT)
    github.reachable = False
    caplog.set_level(logging.WARNING)
    await poll(hass, freezer)
    await poll(hass, freezer)
    assert caplog.text.count("Could not check the repository") == 1
    assert issue(hass, ISSUE_SYNC_FAILED) is None
    assert await ha_config(hass, PATH) == START
    github.reachable = True
    await poll(hass, freezer)
    assert await ha_config(hass, PATH) == DORT


async def test_truncated_list_is_no_deletion(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    remote_edit(github, None)
    github.truncated = True
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "sync_now", blocking=True)
    assert issue(hass, DELETED) is None


# --- 3.1 Konflikte -----------------------------------------------------------


@pytest.fixture
async def conflict(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> MockConfigEntry:
    """Hier und im Repository unterschiedlich geändert."""
    await edit(hass, PATH, HIER)
    remote_edit(github, DORT)
    assert await entry.runtime_data.async_sync()
    return entry


async def test_conflict_pauses_only_this_dashboard(
    hass: HomeAssistant,
    conflict: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    found = issue(hass, CONFLICT)
    assert found.translation_key == "conflict"
    assert found.translation_placeholders["dashboard"] == "Energie"
    assert issue(hass, ISSUE_SYNC_PENDING) is None
    assert await ha_config(hass, PATH) == HIER
    assert remote_config(github) == DORT

    # Weiteres Bearbeiten ändert daran nichts
    await edit(hass, PATH, {"views": [{"title": "Noch mehr"}]})
    assert issue(hass, ISSUE_SYNC_PENDING) is None

    await edit(hass, "lovelace", HIER)
    await poll(hass, freezer)
    assert remote_config(github, "dashboards/lovelace.yaml") == HIER
    assert remote_config(github) == DORT

    await reload(hass, conflict)
    assert issue(hass, CONFLICT)

    # Ein offener Konflikt lädt nicht jedes Mal alles neu
    await poll(hass, freezer)
    aioclient_mock.mock_calls.clear()
    await poll(hass, freezer)
    assert len(aioclient_mock.mock_calls) == 1


@pytest.mark.parametrize(
    ("choice", "expected"), [("home_assistant", HIER), ("github", DORT)]
)
async def test_answer_conflict(
    hass: HomeAssistant,
    conflict: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
    choice: str,
    expected: Any,
) -> None:
    question = await open_question(hass, CONFLICT)
    assert question["menu_options"] == ["home_assistant", "github"]
    result = await answer(hass, question, choice)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert await ha_config(hass, PATH) == expected
    assert remote_config(github) == expected
    assert issue(hass, CONFLICT) is None

    commits = github.commit_count
    await poll(hass, freezer)
    await poll(hass, freezer)
    assert github.commit_count == commits
    assert issue(hass, CONFLICT) is None


async def test_answer_only_affects_this_dashboard(
    hass: HomeAssistant, conflict: MockConfigEntry, github: FakeGitHub
) -> None:
    await edit(hass, "lovelace", HIER)
    await answer(hass, CONFLICT, "home_assistant")
    assert remote_config(github) == HIER
    assert remote_config(github, "dashboards/lovelace.yaml") == START
    assert conflict.runtime_data.pending == {"lovelace"}


async def test_repository_changes_before_answer(
    hass: HomeAssistant, conflict: MockConfigEntry, github: FakeGitHub
) -> None:
    newer = {"views": [{"title": "Noch neuer"}]}
    for choice in ("home_assistant", "github"):
        question = await open_question(hass, CONFLICT)
        newer = {"views": [{"title": f"Neuer als {choice}"}]}
        remote_edit(github, newer)
        result = await answer(hass, question, choice)
        assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "changed")
        assert await ha_config(hass, PATH) == HIER
        assert remote_config(github) == newer
        assert issue(hass, CONFLICT)

    result = await answer(hass, CONFLICT, "github")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert await ha_config(hass, PATH) == newer


async def test_conflict_resolves_itself(
    hass: HomeAssistant,
    conflict: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    question = await open_question(hass, CONFLICT)
    remote_edit(github, HIER)
    await poll(hass, freezer)
    assert issue(hass, CONFLICT) is None
    result = await answer(hass, question, "github")
    assert result["reason"] == "changed"
    assert await ha_config(hass, PATH) == HIER


async def test_answer_without_connection(
    hass: HomeAssistant, conflict: MockConfigEntry, github: FakeGitHub
) -> None:
    question = await open_question(hass, CONFLICT)
    github.reachable = False
    result = await answer(hass, question, "home_assistant")
    assert result["reason"] == "sync_failed"
    assert "offline" in result["description_placeholders"]["error"]
    assert issue(hass, CONFLICT)


@pytest.mark.parametrize("choice", ["home_assistant", "github"])
async def test_title_conflict(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
    choice: str,
) -> None:
    """Titel auf beiden Seiten, Inhalt nur hier geändert: ganze Fassung zählt."""
    await importer._async_call(
        hass, "lovelace/dashboards/update", dashboard_id="dashboard_energie", title="H"
    )
    await advance(hass, freezer, seconds=11)
    await edit(hass, PATH, HIER)
    remote_meta(github, PATH, title="D")
    assert await entry.runtime_data.async_sync()
    result = await answer(hass, CONFLICT, choice)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    title, config = ("H", HIER) if choice == "home_assistant" else ("D", START)
    assert hass.data[DATA_PANELS][PATH].sidebar_title == title
    assert index(github)[PATH]["title"] == title
    assert await ha_config(hass, PATH) == config
    assert remote_config(github) == config


# --- 3.2 Löschungen ----------------------------------------------------------


@pytest.fixture
async def deleted(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> MockConfigEntry:
    remote_edit(github, None)
    await poll(hass, freezer)
    return entry


async def test_remote_deletion_asks(
    hass: HomeAssistant,
    deleted: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    assert issue(hass, DELETED).translation_key == "deleted"
    await edit(hass, PATH, HIER)
    await poll(hass, freezer)
    assert await deleted.runtime_data.async_sync()
    assert FILE not in github.files
    assert await ha_config(hass, PATH) == HIER


async def test_delete_here_too(
    hass: HomeAssistant,
    deleted: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    commits = github.commit_count
    result = await answer(hass, DELETED, "delete")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert PATH not in hass.data[LOVELACE_DATA].dashboards
    assert PATH not in hass.data[DATA_PANELS]
    assert issue(hass, DELETED) is None
    await advance(hass, freezer, seconds=11)
    await poll(hass, freezer)
    assert await deleted.runtime_data.async_sync()
    assert github.commit_count == commits
    assert issue(hass, ISSUE_SYNC_PENDING) is None


async def test_keep_after_remote_deletion(
    hass: HomeAssistant,
    deleted: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    result = await answer(hass, DELETED, "keep")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert remote_config(github) == START
    assert index(github)[PATH]["title"] == "Energie"
    await poll(hass, freezer)
    assert issue(hass, DELETED) is None


async def test_file_returns(
    hass: HomeAssistant,
    deleted: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    remote_edit(github, DORT)
    await poll(hass, freezer)
    assert issue(hass, DELETED) is None
    assert await ha_config(hass, PATH) == DORT


async def test_deleted_here_but_changed_there(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    remote_edit(github, DORT)
    await delete(hass, "dashboard_energie")
    await advance(hass, freezer, seconds=11)
    assert await entry.runtime_data.async_sync()
    assert remote_config(github) == DORT
    assert entry.runtime_data.pending == set()
    assert PATH in labels(await open_options(hass, entry), CONF_ADD)


async def test_delete_default_dashboard(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    remote_edit(github, None, "dashboards/lovelace.yaml")
    await poll(hass, freezer)
    result = await answer(hass, "deleted_lovelace", "delete")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "lovelace" not in hass.data[LOVELACE_DATA].dashboards


# --- 3.3 Fehlerhafte Dateien -------------------------------------------------


async def test_invalid_file(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    remote_edit(github, "views: [")
    await poll(hass, freezer)
    found = issue(hass, ISSUE_DASHBOARD_INVALID)
    assert FILE in found.translation_placeholders["problems"]
    assert await entry.runtime_data.async_sync()
    assert await ha_config(hass, PATH) == START
    assert github.files[FILE] == "views: ["

    remote_edit(github, DORT)
    await poll(hass, freezer)
    assert await ha_config(hass, PATH) == DORT
    assert issue(hass, ISSUE_DASHBOARD_INVALID) is None


async def test_invalid_file_and_changed_here(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    remote_edit(github, "views: [")
    await edit(hass, PATH, HIER)
    assert await entry.runtime_data.async_sync()
    assert issue(hass, CONFLICT).translation_key == "conflict_invalid"
    question = await open_question(hass, CONFLICT)
    assert question["menu_options"] == ["home_assistant"]
    await answer(hass, question, "home_assistant")
    assert remote_config(github) == HIER


async def test_home_assistant_refuses_change(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    remote_edit(github, DORT)
    commands = hass.data["websocket_api"]
    save = commands.pop("lovelace/config/save")
    await poll(hass, freezer)
    assert issue(hass, ISSUE_DASHBOARD_INVALID)
    assert remote_config(github) == DORT
    commands["lovelace/config/save"] = save
    await poll(hass, freezer)
    assert await ha_config(hass, PATH) == DORT
    assert issue(hass, ISSUE_DASHBOARD_INVALID) is None


async def test_questions_disappear(
    hass: HomeAssistant, conflict: MockConfigEntry, github: FakeGitHub
) -> None:
    """Beim Abwählen und beim Entfernen der Integration."""
    result = await open_options(hass, conflict)
    await submit(hass, result, [], **{CONF_INCLUDED: ["lovelace"]})
    await settle(hass)
    assert issue(hass, CONFLICT) is None
    await submit(
        hass,
        await open_options(hass, conflict),
        [],
        **{CONF_INCLUDED: ["lovelace", PATH]},
    )
    await settle(hass)
    assert issue(hass, CONFLICT)
    await hass.config_entries.async_remove(conflict.entry_id)
    await settle(hass)
    assert not [i for i in ir.async_get(hass).issues if i[0] == DOMAIN]


# --- 5.1 Zwei Instanzen ------------------------------------------------------


@pytest.fixture
async def second(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> AsyncGenerator[HomeAssistant]:
    """Zweite Instanz mit eigenem Speicher unter dem Präfix `b/`."""
    fill(storage, "b/")
    original = Store.__init__

    async with async_test_home_assistant() as other:

        def init(self: Any, owner: Any, version: Any, key: str, *a: Any, **k: Any):
            prefix = "b/" if owner is other else ""
            original(self, owner, version, prefix + key, *a, **k)

        with patch.object(Store, "__init__", init):
            other.data.pop(DATA_CUSTOM_COMPONENTS)
            other.config.location_name = "Ferienhaus"
            yield other
            for entry in other.config_entries.async_entries(DOMAIN):
                await other.config_entries.async_unload(entry.entry_id)
            await other.async_stop(force=True)


async def test_two_instances(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    second: HomeAssistant,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    other = await setup(second)
    both = (hass, second)

    async def poll_both(times: int = 1) -> None:
        for _ in range(times):
            for instance in both:
                await poll(instance, freezer)

    async def configs() -> list[Any]:
        return [await ha_config(instance, PATH) for instance in both]

    assert other.runtime_data.questions == {}  # gleicher Stand, keine Rückfrage
    await poll_both(3)
    commits = github.commit_count

    # A -> B
    await edit(hass, PATH, HIER)
    await poll_both(3)
    assert await configs() == [HIER, HIER]
    assert github.commit_count == commits + 1

    # B -> A
    await edit(second, PATH, DORT)
    await poll_both(3)
    assert await configs() == [DORT, DORT]
    assert github.commit_count == commits + 2
    assert github.head.author["name"] == "Ferienhaus"

    # Danach herrscht Ruhe
    await poll_both(3)
    assert github.commit_count == commits + 2
    for instance in both:
        assert issue(instance, ISSUE_SYNC_PENDING) is None

    # Gleichzeitig geändert: A sichert zuerst, B fragt nach
    a, b = {"views": [{"title": "A"}]}, {"views": [{"title": "B"}]}
    await edit(hass, PATH, a)
    await edit(second, PATH, b)
    assert await entry.runtime_data.async_sync()
    assert await other.runtime_data.async_sync()
    assert await configs() == [a, b]
    assert issue(second, CONFLICT)
    assert issue(hass, CONFLICT) is None

    result = await answer(second, CONFLICT, "home_assistant")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await poll_both()
    assert await configs() == [b, b]
    assert issue(second, CONFLICT) is None

    # Auf A gelöscht, auf B behalten: A bekommt es wieder angeboten
    await delete(hass, "dashboard_energie")
    await advance(hass, freezer, seconds=11)
    assert await entry.runtime_data.async_sync()
    assert FILE not in github.files
    await poll(second, freezer)
    assert issue(second, DELETED)
    await answer(second, DELETED, "keep")
    await poll_both()
    assert remote_config(github) == b
    assert PATH not in hass.data[LOVELACE_DATA].dashboards
    assert PATH in labels(await open_options(hass, entry), CONF_ADD)
