"""Tests für Ausstehend-Zustand, Ruhezeit, Sicherung und Reparaturen.

Aufgaben 4.3 (Sync nach Reauth), 5.1-5.4, 6.1-6.3 und 7.1-7.4.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.repairs import repairs_flow_manager
from homeassistant.const import EVENT_PANELS_UPDATED
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.dashboard_sync import sync as sync_module
from custom_components.dashboard_sync.const import (
    CONF_EXCLUDED,
    CONF_QUIET_PERIOD,
    CONF_TOKEN,
    DOMAIN,
    ISSUE_SYNC_FAILED,
    ISSUE_SYNC_PENDING,
)
from custom_components.dashboard_sync.sync import (
    DashboardSyncManager,
    commit_author,
    commit_message,
)

from .fake_github import BRANCH, REPO, FakeGitHub
from .test_config_flow import USER_INPUT
from .test_dashboards_export import (
    ENERGIE,
    LOVELACE,
    dashboard_storage,
    dashboards_storage,
)

HANDY = {**ENERGIE, "id": "handy", "url_path": "handy", "title": "Handy"}
CONFIGS = {
    "lovelace": {"views": [{"title": "Start", "cards": []}]},
    "dashboard_energie": {"views": [{"title": "Strom", "cards": []}]},
    "handy": {"views": [{"title": "Mobil", "cards": []}]},
}


@pytest.fixture(autouse=True)
def no_settle() -> Any:
    """Die 15-s-Wartezeit nach Änderungen in Tests abschalten."""
    with patch.object(sync_module, "SETTLE_SECONDS", 0):
        yield


@pytest.fixture
def github(aioclient_mock: AiohttpClientMocker) -> FakeGitHub:
    fake = FakeGitHub()
    fake.register(aioclient_mock)
    return fake


@pytest.fixture
def storage(hass_storage: dict[str, Any]) -> dict[str, Any]:
    hass_storage["lovelace_dashboards"] = dashboards_storage(LOVELACE, ENERGIE, HANDY)
    for key, config in CONFIGS.items():
        hass_storage[f"lovelace.{key}"] = dashboard_storage(f"lovelace.{key}", config)
    return hass_storage


def save_dashboard(
    hass: HomeAssistant, storage: dict[str, Any], key: str, url_path: str, config: Any
) -> None:
    """Simuliert das Speichern eines Dashboards in der Oberfläche."""
    storage[f"lovelace.{key}"] = dashboard_storage(f"lovelace.{key}", config)
    hass.bus.async_fire("lovelace_updated", {"url_path": url_path})


async def setup_entry(
    hass: HomeAssistant, excluded: list[str] | None = None, quiet: int = 5
) -> tuple[MockConfigEntry, DashboardSyncManager]:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=REPO,
        data=USER_INPUT,
        options={CONF_EXCLUDED: excluded or [], CONF_QUIET_PERIOD: quiet},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, entry.runtime_data


async def setup_synced(
    hass: HomeAssistant, **kwargs: Any
) -> tuple[MockConfigEntry, DashboardSyncManager]:
    """Einrichten und die Erst-Sicherung sofort erledigen."""
    entry, manager = await setup_entry(hass, **kwargs)
    assert await manager.async_sync()
    return entry, manager


async def advance(hass: HomeAssistant, freezer: FrozenDateTimeFactory, **delta: Any):
    freezer.tick(timedelta(**delta))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def issue(hass: HomeAssistant, issue_id: str) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, issue_id)


# --- 5.4 Erste Sicherung -----------------------------------------------------


async def test_initial_sync_marks_all_included(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    _, manager = await setup_entry(hass, excluded=["handy"])
    assert manager.pending == {"lovelace", "dashboard-energie"}
    assert issue(hass, ISSUE_SYNC_PENDING) is not None

    await advance(hass, freezer, minutes=5)

    assert github.commit_count == 2
    assert set(github.files) == {
        "README.md",
        "dashboards.yaml",
        "dashboards/lovelace.yaml",
        "dashboards/dashboard-energie.yaml",
    }
    assert "url_path: handy" not in github.files["dashboards.yaml"]
    assert issue(hass, ISSUE_SYNC_PENDING) is None


async def test_initial_sync_only_once(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    entry, _ = await setup_synced(hass)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.pending == set()


# --- 5.2 Listener und Ausschluss ---------------------------------------------


async def test_only_included_dashboards_are_marked(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    _, manager = await setup_synced(hass, excluded=["handy"])

    save_dashboard(hass, storage, "handy", "handy", {"views": []})
    await hass.async_block_till_done()
    assert manager.pending == set()
    assert issue(hass, ISSUE_SYNC_PENDING) is None

    save_dashboard(hass, storage, "dashboard_energie", "dashboard-energie", {})
    await hass.async_block_till_done()
    assert manager.pending == {"dashboard-energie"}


async def test_legacy_default_event_maps_to_lovelace(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    _, manager = await setup_synced(hass)
    hass.bus.async_fire("lovelace_updated", {"url_path": None})
    await hass.async_block_till_done()
    assert manager.pending == {"lovelace"}


async def test_new_dashboard_is_included_automatically(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    _, manager = await setup_synced(hass)
    neu = {**ENERGIE, "id": "neu", "url_path": "neu", "title": "Neu"}
    storage["lovelace_dashboards"] = dashboards_storage(LOVELACE, ENERGIE, HANDY, neu)
    hass.bus.async_fire(EVENT_PANELS_UPDATED)
    await advance(hass, freezer, seconds=1)
    assert manager.pending == {"neu"}

    save_dashboard(hass, storage, "neu", "neu", {"views": [{"title": "N"}]})
    await advance(hass, freezer, minutes=5)
    assert "dashboards/neu.yaml" in github.files
    assert "url_path: neu" in github.files["dashboards.yaml"]


async def test_title_change_updates_index(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup_synced(hass)
    storage["lovelace_dashboards"] = dashboards_storage(
        LOVELACE, {**ENERGIE, "title": "Strom & Gas"}, HANDY
    )
    hass.bus.async_fire(EVENT_PANELS_UPDATED)
    await advance(hass, freezer, seconds=1)
    await advance(hass, freezer, minutes=5)
    assert "title: Strom & Gas" in github.files["dashboards.yaml"]
    assert github.head.message == "Dashboards aktualisiert: Strom & Gas"


async def test_panels_updated_without_change_does_nothing(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    _, manager = await setup_synced(hass)
    hass.bus.async_fire(EVENT_PANELS_UPDATED)
    await advance(hass, freezer, seconds=1)
    assert manager.pending == set()


# --- 5.3 Ruhezeit ------------------------------------------------------------


async def test_quiet_period_restarts_on_each_change(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup_synced(hass)
    commits = github.commit_count

    save_dashboard(hass, storage, "handy", "handy", {"views": [{"title": "1"}]})
    await advance(hass, freezer, minutes=4)
    save_dashboard(hass, storage, "handy", "handy", {"views": [{"title": "2"}]})
    await advance(hass, freezer, minutes=4)
    assert github.commit_count == commits  # Ruhezeit lief neu an

    await advance(hass, freezer, minutes=1, seconds=1)
    assert github.commit_count == commits + 1
    assert "title: '2'" in github.files["dashboards/handy.yaml"]


async def test_quiet_period_from_options(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup_synced(hass, quiet=30)
    commits = github.commit_count
    save_dashboard(hass, storage, "handy", "handy", {"views": []})
    await advance(hass, freezer, minutes=29)
    assert github.commit_count == commits
    await advance(hass, freezer, minutes=1, seconds=1)
    assert github.commit_count == commits + 1


async def test_sync_waits_for_ha_to_write_dashboard_list(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    _, manager = await setup_synced(hass)
    save_dashboard(hass, storage, "handy", "handy", {"views": []})
    with (
        patch.object(sync_module, "SETTLE_SECONDS", 15),
        patch.object(sync_module.asyncio, "sleep") as sleep,
    ):
        await manager.async_sync()
    assert 14 < sleep.call_args.args[0] <= 15


# --- 5.1 Neustart ------------------------------------------------------------


async def test_pending_survives_restart(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    entry, _ = await setup_synced(hass)
    commits = github.commit_count
    save_dashboard(hass, storage, "handy", "handy", {"views": [{"title": "neu"}]})
    await advance(hass, freezer, seconds=2)  # verzögertes Speichern des Zustands
    assert storage["dashboard_sync.state"]["data"]["pending"] == ["handy"]

    # "Neustart": entladen, Hinweise sind nicht persistent, wieder laden
    await hass.config_entries.async_unload(entry.entry_id)
    ir.async_delete_issue(hass, DOMAIN, ISSUE_SYNC_PENDING)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.runtime_data.pending == {"handy"}
    assert issue(hass, ISSUE_SYNC_PENDING) is not None
    await advance(hass, freezer, minutes=5)
    assert github.commit_count == commits + 1
    assert issue(hass, ISSUE_SYNC_PENDING) is None


# --- 6.1 Sicherung -----------------------------------------------------------


async def test_multiple_dashboards_one_commit(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup_synced(hass)
    commits = github.commit_count
    save_dashboard(hass, storage, "handy", "handy", {"views": [{"title": "H"}]})
    save_dashboard(
        hass, storage, "dashboard_energie", "dashboard-energie", {"views": []}
    )
    await advance(hass, freezer, minutes=5)

    assert github.commit_count == commits + 1
    assert github.head.message == "Dashboards aktualisiert: Energie, Handy"
    assert "title: H" in github.files["dashboards/handy.yaml"]
    assert github.files["dashboards/dashboard-energie.yaml"] == "views: []\n"


@pytest.mark.parametrize(
    ("location", "name", "email"),
    [
        ("Zuhause", "Zuhause", "zuhause@homeassistant.local"),
        ("Ferienhaus Süd", "Ferienhaus Süd", "ferienhaus-sud@homeassistant.local"),
        ("", "Home Assistant", "home-assistant@homeassistant.local"),
    ],
)
async def test_commit_author_is_instance_name(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    location: str,
    name: str,
    email: str,
) -> None:
    hass.config.location_name = location
    assert commit_author(hass).name == name
    await setup_synced(hass)
    assert github.head.author == {"name": name, "email": email}


async def test_no_change_no_commit_but_issue_cleared(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    _, manager = await setup_synced(hass)
    commits = github.commit_count
    save_dashboard(hass, storage, "handy", "handy", CONFIGS["handy"])
    await hass.async_block_till_done()
    assert issue(hass, ISSUE_SYNC_PENDING) is not None

    assert await manager.async_sync()
    assert github.commit_count == commits
    assert issue(hass, ISSUE_SYNC_PENDING) is None


async def test_deleted_dashboard_file_is_removed(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    _, manager = await setup_synced(hass)
    assert "dashboards/handy.yaml" in github.files

    storage["lovelace_dashboards"] = dashboards_storage(LOVELACE, ENERGIE)
    del storage["lovelace.handy"]
    hass.bus.async_fire("lovelace_updated", {"url_path": "handy"})
    await hass.async_block_till_done()
    assert await manager.async_sync()

    assert "dashboards/handy.yaml" not in github.files
    assert "url_path: handy" not in github.files["dashboards.yaml"]
    assert github.head.message == "Dashboards entfernt: Handy"


def test_commit_message() -> None:
    assert commit_message(["B", "A"], []) == "Dashboards aktualisiert: A, B"
    assert (
        commit_message(["A"], ["X"])
        == "Dashboards aktualisiert: A; Dashboards entfernt: X"
    )


# --- 6.2 Ausschluss und Änderungen während des Syncs --------------------------


async def test_excluding_keeps_file(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    entry, _ = await setup_synced(hass)
    before = github.files["dashboards/handy.yaml"]
    hass.config_entries.async_update_entry(
        entry, options={CONF_EXCLUDED: ["handy"], CONF_QUIET_PERIOD: 5}
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    manager = entry.runtime_data

    save_dashboard(hass, storage, "handy", "handy", {"views": [{"title": "X"}]})
    save_dashboard(hass, storage, "lovelace", "lovelace", {"views": []})
    await hass.async_block_till_done()
    assert await manager.async_sync()

    assert github.files["dashboards/handy.yaml"] == before


async def test_excluded_while_pending_keeps_file(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    entry, manager = await setup_synced(hass)
    before = github.files["dashboards/handy.yaml"]
    save_dashboard(hass, storage, "handy", "handy", {"views": [{"title": "X"}]})
    await hass.async_block_till_done()
    hass.config_entries.async_update_entry(
        entry, options={CONF_EXCLUDED: ["handy"], CONF_QUIET_PERIOD: 5}
    )
    assert await manager.async_sync()
    assert github.files["dashboards/handy.yaml"] == before
    assert manager.pending == set()


async def test_change_during_sync_is_not_lost(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    _, manager = await setup_synced(hass)
    save_dashboard(hass, storage, "handy", "handy", {"views": [{"title": "1"}]})
    await hass.async_block_till_done()

    def change_meanwhile(_: FakeGitHub) -> None:
        save_dashboard(hass, storage, "lovelace", "lovelace", {"views": []})

    github.before_ref_update = change_meanwhile
    assert await manager.async_sync()

    assert manager.pending == {"lovelace"}
    assert issue(hass, ISSUE_SYNC_PENDING) is not None
    await advance(hass, freezer, minutes=5)
    assert github.files["dashboards/lovelace.yaml"] == "views: []\n"
    assert manager.pending == set()


# --- 6.3 Dienst --------------------------------------------------------------


async def test_service_sync_now_full_compare(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    await setup_synced(hass)
    # Ohne Ereignis geändert, z. B. während die Integration deaktiviert war
    storage["lovelace.handy"] = dashboard_storage("lovelace.handy", {"views": []})

    await hass.services.async_call(DOMAIN, "sync_now", blocking=True)

    assert github.files["dashboards/handy.yaml"] == "views: []\n"


async def test_service_sync_now_failure(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    await setup_entry(hass)
    github.reachable = False
    with pytest.raises(HomeAssistantError, match="offline"):
        await hass.services.async_call(DOMAIN, "sync_now", blocking=True)


# --- 7.1 / 7.2 Reparatur-Einträge -------------------------------------------


async def test_pending_issue_lists_dashboards(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    await setup_synced(hass)
    save_dashboard(hass, storage, "handy", "handy", {})
    await hass.async_block_till_done()
    found = issue(hass, ISSUE_SYNC_PENDING)
    assert found.translation_placeholders["dashboards"] == "Handy"
    assert found.severity is ir.IssueSeverity.WARNING
    assert found.is_fixable

    save_dashboard(hass, storage, "dashboard_energie", "dashboard-energie", {})
    await hass.async_block_till_done()
    found = issue(hass, ISSUE_SYNC_PENDING)
    assert found.translation_placeholders["dashboards"] == "Energie, Handy"


async def test_unreachable_creates_failed_issue(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    _, manager = await setup_entry(hass)
    github.reachable = False
    await advance(hass, freezer, minutes=5)

    failed = issue(hass, ISSUE_SYNC_FAILED)
    assert failed.translation_key == "sync_failed"
    assert failed.severity is ir.IssueSeverity.ERROR
    assert "offline" in failed.translation_placeholders["error"]
    assert manager.pending == {"lovelace", "dashboard-energie", "handy"}
    assert issue(hass, ISSUE_SYNC_PENDING) is not None

    github.reachable = True
    assert await manager.async_sync()
    assert issue(hass, ISSUE_SYNC_FAILED) is None
    assert issue(hass, ISSUE_SYNC_PENDING) is None


async def test_rejected_token_creates_auth_issue_and_reauth(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    entry, manager = await setup_entry(hass)
    github.failures[("POST", r"/git/trees$")] = 401
    assert not await manager.async_sync()

    assert issue(hass, ISSUE_SYNC_FAILED).translation_key == "sync_failed_auth"
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == ["reauth"]


# --- 4.3 Sync nach Reauth ----------------------------------------------------


async def test_sync_works_after_reauth(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    entry, manager = await setup_entry(hass)
    github.failures[("POST", r"/git/trees$")] = 401
    assert not await manager.async_sync()
    github.failures.clear()

    flow = hass.config_entries.flow.async_progress_by_handler(DOMAIN)[0]
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_TOKEN: "new-token"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"

    manager = entry.runtime_data  # neu geladen
    assert manager.client._token == "new-token"
    assert manager.pending  # nichts verloren
    assert await manager.async_sync()
    assert "dashboards/handy.yaml" in github.files
    assert issue(hass, ISSUE_SYNC_FAILED) is None


# --- 7.3 Beheben -------------------------------------------------------------


async def _fix(hass: HomeAssistant, issue_id: str) -> dict[str, Any]:
    assert await async_setup_component(hass, "repairs", {})
    flows = repairs_flow_manager(hass)
    result = await flows.async_init(DOMAIN, data={"issue_id": issue_id})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "confirm"
    return await flows.async_configure(result["flow_id"], {})


async def test_fix_pending_syncs_now_and_discards_timer(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    await setup_synced(hass)
    commits = github.commit_count
    save_dashboard(hass, storage, "handy", "handy", {"views": [{"title": "jetzt"}]})
    await hass.async_block_till_done()

    result = await _fix(hass, ISSUE_SYNC_PENDING)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert github.commit_count == commits + 1
    assert issue(hass, ISSUE_SYNC_PENDING) is None
    await advance(hass, freezer, minutes=10)
    assert github.commit_count == commits + 1  # Timer verworfen


async def test_fix_failed_retries(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    _, manager = await setup_entry(hass)
    github.reachable = False
    assert not await manager.async_sync()

    result = await _fix(hass, ISSUE_SYNC_FAILED)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "sync_failed"

    github.reachable = True
    result = await _fix(hass, ISSUE_SYNC_FAILED)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert issue(hass, ISSUE_SYNC_FAILED) is None
    assert issue(hass, ISSUE_SYNC_PENDING) is None


# --- 7.4 Entfernen -----------------------------------------------------------


async def test_remove_entry_cleans_up(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    entry, manager = await setup_entry(hass)
    github.reachable = False
    assert not await manager.async_sync()
    await advance(hass, freezer, seconds=2)
    assert "dashboard_sync.state" in storage
    github.reachable = True
    commits = github.commit_count

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()

    assert issue(hass, ISSUE_SYNC_PENDING) is None
    assert issue(hass, ISSUE_SYNC_FAILED) is None
    assert "dashboard_sync.state" not in storage
    await advance(hass, freezer, minutes=10)
    assert github.commit_count == commits
    assert BRANCH in github.refs


async def test_reload_right_after_change_keeps_pending(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    """Regression: Zustand wird beim Entladen sofort geschrieben."""
    entry, _ = await setup_synced(hass)
    save_dashboard(hass, storage, "handy", "handy", {"views": []})
    await hass.async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)  # < 1 s später
    await hass.async_block_till_done()
    assert entry.runtime_data.pending == {"handy"}
