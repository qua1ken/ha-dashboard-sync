"""Entscheidet je Dashboard, welche Seite übernommen wird.

Drei-Wege-Vergleich mit dem letzten gemeinsamen Stand (Change
sync-dashboards-both-ways, D1). Bewusst ohne Zugriff auf Home Assistant oder
GitHub.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import Any

from .dashboards import Metadata


class Action(Enum):
    """Was mit Inhalt oder Metadaten geschieht."""

    NONE = auto()
    PUSH = auto()  # ins Repository schreiben
    PULL = auto()  # in Home Assistant übernehmen


class Kind(Enum):
    """Ergebnis für ein Dashboard."""

    NOTHING = auto()  # gehört nicht zum Abgleich
    SYNC = auto()  # siehe Decision.content und Decision.meta
    CONFLICT = auto()  # beide Seiten geändert
    REMOTE_DELETED = auto()  # im Repository gelöscht, nachfragen
    LOCAL_DELETED = auto()  # hier gelöscht, Datei entfernen
    FORGET = auto()  # nur den gemeinsamen Stand vergessen
    INVALID = auto()  # Datei geändert, aber nicht lesbar


@dataclass(frozen=True, slots=True)
class Base:
    """Letzter gemeinsamer Stand.

    Zwei Prüfsummen, weil von Hand bearbeitete Dateien anders formatiert sind
    als die, die aus der lokalen Konfiguration entstehen.
    """

    remote: str  # Blob-SHA der Datei
    local: str  # Blob-SHA der aus der lokalen Konfiguration erzeugten Datei
    meta: Metadata | None  # None: unbekannt


@dataclass(frozen=True, slots=True)
class Local:
    """Stand in Home Assistant."""

    digest: str  # leer, solange das Dashboard keinen Inhalt hat
    config: dict[str, Any] | None
    meta: Metadata


@dataclass(frozen=True, slots=True)
class Remote:
    """Stand im Repository."""

    sha: str
    meta: Metadata | None  # None: kein Eintrag in dashboards.yaml
    config: dict[str, Any] | None = None  # nur geladen, wenn needs_config
    error: str | None = None  # Datei ist kein gültiges Dashboard


@dataclass(frozen=True, slots=True)
class Decision:
    """Ergebnis für ein Dashboard."""

    kind: Kind
    content: Action = Action.NONE
    meta: Action = Action.NONE


def needs_config(base: Base | None, local: Local | None, sha: str) -> bool:
    """Ob der Inhalt der Datei für die Entscheidung geladen werden muss."""
    if local is None or sha == local.digest:
        return False
    return base is None or sha != base.remote


def decide(base: Base | None, local: Local | None, remote: Remote | None) -> Decision:
    """Entscheidung nach der Tabelle in design.md D1."""
    if local is None:
        if base is None:
            return Decision(Kind.NOTHING)
        if remote is None or _remote_changed(base, remote):
            return Decision(Kind.FORGET)
        return Decision(Kind.LOCAL_DELETED)

    if remote is None:
        if base is not None:
            return Decision(Kind.REMOTE_DELETED)
        if local.config is None:
            return Decision(Kind.NOTHING)
        return Decision(Kind.SYNC, Action.PUSH, Action.PUSH)

    content = _content(base, local, remote)
    meta = _meta(base, local, remote)
    if remote.error is not None:
        # Hier unverändert: abwarten, bis die Datei korrigiert ist
        if content is Action.PULL and meta in (Action.NONE, Action.PULL):
            return Decision(Kind.INVALID)
        return Decision(Kind.CONFLICT)
    if content is None or meta is None:
        return Decision(Kind.CONFLICT)
    return Decision(Kind.SYNC, content, meta)


def _remote_changed(base: Base, remote: Remote) -> bool:
    return remote.sha != base.remote or (
        None not in (remote.meta, base.meta) and remote.meta != base.meta
    )


def _content(base: Base | None, local: Local, remote: Remote) -> Action | None:
    """Aktion für den Inhalt, `None` bei einem Konflikt."""
    if remote.sha == local.digest or (
        remote.config is not None and remote.config == local.config
    ):
        return Action.NONE
    if base is None:
        return None
    return _direction(local.digest != base.local, remote.sha != base.remote)


def _meta(base: Base | None, local: Local, remote: Remote) -> Action | None:
    """Aktion für die Metadaten, `None` bei einem Konflikt."""
    if remote.meta is None:
        return Action.PUSH
    if remote.meta == local.meta:
        return Action.NONE
    if base is None:
        return None
    if base.meta is None:
        return Action.PULL
    return _direction(local.meta != base.meta, remote.meta != base.meta)


def _direction(local_changed: bool, remote_changed: bool) -> Action | None:
    if local_changed and remote_changed:
        return None
    if local_changed:
        return Action.PUSH
    return Action.PULL if remote_changed else Action.NONE
