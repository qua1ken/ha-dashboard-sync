"""Stand des Repositorys zu einem bestimmten Commit."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .export import INDEX_PATH, parse_index
from .github import GitHubClient, Tree


@dataclass(frozen=True, slots=True)
class RepositoryState:
    """Dateien und Index eines Commits."""

    tree: Tree
    index: dict[str, dict[str, Any]]

    @property
    def files(self) -> dict[str, str]:
        """Blob-SHA je Pfad."""
        return self.tree.files


async def async_load_repository(
    client: GitHubClient, commit: str | None = None
) -> RepositoryState:
    """Lädt Dateiliste und Index, ohne Angabe zum neuesten Commit."""
    tree = await client.async_get_tree(commit)
    index = (
        parse_index(await client.async_read_blob(tree.files[INDEX_PATH]))
        if INDEX_PATH in tree.files
        else {}
    )
    return RepositoryState(tree, index)
