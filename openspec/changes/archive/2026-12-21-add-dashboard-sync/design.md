# Design

## Context

Siehe proposal.md (Why) und specs/dashboard-sync/spec.md (Anforderungen).

Ausgangslage in Home Assistant:
- UI-verwaltete Dashboards liegen im Storage: `.storage/lovelace` (Standard-Dashboard), `.storage/lovelace.<id>` pro Dashboard, `.storage/lovelace_dashboards` (Liste mit Metadaten).
- Beim Speichern feuert HA das Event `lovelace_updated` mit `url_path` (beim Standard-Dashboard `None`). Anlegen, Umbenennen und Löschen eines Dashboards ändern `lovelace_dashboards`.
- Die Issue Registry (`homeassistant.helpers.issue_registry`) erlaubt Integrationen, Reparatur-Einträge anzulegen; mit `is_fixable=True` und einer `repairs.py`-Plattform bekommt der Eintrag einen eigenen Beheben-Ablauf.
- Der HA-Core-Container hat kein garantiertes `git`; HTTP-Zugriffe laufen über die gemeinsame aiohttp-Session von HA.

## Goals / Non-Goals

**Goals:**
- Lauffähig auf allen Installationsarten (HA OS, Supervised, Container, Core).
- Keine zusätzlichen Python-Abhängigkeiten außer denen, die HA ohnehin mitbringt (aiohttp, PyYAML).
- Robuste, nachvollziehbare Commits: ein Commit pro Sicherung, keine leeren Commits.

**Non-Goals:**
- Konfliktauflösung bei Änderungen, die direkt im Repository gemacht wurden: Die Integration schreibt ihren Stand drüber (HA ist maßgeblich).
- Mehrere Repositories oder mehrere Ziel-Branches pro HA-Instanz.

## Decisions

### D1: Custom Integration statt App (Add-on)
Nur Integrationen können Einträge in der Issue Registry mit eigener Beheben-Aktion anlegen, und sie hängen direkt am Event-Bus. Eine App würde zudem HA OS oder Supervised voraussetzen.
*Alternative:* App mit `git` im Container und WebSocket-Abo auf `lovelace_updated`; verworfen, weil keine nativen Reparaturen möglich sind und sie nicht auf allen Installationsarten läuft.

### D2: Commits über die GitHub Git-Data-API
Ablauf pro Sicherung: Ref des Branches lesen → Basis-Commit und Tree lesen → einen neuen Tree mit `base_tree` erzeugen (geänderte Dateien als Inhalt, gelöschte Dateien als Eintrag mit `sha: null`) → Commit erzeugen → Ref per PATCH aktualisieren (ohne `force`).
Damit entsteht ein atomarer Commit für beliebig viele Dateien, ohne lokale Repository-Kopie.
*Alternative:* Contents-API (`PUT /contents/{path}`); verworfen, weil sie pro Datei einen eigenen Commit erzeugt.
*Alternative:* `git`-Binary bzw. dulwich; verworfen wegen fehlender Verfügbarkeit bzw. zusätzlicher Abhängigkeit und lokalem Speicherbedarf.

### D3: Dashboard-Daten über den Lovelace-Storage lesen
Gelesen wird über die Store-Schicht von HA (`homeassistant.helpers.storage.Store`) mit den Keys `lovelace`, `lovelace.<id>` und `lovelace_dashboards`, nicht über interne Objekte der Lovelace-Integration. Der Storage-Inhalt ist das stabilere Format; interne Klassen ändern sich häufiger zwischen HA-Versionen.
Die Zuordnung `url_path` → Storage-Key (`id`) kommt aus `lovelace_dashboards`.
*Risiko:* Auch das Storage-Format kann sich ändern; die Leselogik ist daher in einem Modul gekapselt (siehe Risiken).

### D4: Ausstehender Zustand als persistierte Menge
Die Integration hält eine Menge ausstehender `url_path`s und den Zeitpunkt der letzten Änderung in einem eigenen `Store` (`<domain>.pending`). Beim Start werden ausstehende Einträge wiederhergestellt, der Hinweis neu angelegt und die Ruhezeit neu gestartet (erfüllt die Neustart-Anforderung).
Die Ruhezeit ist ein Debounce mit `async_call_later`; jede neue Änderung bricht den alten Timer ab und startet einen neuen.
Gelöschte Dashboards melden sich ebenfalls über `lovelace_updated`. Titel, Icon und neu angelegte Dashboards lösen dagegen nur `panels_updated` aus; darauf wird die Dashboard-Liste neu gelesen und mit dem zuletzt bekannten Stand verglichen, geänderte Dashboards werden als ausstehend markiert.
Der Zustand wird verzögert gespeichert und beim Entladen (Neustart, Neuladen nach Optionsänderung) sofort geschrieben, damit nichts verloren geht.

### D5: Änderungserkennung über Inhalt
Vor dem Commit wird der erzeugte YAML-Inhalt jeder Datei mit dem Blob im aktuellen Repository-Tree verglichen (Git-Blob-SHA lokal berechnen). Unveränderte Dateien werden ausgelassen; ist nichts übrig, entsteht kein Commit. Das deckt „gespeichert ohne inhaltliche Änderung“ ab und macht die erste Sicherung nach der Einrichtung zu einem vollständigen Abgleich.

