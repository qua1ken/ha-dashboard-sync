# Proposal

## Why

Bearbeitbare Dashboards werden bisher nur von Home Assistant nach GitHub gesichert. Teilen sich mehrere Home-Assistant-Instanzen ein Repository, kommt eine Änderung auf den anderen Instanzen nicht an, und deren nächste Sicherung überschreibt sie. Dashboards sollen auf allen Instanzen gleich bleiben, egal wo sie geändert werden.

## What Changes

- **BREAKING:** Angehakte Dashboards werden in beide Richtungen abgeglichen. Änderungen im Repository, von einer anderen Instanz oder direkt auf GitHub, werden spätestens alle 5 Minuten übernommen (Inhalt, Titel, Icon, Sidebar-Sichtbarkeit, Admin-Beschränkung). Bisher war Home Assistant maßgeblich.
- Die Integration merkt sich je Dashboard den letzten gemeinsamen Stand und erkennt daran, welche Seite geändert wurde. Eine Sicherung überschreibt keine fremden Änderungen mehr.
- Wurde ein Dashboard auf beiden Seiten geändert, pausiert nur dieses Dashboard. Ein Reparatur-Eintrag lässt den Nutzer zwischen der Fassung aus Home Assistant und der aus GitHub wählen.
- Wird ein Dashboard im Repository gelöscht, fragt ein Reparatur-Eintrag, ob es auch hier gelöscht oder behalten und wieder gesichert werden soll.
- Wird ein Dashboard hier gelöscht, das im Repository inzwischen geändert wurde, bleibt die Datei erhalten.
- Erstmaliger Abgleich ohne gemeinsamen Stand (neue Einrichtung, Update): Unterschiede gelten als Konflikt, statt dass Home Assistant gewinnt.
- Die Auswahl „Diese Dashboards sichern“ heißt „Diese Dashboards synchronisieren“.
- Neue Dashboards anderer Instanzen werden weiterhin unter „Aus dem Repository hinzufügen“ angeboten und nicht automatisch angelegt.

Nicht enthalten: Zusammenführen einzelner Karten bei Konflikten, sofortige Übertragung ohne Abfrageintervall, Änderungen an Server-Dashboards (`-srv`), eine Option für die alte Einbahn-Sicherung.

## Capabilities

### New Capabilities

Keine.

### Modified Capabilities

- `dashboard-sync`: Abgleich in beide Richtungen, Konflikte, Löschungen im Repository; geänderte Regeln für Auswahl, Löschen, Commit und Index.

## Impact

- Code: `sync.py` (Abgleich statt reiner Sicherung), neues Modul für die Entscheidung je Dashboard, `github.py` (Commit nur auf dem geprüften Stand), `export.py` (Index), `importer.py` (vorhandene Dashboards ändern und löschen), `server.py` (gemeinsamer Abruf), `repairs.py`, `config_flow.py`, Texte, README.
- Gespeicherter Zustand: `dashboard_sync.state` erhält den gemeinsamen Stand je Dashboard.
- Interne Schnittstellen von Home Assistant: zusätzlich `lovelace/dashboards/update` und `lovelace/dashboards/delete`.
- Betrieb: Alle Instanzen eines Repositorys müssen aktualisiert werden, weil ältere Versionen fremde Änderungen weiterhin überschreiben.
- Sicherheit: Wer in das Repository schreiben darf, kann jetzt auch angehakte normale Dashboards in Home Assistant ändern.
