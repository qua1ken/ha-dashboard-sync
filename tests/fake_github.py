"""In-Memory-Nachbildung der benötigten GitHub-API für Tests."""

from __future__ import annotations

import base64
from collections.abc import Callable
from dataclasses import dataclass, field
import hashlib
from http import HTTPStatus
import itertools
import re
from typing import Any

from aiohttp import ClientError
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)
from yarl import URL

from custom_components.dashboard_sync.github import git_blob_sha

REPO = "owner/dashboards"
BRANCH = "main"
API_PATTERN = re.compile(r"^https://api\.github\.com/")


@dataclass
class FakeCommit:
    """Ein gespeicherter Commit."""

    sha: str
    tree: str
    parents: list[str]
    message: str
    author: dict[str, str]


@dataclass
class FakeGitHub:
    """Hält Repository-Zustand und beantwortet API-Anfragen."""

    repository: str = REPO
    branch: str = BRANCH
    token: str = "good-token"
    can_push: bool = True
    exists: bool = True
    reachable: bool = True
    truncated: bool = False
    # Fehler-Injektion: (Methode, Pfad-Regex) -> HTTP-Status
    failures: dict[tuple[str, str], int] = field(default_factory=dict)
    # Wird vor dem Ref-Update aufgerufen (z. B. um einen parallelen Push zu simulieren)
    before_ref_update: Callable[[FakeGitHub], None] | None = None

    trees: dict[str, dict[str, str]] = field(default_factory=dict)
    commits: dict[str, FakeCommit] = field(default_factory=dict)
    refs: dict[str, str] = field(default_factory=dict)
    _ids: itertools.count = field(default_factory=lambda: itertools.count(1))

    def __post_init__(self) -> None:
        self.push_commit({"README.md": "# Dashboards\n"}, "Initial commit")

    # --- Zustand -----------------------------------------------------------

    def _new_sha(self, prefix: str) -> str:
        return hashlib.sha1(f"{prefix}{next(self._ids)}".encode()).hexdigest()

    def _store_tree(self, files: dict[str, str]) -> str:
        sha = self._new_sha("tree")
        self.trees[sha] = dict(files)
        return sha

    def push_commit(
        self, files: dict[str, str], message: str, author: str = "Someone"
    ) -> str:
        """Simuliert einen Push von außen, der den ganzen Inhalt ersetzt."""
        parent = self.refs.get(self.branch)
        sha = self._new_sha("commit")
        self.commits[sha] = FakeCommit(
            sha,
            self._store_tree(files),
            [parent] if parent else [],
            message,
            {"name": author, "email": "x@example.com"},
        )
        self.refs[self.branch] = sha
        return sha

    @property
    def head(self) -> FakeCommit:
        """Aktueller Commit des Branches."""
        return self.commits[self.refs[self.branch]]

    @property
    def files(self) -> dict[str, str]:
        """Dateien im aktuellen Stand des Branches."""
        return self.trees[self.head.tree]

    @property
    def commit_count(self) -> int:
        """Anzahl Commits auf dem Branch."""
        count, commit = 0, self.head
        while True:
            count += 1
            if not commit.parents:
                return count
            commit = self.commits[commit.parents[0]]

    # --- HTTP --------------------------------------------------------------

    def register(self, aioclient_mock: AiohttpClientMocker) -> None:
        """Hängt sich an alle Anfragen an api.github.com."""
        for method in ("GET", "POST", "PATCH"):
            aioclient_mock.request(method, API_PATTERN, side_effect=self._handle)

    async def _handle(self, method: str, url: URL, data: Any) -> Any:
        if not self.reachable:
            return AiohttpClientMockResponse(method, url, exc=ClientError("offline"))
        path = url.path
        for (fail_method, pattern), status in self.failures.items():
            if fail_method == method.upper() and re.search(pattern, path):
                return self._resp(method, url, status, {"message": "injected"})

        prefix = f"/repos/{self.repository}"
        if not self.exists or not path.startswith(prefix):
            return self._resp(
                method, url, HTTPStatus.NOT_FOUND, {"message": "Not Found"}
            )
        sub = path[len(prefix) :]
        method = method.upper()

        if method == "GET" and sub == "":
            return self._resp(
                method, url, 200, {"permissions": {"push": self.can_push}}
            )

        if method == "GET" and (m := re.fullmatch(r"/git/ref/heads/(.+)", sub)):
            if m[1] not in self.refs:
                return self._resp(method, url, 404, {"message": "Not Found"})
            return self._resp(method, url, 200, {"object": {"sha": self.refs[m[1]]}})

        if method == "GET" and (m := re.fullmatch(r"/git/commits/(\w+)", sub)):
            return self._resp(
                method, url, 200, {"tree": {"sha": self.commits[m[1]].tree}}
            )

        if method == "GET" and (m := re.fullmatch(r"/git/trees/(\w+)", sub)):
            tree = [
                {"path": p, "type": "blob", "sha": git_blob_sha(c), "mode": "100644"}
                for p, c in sorted(self.trees[m[1]].items())
            ]
            return self._resp(
                method, url, 200, {"tree": tree, "truncated": self.truncated}
            )

        if method == "GET" and (m := re.fullmatch(r"/git/blobs/(\w+)", sub)):
            for files in self.trees.values():
                for content in files.values():
                    if git_blob_sha(content) == m[1]:
                        encoded = base64.encodebytes(content.encode()).decode()
                        return self._resp(
                            method, url, 200, {"content": encoded, "encoding": "base64"}
                        )
            return self._resp(method, url, 404, {"message": "Not Found"})

        if method == "POST" and sub == "/git/trees":
            files = dict(self.trees[data["base_tree"]])
            for entry in data["tree"]:
                if "content" in entry:
                    files[entry["path"]] = entry["content"]
                elif entry.get("sha") is None:
                    files.pop(entry["path"], None)
            return self._resp(method, url, 201, {"sha": self._store_tree(files)})

        if method == "POST" and sub == "/git/commits":
            sha = self._new_sha("commit")
            self.commits[sha] = FakeCommit(
                sha, data["tree"], data["parents"], data["message"], data["author"]
            )
            return self._resp(method, url, 201, {"sha": sha})

        if method == "PATCH" and (m := re.fullmatch(r"/git/refs/heads/(.+)", sub)):
            if self.before_ref_update:
                hook, self.before_ref_update = self.before_ref_update, None
                hook(self)
            new = self.commits[data["sha"]]
            if not data.get("force") and new.parents != [self.refs[m[1]]]:
                return self._resp(
                    method, url, 422, {"message": "Update is not a fast forward"}
                )
            self.refs[m[1]] = data["sha"]
            return self._resp(method, url, 200, {"object": {"sha": data["sha"]}})

        raise AssertionError(f"Unexpected request {method} {path}")

    @staticmethod
    def _resp(method: str, url: URL, status: int, payload: Any) -> Any:
        return AiohttpClientMockResponse(method, url, status=status, json=payload)
