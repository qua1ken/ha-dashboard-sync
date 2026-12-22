"""Tests für den GitHub-Client (Aufgaben 2.1-2.3)."""

from __future__ import annotations

import subprocess

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.dashboard_sync.github import (
    Author,
    GitHubAuthError,
    GitHubClient,
    GitHubConflictError,
    GitHubConnectionError,
    GitHubNotFoundError,
    git_blob_sha,
)

from .fake_github import BRANCH, REPO, FakeGitHub

AUTHOR = Author("Zuhause", "zuhause@homeassistant.local")


@pytest.fixture
def github(aioclient_mock: AiohttpClientMocker) -> FakeGitHub:
    fake = FakeGitHub()
    fake.register(aioclient_mock)
    return fake


@pytest.fixture
def client(hass: HomeAssistant, github: FakeGitHub) -> GitHubClient:
    return GitHubClient(async_get_clientsession(hass), "good-token", REPO, BRANCH)


# --- 2.1 Grundfunktionen -----------------------------------------------------


async def test_validate_ok(client: GitHubClient) -> None:
    await client.async_validate()


async def test_sends_token_and_api_headers(
    client: GitHubClient, aioclient_mock: AiohttpClientMocker
) -> None:
    await client.async_validate()
    _, url, _, headers = aioclient_mock.mock_calls[0]
    assert str(url) == f"https://api.github.com/repos/{REPO}"
    assert headers["Authorization"] == "Bearer good-token"
    assert headers["X-GitHub-Api-Version"] == "2022-11-28"


async def test_commit_writes_files_in_one_commit(
    client: GitHubClient, github: FakeGitHub
) -> None:
    sha = await client.async_commit_files(
        {"dashboards/a.yaml": "title: A\n", "dashboards/b.yaml": "title: B\n"},
        "Dashboards aktualisiert: a, b",
        AUTHOR,
    )
    assert sha == github.head.sha
    assert github.commit_count == 2
    assert github.files == {
        "README.md": "# Dashboards\n",
        "dashboards/a.yaml": "title: A\n",
        "dashboards/b.yaml": "title: B\n",
    }
    assert github.head.message == "Dashboards aktualisiert: a, b"
    assert github.head.author == {
        "name": "Zuhause",
        "email": "zuhause@homeassistant.local",
    }


async def test_commit_deletes_files(client: GitHubClient, github: FakeGitHub) -> None:
    github.push_commit({"README.md": "x", "dashboards/old.yaml": "y"}, "setup")
    await client.async_commit_files({"dashboards/old.yaml": None}, "rm", AUTHOR)
    assert github.files == {"README.md": "x"}


async def test_commit_without_changes_creates_no_commit(
    client: GitHubClient, github: FakeGitHub, aioclient_mock: AiohttpClientMocker
) -> None:
    github.push_commit({"dashboards/a.yaml": "title: A\n"}, "setup")
    before = github.commit_count
    aioclient_mock.clear_requests()
    github.register(aioclient_mock)

    result = await client.async_commit_files(
        {"dashboards/a.yaml": "title: A\n", "dashboards/gone.yaml": None},
        "noop",
        AUTHOR,
    )

    assert result is None
    assert github.commit_count == before
    assert all(method.upper() == "GET" for method, *_ in aioclient_mock.mock_calls)


async def test_commit_only_sends_changed_files(
    client: GitHubClient, github: FakeGitHub, aioclient_mock: AiohttpClientMocker
) -> None:
    github.push_commit({"a.yaml": "same\n", "b.yaml": "old\n"}, "setup")
    await client.async_commit_files(
        {"a.yaml": "same\n", "b.yaml": "new\n"}, "m", AUTHOR
    )
    tree_call = next(
        c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/git/trees")
    )
    assert [e["path"] for e in tree_call[2]["tree"]] == ["b.yaml"]


# --- 2.2 Fehlerklassen und Wiederholung --------------------------------------


async def test_validate_invalid_token(client: GitHubClient, github: FakeGitHub) -> None:
    github.failures[("GET", r"^/repos/")] = 401
    with pytest.raises(GitHubAuthError) as err:
        await client.async_validate()
    assert err.value.reason == "invalid_auth"


async def test_validate_no_write_access(
    client: GitHubClient, github: FakeGitHub
) -> None:
    github.can_push = False
    with pytest.raises(GitHubAuthError) as err:
        await client.async_validate()
    assert err.value.reason == "no_write_access"


async def test_validate_repository_not_found(
    client: GitHubClient, github: FakeGitHub
) -> None:
    github.exists = False
    with pytest.raises(GitHubNotFoundError) as err:
        await client.async_validate()
    assert err.value.reason == "repository_not_found"


