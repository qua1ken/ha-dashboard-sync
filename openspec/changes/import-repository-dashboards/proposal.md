# Proposal

## Why

Dashboard Sync überträgt bisher nur von Home Assistant nach GitHub. Dashboards, die nur im Repository liegen (nach einer Neuinstallation, nach dem Löschen in HA, von einer anderen Instanz oder von Hand angelegt), lassen sich nur mühsam über den Raw-Editor zurückholen. Sie sollen in den Optionen sichtbar sein und sich per Haken in Home Assistant anlegen lassen.

## What Changes

- Die Optionen erhalten eine zweite Auswahl „Aus dem Repository hinzufügen“. Sie listet Dashboards, die im Repository liegen, in Home Assistant aber fehlen. Standardmäßig ist nichts angehakt; gibt es keine solchen Dashboards, entfällt das Feld.
- Beim Speichern werden die angehakten Dashboards mit Inhalt und Metadaten (Titel, Icon, Sidebar, Admin-only) in Home Assistant angelegt, ohne Neustart. Danach werden sie wie alle anderen gesichert und erscheinen unter „Diese Dashboards sichern“ angehakt.
- Hinzugefügte Dashboards bleiben in „Diese Dashboards sichern“ als aus GitHub stammend erkennbar.
- Nach dem Hinzufügen weist ein bestätigbarer Reparatur-Eintrag darauf hin, dass Änderungen an diesen Dashboards zurück nach GitHub gesichert werden. Die Sicherung wartet nicht auf die Bestätigung.
- Bestehende Dashboards werden dabei nie überschrieben.
- Ist GitHub nicht erreichbar, bleiben die übrigen Optionen bedienbar.
- `dashboards.yaml` behält die Einträge von Dashboards, deren Datei im Repository liegt, die aber gerade nicht gesichert werden. Heute streicht jede Sicherung diese Einträge; Titel und Icon gingen verloren, bevor man das Dashboard zurückholen kann (z. B. durch die erste Sicherung nach einer Neuinstallation).

**Nicht Teil dieser Änderung:**
- Dashboards, die in Home Assistant bereits existieren, aus dem Repository aktualisieren oder auf einen älteren Stand zurücksetzen.
- Automatisches Übernehmen neuer Dateien aus dem Repository ohne Haken.
- Benutzerdefinierte Karten (Ressourcen) und Entitäten, die ein Dashboard voraussetzt.

## Capabilities

### New Capabilities
<!-- keine -->

### Modified Capabilities
- `dashboard-sync`: Dashboards, die nur im Repository liegen, werden in den Optionen angeboten, auf Wunsch in Home Assistant angelegt und als solche gekennzeichnet, mit bestätigbarem Hinweis auf die Rücksicherung; `dashboards.yaml` behält die Metadaten nicht gesicherter Dashboards.

## Impact

- **Code:** Options Flow, neues Modul zum Anlegen von Dashboards, GitHub-Client (Dateiinhalte lesen), Index-Erzeugung und Sicherungsablauf, gespeicherter Zustand, Reparatur-Einträge, Texte (de, en), README.
- **Home Assistant:** Die Integration schreibt erstmals Dashboards. Sie nutzt dafür dieselben internen Befehle wie die Oberfläche, weil es keine offizielle Python-Schnittstelle gibt.
- **GitHub:** Beim Öffnen der Optionen wird das Repository gelesen. Das Token braucht keine weiteren Rechte.
- **Abhängigkeit:** Baut auf dem Change `invert-dashboard-selection` auf (umgesetzt und archiviert).