### D6: Erste Sicherung nach Einrichtung
Nach dem Anlegen der Integration werden alle eingeschlossenen Dashboards als ausstehend markiert. So ist das Repository ab Tag 1 vollständig, ohne dass erst jedes Dashboard gespeichert werden muss.

### D7: Zwei Reparatur-Einträge mit festen IDs
`sync_pending` (Severity `warning`, fixable) und `sync_failed` (Severity `error`, fixable). Die Beheben-Abläufe in `repairs.py` lösen beide dieselbe Sofort-Sicherung aus. Die betroffenen Dashboards bzw. der Fehlergrund stehen in den `translation_placeholders`.

### D8: Ein Sync gleichzeitig
Eine `asyncio.Lock` serialisiert Sicherungen. Änderungen, die während eines laufenden Syncs eintreffen, landen wieder in der Ausstehend-Menge und lösen eine neue Ruhezeit aus, statt verloren zu gehen. Eine Sicherung entfernt nur die `url_path`s aus der Menge, die sie tatsächlich übertragen hat.

### D9: YAML-Ausgabe
Ausgabe mit PyYAML, `sort_keys=False` (Reihenfolge wie im UI), `allow_unicode=True`, Blockstil. Dateiname ist der `url_path`; das Standard-Dashboard heißt `lovelace.yaml`. `dashboards.yaml` enthält nur eingeschlossene Dashboards mit `url_path`, `title`, `icon`, `show_in_sidebar`, `require_admin`.

### D10: Commit-Autor ist der Name der HA-Instanz
Als Autorname jedes Commits wird der in HA eingestellte Name der Instanz verwendet (`hass.config.location_name`, Einstellungen → System → Allgemein → Name, z. B. „Zuhause“). E-Mail: `<slug-des-namens>@homeassistant.local`. Der Name wird bei jeder Sicherung frisch gelesen, eine Umbenennung in HA gilt also ab dem nächsten Commit. Ist kein Name gesetzt, wird „Home Assistant“ verwendet.
*Alternative:* Hostname des Geräts; verworfen, weil er bei HA OS fast immer `homeassistant` lautet und mehrere Instanzen nicht unterscheidet.
*Alternative:* fester Autor „Home Assistant“; verworfen, weil man bei mehreren Instanzen in einem Repository nicht sieht, woher ein Commit kommt.

### D11: Konfiguration
Config Flow: Repository, Branch, Token; Prüfung über `GET /repos/{owner}/{repo}` und `GET /repos/{owner}/{repo}/branches/{branch}`. Options Flow: Ausschlussliste (Mehrfachauswahl aus `lovelace_dashboards` plus Standard-Dashboard, ohne YAML-Modus-Dashboards) und Ruhezeit in Minuten (1–1440, Standard 5). Ein Reauth-Flow erlaubt, das Token zu erneuern, ohne die Integration neu anzulegen.

## Risks / Trade-offs

- [Storage-Format oder Event ändert sich in einer HA-Version] → Lesezugriffe in einem Modul kapseln; Mindest-HA-Version in `hacs.json`/`manifest.json` festlegen; Tests gegen Beispiel-Storage-Dateien.
- [Ref-Update scheitert, weil jemand parallel in den Branch pusht (non-fast-forward)] → Sicherung einmal mit frischem Basis-Commit wiederholen; scheitert sie erneut, „Sync fehlgeschlagen“ anzeigen.
- [Token liegt im Config Entry von HA im Klartext in `.storage`] → Fine-grained Token mit Zugriff nur auf das Ziel-Repository empfehlen; in der Doku darauf hinweisen. HA-Backups enthalten das Token.
- [Dashboards enthalten interne URLs, Namen oder Kamera-Links] → Privates Repository empfehlen; Hinweis in der Einrichtung.
- [HA schreibt `lovelace_dashboards` erst 10 s nach einer Änderung auf die Platte (verzögertes Speichern der Collection); ein sofortiger Sync oder Listen-Abgleich läse einen veralteten Stand] → Jeder Sync und jeder Listen-Abgleich wartet mindestens 15 s nach der letzten Änderung, auch bei „Beheben“ und `sync_now`.
- [GitHub-Rate-Limits] → Durch Ruhezeit und einen Commit pro Sicherung unkritisch (ca. 5–6 API-Aufrufe pro Sicherung).
- [Sehr viele Änderungen während HA ausgeschaltet ist, z. B. Storage per Hand ersetzt] → Werden nicht erkannt, weil kein Event kommt; der vollständige Abgleich bei der nächsten Sicherung (D5) fängt sie spätestens dann auf. Optional später: Abgleich beim Start.

## Migration Plan

Neue Integration, keine Migration nötig. Installation über HACS als benutzerdefiniertes Repository; Entfernen der Integration löscht ihren Store und ihre Reparatur-Einträge, lässt das GitHub-Repository aber unverändert.

## Open Questions

- Domain- und Anzeigename der Integration (Vorschlag: `dashboard_sync` / „Dashboard Sync“).
