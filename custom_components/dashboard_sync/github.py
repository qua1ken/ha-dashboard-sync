"""Schlanker GitHub-Client für Dashboard Sync.

Schreibt Änderungen über die Git-Data-API als einen einzigen Commit
(siehe design.md D2) und lässt unveränderte Dateien aus (D5).
"""

from __future__ import annotations

import base64
from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import logging
from typing import Any

import aiohttp

_LOGGER = logging.getLogger(__name__)

API_URL = "https://api.github.com"
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)
FILE_MODE = "100644"

# Erzeugt den Inhalt einer Datei aus ihrem bisherigen Inhalt (`None`, wenn es sie
# nicht gibt) und den Pfaden, die nach dem Commit im Repository liegen.
type RenderFile = Callable[[bytes | None, set[str]], str]


class GitHubError(Exception):
    """Basisfehler. `reason` ist ein Übersetzungsschlüssel."""

    reason = "unknown"

    def __init__(self, message: str = "", reason: str | None = None) -> None:
        super().__init__(message or self.reason)
        if reason is not None:
            self.reason = reason


class GitHubAuthError(GitHubError):
    """Token ungültig, abgelaufen oder ohne Schreibrecht."""

    reason = "invalid_auth"


class GitHubNotFoundError(GitHubError):
    """Repository oder Branch nicht gefunden."""

    reason = "not_found"


class GitHubConnectionError(GitHubError):
    """GitHub nicht erreichbar, Serverfehler oder Rate-Limit."""

    reason = "cannot_connect"


class GitHubConflictError(GitHubError):
    """Branch wurde zwischenzeitlich verändert (kein Fast-Forward)."""

    reason = "conflict"


@dataclass(frozen=True, slots=True)
class Author:
    """Autor eines Commits."""

    name: str
    email: str


def git_blob_sha(content: str) -> str:
    """Berechnet die Git-Blob-SHA eines Textinhalts (wie `git hash-object`)."""
    data = content.encode("utf-8")
    header = f"blob {len(data)}\0".encode()
    return hashlib.sha1(header + data, usedforsecurity=False).hexdigest()


