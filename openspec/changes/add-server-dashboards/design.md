# Design

## Context

- `importer.py` kennt bereits Kandidatensuche, Prüfung der Dateien (`safe_load`, `views` oder `strategy`) und Metadaten aus dem Index; `merge_index` behält Einträge nicht gesicherter Dashboards.
- HA verwaltet alle Dashboards in `hass.data[LOVELACE_DATA].dashboards` (Pfad → `LovelaceConfig`) und zeigt sie über registrierte Seiten (`frontend.async_register_built_in_panel`). Die Basisklasse `LovelaceConfig` lehnt Speichern und Löschen ab.
- `sync.py` behandelt ein ausstehendes Dashboard, das nicht in der UI-Liste steht, als gelöscht und entfernt seine Datei.
- Änderungen der Optionen laden die Integration neu.

## Goals / Non-Goals

**Goals:**
- Schreibschutz durch Home Assistant selbst, nicht nur durch Überspringen der Sicherung.
- Kein Schreibpfad, der eine `-srv`-Datei im Repository erreichen kann.

**Non-Goals:**
- Dateien im Konfigurationsordner von Home Assistant ablegen.

## Decisions

### D1: Suffix im Pfad, `-srv`
`is_server_dashboard(url_path)` prüft auf die Endung `-srv` und ist die einzige Stelle, die die Regel kennt. Ein `/srv` ist nicht möglich: Der Dateiname ist zugleich die Adresse des Dashboards, ein Schrägstrich ergäbe einen Unterordner.

*Alternativen:* Kommentar (geht verloren), Feld in der Datei (von außen nicht sichtbar, zum Einordnen müsste jede Datei gelesen werden), Unterordner `dashboards/srv/` (Pfad in HA und Dateiname wären verschieden, Namenskonflikte möglich).

### D2: Eigene `LovelaceConfig`-Klasse im Speicher
Ein neues Modul `server.py` enthält eine Unterklasse von `LovelaceConfig` mit `mode = "yaml"`, die ihre Konfiguration im Speicher hält. Beim Aktivieren wird sie in `LOVELACE_DATA.dashboards` eingetragen und die Seite registriert; beim Deaktivieren und Entladen wird beides entfernt. Im Vorabtest mit HA 2026.10.4 lehnte HA Speichern, Löschen, Umbenennen und Neuanlegen unter demselben Pfad ab; Anzeigen, Aktualisieren und Umbenennen durch die Integration funktionierten ohne Neustart.

*Alternative:* `LovelaceYAML` mit Dateien im Konfigurationsordner. Verworfen: Diese Klasse löst `!secret` und `!include` auf, eine Datei aus dem Repository könnte damit lokale Geheimnisse auf einem Dashboard sichtbar machen. Außerdem könnten lokale Kopien versehentlich bearbeitet werden.

### D3: Eigenes Feld `server_dashboards`
Der Haken bedeutet hier „in Home Assistant bereitstellen“, anders als bei „sichern“ und „hinzufügen“. Gespeichert wird die Liste der aktiven Pfade in den Optionen (`server_dashboards`, fehlt = leer, keine Migration). Neue Server-Dashboards sind nicht angehakt, damit eine Datei im Repository nicht ungefragt eine Seite in HA erzeugt. Angeboten werden Server-Dashboards aus dem Repository und bereits aktive, auch wenn GitHub nicht erreichbar oder die Datei gerade gelöscht ist. Neu angehakte Dateien werden vor dem Speichern geprüft.

### D4: Abruf alle 5 Minuten, nur bei neuem Commit
Ein `async_track_time_interval` fragt den Branch ab, solange mindestens ein Server-Dashboard aktiv ist. Hat sich der Commit nicht geändert, endet der Lauf nach dieser einen Anfrage. Sonst werden Dateiliste, Index und nur die Dateien mit geänderter Blob-SHA geladen. Der erste Abruf erfolgt direkt nach dem Laden im Hintergrund. Eigene Sicherungs-Commits lösen höchstens einen zusätzlichen Vergleich aus. `sync_now` ruft zusätzlich zur Sicherung ab; scheitert der Abruf, meldet der Dienst den Fehler.

Eine unvollständige Dateiliste (`truncated`) gilt als Fehler, damit kein Dashboard fälschlich als gelöscht gilt.

*Alternative:* Webhook von GitHub. Verworfen: Dafür müsste Home Assistant aus dem Internet erreichbar sein.

### D5: Letzten gültigen Stand speichern
Ein eigener Store `dashboard_sync.server` enthält je aktivem Dashboard Konfiguration, Metadaten und Blob-SHA. Beim Laden werden die Dashboards sofort daraus bereitgestellt, danach wird abgerufen. Beim Abwählen und beim Entfernen der Integration werden die Daten gelöscht.

### D6: Sicherung schützt `-srv` an mehreren Stellen
- `async_mark_pending` ignoriert Server-Pfade. Das ist zwingend: Beim Aktualisieren feuert HA `lovelace_updated`, und ein vorgemerkter Pfad ohne UI-Dashboard würde als gelöscht gelten.
- `async_setup` entfernt Server-Pfade aus einem gespeicherten Ausstehend-Zustand; die vollständige Sicherung und der Index lassen sie aus.
- Als letzte Sicherung verweigert `_async_commit` jeden Dateipfad eines Server-Dashboards.

### D7: Fehler und Hinweise
- `server_dashboard_invalid` (Severity `error`, nicht behebbar per Klick) sammelt fehlerhafte Dateien und Pfadkonflikte mit Grund und verschwindet nach der nächsten erfolgreichen Übernahme.
- `reserved_suffix` (Severity `warning`, nicht behebbar per Klick) nennt UI-Dashboards mit dem Suffix. Geprüft wird beim Laden und beim Abgleich der Dashboard-Liste.
- Verbindungsfehler beim Abruf werden nur protokolliert, einmal bis zur nächsten erfolgreichen Verbindung. Ein abgelehntes Token startet wie bisher die erneute Anmeldung.

Wer eine `-srv`-Datei schon mit Version 0.2.1 hinzugefügt hat, hat ein bearbeitbares UI-Dashboard. Der Hinweis `reserved_suffix` erklärt den Weg: in Home Assistant löschen, danach unter „Server-Dashboards“ anhaken. Die Datei bleibt dabei erhalten (D6).

### D8: Version
Während der Tests 0.2.2 (Vorabversion). Nach dem Archivieren folgt 0.3.0 als gemeinsames Release mit dem bereits archivierten Change `import-repository-dashboards`.

## Risks / Trade-offs

- [HA ändert interne Klassen oder Daten] → Zugriff nur in `server.py`; Tests gegen die echte Lovelace-Integration. Fehler beim Bereitstellen werden abgefangen und gemeldet, die Sicherung läuft weiter.
- [Integration entfernt, deaktiviert oder nicht geladen] → Server-Dashboards fehlen in HA; Hinweis in der README. Die Dateien bleiben in GitHub.
- [Beim Neuladen verschwinden die Seiten für einen Moment] → Bereitstellung aus dem lokalen Store ohne Netzzugriff, daher nur sehr kurz.
- [Änderungen erscheinen mit bis zu 5 Minuten Verzögerung] → `sync_now` für sofortiges Übernehmen.
- [`dashboards.yaml` wird von der Sicherung neu geschrieben] → Einträge von Server-Dashboards bleiben erhalten, Kommentare in dieser Datei nicht; Hinweis in der README.
- [Wer ins Repository schreiben darf, bestimmt den Inhalt der Dashboards] → Aktivierung nur durch Administratoren, Verarbeitung nur als Daten; Hinweis in der README.
