# Tasks

## 1. Sicherung gegen Server-Dashboards absichern

- [x] 1.1 `is_server_dashboard` (D1) einführen und Server-Pfade in `sync.py` nach D6 ausnehmen (Vormerken, gespeicherter Zustand, vollständige Sicherung, Index, letzte Sperre vor dem Commit); mit Tests verifizieren: UI-Dashboard mit Suffix speichern und löschen, altes `pending` mit Server-Pfad, `lovelace_updated` für einen Server-Pfad; Datei mit Kommentaren bleibt jeweils Byte für Byte gleich, Index-Eintrag bleibt
- [x] 1.2 Server-Dashboards aus „Diese Dashboards sichern“ und „Aus dem Repository hinzufügen“ ausnehmen; mit Tests verifizieren, auch für `garten-srv-alt` als normales Dashboard

## 2. Bereitstellen und aktualisieren

- [x] 2.1 `server.py`: schreibgeschützte Dashboard-Klasse sowie Bereitstellen, Aktualisieren und Entfernen (D2); mit Tests gegen die echte Lovelace-Integration verifizieren: Inhalt und Metadaten, Speichern, Umbenennen und Löschen abgelehnt, belegter Pfad bleibt unverändert, Entladen entfernt die Seite
- [x] 2.2 Letzten gültigen Stand speichern und beim Laden bereitstellen (D5); mit Tests verifizieren: Neustart ohne GitHub, Aufräumen beim Abwählen und beim Entfernen der Integration
- [x] 2.3 Abruf nach D4 implementieren und an `sync_now` anbinden; mit Tests verifizieren: Inhalt und Metadaten geändert, unveränderter Commit braucht nur eine Anfrage, nur geänderte Dateien werden geladen, Datei gelöscht und zurückgekehrt, unvollständige Dateiliste, kein Abruf ohne aktive Dashboards
- [x] 2.4 Fehlerbehandlung und Reparatur-Einträge `server_dashboard_invalid` und `reserved_suffix` (D7); mit Tests verifizieren: ungültiges YAML, `!secret`, Behebung, GitHub nicht erreichbar, abgelehntes Token, Suffix-Hinweis erscheint und verschwindet, Aufräumen beim Entfernen der Integration

## 3. Optionen, Texte und Dokumentation

- [x] 3.1 Options Flow um `server_dashboards` erweitern (D3); mit Tests verifizieren: Feld nur bei Bedarf, neue nicht angehakt, aktivieren, abwählen, GitHub nicht erreichbar, ungültige Datei und belegter Pfad mit erhaltenen Eingaben
- [x] 3.2 Texte in `strings.json`, `translations/en.json` und `translations/de.json` ergänzen; mit `pytest tests/test_translations.py` verifizieren, dass alle neuen Schlüssel geprüft werden
- [x] 3.3 README ergänzen: Vergleich normale und Server-Dashboards, Verhalten von Kommentaren in beiden Fällen, Einrichtung, Einschränkungen (D7, Risiken); gegen das umgesetzte Verhalten gegenlesen

## 4. Gesamtprüfung

- [x] 4.1 Gesamtablauf testen: Server-Dashboard mit Kommentaren aktivieren, im Repository ändern, Abruf abwarten, gleichzeitig ein normales Dashboard sichern; Server-Datei bleibt unverändert, beide Stände stimmen
- [x] 4.2 Version auf 0.2.2 setzen (D8); `pytest`, `ruff check .` und `ruff format --check .` laufen ohne Fehler

## Workflow follow-up

- In Home Assistant testen (Vorabversion), dabei prüfen, dass die Oberfläche das Bearbeiten eines Server-Dashboards verständlich ablehnt.
- Nach dem Archivieren nach Freigabe 0.3.0 setzen und pushen.
