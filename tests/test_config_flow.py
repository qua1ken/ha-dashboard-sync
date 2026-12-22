"""Tests für Config-, Reauth- und Options-Flow (Aufgaben 4.1-4.3)."""

from __future__ import annotations

from typing import Any

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.dashboard_sync.const import (
    CONF_BRANCH,
    CONF_EXCLUDED,
    CONF_INCLUDED,
    CONF_QUIET_PERIOD,
    CONF_REPOSITORY,
    CONF_TOKEN,
    DOMAIN,
)
from custom_components.dashboard_sync.dashboards import async_list_dashboards

from .fake_github import BRANCH, REPO, FakeGitHub
from .test_dashboards_export import ENERGIE, LOVELACE, dashboards_storage

USER_INPUT = {CONF_REPOSITORY: REPO, CONF_BRANCH: BRANCH, CONF_TOKEN: "good-token"}


@pytest.fixture
def github(aioclient_mock: AiohttpClientMocker) -> FakeGitHub:
    fake = FakeGitHub()
    fake.register(aioclient_mock)
    return fake


@pytest.fixture
def mock_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=REPO,
        title=f"{REPO} ({BRANCH})",
        data=USER_INPUT,
        options={CONF_EXCLUDED: [], CONF_QUIET_PERIOD: 5},
    )
    entry.add_to_hass(hass)
    return entry


async def _start(hass: HomeAssistant) -> dict[str, Any]:
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )


# --- 4.1 Einrichtung ---------------------------------------------------------


async def test_user_flow_success(hass: HomeAssistant, github: FakeGitHub) -> None:
    result = await _start(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_REPOSITORY: f" {REPO}/ "}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"{REPO} ({BRANCH})"
    assert result["data"] == USER_INPUT
    assert result["options"] == {CONF_EXCLUDED: [], CONF_QUIET_PERIOD: 5}
    assert result["result"].unique_id == REPO.lower()


@pytest.mark.parametrize(
    ("setup", "error"),
    [
        (lambda g: g.failures.__setitem__(("GET", r"^/repos/"), 401), "invalid_auth"),
        (lambda g: setattr(g, "can_push", False), "no_write_access"),
        (lambda g: setattr(g, "exists", False), "repository_not_found"),
        (lambda g: g.refs.pop(BRANCH), "branch_not_found"),
        (lambda g: setattr(g, "reachable", False), "cannot_connect"),
    ],
)
async def test_user_flow_errors_then_recover(
    hass: HomeAssistant, github: FakeGitHub, setup: Any, error: str
) -> None:
    result = await _start(hass)
    setup(github)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    assert not hass.config_entries.async_entries(DOMAIN)

    # Nach Korrektur klappt es im selben Formular
    github.failures.clear()
    github.can_push = github.exists = github.reachable = True
    if BRANCH not in github.refs:
        github.push_commit({"README.md": "x"}, "Branch wieder angelegt")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_invalid_repository_format(
    hass: HomeAssistant, github: FakeGitHub
) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_REPOSITORY: "nur-ein-name"}
    )
    assert result["errors"] == {CONF_REPOSITORY: "invalid_repository"}


async def test_only_one_entry(
    hass: HomeAssistant, github: FakeGitHub, mock_entry: MockConfigEntry
) -> None:
    result = await _start(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


# --- 4.2 Optionen ------------------------------------------------------------


YAML_DASHBOARD = {**ENERGIE, "id": "y", "url_path": "yaml-dash", "mode": "yaml"}


async def _open_options(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, Any]:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    return result


async def _save_options(
    hass: HomeAssistant, result: dict[str, Any], user_input: dict[str, Any]
) -> None:
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_QUIET_PERIOD: 5, **user_input}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY


def _checked(result: dict[str, Any]) -> list[str]:
    """Im Formular angehakte Dashboards."""
    key = next(k for k in result["data_schema"].schema if k == CONF_INCLUDED)
    return key.description["suggested_value"]


@pytest.fixture
async def options_entry(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    github: FakeGitHub,
    mock_entry: MockConfigEntry,
) -> MockConfigEntry:
    """Eingerichtete Integration mit zwei UI- und einem YAML-Dashboard."""
    hass_storage["lovelace_dashboards"] = dashboards_storage(
        LOVELACE, ENERGIE, YAML_DASHBOARD
    )
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    return mock_entry


