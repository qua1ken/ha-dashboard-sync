"""Tests für Dashboards aus dem Repository (Change import-repository-dashboards).

Laufen gegen die echte Lovelace-Integration, damit Änderungen an deren internen
Befehlen auffallen.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from datetime import timedelta
from typing import Any
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components import websocket_api
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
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
import yaml

from custom_components.dashboard_sync import importer, sync as sync_module
from custom_components.dashboard_sync.const import (
    CONF_ADD,
    CONF_EXCLUDED,
    CONF_INCLUDED,
    CONF_QUIET_PERIOD,
    DOMAIN,
    ISSUE_IMPORT_NOTICE,
    ISSUE_SYNC_PENDING,
)
from custom_components.dashboard_sync.github import GitHubClient
from custom_components.dashboard_sync.importer import (
    DashboardImportError,
    RepositoryDashboard,
    async_create_dashboard,
    async_filter_addable,
    async_read_repository,
)
from custom_components.dashboard_sync.sync import DashboardSyncManager

from .fake_github import REPO, FakeGitHub
from .test_config_flow import USER_INPUT
from .test_dashboards_export import (
    ENERGIE,
    LOVELACE,
    dashboard_storage,
    dashboards_storage,
)
from .test_sync import _fix

GARTEN = {"views": [{"title": "Gärten", "cards": [{"type": "markdown"}]}]}
GARTEN_ENTRY = {
    "url_path": "dashboard-garten",
    "title": "Mein Garten",
    "icon": "mdi:flower",
    "show_in_sidebar": False,
    "require_admin": True,
}
GARTEN_FILE = "dashboards/dashboard-garten.yaml"


def push(
    github: FakeGitHub, files: dict[str, str], *entries: dict[str, Any]
) -> dict[str, str]:
    """Repository-Stand mit Index setzen."""
    if entries:
        files = {**files, "dashboards.yaml": to_yaml({"dashboards": list(entries)})}
    github.push_commit(files, "extern")
    return files


def to_yaml(data: Any) -> str:
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def index(github: FakeGitHub) -> dict[str, dict[str, Any]]:
    data = yaml.safe_load(github.files["dashboards.yaml"])
    return {entry["url_path"]: entry for entry in data["dashboards"]}


@pytest.fixture(autouse=True)
def no_settle() -> Any:
    with patch.object(sync_module, "SETTLE_SECONDS", 0):
        yield


@pytest.fixture
def github(aioclient_mock: AiohttpClientMocker) -> FakeGitHub:
    fake = FakeGitHub()
    fake.register(aioclient_mock)
    push(fake, {GARTEN_FILE: to_yaml(GARTEN)}, GARTEN_ENTRY)
    return fake


@pytest.fixture
def storage(hass_storage: dict[str, Any]) -> dict[str, Any]:
    """Home Assistant mit zwei Dashboards."""
    hass_storage["lovelace_dashboards"] = dashboards_storage(LOVELACE, ENERGIE)
    for key in ("lovelace", "dashboard_energie"):
        hass_storage[f"lovelace.{key}"] = dashboard_storage(
            f"lovelace.{key}", {"views": []}
        )
    return hass_storage


@pytest.fixture
async def entry(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> AsyncGenerator[MockConfigEntry]:
    """Eingerichtete Integration, Erst-Sicherung erledigt."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=REPO,
        data=USER_INPUT,
        options={CONF_EXCLUDED: [], CONF_QUIET_PERIOD: 5},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await entry.runtime_data.async_sync()
    return entry


async def advance(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory, **delta: Any
) -> None:
    freezer.tick(timedelta(**delta))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def open_options(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, Any]:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    return result


def labels(result: dict[str, Any], field: str) -> dict[str, str] | None:
    """Angebotene Dashboards eines Feldes, `None` wenn das Feld fehlt."""
    selector = result["data_schema"].schema.get(field)
    if selector is None:
        return None
    return {o["value"]: o["label"] for o in selector.config["options"]}


def checked(result: dict[str, Any], field: str) -> Any:
    key = next(k for k in result["data_schema"].schema if k == field)
    return key.description["suggested_value"]


async def submit(
    hass: HomeAssistant, result: dict[str, Any], add: list[str], **extra: Any
) -> dict[str, Any]:
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_INCLUDED: checked(result, CONF_INCLUDED),
            **({CONF_ADD: add} if add else {}),
            CONF_QUIET_PERIOD: 5,
            **extra,
        },
    )
    await hass.async_block_till_done()
    return result


