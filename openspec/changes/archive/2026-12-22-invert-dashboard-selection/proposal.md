# Proposal

## Why

Die Optionen zeigen heute eine Liste „Diese Dashboards nicht sichern“, in der ein Haken *Ausschluss* bedeutet. Das ist eine doppelte Verneinung: Im Normalfall ist nichts angehakt, obwohl alles gesichert wird. Ein Haken soll stattdessen bedeuten: „Dieses Dashboard wird gesichert“.

## What Changes

- Die Auswahl in den Optionen wird umgedreht: Sie heißt „Diese Dashboards sichern“, und angehakte Dashboards werden gesichert.
- Standardmäßig sind alle Dashboards angehakt. Abwählen nimmt ein Dashboard von der Sicherung aus (Opt-out).
- Später angelegte Dashboards werden weiterhin automatisch gesichert und erscheinen angehakt.
- Bestehende Einstellungen bleiben erhalten: Bisher ausgeschlossene Dashboards erscheinen abgewählt, alle anderen angehakt.
- Texte (Deutsch, Englisch) und README werden angepasst.

**Nicht Teil dieser Änderung:**
- Das Sicherungsverhalten selbst. Insbesondere bleibt die Datei eines abgewählten Dashboards unverändert im Repository, und ein wieder angehaktes Dashboard wird wie bisher erst bei seiner nächsten Änderung oder über `dashboard_sync.sync_now` gesichert.
- Eine Dashboard-Auswahl schon bei der Ersteinrichtung.

## Capabilities

### New Capabilities
<!-- keine -->

### Modified Capabilities
- `dashboard-sync`: Die Optionen zeigen die zu sichernden statt der ausgeschlossenen Dashboards; standardmäßig sind alle ausgewählt.

## Impact

- **Code:** Options Flow (`config_flow.py`), neue Feldkonstante (`const.py`), `strings.json` und `translations/`. Die Sicherungslogik (`sync.py`) bleibt unverändert.
- **Gespeicherte Daten:** Format unverändert, keine Migration.
- **Tests und Doku:** `tests/test_config_flow.py`, `tests/test_translations.py`, README-Abschnitt „Optionen“.
