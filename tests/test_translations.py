"""Übersetzungsprüfung (Aufgabe 4.4), ersetzt lokal die Prüfung durch hassfest."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

import pytest

from custom_components.dashboard_sync import github
from custom_components.dashboard_sync.repairs import (
    ConflictRepairFlow,
    DeletedRepairFlow,
    QuestionRepairFlow,
)

COMPONENT = Path(__file__).parent.parent / "custom_components" / "dashboard_sync"
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _load(name: str) -> dict[str, Any]:
    return json.loads((COMPONENT / name).read_text(encoding="utf-8"))


def _flatten(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    result: dict[str, str] = {}
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            result.update(_flatten(value, path))
        else:
            result[path] = value
    return result


STRINGS = _flatten(_load("strings.json"))


def test_english_matches_strings() -> None:
    assert _load("translations/en.json") == _load("strings.json")


@pytest.mark.parametrize("language", ["de"])
def test_translation_has_same_keys(language: str) -> None:
    translated = _flatten(_load(f"translations/{language}.json"))
    assert sorted(translated) == sorted(STRINGS)


@pytest.mark.parametrize("language", ["de"])
def test_translation_keeps_placeholders(language: str) -> None:
    translated = _flatten(_load(f"translations/{language}.json"))
    for key, text in STRINGS.items():
        assert set(PLACEHOLDER.findall(translated[key])) == set(
            PLACEHOLDER.findall(text)
        ), key


def test_no_empty_strings() -> None:
    assert all(text.strip() for text in STRINGS.values())


def test_every_github_error_reason_is_translated() -> None:
    reasons = {
        cls.reason
        for cls in vars(github).values()
        if isinstance(cls, type) and issubclass(cls, github.GitHubError)
    }
    # zusätzliche Gründe, die per Argument gesetzt werden
    reasons |= {
        "no_write_access",
        "repository_not_found",
        "branch_not_found",
        "rate_limited",
    }
    for reason in reasons:
        assert f"config.error.{reason}" in STRINGS, reason


def test_config_flow_fields_are_translated() -> None:
    for field in ("repository", "branch", "token"):
        assert f"config.step.user.data.{field}" in STRINGS
    assert "config.step.reauth_confirm.data.token" in STRINGS
    for field in (
        "included_dashboards",
        "add_dashboards",
        "server_dashboards",
        "quiet_period",
    ):
        assert f"options.step.init.data.{field}" in STRINGS
        assert f"options.step.init.data_description.{field}" in STRINGS
    for error in (
        "repository_unavailable",
        "import_invalid_file",
        "import_path_in_use",
        "import_failed",
    ):
        assert f"options.error.{error}" in STRINGS


def test_server_issues_are_translated() -> None:
    for key, placeholders in (
        ("dashboard_invalid", {"repository", "problems"}),
        ("reserved_suffix", {"dashboards"}),
    ):
        assert f"issues.{key}.title" in STRINGS
        description = STRINGS[f"issues.{key}.description"]
        assert set(PLACEHOLDER.findall(description)) == placeholders


def test_import_notice_is_translated() -> None:
    prefix = "issues.import_notice"
    assert f"{prefix}.title" in STRINGS
    description = STRINGS[f"{prefix}.fix_flow.step.confirm.description"]
    assert set(PLACEHOLDER.findall(description)) == {"dashboards", "repository"}
    assert f"{prefix}.fix_flow.abort.not_loaded" in STRINGS


@pytest.mark.parametrize(
    ("key", "flow"),
    [
        ("conflict", ConflictRepairFlow),
        ("conflict_invalid", ConflictRepairFlow),
        ("deleted", DeletedRepairFlow),
    ],
)
def test_questions_are_translated(key: str, flow: type[QuestionRepairFlow]) -> None:
    prefix = f"issues.{key}"
    assert set(PLACEHOLDER.findall(STRINGS[f"{prefix}.title"])) == {"dashboard"}
    step = f"{prefix}.fix_flow.step.init"
    assert set(PLACEHOLDER.findall(STRINGS[f"{step}.description"])) == {
        "dashboard",
        "repository",
    }
    options = {flow.keep_step, flow.take_step}
    if key.endswith("_invalid"):
        options = {flow.keep_step}
    for option in options:
        assert f"{step}.menu_options.{option}" in STRINGS
        assert hasattr(flow, f"async_step_{option}")
    for reason in ("not_loaded", "sync_failed", "changed", "not_applied"):
        assert f"{prefix}.fix_flow.abort.{reason}" in STRINGS