async def add_garten(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Hinzufügen und warten, bis HA die Liste gespeichert hat."""
    result = await submit(hass, await open_options(hass, entry), ["dashboard-garten"])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await advance(hass, freezer, seconds=11)


async def async_find_repository_dashboards(
    hass: HomeAssistant, client: GitHubClient
) -> dict[str, RepositoryDashboard]:
    return await async_filter_addable(hass, await async_read_repository(client))


async def ha_config(hass: HomeAssistant, url_path: str | None) -> Any:
    return await hass.data[LOVELACE_DATA].dashboards[url_path].async_load(False)


async def edit(hass: HomeAssistant, url_path: str, config: dict[str, Any]) -> None:
    """Dashboard wie über die Oberfläche speichern."""
    await hass.data[LOVELACE_DATA].dashboards[url_path].async_save(config)
    await hass.async_block_till_done()


async def delete(hass: HomeAssistant, item_id: str) -> None:
    """Dashboard wie über die Oberfläche löschen."""
    await importer._async_call(hass, "lovelace/dashboards/delete", dashboard_id=item_id)
    await hass.async_block_till_done()


def notice(hass: HomeAssistant) -> str | None:
    issue = ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_IMPORT_NOTICE)
    return issue.translation_placeholders["dashboards"] if issue else None


# --- 1.2 Index ---------------------------------------------------------------


async def test_index_keeps_repository_only_entry(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    """Schon die Erst-Sicherung darf Titel und Icon nicht verlieren."""
    assert set(index(github)) == {"dashboard-garten", "dashboard-energie", "lovelace"}
    assert index(github)["dashboard-garten"] == GARTEN_ENTRY
    assert github.files[GARTEN_FILE] == to_yaml(GARTEN)

    commits = github.commit_count
    assert await entry.runtime_data.async_sync()
    assert github.commit_count == commits  # kein leerer Commit


async def test_index_keeps_excluded_and_drops_deleted(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    hass.config_entries.async_update_entry(
        entry, options={CONF_EXCLUDED: ["dashboard-energie"], CONF_QUIET_PERIOD: 5}
    )
    await edit(hass, "lovelace", {"views": [{"title": "neu"}]})
    assert await entry.runtime_data.async_sync()
    assert "dashboard-energie" in index(github)

    hass.config_entries.async_update_entry(
        entry, options={CONF_EXCLUDED: [], CONF_QUIET_PERIOD: 5}
    )
    await delete(hass, "dashboard_energie")
    await advance(hass, freezer, seconds=15)
    assert await entry.runtime_data.async_sync()
    assert "dashboard-energie" not in index(github)
    assert "dashboards/dashboard-energie.yaml" not in github.files


@pytest.mark.parametrize("content", ["{kaputt", "nur text", "dashboards: 5", "\x00"])
async def test_unreadable_index_is_rewritten(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    content: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    github.push_commit({**github.files, "dashboards.yaml": content}, "kaputt")
    assert await entry.runtime_data.async_sync()
    assert set(index(github)) == {"dashboard-energie", "lovelace"}
    assert "Ignoring" in caplog.text
    # Ohne Metadaten wird das Dashboard trotzdem noch angeboten
    result = await open_options(hass, entry)
    assert labels(result, CONF_ADD) == {"dashboard-garten": "Garten (dashboard-garten)"}


# --- 2.1 Kandidaten ----------------------------------------------------------


async def test_candidates(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    hass.data[DATA_PANELS]["dashboard-belegt"] = object()
    push(
        github,
        {
            GARTEN_FILE: to_yaml(GARTEN),
            "dashboards/ohne_metadaten-hier.yaml": "views: []",
            "dashboards/dashboard-energie.yaml": "views: []",
            "dashboards/lovelace.yaml": "views: []",
            "dashboards/dashboard-belegt.yaml": "views: []",
            "dashboards/Groß Schreibung.yaml": "views: []",
            "dashboards/unter/ordner.yaml": "views: []",
            "dashboards/notiz.txt": "x",
            "andere/dashboard-x.yaml": "views: []",
        },
        GARTEN_ENTRY,
    )
    found = await async_find_repository_dashboards(hass, entry.runtime_data.client)
    assert set(found) == {"dashboard-garten", "ohne_metadaten-hier"}
    garten = found["dashboard-garten"]
    assert (garten.title, garten.icon) == ("Mein Garten", "mdi:flower")
    assert (garten.show_in_sidebar, garten.require_admin) == (False, True)
    assert found["ohne_metadaten-hier"].title == "Ohne Metadaten Hier"


async def test_invalid_metadata_falls_back(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    broken = {
        "url_path": "dashboard-garten",
        "title": 5,
        "icon": "blume",
        "show_in_sidebar": "x",
        "require_admin": None,
    }
    push(github, {GARTEN_FILE: "views: []"}, broken)
    found = await async_find_repository_dashboards(hass, entry.runtime_data.client)
    garten = found["dashboard-garten"]
    assert (garten.title, garten.icon) == ("Garten", None)
    assert (garten.show_in_sidebar, garten.require_admin) == (True, False)


async def test_yaml_dashboard_is_not_offered(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    yaml_dashboard = {"mode": "yaml", "title": "Y", "filename": "y.yaml"}
    assert await async_setup_component(
        hass,
        "lovelace",
        {"lovelace": {"dashboards": {"dashboard-garten": yaml_dashboard}}},
    )
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT, options={})
    manager = DashboardSyncManager(hass, entry)
    assert await async_find_repository_dashboards(hass, manager.client) == {}


# --- 2.2 / 3.1 Hinzufügen ----------------------------------------------------


async def test_add_dashboard(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    result = await open_options(hass, entry)
    assert labels(result, CONF_ADD) == {
        "dashboard-garten": "Mein Garten (dashboard-garten)"
    }
    assert checked(result, CONF_ADD) == []
    assert not result["errors"]

    result = await submit(hass, result, ["dashboard-garten"])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {CONF_EXCLUDED: [], CONF_QUIET_PERIOD: 5}

    assert await ha_config(hass, "dashboard-garten") == GARTEN
    item = hass.data[LOVELACE_DATA].dashboards["dashboard-garten"].config
    assert {k: item[k] for k in GARTEN_ENTRY} == GARTEN_ENTRY
    assert "dashboard-garten" in hass.data[DATA_PANELS]


async def test_unchecked_dashboard_is_not_added(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    files = dict(github.files)
    result = await submit(hass, await open_options(hass, entry), [])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert "dashboard-garten" not in hass.data[LOVELACE_DATA].dashboards
    assert github.files == files
    assert notice(hass) is None


async def test_added_dashboard_is_listed_and_marked(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    await add_garten(hass, entry, freezer)
    # sofort (HA hat die Liste noch nicht geschrieben) und danach
    for seconds in (0, 15):
        await advance(hass, freezer, seconds=seconds)
        result = await open_options(hass, entry)
        assert labels(result, CONF_INCLUDED) == {
            "dashboard-energie": "Energie (dashboard-energie)",
            "dashboard-garten": "Mein Garten (dashboard-garten) · GitHub",
            "lovelace": "Übersicht (lovelace)",
        }
        assert "dashboard-garten" in checked(result, CONF_INCLUDED)
        assert labels(result, CONF_ADD) is None  # nichts mehr hinzuzufügen


async def test_add_single_word_path(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    push(github, {"dashboards/handy.yaml": to_yaml(GARTEN)})
    await submit(hass, await open_options(hass, entry), ["handy"])
    assert await ha_config(hass, "handy") == GARTEN


async def test_add_default_dashboard(
    hass: HomeAssistant, hass_storage: dict[str, Any], github: FakeGitHub
) -> None:
    push(github, {"dashboards/lovelace.yaml": to_yaml(GARTEN)})
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=USER_INPUT,
        options={CONF_EXCLUDED: [], CONF_QUIET_PERIOD: 5},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    result = await open_options(hass, entry)
    assert labels(result, CONF_ADD) == {"lovelace": "Lovelace (lovelace)"}
    await submit(hass, result, ["lovelace"])
    assert await ha_config(hass, None) == GARTEN

    result = await open_options(hass, entry)
    assert labels(result, CONF_ADD) is None
    assert labels(result, CONF_INCLUDED)["lovelace"].endswith(" · GitHub")
    assert await entry.runtime_data.async_sync()
    assert yaml.safe_load(github.files["dashboards/lovelace.yaml"]) == GARTEN


async def test_never_overwrites_existing(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    for url_path in ("dashboard-energie", "lovelace"):
        with pytest.raises(DashboardImportError) as err:
            await async_create_dashboard(
                hass, RepositoryDashboard(url_path, "sha", "X"), GARTEN
            )
        assert err.value.reason == "import_path_in_use"
        assert await ha_config(hass, url_path) == {"views": []}


@pytest.mark.parametrize(
    "content",
    [
        "{kaputt",
        "nur text",
        "",
        "title: ohne Ansichten",
        "views: !include x.yaml",
        "views: [2026-12-22]",
        "views: [.nan]",
        "&a\nviews: [*a]",
    ],
)
async def test_invalid_file_adds_nothing(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub, content: str
) -> None:
    files = push(
        github,
        {GARTEN_FILE: to_yaml(GARTEN), "dashboards/dashboard-kaputt.yaml": content},
        GARTEN_ENTRY,
    )
    result = await submit(
        hass,
        await open_options(hass, entry),
        ["dashboard-garten", "dashboard-kaputt"],
        **{CONF_INCLUDED: ["lovelace"], CONF_QUIET_PERIOD: 42},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "import_invalid_file"}
    placeholders = result["description_placeholders"]
    assert placeholders["dashboard"] == "Kaputt (dashboard-kaputt)"
    assert placeholders["error"]
    assert "dashboard-garten" not in hass.data[LOVELACE_DATA].dashboards
    assert github.files == files
    assert notice(hass) is None

    # Eingaben bleiben erhalten, ein zweiter Versuch ohne die Datei gelingt
    assert checked(result, CONF_INCLUDED) == ["lovelace"]
    assert checked(result, CONF_ADD) == ["dashboard-garten", "dashboard-kaputt"]
    assert checked(result, CONF_QUIET_PERIOD) == 42
    result = await submit(hass, result, ["dashboard-garten"])
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_EXCLUDED] == ["dashboard-energie"]
    assert await ha_config(hass, "dashboard-garten") == GARTEN


async def test_path_taken_while_form_open(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    result = await open_options(hass, entry)
    own = {"views": [{"title": "Eigenes"}]}
    await async_create_dashboard(
        hass, RepositoryDashboard("dashboard-garten", "sha", "Eigenes"), own
    )
    result = await submit(hass, result, ["dashboard-garten"])
    assert result["errors"] == {"base": "import_path_in_use"}
    assert await ha_config(hass, "dashboard-garten") == own
    assert labels(result, CONF_ADD) is None
    assert notice(hass) is None


async def test_partial_failure_keeps_created(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    push(
        github,
        {GARTEN_FILE: to_yaml(GARTEN), "dashboards/dashboard-z.yaml": "views: []"},
        GARTEN_ENTRY,
    )
    result = await open_options(hass, entry)
    hass.data[DATA_PANELS]["dashboard-z"] = object()
    result = await submit(hass, result, ["dashboard-garten", "dashboard-z"])
    assert result["errors"] == {"base": "import_path_in_use"}
    assert result["description_placeholders"]["dashboard"] == "Z (dashboard-z)"
    assert await ha_config(hass, "dashboard-garten") == GARTEN
    assert "dashboard-garten" in checked(result, CONF_INCLUDED)
    assert notice(hass) == "Mein Garten"


async def test_missing_command_and_timeout(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    commands = hass.data[websocket_api.DOMAIN]
    create = commands.pop("lovelace/dashboards/create")
    result = await submit(hass, await open_options(hass, entry), ["dashboard-garten"])
    assert result["errors"] == {"base": "import_failed"}

    commands["lovelace/dashboards/create"] = (lambda *_: None, create[1])
    with patch.object(importer, "COMMAND_TIMEOUT", 0.01):
        result = await submit(hass, result, ["dashboard-garten"])
    assert result["errors"] == {"base": "import_failed"}
    assert result["description_placeholders"]["error"] == "TimeoutError"

    commands["lovelace/dashboards/create"] = create
    result = await submit(hass, result, ["dashboard-garten"])
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_unreachable_repository_keeps_options_usable(
    hass: HomeAssistant, entry: MockConfigEntry, github: FakeGitHub
) -> None:
    github.reachable = False
    result = await open_options(hass, entry)
    assert result["errors"] == {"base": "repository_unavailable"}
    assert "offline" in result["description_placeholders"]["error"]
    assert labels(result, CONF_ADD) is None

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_INCLUDED: ["lovelace"], CONF_QUIET_PERIOD: 9}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {
        CONF_EXCLUDED: ["dashboard-energie"],
        CONF_QUIET_PERIOD: 9,
    }


# --- 1.3 Schutz vor Löschen durch eine veraltete Liste -------------------------


async def test_sync_right_after_adding_keeps_file(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    # Geänderte Ruhezeit: Die Integration wird beim Speichern neu geladen
    result = await submit(
        hass,
        await open_options(hass, entry),
        ["dashboard-garten"],
        **{CONF_QUIET_PERIOD: 7},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    manager = entry.runtime_data
    assert manager.pending == {"dashboard-garten"}

    waited: list[float] = []
    real_sleep = asyncio.sleep

    async def sleep(seconds: float) -> None:
        if seconds == 0:
            await real_sleep(0)
            return
        waited.append(seconds)
        freezer.tick(timedelta(seconds=seconds))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()

    with (
        patch.object(sync_module, "SETTLE_SECONDS", 15),
        patch.object(sync_module.asyncio, "sleep", sleep),
    ):
        assert await manager.async_sync()
    assert waited
    assert yaml.safe_load(github.files[GARTEN_FILE]) == GARTEN
    assert index(github)["dashboard-garten"] == GARTEN_ENTRY


# --- 2.3 / 2.4 Herkunft und Hinweis --------------------------------------------


async def test_old_state_without_import_lists(
    hass: HomeAssistant, storage: dict[str, Any], github: FakeGitHub
) -> None:
    storage["dashboard_sync.state"] = {
        "version": 1,
        "minor_version": 1,
        "key": "dashboard_sync.state",
        "data": {"pending": [], "initialized": True},
    }
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.runtime_data.imported == set()
    assert notice(hass) is None


async def test_notice_survives_restart_until_confirmed(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    await add_garten(hass, entry, freezer)
    assert notice(hass) == "Mein Garten"

    async def restart() -> None:
        await hass.config_entries.async_unload(entry.entry_id)
        ir.async_delete_issue(hass, DOMAIN, ISSUE_IMPORT_NOTICE)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    await restart()
    assert notice(hass) == "Mein Garten"

    result = await _fix(hass, ISSUE_IMPORT_NOTICE)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert notice(hass) is None
    # Bestätigen löst keine Sicherung aus
    assert entry.runtime_data.pending == {"dashboard-garten"}

    await restart()
    assert notice(hass) is None
    assert entry.runtime_data.imported == {"dashboard-garten"}


async def test_notice_collects_dashboards(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    await add_garten(hass, entry, freezer)
    github.push_commit(
        {**github.files, "dashboards/dashboard-auto.yaml": "views: []"}, "mehr"
    )
    await submit(hass, await open_options(hass, entry), ["dashboard-auto"])
    assert notice(hass) == "Auto, Mein Garten"


async def test_change_is_backed_up_without_confirmation(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Gesamtablauf (4.1): hinzufügen, ändern, Ruhezeit, Commit."""
    await add_garten(hass, entry, freezer)
    await advance(hass, freezer, minutes=6)
    commits = github.commit_count

    changed = {"views": [{"title": "Beete"}]}
    await edit(hass, "dashboard-garten", changed)
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_SYNC_PENDING)
    await advance(hass, freezer, minutes=6)

    assert github.commit_count == commits + 1
    assert github.head.message == "Dashboards aktualisiert: Mein Garten"
    assert yaml.safe_load(github.files[GARTEN_FILE]) == changed
    assert set(index(github)) == {"dashboard-garten", "dashboard-energie", "lovelace"}
    assert index(github)["dashboard-garten"] == GARTEN_ENTRY
    assert notice(hass) == "Mein Garten"
    result = await open_options(hass, entry)
    assert labels(result, CONF_INCLUDED)["dashboard-garten"].endswith(" · GitHub")


@pytest.mark.parametrize("excluded", [False, True])
async def test_deleting_forgets_origin(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    github: FakeGitHub,
    freezer: FrozenDateTimeFactory,
    excluded: bool,
) -> None:
    await add_garten(hass, entry, freezer)
    await advance(hass, freezer, minutes=6)
    if excluded:
        await submit(
            hass,
            await open_options(hass, entry),
            [],
            **{CONF_INCLUDED: ["lovelace", "dashboard-energie"]},
        )
    manager = entry.runtime_data
    assert manager.imported == {"dashboard-garten"}

    await delete(hass, "dashboard_garten")
    await advance(hass, freezer, seconds=15)
    # Erst jetzt steht die Löschung auf der Platte; Abgleich erneut anstoßen
    hass.bus.async_fire("panels_updated")
    await advance(hass, freezer, seconds=1)
    await advance(hass, freezer, minutes=6)

    assert manager.imported == set()
    assert notice(hass) is None
    # Ausgeschlossene Dateien bleiben liegen, andere werden entfernt
    assert (GARTEN_FILE in github.files) is excluded


async def test_remove_entry_deletes_notice(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    await add_garten(hass, entry, freezer)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert notice(hass) is None
