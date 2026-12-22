"""Tests für Server-Dashboards (Change add-server-dashboards).

Laufen gegen die echte Lovelace-Integration, damit Änderungen an deren Interna
auffallen.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.dashboard_sync import importer, sync as sync_module
from custom_components.dashboard_sync.const import (
    CONF_ADD,
    CONF_EXCLUDED,
    CONF_INCLUDED,
    CONF_QUIET_PERIOD,
    CONF_SERVER,
    DOMAIN,
    ISSUE_RESERVED_SUFFIX,
    ISSUE_SERVER_INVALID,
    SERVICE_SYNC_NOW,
)
from custom_components.dashboard_sync.dashboards import is_server_dashboard
from custom_components.dashboard_sync.importer import DashboardImportError
from custom_components.dashboard_sync.server import STORE_KEY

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
    checked,
    delete,
    edit,
    ha_config,
    index,
    labels,
    open_options,
    push,
    submit,
)

PATH = "garten-srv"
FILE = "dashboards/garten-srv.yaml"
CONTENT = """# Nur hier bearbeiten!
views:
  - title: Beete   # Kommentar

    cards: []
"""
CONFIG = {"views": [{"title": "Beete", "cards": []}]}
NEW_CONTENT = "# neu\nviews:\n  - title: Teich\n"
NEW_CONFIG = {"views": [{"title": "Teich"}]}
ENTRY = {
    "url_path": PATH,
    "title": "Mein Garten",
    "icon": "mdi:flower",
    "show_in_sidebar": False,
    "require_admin": True,
}
OPTIONS = {CONF_EXCLUDED: [], CONF_QUIET_PERIOD: 5}
UI_SRV = {**ENERGIE, "id": "garten_srv", "url_path": PATH, "title": "Aus der UI"}


@pytest.fixture(autouse=True)
def no_settle() -> Any:
    with patch.object(sync_module, "SETTLE_SECONDS", 0):
        yield


@pytest.fixture
def github(aioclient_mock: AiohttpClientMocker) -> FakeGitHub:
    fake = FakeGitHub()
    fake.register(aioclient_mock)
    push(fake, {FILE: CONTENT}, ENTRY)
    return fake


@pytest.fixture
def storage(hass_storage: dict[str, Any]) -> dict[str, Any]:
    hass_storage["lovelace_dashboards"] = dashboards_storage(LOVELACE, ENERGIE)
    for key in ("lovelace", "dashboard_energie"):
        hass_storage[f"lovelace.{key}"] = dashboard_storage(
            f"lovelace.{key}", {"views": []}
        )
    return hass_storage


async def settle(hass: HomeAssistant) -> None:
    await hass.async_block_till_done(wait_background_tasks=True)


async def setup(hass: HomeAssistant, active: list[str]) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=REPO,
        data=USER_INPUT,
        options={**OPTIONS, **({CONF_SERVER: active} if active else {})},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    assert await entry.runtime_data.async_sync()
    return entry


@pytest.fixture
async def inactive(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> AsyncGenerator[MockConfigEntry]:
    """Eingerichtet, das Server-Dashboard ist nicht aktiviert."""
    return await setup(hass, [])


@pytest.fixture
async def active(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> AsyncGenerator[MockConfigEntry]:
    """Eingerichtet, `garten-srv` ist aktiv."""
    return await setup(hass, [PATH])


async def poll(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    await advance(hass, freezer, minutes=5)
    await settle(hass)


def change(github: FakeGitHub, content: str | None, path: str = FILE) -> None:
    files = {k: v for k, v in github.files.items() if k != path}
    github.push_commit(files if content is None else {**files, path: content}, "extern")


def shown(hass: HomeAssistant, url_path: str = PATH) -> bool:
    in_lovelace = url_path in hass.data[LOVELACE_DATA].dashboards
    assert in_lovelace == (url_path in hass.data[DATA_PANELS])
    return in_lovelace


def problems(hass: HomeAssistant) -> str | None:
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_SERVER_INVALID)
    return issue.translation_placeholders["problems"] if issue else None


def reserved(hass: HomeAssistant) -> str | None:
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_RESERVED_SUFFIX)
    return issue.translation_placeholders["dashboards"] if issue else None


async def create_ui_dashboard(hass: HomeAssistant, url_path: str) -> None:
    await importer._async_call(
        hass, "lovelace/dashboards/create", url_path=url_path, title="Aus der UI"
    )
    await settle(hass)


# --- 1 Sicherung lässt Server-Dateien in Ruhe --------------------------------


def test_suffix() -> None:
    assert is_server_dashboard(PATH)
    assert not is_server_dashboard("garten-srv-alt")
    assert not is_server_dashboard("lovelace")


async def test_ui_dashboard_with_suffix_never_touches_file(
    hass: HomeAssistant,
    inactive: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    manager = inactive.runtime_data
    commits = github.commit_count
    assert reserved(hass) is None

    # Echte Wartezeit: HA schreibt die Liste erst nach 10 s auf die Platte
    with patch.object(sync_module, "SETTLE_SECONDS", 15):
        await create_ui_dashboard(hass, PATH)
    await advance(hass, freezer, seconds=11)
    await advance(hass, freezer, seconds=5)
    await settle(hass)
    assert reserved(hass) == f"Aus der UI ({PATH})"
    await edit(hass, PATH, {"views": []})
    assert manager.pending == set()
    assert await manager.async_sync(full=True)
    assert PATH not in labels(await open_options(hass, inactive), CONF_INCLUDED)

    with patch.object(sync_module, "SETTLE_SECONDS", 15):
        await delete(hass, "garten_srv")
    await advance(hass, freezer, seconds=11)
    await advance(hass, freezer, seconds=5)
    await settle(hass)
    assert reserved(hass) is None
    assert await manager.async_sync(full=True)
    assert github.commit_count == commits
    assert github.files[FILE] == CONTENT
    assert index(github)[PATH] == ENTRY


async def test_old_pending_state_is_dropped(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    storage[sync_module.STATE_KEY] = {
        "version": sync_module.STATE_VERSION,
        "key": sync_module.STATE_KEY,
        "data": {
            "initialized": True,
            "pending": [PATH, "dashboard-energie"],
            "imported": [PATH],
            "import_unconfirmed": {PATH: "Garten"},
        },
    }
    entry = await setup(hass, [])
    assert entry.runtime_data.imported == set()
    assert entry.runtime_data.import_unconfirmed == {}
    assert "dashboards/dashboard-energie.yaml" in github.files
    assert github.files[FILE] == CONTENT


async def test_commit_guard(
    hass: HomeAssistant, active: MockConfigEntry, github: FakeGitHub
) -> None:
    """Selbst ein fälschlich vorgemerktes Server-Dashboard bleibt unberührt."""
    active.runtime_data.pending.add(PATH)
    assert await active.runtime_data.async_sync()
    assert github.files[FILE] == CONTENT


# --- 2.1 Bereitstellen -------------------------------------------------------


async def test_content_and_metadata(
    hass: HomeAssistant, active: MockConfigEntry
) -> None:
    assert shown(hass)
    assert await ha_config(hass, PATH) == CONFIG
    panel = hass.data[DATA_PANELS][PATH]
    assert (panel.sidebar_title, panel.sidebar_icon) == ("Mein Garten", "mdi:flower")
    assert (panel.show_in_sidebar, panel.require_admin) == (False, True)
    result = await importer._async_call(hass, "lovelace/dashboards/list")
    listed = next(d for d in result if d["url_path"] == PATH)
    assert (listed["mode"], listed["title"]) == ("yaml", "Mein Garten")


@pytest.mark.parametrize(
    ("command", "data"),
    [
        ("lovelace/config/save", {"url_path": PATH, "config": {"views": []}}),
        ("lovelace/config/delete", {"url_path": PATH}),
        ("lovelace/dashboards/update", {"dashboard_id": PATH, "title": "X"}),
        ("lovelace/dashboards/update", {"dashboard_id": "garten_srv", "title": "X"}),
        ("lovelace/dashboards/delete", {"dashboard_id": PATH}),
        ("lovelace/dashboards/create", {"url_path": PATH, "title": "X"}),
    ],
)
async def test_read_only(
    hass: HomeAssistant,
    active: MockConfigEntry,
    github: FakeGitHub,
    command: str,
    data: dict[str, Any],
) -> None:
    with pytest.raises(DashboardImportError):
        await importer._async_call(hass, command, **data)
    assert shown(hass)
    assert await ha_config(hass, PATH) == CONFIG
    assert hass.data[DATA_PANELS][PATH].sidebar_title == "Mein Garten"
    assert github.files[FILE] == CONTENT


async def test_occupied_path_is_left_alone(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    storage["lovelace_dashboards"] = dashboards_storage(LOVELACE, ENERGIE, UI_SRV)
    storage["lovelace.garten_srv"] = dashboard_storage(
        "lovelace.garten_srv", {"views": [{"title": "UI"}]}
    )
    entry = await setup(hass, [PATH])
    assert await ha_config(hass, PATH) == {"views": [{"title": "UI"}]}
    assert "already in use" in problems(hass)
    assert reserved(hass) == f"Aus der UI ({PATH})"

    # Entladen darf das fremde Dashboard nicht entfernen
    await hass.config_entries.async_reload(entry.entry_id)
    await settle(hass)
    assert await ha_config(hass, PATH) == {"views": [{"title": "UI"}]}

    # Pfad wird ohne neuen Commit frei
    await delete(hass, "garten_srv")
    await poll(hass, freezer)
    assert await ha_config(hass, PATH) == CONFIG
    assert problems(hass) is None


async def test_unload_removes_dashboard(
    hass: HomeAssistant, active: MockConfigEntry
) -> None:
    assert await hass.config_entries.async_unload(active.entry_id)
    assert not shown(hass)


# --- 2.2 Letzter gültiger Stand ----------------------------------------------


async def test_restart_without_github(
    hass: HomeAssistant, active: MockConfigEntry, github: FakeGitHub
) -> None:
    github.reachable = False
    assert await hass.config_entries.async_reload(active.entry_id)
    await settle(hass)
    assert await ha_config(hass, PATH) == CONFIG
    assert hass.data[DATA_PANELS][PATH].sidebar_title == "Mein Garten"
    assert problems(hass) is None


async def test_remove_integration_cleans_up(
    hass: HomeAssistant,
    active: MockConfigEntry,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    assert STORE_KEY in storage
    change(github, "views: 5")
    await poll(hass, freezer)
    assert problems(hass)
    await hass.config_entries.async_remove(active.entry_id)
    await settle(hass)
    assert not shown(hass)
    assert STORE_KEY not in storage
    assert problems(hass) is None
    assert github.files[FILE] == "views: 5"


# --- 2.3 Abruf ---------------------------------------------------------------


async def test_content_update(
    hass: HomeAssistant,
    active: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    events = async_capture_events(hass, "lovelace_updated")
    change(github, NEW_CONTENT)
    await poll(hass, freezer)
    assert await ha_config(hass, PATH) == NEW_CONFIG
    assert [e.data["url_path"] for e in events] == [PATH]
    # Das Ereignis darf keine Sicherung auslösen
    assert active.runtime_data.pending == set()
    assert await active.runtime_data.async_sync(full=True)
    assert github.files[FILE] == NEW_CONTENT


async def test_metadata_update(
    hass: HomeAssistant,
    active: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    entry = {**ENTRY, "title": "Neuer Titel", "icon": "mdi:tree"}
    push(github, dict(github.files), entry)
    await poll(hass, freezer)
    panel = hass.data[DATA_PANELS][PATH]
    assert (panel.sidebar_title, panel.sidebar_icon) == ("Neuer Titel", "mdi:tree")
    assert await ha_config(hass, PATH) == CONFIG


async def test_only_changes_are_requested(
    hass: HomeAssistant,
    storage: dict[str, Any],
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    change(github, "views: []", "dashboards/zwei-srv.yaml")
    await setup(hass, [PATH, "zwei-srv"])
    await poll(hass, freezer)

    aioclient_mock.mock_calls.clear()
    await poll(hass, freezer)
    assert len(aioclient_mock.mock_calls) == 1

    change(github, NEW_CONTENT)
    aioclient_mock.mock_calls.clear()
    await poll(hass, freezer)
    blobs = [c for c in aioclient_mock.mock_calls if "/git/blobs/" in str(c[1])]
    assert len(blobs) == 2  # dashboards.yaml und die geänderte Datei


async def test_no_polling_without_active_dashboards(
    hass: HomeAssistant,
    inactive: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    aioclient_mock.mock_calls.clear()
    await poll(hass, freezer)
    assert aioclient_mock.mock_calls == []


async def test_file_deleted_and_returned(
    hass: HomeAssistant,
    active: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    change(github, None)
    await poll(hass, freezer)
    assert not shown(hass)
    assert active.options[CONF_SERVER] == [PATH]
    assert problems(hass) is None

    change(github, NEW_CONTENT)
    await poll(hass, freezer)
    assert await ha_config(hass, PATH) == NEW_CONFIG


async def test_incomplete_file_list_removes_nothing(
    hass: HomeAssistant,
    active: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    change(github, None)
    github.truncated = True
    await poll(hass, freezer)
    assert await ha_config(hass, PATH) == CONFIG


async def test_sync_now(
    hass: HomeAssistant, active: MockConfigEntry, github: FakeGitHub
) -> None:
    change(github, NEW_CONTENT)
    await hass.services.async_call(DOMAIN, SERVICE_SYNC_NOW, blocking=True)
    assert await ha_config(hass, PATH) == NEW_CONFIG

    change(github, CONTENT)
    github.truncated = True
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(DOMAIN, SERVICE_SYNC_NOW, blocking=True)
    assert "incomplete" in err.value.translation_placeholders["error"]


# --- 2.4 Fehler --------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [
        "views: [",
        "nur text",
        "title: ohne Ansichten",
        "views: !secret ansichten",
        "views: !include andere.yaml",
    ],
)
async def test_invalid_file_keeps_last_state(
    hass: HomeAssistant,
    active: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
    content: str,
) -> None:
    change(github, content)
    await poll(hass, freezer)
    assert await ha_config(hass, PATH) == CONFIG
    assert FILE in problems(hass)

    # Auch nach einem Neustart: alter Stand und weiterhin der Hinweis
    assert await hass.config_entries.async_reload(active.entry_id)
    await settle(hass)
    assert await ha_config(hass, PATH) == CONFIG
    assert FILE in problems(hass)

    change(github, NEW_CONTENT)
    await poll(hass, freezer)
    assert await ha_config(hass, PATH) == NEW_CONFIG
    assert problems(hass) is None


async def test_unreachable_is_logged_once(
    hass: HomeAssistant,
    active: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
) -> None:
    message = "Could not refresh server dashboards"
    github.reachable = False
    await poll(hass, freezer)
    await poll(hass, freezer)
    assert caplog.text.count(message) == 1
    assert await ha_config(hass, PATH) == CONFIG
    assert problems(hass) is None

    github.reachable = True
    await poll(hass, freezer)
    github.reachable = False
    await poll(hass, freezer)
    assert caplog.text.count(message) == 2


async def test_rejected_token_starts_reauth(
    hass: HomeAssistant,
    active: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    github.failures[("GET", ".*")] = 401
    await poll(hass, freezer)
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]
    assert await ha_config(hass, PATH) == CONFIG


# --- 3.1 Optionen ------------------------------------------------------------


async def test_field_only_with_server_dashboards(
    hass: HomeAssistant, inactive: MockConfigEntry, github: FakeGitHub
) -> None:
    change(github, None)
    change(github, "views: []", "dashboards/garten-srv-alt.yaml")
    result = await open_options(hass, inactive)
    assert labels(result, CONF_SERVER) is None
    assert set(labels(result, CONF_ADD)) == {"garten-srv-alt"}


async def test_activate_and_deactivate(
    hass: HomeAssistant,
    inactive: MockConfigEntry,
    storage: dict[str, Any],
    github: FakeGitHub,
) -> None:
    result = await open_options(hass, inactive)
    assert labels(result, CONF_SERVER) == {PATH: f"Mein Garten ({PATH})"}
    assert checked(result, CONF_SERVER) == []
    assert labels(result, CONF_ADD) is None
    assert not shown(hass)

    result = await submit(hass, result, [], **{CONF_SERVER: [PATH]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await settle(hass)
    assert inactive.options == {**OPTIONS, CONF_SERVER: [PATH]}
    assert await ha_config(hass, PATH) == CONFIG

    result = await open_options(hass, inactive)
    assert checked(result, CONF_SERVER) == [PATH]
    assert PATH not in labels(result, CONF_INCLUDED)
    await submit(hass, result, [], **{CONF_SERVER: []})
    await settle(hass)
    assert not shown(hass)
    assert inactive.options == OPTIONS
    assert storage[STORE_KEY]["data"]["dashboards"] == {}
    assert github.files[FILE] == CONTENT
    assert PATH in labels(await open_options(hass, inactive), CONF_SERVER)


async def test_title_without_metadata(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    push(github, {FILE: CONTENT})
    entry = await setup(hass, [PATH])
    assert hass.data[DATA_PANELS][PATH].sidebar_title == "Garten"
    result = await open_options(hass, entry)
    assert labels(result, CONF_SERVER) == {PATH: f"Garten ({PATH})"}


async def test_options_without_github(
    hass: HomeAssistant, active: MockConfigEntry, github: FakeGitHub
) -> None:
    github.reachable = False
    result = await open_options(hass, active)
    assert result["errors"] == {"base": "repository_unavailable"}
    assert labels(result, CONF_SERVER) == {PATH: f"Mein Garten ({PATH})"}
    assert checked(result, CONF_SERVER) == [PATH]
    result = await submit(
        hass, result, [], **{CONF_SERVER: [PATH], CONF_QUIET_PERIOD: 9}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await settle(hass)
    assert active.options == {**OPTIONS, CONF_QUIET_PERIOD: 9, CONF_SERVER: [PATH]}
    assert await ha_config(hass, PATH) == CONFIG


async def test_activate_invalid_file(
    hass: HomeAssistant, inactive: MockConfigEntry, github: FakeGitHub
) -> None:
    change(github, "views: !secret x")
    result = await open_options(hass, inactive)
    result = await submit(
        hass, result, [], **{CONF_SERVER: [PATH], CONF_QUIET_PERIOD: 9}
    )
    assert result["errors"] == {"base": "import_invalid_file"}
    assert "Mein Garten" in result["description_placeholders"]["dashboard"]
    assert checked(result, CONF_SERVER) == [PATH]
    assert checked(result, CONF_QUIET_PERIOD) == 9
    assert not shown(hass)
    assert inactive.options == OPTIONS


async def test_activate_occupied_path(
    hass: HomeAssistant, inactive: MockConfigEntry
) -> None:
    result = await open_options(hass, inactive)
    await create_ui_dashboard(hass, PATH)
    before = hass.data[LOVELACE_DATA].dashboards[PATH]
    result = await submit(hass, result, [], **{CONF_SERVER: [PATH]})
    assert result["errors"] == {"base": "import_path_in_use"}
    assert checked(result, CONF_SERVER) == [PATH]
    assert hass.data[LOVELACE_DATA].dashboards[PATH] is before


# --- 4.1 Gesamtablauf --------------------------------------------------------


async def test_end_to_end(
    hass: HomeAssistant,
    inactive: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    await submit(hass, await open_options(hass, inactive), [], **{CONF_SERVER: [PATH]})
    await settle(hass)

    await edit(hass, "dashboard-energie", {"views": [{"title": "Strom"}]})
    assert inactive.runtime_data.pending == {"dashboard-energie"}
    change(github, NEW_CONTENT)
    await poll(hass, freezer)
    await settle(hass)

    assert inactive.runtime_data.pending == set()
    assert await ha_config(hass, PATH) == NEW_CONFIG
    assert github.files[FILE] == NEW_CONTENT
    assert "Strom" in github.files["dashboards/dashboard-energie.yaml"]
    assert index(github)[PATH] == ENTRY
    assert set(index(github)) == {PATH, "lovelace", "dashboard-energie"}
