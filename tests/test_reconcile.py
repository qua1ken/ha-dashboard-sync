"""Entscheidungstabelle für den Abgleich (Change sync-dashboards-both-ways, D1)."""

from __future__ import annotations

import pytest

from custom_components.dashboard_sync.dashboards import Metadata
from custom_components.dashboard_sync.reconcile import (
    Action,
    Base,
    Decision,
    Kind,
    Local,
    Remote,
    decide,
    needs_config,
)

ALT, HIER, DORT = {"views": []}, {"views": [1]}, {"views": [2]}
M, M_HIER, M_DORT = Metadata("Alt"), Metadata("Hier"), Metadata("Dort")

# Datei von Hand formatiert: Blob-SHA und lokale Prüfsumme verschieden
BASE = Base("sha-alt", "lokal-alt", M)
L_ALT = Local("lokal-alt", ALT, M)
L_NEU = Local("lokal-neu", HIER, M)
R_ALT = Remote("sha-alt", M)
R_NEU = Remote("sha-neu", M, DORT)
R_KAPUTT = Remote("sha-neu", M, None, "kaputt")

NONE, PUSH, PULL = Action.NONE, Action.PUSH, Action.PULL


def sync(content: Action, meta: Action = NONE) -> Decision:
    return Decision(Kind.SYNC, content, meta)


@pytest.mark.parametrize(
    ("base", "local", "remote", "expected"),
    [
        # Tabelle in design.md D1
        (BASE, L_ALT, R_ALT, sync(NONE)),
        (BASE, L_NEU, R_ALT, sync(PUSH)),
        (BASE, L_ALT, R_NEU, sync(PULL)),
        (BASE, L_NEU, Remote("sha-neu", M, HIER), sync(NONE)),
        (BASE, L_NEU, Remote("lokal-neu", M), sync(NONE)),
        (BASE, L_NEU, R_NEU, Decision(Kind.CONFLICT)),
        (BASE, None, R_ALT, Decision(Kind.LOCAL_DELETED)),
        (BASE, None, R_NEU, Decision(Kind.FORGET)),
        (BASE, None, Remote("sha-alt", M_DORT), Decision(Kind.FORGET)),
        (BASE, L_ALT, None, Decision(Kind.REMOTE_DELETED)),
        (BASE, L_NEU, None, Decision(Kind.REMOTE_DELETED)),
        (BASE, None, None, Decision(Kind.FORGET)),
        # Ohne gemeinsamen Stand
        (None, L_NEU, None, sync(PUSH, PUSH)),
        (None, None, R_NEU, Decision(Kind.NOTHING)),
        (None, L_NEU, Remote("lokal-neu", M), sync(NONE)),
        (None, L_NEU, Remote("x", M, HIER), sync(NONE)),
        (None, L_NEU, R_NEU, Decision(Kind.CONFLICT)),
        (None, L_NEU, Remote("lokal-neu", M_DORT), Decision(Kind.CONFLICT)),
        # Inhalt und Metadaten getrennt
        (BASE, Local("lokal-alt", ALT, M_HIER), R_NEU, sync(PULL, PUSH)),
        (BASE, L_NEU, Remote("sha-alt", M_DORT), sync(PUSH, PULL)),
        (
            BASE,
            Local("lokal-alt", ALT, M_HIER),
            Remote("sha-alt", M_DORT),
            Decision(Kind.CONFLICT),
        ),
        (BASE, L_ALT, Remote("sha-alt", None), sync(NONE, PUSH)),
        # Nur die Formatierung der Datei geändert
        (BASE, L_ALT, Remote("sha-neu", M, ALT), sync(NONE)),
        # Fehlerhafte Datei
        (BASE, L_ALT, R_KAPUTT, Decision(Kind.INVALID)),
        (BASE, L_NEU, R_KAPUTT, Decision(Kind.CONFLICT)),
        (BASE, Local("lokal-alt", ALT, M_HIER), R_KAPUTT, Decision(Kind.CONFLICT)),
        (None, L_NEU, R_KAPUTT, Decision(Kind.CONFLICT)),
        # Dashboard ohne Inhalt
        (None, Local("", None, M), None, Decision(Kind.NOTHING)),
        (BASE, Local("", None, M), R_ALT, sync(PUSH)),
        (Base("sha-alt", "", M), Local("", None, M), R_ALT, sync(NONE)),
        # Gemeinsame Metadaten unbekannt
        (Base("sha-alt", "lokal-alt", None), L_ALT, R_ALT, sync(NONE)),
        (
            Base("sha-alt", "lokal-alt", None),
            L_ALT,
            Remote("sha-alt", M_DORT),
            sync(NONE, PULL),
        ),
    ],
)
def test_decide(
    base: Base | None, local: Local | None, remote: Remote | None, expected: Decision
) -> None:
    assert decide(base, local, remote) == expected


def test_needs_config() -> None:
    assert not needs_config(BASE, L_ALT, "sha-alt")
    assert not needs_config(BASE, L_NEU, "lokal-neu")
    assert not needs_config(BASE, None, "sha-neu")
    assert needs_config(BASE, L_ALT, "sha-neu")
    assert needs_config(None, L_ALT, "sha-alt")
