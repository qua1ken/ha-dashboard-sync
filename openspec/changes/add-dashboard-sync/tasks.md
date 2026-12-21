# Tasks

## 1. Projektgerüst

- [x] 1.1 HACS-Repository-Struktur anlegen (`custom_components/dashboard_sync/` mit `__init__.py`, `manifest.json`, `const.py`, `strings.json`, `translations/de.json`, `translations/en.json`; im Root `hacs.json`, `README.md`) und prüfen, dass `manifest.json` und `hacs.json` gültiges JSON mit Domain, Version und Mindest-HA-Version sind
- [x] 1.2 Testumgebung mit `pytest-homeassistant-custom-component` einrichten (`requirements_test.txt`, `pyproject.toml`/`setup.cfg`, `tests/conftest.py`) und prüfen, dass ein leerer Testlauf mit `pytest` grün ist

## 2. GitHub-Client

- [x] 2.1 Client auf Basis der HA-aiohttp-Session implementieren: Repository und Branch prüfen, Ref/Commit/Tree lesen, Tree mit `base_tree` erzeugen (inkl. Löschungen per `sha: null`), Commit erzeugen, Ref ohne `force` aktualisieren; mit Unit-Tests gegen gemockte HTTP-Antworten verifizieren
- [x] 2.2 Fehler klassifizieren (Token ungültig, Repository/Branch nicht gefunden, nicht erreichbar, non-fast-forward) und bei non-fast-forward einmal mit frischem Basis-Commit wiederholen; mit Tests für jede Fehlerklasse verifizieren
- [x] 2.3 Lokale Git-Blob-SHA-Berechnung implementieren und mit einem Test gegen eine bekannte SHA (z. B. aus `git hash-object`) verifizieren

## 3. Dashboard-Daten lesen und exportieren

- [x] 3.1 Lese-Modul für `lovelace_dashboards`, `lovelace` und `lovelace.<id>` über `Store` implementieren (Zuordnung `url_path` → Storage-Key, YAML-Modus-Dashboards ausfiltern); mit Tests gegen Beispiel-Storage-Dateien verifizieren
- [x] 3.2 YAML-Export nach D9 implementieren (`dashboards/<url_path>.yaml`, `dashboards/lovelace.yaml`, `dashboards.yaml` mit Metadaten nur für eingeschlossene Dashboards); mit Snapshot-Tests für Umlaute, Reihenfolge und Blockstil verifizieren

## 4. Einrichtung und Optionen

- [ ] 4.1 Config Flow (Repository, Branch, Token) mit Zugriffsprüfung implementieren; mit Tests für Erfolg, ungültiges Token und fehlendes Repository/Branch verifizieren (Spec: Einrichtung über die Oberfläche)
- [ ] 4.2 Options Flow mit Ausschlussliste (Mehrfachauswahl aller UI-Dashboards) und Ruhezeit (1–1440 Minuten, Standard 5) implementieren; mit Tests verifizieren, dass YAML-Dashboards nicht angeboten werden und Änderungen übernommen werden
- [ ] 4.3 Reauth-Flow zum Erneuern des Tokens implementieren und per Test verifizieren, dass danach ein Sync wieder möglich ist
- [ ] 4.4 Deutsche und englische Texte für alle Flows und Fehler in `strings.json`/`translations/` ergänzen und prüfen, dass `hassfest` bzw. die Übersetzungsprüfung ohne Fehler durchläuft

## 5. Ausstehend-Zustand und Ruhezeit

- [ ] 5.1 Persistierten Ausstehend-Store (D4) implementieren und per Test verifizieren, dass ausstehende `url_path`s einen Neustart überstehen (Spec: Ausstehende Änderungen überstehen einen Neustart)
- [ ] 5.2 Listener auf `lovelace_updated` und auf Änderungen von `lovelace_dashboards` registrieren, ausgeschlossene Dashboards ignorieren; per Test verifizieren, dass nur eingeschlossene Dashboards als ausstehend markiert werden (Spec: Ausschlussliste)
- [ ] 5.3 Debounce mit `async_call_later` implementieren (Neustart bei jeder Änderung, Ruhezeit aus Optionen); mit Zeit-Mocks verifizieren (Spec: Sicherung nach Ruhezeit)
- [ ] 5.4 Erste Sicherung nach Einrichtung (D6) umsetzen: alle eingeschlossenen Dashboards als ausstehend markieren; per Test verifizieren

## 6. Sicherung

- [ ] 6.1 Sync-Ablauf implementieren: Lock (D8), Dateien erzeugen, gegen Repository-Tree vergleichen (D5), gelöschte Dashboards entfernen, genau einen Commit mit Dashboard-Namen in der Nachricht und dem HA-Instanznamen als Autor (D10) erzeugen; mit Tests für mehrere Dashboards, Autor mit und ohne gesetzten Instanznamen, keine inhaltliche Änderung und gelöschtes Dashboard verifizieren
- [ ] 6.2 Verifizieren, dass ein nachträglich ausgeschlossenes Dashboard seine Datei im Repository behält und Änderungen während eines laufenden Syncs nicht verloren gehen (Tests)
- [ ] 6.3 Dienst `dashboard_sync.sync_now` registrieren (inkl. `services.yaml` und Übersetzungen) und per Test verifizieren, dass er eine Sofort-Sicherung auslöst

## 7. Reparatur-Einträge

- [ ] 7.1 Eintrag `sync_pending` (warning, fixable) mit Dashboard-Namen anlegen, aktualisieren und nach erfolgreichem Sync entfernen; per Test verifizieren (Spec: Hinweis „Sync ausstehend“)
- [ ] 7.2 Eintrag `sync_failed` (error, fixable) mit Fehlergrund anlegen und nach erfolgreichem Sync entfernen; per Test für „nicht erreichbar“ und „Token abgelehnt“ verifizieren (Spec: Fehlgeschlagene Sicherung)
- [ ] 7.3 `repairs.py` mit Beheben-Abläufen für beide Einträge implementieren, die die Sofort-Sicherung auslösen und die Ruhezeit verwerfen; per Test verifizieren (Spec: Sofort synchronisieren)
- [ ] 7.4 Beim Entfernen der Integration Store, Timer und Reparatur-Einträge aufräumen; per Test verifizieren

## 8. Dokumentation und Gesamtprüfung

- [ ] 8.1 README mit Installation über HACS, Anlegen eines Fine-grained Tokens (nur `Contents: Read & Write` auf das Ziel-Repo), Empfehlung privates Repository und Beispiel der Repository-Struktur schreiben; prüfen, dass die Schritte zu den Feldern im Config Flow passen
- [ ] 8.2 Gesamtlauf: `pytest`, `ruff` und `hassfest` (HACS-Action bzw. lokal) laufen fehlerfrei
- [ ] 8.3 Manueller Test in einer echten HA-Instanz mit Test-Repository: Einrichtung, erste Sicherung, Dashboard ändern → Hinweis erscheint → Commit nach Ruhezeit, „Beheben“ sofort, Token entziehen → „Sync fehlgeschlagen“, Dashboard löschen → Datei entfernt

## Workflow follow-up

- Nach erfolgreichem manuellem Test den Change archivieren (`openspec archive add-dashboard-sync`).
- Restore-Richtung (GitHub → HA) als eigenen Change planen.