async def test_options_all_checked_by_default(
    hass: HomeAssistant, options_entry: MockConfigEntry
) -> None:
    result = await _open_options(hass, options_entry)
    selector = result["data_schema"].schema[CONF_INCLUDED]
    offered = [o["value"] for o in selector.config["options"]]
    assert offered == ["dashboard-energie", "lovelace"]
    assert selector.config["options"][1]["label"] == "Übersicht (lovelace)"
    assert _checked(result) == ["dashboard-energie", "lovelace"]

    await _save_options(
        hass, result, {CONF_INCLUDED: _checked(result), CONF_QUIET_PERIOD: 15}
    )
    assert options_entry.options == {CONF_EXCLUDED: [], CONF_QUIET_PERIOD: 15}


async def test_options_uncheck_and_recheck(
    hass: HomeAssistant, options_entry: MockConfigEntry
) -> None:
    result = await _open_options(hass, options_entry)
    await _save_options(hass, result, {CONF_INCLUDED: ["lovelace"]})
    assert options_entry.options == {
        CONF_EXCLUDED: ["dashboard-energie"],
        CONF_QUIET_PERIOD: 5,
    }

    result = await _open_options(hass, options_entry)
    assert _checked(result) == ["lovelace"]
    await _save_options(
        hass, result, {CONF_INCLUDED: ["lovelace", "dashboard-energie"]}
    )
    assert options_entry.options[CONF_EXCLUDED] == []


@pytest.mark.parametrize("user_input", [{CONF_INCLUDED: []}, {}])
async def test_options_uncheck_all(
    hass: HomeAssistant, options_entry: MockConfigEntry, user_input: dict[str, Any]
) -> None:
    result = await _open_options(hass, options_entry)
    await _save_options(hass, result, user_input)
    assert options_entry.options[CONF_EXCLUDED] == ["dashboard-energie", "lovelace"]
    assert _checked(await _open_options(hass, options_entry)) == []


async def test_options_dashboard_created_while_form_open(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    options_entry: MockConfigEntry,
) -> None:
    result = await _open_options(hass, options_entry)
    neu = {**ENERGIE, "id": "neu", "url_path": "dashboard-neu"}
    hass_storage["lovelace_dashboards"] = dashboards_storage(LOVELACE, ENERGIE, neu)
    assert "dashboard-neu" in await async_list_dashboards(hass)

    await _save_options(hass, result, {CONF_INCLUDED: ["lovelace"]})
    assert options_entry.options[CONF_EXCLUDED] == ["dashboard-energie"]
    assert "dashboard-neu" in _checked(await _open_options(hass, options_entry))


async def test_options_existing_exclusions_and_vanished_dashboards(
    hass: HomeAssistant, options_entry: MockConfigEntry
) -> None:
    hass.config_entries.async_update_entry(
        options_entry,
        options={CONF_EXCLUDED: ["weg", "dashboard-energie"], CONF_QUIET_PERIOD: 5},
    )
    result = await _open_options(hass, options_entry)
    assert _checked(result) == ["lovelace"]

    await _save_options(hass, result, {CONF_INCLUDED: _checked(result)})
    assert options_entry.options[CONF_EXCLUDED] == ["dashboard-energie"]


async def test_options_quiet_period_bounds(
    hass: HomeAssistant, github: FakeGitHub, mock_entry: MockConfigEntry
) -> None:
    await hass.config_entries.async_setup(mock_entry.entry_id)
    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    number = result["data_schema"].schema[CONF_QUIET_PERIOD]
    assert number.config["min"] == 1
    assert number.config["max"] == 1440


# --- 4.3 Reauth --------------------------------------------------------------


async def test_reauth_updates_token(
    hass: HomeAssistant, github: FakeGitHub, mock_entry: MockConfigEntry
) -> None:
    await hass.config_entries.async_setup(mock_entry.entry_id)
    result = await mock_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"

    github.failures[("GET", r"^/repos/")] = 401
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TOKEN: "still-bad"}
    )
    assert result["errors"] == {"base": "invalid_auth"}

    github.failures.clear()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TOKEN: "new-token"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_entry.data[CONF_TOKEN] == "new-token"
    assert mock_entry.data[CONF_REPOSITORY] == REPO
