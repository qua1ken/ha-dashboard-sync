"""Konstanten für Dashboard Sync."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "dashboard_sync"

CONF_REPOSITORY: Final = "repository"
CONF_BRANCH: Final = "branch"
CONF_TOKEN: Final = "token"
CONF_EXCLUDED: Final = "excluded_dashboards"
# Nur Formularfeld im Options Flow; gespeichert wird CONF_EXCLUDED
CONF_INCLUDED: Final = "included_dashboards"
# Nur Formularfeld: Dashboards, die aus dem Repository angelegt werden sollen
CONF_ADD: Final = "add_dashboards"
# Aktive Server-Dashboards (url_path-Liste); fehlt, wenn keine aktiv sind
CONF_SERVER: Final = "server_dashboards"
CONF_QUIET_PERIOD: Final = "quiet_period"

DEFAULT_BRANCH: Final = "main"
DEFAULT_QUIET_PERIOD: Final = 5  # Minuten
MIN_QUIET_PERIOD: Final = 1
MAX_QUIET_PERIOD: Final = 1440

# url_path, unter dem das Standard-Dashboard geführt wird
DEFAULT_DASHBOARD: Final = "lovelace"

ISSUE_SYNC_PENDING: Final = "sync_pending"
ISSUE_SYNC_FAILED: Final = "sync_failed"
ISSUE_IMPORT_NOTICE: Final = "import_notice"
ISSUE_DASHBOARD_INVALID: Final = "dashboard_invalid"
ISSUE_RESERVED_SUFFIX: Final = "reserved_suffix"
# Je Dashboard ein Eintrag, der url_path folgt
ISSUE_CONFLICT: Final = "conflict_"
ISSUE_DELETED: Final = "deleted_"

# Dashboards mit dieser Endung werden nur im Repository gepflegt
SERVER_SUFFIX: Final = "-srv"

SERVICE_SYNC_NOW: Final = "sync_now"

DEFAULT_AUTHOR: Final = "Home Assistant"