class GitHubClient:
    """Zugriff auf genau ein Repository und einen Branch."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str,
        repository: str,
        branch: str,
    ) -> None:
        self._session = session
        self._token = token
        self.repository = repository
        self.branch = branch

    @property
    def _repo_url(self) -> str:
        return f"{API_URL}/repos/{self.repository}"

    async def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None
    ) -> Any:
        """Führt eine API-Anfrage aus und übersetzt Fehler."""
        url = f"{self._repo_url}{path}"
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        try:
            async with self._session.request(
                method, url, json=payload, headers=headers, timeout=REQUEST_TIMEOUT
            ) as resp:
                status = resp.status
                if status < 400:
                    return await resp.json()
                body = await _safe_json(resp)
                message = str(body.get("message", "")) if body else ""
                remaining = resp.headers.get("x-ratelimit-remaining")
        except (aiohttp.ClientError, TimeoutError) as err:
            raise GitHubConnectionError(str(err) or type(err).__name__) from err

        _LOGGER.debug("GitHub %s %s -> %s: %s", method, path, status, message)
        if status in (403, 429) and remaining == "0":
            raise GitHubConnectionError(message, reason="rate_limited")
        if status in (401, 403):
            raise GitHubAuthError(message)
        if status == 404:
            raise GitHubNotFoundError(message)
        if status in (409, 422):
            raise GitHubConflictError(message)
        raise GitHubConnectionError(f"HTTP {status}: {message}")

    async def async_validate(self) -> None:
        """Prüft Repository, Schreibrecht und Branch.

        Wirft GitHubNotFoundError mit reason `repository_not_found` bzw.
        `branch_not_found`, GitHubAuthError (ggf. reason `no_write_access`)
        oder GitHubConnectionError.
        """
        try:
            repo = await self._request("GET", "")
        except GitHubNotFoundError as err:
            raise GitHubNotFoundError(str(err), "repository_not_found") from err
        permissions = repo.get("permissions") or {}
        if permissions and not permissions.get("push"):
            raise GitHubAuthError("Token has no write access", "no_write_access")
        try:
            await self.async_get_head_commit()
        except (GitHubNotFoundError, GitHubConflictError) as err:
            # 409 kommt bei einem leeren Repository ohne Commits
            raise GitHubNotFoundError(str(err), "branch_not_found") from err

    async def async_get_head_commit(self) -> str:
        """SHA des neuesten Commits auf dem Branch."""
        ref = await self._request("GET", f"/git/ref/heads/{self.branch}")
        return ref["object"]["sha"]

    async def async_get_files(
        self, *, require_complete: bool = False
    ) -> tuple[str, str, dict[str, str]]:
        """Liefert (Commit-SHA, Tree-SHA, {Pfad: Blob-SHA}) des Branches.

        Mit `require_complete` ist eine von GitHub gekürzte Liste ein Fehler.
        """
        commit_sha = await self.async_get_head_commit()
        commit = await self._request("GET", f"/git/commits/{commit_sha}")
        tree_sha = commit["tree"]["sha"]
        tree = await self._request("GET", f"/git/trees/{tree_sha}?recursive=1")
        if tree.get("truncated"):
            if require_complete:
                raise GitHubError("GitHub returned an incomplete file list")
            _LOGGER.warning(
                "Repository tree of %s is truncated; change detection may be "
                "incomplete",
                self.repository,
            )
        files = {
            entry["path"]: entry["sha"]
            for entry in tree.get("tree", [])
            if entry.get("type") == "blob"
        }
        return commit_sha, tree_sha, files

    async def async_read_blob(self, sha: str) -> bytes:
        """Inhalt einer Datei anhand ihrer Blob-SHA."""
        blob = await self._request("GET", f"/git/blobs/{sha}")
        return base64.b64decode(blob["content"])

    async def async_commit_files(
        self,
        files: dict[str, str | None],
        message: str,
        author: Author,
        rendered: dict[str, RenderFile] | None = None,
    ) -> str | None:
        """Schreibt Dateien in einem Commit.

        `files` ordnet Pfade ihrem neuen Inhalt zu; `None` löscht die Datei.
        `rendered` enthält Dateien, deren Inhalt vom Stand im Repository abhängt;
        er wird bei jedem Versuch neu erzeugt.
        Unveränderte Dateien und Löschungen nicht vorhandener Dateien werden
        ausgelassen. Gibt die SHA des neuen Commits zurück oder `None`, wenn
        es nichts zu ändern gab. Bei einem Konflikt wird einmal mit frischem
        Stand wiederholt.
        """
        try:
            return await self._async_commit_once(files, message, author, rendered)
        except GitHubConflictError:
            _LOGGER.debug("Branch moved during commit, retrying once")
            return await self._async_commit_once(files, message, author, rendered)

    async def _async_commit_once(
        self,
        files: dict[str, str | None],
        message: str,
        author: Author,
        rendered: dict[str, RenderFile] | None,
    ) -> str | None:
        parent_sha, tree_sha, existing = await self.async_get_files()

        if rendered:
            deleted = {path for path, content in files.items() if content is None}
            paths = (existing.keys() | files.keys()) - deleted
            files = dict(files)
            for path, render in rendered.items():
                current = (
                    await self.async_read_blob(existing[path])
                    if path in existing
                    else None
                )
                files[path] = render(current, paths)

        entries: list[dict[str, Any]] = []
        for path, content in sorted(files.items()):
            if content is None:
                if path in existing:
                    entries.append(
                        {"path": path, "mode": FILE_MODE, "type": "blob", "sha": None}
                    )
            elif existing.get(path) != git_blob_sha(content):
                entries.append(
                    {
                        "path": path,
                        "mode": FILE_MODE,
                        "type": "blob",
                        "content": content,
                    }
                )
        if not entries:
            return None

        new_tree = await self._request(
            "POST", "/git/trees", {"base_tree": tree_sha, "tree": entries}
        )
        commit = await self._request(
            "POST",
            "/git/commits",
            {
                "message": message,
                "tree": new_tree["sha"],
                "parents": [parent_sha],
                "author": {"name": author.name, "email": author.email},
            },
        )
        await self._request(
            "PATCH",
            f"/git/refs/heads/{self.branch}",
            {"sha": commit["sha"], "force": False},
        )
        return commit["sha"]


async def _safe_json(resp: aiohttp.ClientResponse) -> dict[str, Any] | None:
    try:
        data = await resp.json(content_type=None)
    except aiohttp.ContentTypeError, ValueError:
        return None
    return data if isinstance(data, dict) else None
