# Tasks

## 1. Repository lesen und Index erhalten

- [x] 1.1 GitHub-Client um das Lesen von Dateiinhalten (`GET /git/blobs/{sha}`) erweitern und `tests/fake_github.py` um diesen Endpunkt ergänzen; mit Tests in `tests/test_github.py` für Umlaute und Fehlerfälle verifizieren
- [x] 1.2 Einlesen von `dashboards.yaml` und Zusammenführen des Index nach D7 implementieren; mit Tests verifizieren: Eintrag eines nur im Repository vorhandenen und eines ausgeschlossenen Dashboards bleibt, Eintrag eines gelöschten Dashboards verschwindet, unlesbarer Index, Konflikt mit Wiederholung, kein leerer Commit
- [x] 1.3 Wartezeit nach dem Neuladen (D6) umsetzen; mit einem Test verifizieren, dass eine Sicherung direkt nach dem Neuladen wartet und die Datei eines neu angelegten Dashboards nicht löscht

## 2. Dashboards anlegen

- [x] 2.1 `importer.py`: Kandidaten nach D4 ermitteln; mit Tests verifizieren: nur im Repository, ohne Metadaten, in HA vorhanden, YAML-Dashboard, belegter Pfad, ungültiger Dateiname, `lovelace` vorhanden und nicht vorhanden
- [x] 2.2 `importer.py`: Dateien prüfen und über die WebSocket-Befehle anlegen (D2, D3, D5); mit Tests gegen die echte Lovelace-Integration verifizieren: Inhalt und Metadaten, Pfad ohne Bindestrich, Standard-Dashboard, belegter Pfad ohne Überschreiben, ungültiges YAML legt nichts an, fehlender Befehl und Zeitlimit ergeben einen Fehler

- [x] 2.3 Zustand um `imported` und `import_unconfirmed` erweitern (D8); mit Tests verifizieren: alter Zustand ohne die Listen, Neustart, Entfernen nach Löschen (eingeschlossen und ausgeschlossen)
- [x] 2.4 Reparatur-Eintrag `import_notice` mit Bestätigungsablauf in `repairs.py` (D8); mit Tests verifizieren: erscheint mit Namen, sammelt mehrere Dashboards, übersteht Neustart, verschwindet nach Bestätigung, hält die Sicherung nicht auf, wird beim Entfernen der Integration gelöscht

## 3. Optionen, Texte und Dokumentation

- [x] 3.1 Options Flow um `add_dashboards` erweitern (D1, D4, D5); mit Tests verifizieren: Feld erscheint nur bei Kandidaten und ohne Haken, Hinzufügen, GitHub nicht erreichbar und Speichern trotzdem möglich, Fehler mit erhaltenen Eingaben, hinzugefügtes Dashboard erscheint danach angehakt und mit „· GitHub“ gekennzeichnet, andere ohne Kennzeichnung
- [x] 3.2 Texte in `strings.json`, `translations/en.json` und `translations/de.json` ergänzen (Feld, Hilfetext mit Hinweis auf Karten und Entitäten, Erklärung von „· GitHub“, Fehler, Reparatur-Eintrag); mit `pytest tests/test_translations.py` verifizieren, dass alle neuen Schlüssel geprüft werden
- [x] 3.3 README anpassen (Einleitung „nur in eine Richtung“, Optionen, Kennzeichnung und Hinweis, Wiederherstellung nach Neuinstallation, Grenzen) und gegen das umgesetzte Verhalten gegenlesen

## 4. Gesamtprüfung

- [x] 4.1 Gesamtablauf testen: Dashboard aus dem Repository hinzufügen, ohne Bestätigung des Hinweises ändern, Ruhezeit abwarten, Commit enthält die Änderung und den vollständigen Index
- [x] 4.2 Version in `manifest.json` und `pyproject.toml` auf 0.2.1 setzen (D9); `pytest`, `ruff check .` und `ruff format --check .` laufen ohne Fehler

## Workflow follow-up

- Umsetzung in Home Assistant testen (Vorabversion 0.2.x).
- Beim Archivieren den Zweck (Purpose) der Spec `dashboard-sync` um das Hinzufügen aus dem Repository ergänzen.
- Nach dem Archivieren die Version auf 0.3.0 setzen und pushen; das löst das Release aus.
