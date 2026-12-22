# Tasks

## 1. Entscheiden

- [x] 1.1 Reine Entscheidungsfunktion nach D1 mit eigenem Modul; mit je einem Test pro Tabellenzeile verifizieren, dazu ohne gemeinsamen Stand, getrennte Änderungen an Inhalt und Metadaten sowie nur anders formatierte Dateien
- [x] 1.2 Gemeinsamen Stand je Dashboard im Zustand speichern und laden; mit Tests verifizieren: Neustart, Zustand aus 0.3.0 ohne das Feld, Aufräumen beim Entfernen der Integration

## 2. Abgleichen

- [x] 2.1 `github.py`: Commit nur auf dem geprüften Stand, Konflikt an den Aufrufer melden (D2); mit Tests verifizieren: gleichzeitiger Push auf dasselbe und auf ein anderes Dashboard, drei Fehlversuche, gekürzte Dateiliste
- [x] 2.2 Index nur für eigene Änderungen schreiben (D7); mit Tests verifizieren, dass ein fremder Titel erhalten bleibt
- [x] 2.3 Vorhandene Dashboards über Home Assistant ändern und löschen, einschließlich `lovelace`; gegen die echte Lovelace-Integration verifizieren: Inhalt, Titel, Icon entfernen, Sichtbarkeit, Admin-Beschränkung
- [x] 2.4 Abgleich in `sync.py` nach D1 bis D4; mit Tests verifizieren: Übernehmen ohne Rück-Commit und ohne Hinweis, Änderung während der Wartezeit, Abbruch vor dem Schreiben der Metadaten, ausgeschlossene und wieder angehakte Dashboards
- [x] 2.5 Gemeinsamer Abruf für normale und Server-Dashboards (D5); mit Tests verifizieren: eine Anfrage bei unverändertem Commit, Abgleich beim Laden, `sync_now` und „Beheben“ in beide Richtungen, GitHub nicht erreichbar, abgelehntes Token; bestehende Tests für Server-Dashboards bleiben grün

## 3. Nachfragen

- [x] 3.1 Konflikt-Eintrag mit Auswahl (D6); mit Tests verifizieren: beide Entscheidungen, Stand ändert sich vor der Auswahl, Konflikt löst sich von selbst, andere Dashboards laufen weiter, Neustart
- [x] 3.2 Eintrag für im Repository gelöschte Dashboards (D6); mit Tests verifizieren: hier löschen, behalten, Datei kehrt zurück, lokal gelöscht und im Repository geändert
- [x] 3.3 Fehlerhafte Dateien melden (D8); mit Tests verifizieren: Datei bleibt unverändert, Behebung, Konflikt ohne Auswahl „GitHub“

## 4. Texte und Dokumentation

- [x] 4.1 Texte in `strings.json`, `translations/en.json` und `translations/de.json`: umbenannte Auswahl, neue Einträge, angepasste Hinweise; mit `pytest tests/test_translations.py` verifizieren
- [x] 4.2 README überarbeiten: Abgleich in beide Richtungen, mehrere Instanzen einrichten, Konflikte, Löschen, Einschränkungen (Risiken), Sicherheit; alle Aussagen zur Einbahn-Sicherung ersetzen und gegen das Verhalten gegenlesen

## 5. Gesamtprüfung

- [x] 5.1 Gesamtablauf mit zwei Instanzen gegen dasselbe nachgebildete Repository testen: Änderung wandert von A nach B und zurück, danach entstehen keine weiteren Commits; gleichzeitige Änderung führt zum Konflikt und dessen Lösung erreicht beide
- [x] 5.2 Version 0.3.1 setzen (D9); `pytest`, `ruff check .` und `ruff format --check .` laufen ohne Fehler

## Workflow follow-up

- Vorabversion auf mindestens zwei Instanzen testen.
- Nach dem Archivieren und nach Freigabe 0.4.0 mit Release Notes veröffentlichen, Hinweis auf das Update aller Instanzen aufnehmen.
