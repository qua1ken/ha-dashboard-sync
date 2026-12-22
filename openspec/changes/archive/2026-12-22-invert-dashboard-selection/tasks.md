# Tasks

## 1. Options Flow umdrehen

- [x] 1.1 `CONF_INCLUDED` in `const.py` ergänzen und in `config_flow.py` das Auswahlfeld darauf umstellen, mit allen nicht ausgeschlossenen Dashboards als `suggested_value` (D1, D2, D4); mit Tests verifizieren, dass ohne Ausschlüsse alle angehakt sind, bestehende Ausschlüsse abgewählt erscheinen und YAML-Dashboards fehlen
- [x] 1.2 Beim Speichern die Auswahl gegen die angezeigte Liste in `excluded_dashboards` umrechnen (D1, D3, D4); mit Tests verifizieren: ein Dashboard abgewählt, wieder angehakt, alles abgewählt (Feld leer und Feld fehlt), Dashboard bei offenem Formular angelegt, gelöschtes Dashboard fällt aus der Liste; gespeicherte Optionen enthalten kein `included_dashboards`

## 2. Texte und Dokumentation

- [x] 2.1 In `strings.json`, `translations/en.json` und `translations/de.json` `excluded_dashboards` durch `included_dashboards` ersetzen („Diese Dashboards sichern“ / „Back up these dashboards“; Hilfetext: neue Dashboards werden automatisch gesichert, Dateien abgewählter Dashboards bleiben im Repository) und `tests/test_translations.py` anpassen; mit `pytest tests/test_translations.py` verifizieren
- [x] 2.2 README-Abschnitt „Optionen“ und den Hinweis zum Ausschließen in der Einleitung anpassen; verifizieren, dass „Diese Dashboards nicht sichern“ in README und `custom_components/` nicht mehr vorkommt (`grep`)

## 3. Gesamtprüfung

- [x] 3.1 `.venv/bin/pytest`, `.venv/bin/ruff check .` und `.venv/bin/ruff format --check .` laufen ohne Fehler; `sync.py` und `tests/test_sync.py` sind unverändert (`git diff --stat`)
