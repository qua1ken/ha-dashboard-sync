# Proposal

## Why

Dashboards, die im Home-Assistant-UI bearbeitet werden, liegen nur als JSON in `.storage/` und haben keine Versionsgeschichte: Ein versehentliches Überschreiben oder Löschen lässt sich nur über ein vollständiges HA-Backup rückgängig machen, und Änderungen sind nicht nachvollziehbar. Eine automatische Sicherung in ein GitHub-Repository liefert Historie, Diffs und eine externe Kopie, ohne dass man daran denken muss.

## What Changes

- Neue Custom Integration für Home Assistant (installierbar über HACS), die UI-verwaltete Dashboards automatisch in ein GitHub-Repository sichert (Richtung nur HA → GitHub).
- Jede gespeicherte Dashboard-Änderung erzeugt in HA einen Reparatur-Eintrag „Sync ausstehend“; nach einer einstellbaren Ruhezeit (Standard 5 Minuten, wird bei weiteren Änderungen neu gestartet) werden alle ausstehenden Änderungen in **einem** Commit übertragen.
- Der Reparatur-Eintrag bietet „Beheben“ an, um sofort zu synchronisieren. Schlägt ein Sync fehl, wird stattdessen ein Reparatur-Eintrag „Sync fehlgeschlagen“ angezeigt.
- Dashboards werden als YAML gespeichert (eine Datei pro Dashboard) plus eine Übersicht aller Dashboards (`dashboards.yaml`).
- Konfiguration über das HA-UI: Repository, Branch, Token, Ruhezeit und eine Ausschlussliste. Alle Dashboards werden gesichert, außer den ausgeschlossenen; neu angelegte Dashboards sind automatisch eingeschlossen.
- Wird ein Dashboard in HA gelöscht, wird seine Datei im Repository entfernt. Wird ein Dashboard nur ausgeschlossen, bleibt seine Datei unverändert im Repository liegen.

**Nicht Teil dieser Änderung:**
- Wiederherstellen oder Ausrollen von Dashboards aus GitHub nach HA (folgt als eigener Change).
- Sicherung anderer Konfiguration (Automationen, Skripte, Szenen usw.).
- Dashboards im YAML-Modus (diese sind bereits Dateien und lösen kein Speicher-Event aus).

## Capabilities

### New Capabilities
- `dashboard-sync`: Automatische, einseitige Sicherung UI-verwalteter Home-Assistant-Dashboards in ein GitHub-Repository, inklusive Ausstehend-/Fehler-Hinweisen als Reparatur-Einträge und Auswahl der zu sichernden Dashboards.

### Modified Capabilities
<!-- keine -->

## Impact

- **Neuer Code:** Custom Integration (Python) im Format einer HACS-Integration (`custom_components/<domain>/`), inkl. Config Flow, Options Flow und Übersetzungen (de, en).
- **Home Assistant:** Nutzt das Event `lovelace_updated`, die Dashboard-Daten aus dem Lovelace-Storage und die Issue Registry (Reparaturen). Kein Eingriff in bestehende Dashboards; nur lesender Zugriff.
- **Externe Abhängigkeit:** GitHub REST API (Git-Data-Endpunkte) über HTTPS; benötigt ein Fine-grained Personal Access Token mit `Contents: Read & Write` auf das Ziel-Repository. Keine `git`-Installation auf dem HA-Host nötig.
- **Sicherheit:** Das Token wird im Config Entry von HA gespeichert. Dashboards können interne Informationen enthalten; empfohlen ist ein privates Repository.