async def test_validate_branch_not_found(
    hass: HomeAssistant, github: FakeGitHub
) -> None:
    client = GitHubClient(async_get_clientsession(hass), "t", REPO, "nope")
    with pytest.raises(GitHubNotFoundError) as err:
        await client.async_validate()
    assert err.value.reason == "branch_not_found"


async def test_validate_empty_repository(
    client: GitHubClient, github: FakeGitHub
) -> None:
    github.failures[("GET", r"/git/ref/heads/")] = 409
    with pytest.raises(GitHubNotFoundError) as err:
        await client.async_validate()
    assert err.value.reason == "branch_not_found"


async def test_unreachable(client: GitHubClient, github: FakeGitHub) -> None:
    github.reachable = False
    with pytest.raises(GitHubConnectionError) as err:
        await client.async_commit_files({"a": "b"}, "m", AUTHOR)
    assert err.value.reason == "cannot_connect"


async def test_server_error(client: GitHubClient, github: FakeGitHub) -> None:
    github.failures[("POST", r"/git/commits$")] = 502
    with pytest.raises(GitHubConnectionError):
        await client.async_commit_files({"a": "b"}, "m", AUTHOR)


async def test_token_rejected_during_commit(
    client: GitHubClient, github: FakeGitHub
) -> None:
    github.failures[("POST", r"/git/trees$")] = 401
    with pytest.raises(GitHubAuthError):
        await client.async_commit_files({"a": "b"}, "m", AUTHOR)


async def test_retries_once_after_parallel_push(
    client: GitHubClient, github: FakeGitHub
) -> None:
    github.before_ref_update = lambda g: g.push_commit(
        {**g.files, "other.txt": "pushed meanwhile"}, "parallel"
    )
    await client.async_commit_files({"dashboards/a.yaml": "A\n"}, "m", AUTHOR)
    assert github.files["other.txt"] == "pushed meanwhile"
    assert github.files["dashboards/a.yaml"] == "A\n"
    assert github.commits[github.head.parents[0]].message == "parallel"


async def test_gives_up_after_second_conflict(
    client: GitHubClient, github: FakeGitHub
) -> None:
    github.failures[("PATCH", r"/git/refs/heads/")] = 422
    with pytest.raises(GitHubConflictError):
        await client.async_commit_files({"a": "b"}, "m", AUTHOR)


# --- 2.3 Blob-SHA ------------------------------------------------------------


@pytest.mark.parametrize("content", ["", "title: Übersicht\n", "a\nb\n"])
def test_blob_sha_matches_git(content: str) -> None:
    expected = (
        subprocess.run(
            ["git", "hash-object", "--stdin"],
            input=content.encode(),
            capture_output=True,
            check=True,
        )
        .stdout.decode()
        .strip()
    )
    assert git_blob_sha(content) == expected


def test_blob_sha_known_value() -> None:
    # `printf 'hello\n' | git hash-object --stdin`
    assert git_blob_sha("hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"


# --- Dateiinhalte lesen ------------------------------------------------------


async def test_read_blob(client: GitHubClient, github: FakeGitHub) -> None:
    content = "title: Übersicht 🌱\n" * 20  # länger als eine Base64-Zeile
    github.push_commit({"dashboards/a.yaml": content}, "setup")
    _, _, files = await client.async_get_files()
    blob = await client.async_read_blob(files["dashboards/a.yaml"])
    assert blob.decode() == content


async def test_read_blob_errors(client: GitHubClient, github: FakeGitHub) -> None:
    with pytest.raises(GitHubNotFoundError):
        await client.async_read_blob("0" * 40)
    github.reachable = False
    with pytest.raises(GitHubConnectionError):
        await client.async_read_blob("0" * 40)


async def test_rendered_file_is_rebuilt_on_conflict(
    client: GitHubClient, github: FakeGitHub
) -> None:
    github.push_commit({"index": "alt", "weg": "x"}, "setup")
    calls: list[tuple[bytes | None, set[str]]] = []

    def render(current: bytes | None, paths: set[str]) -> str:
        calls.append((current, paths))
        return f"{(current or b'').decode()}+"

    github.before_ref_update = lambda fake: fake.push_commit(
        {"index": "neu", "weg": "x", "fremd": "y"}, "parallel"
    )
    await client.async_commit_files(
        {"weg": None, "a": "1"}, "msg", AUTHOR, rendered={"index": render}
    )
    assert calls == [
        (b"alt", {"index", "a"}),
        (b"neu", {"index", "a", "fremd"}),
    ]
    assert github.files == {"index": "neu+", "a": "1", "fremd": "y"}
