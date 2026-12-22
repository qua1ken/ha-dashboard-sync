# Design

## Context

- `dashboards.py` liest den Lovelace-Storage nur (`read_only`), `github.py` liest bisher nur Pfade und Blob-SHAs, keine Inhalte.
- Home Assistant hält die Dashboard-Liste im Speicher (`DashboardsCollection`). Das Objekt ist nur innerhalb von `lovelace.async_setup` erreichbar; eine Python-Schnittstelle zum Anlegen gibt es nicht.
- HA schreibt die Liste erst 10 s nach einer Änderung auf die Platte (siehe `SETTLE_SECONDS` in `sync.py`).
- Ein ausstehendes Dashboard, das nicht in der gelesenen Liste steht, gilt in `_async_commit` als gelöscht; seine Datei wird aus dem Repository entfernt.
- `render_index` schreibt nur eingeschlossene Dashboards und streicht damit alle anderen Einträge.

## Goals / Non-Goals

**Goals:**
- Anlegen ohne Neustart und ohne Schreibzugriff auf `.storage` an HA vorbei.
- Kein Datenverlust, weder in Home Assistant noch im Repository.

**Non-Goals:**
- Zusammenführen oder Vergleichen von Inhalten bei Dashboards, die auf beiden Seiten existieren.

## Decisions

### D1: Eigene Auswahl statt gemeinsamer Liste
Das Feld `add_dashboards` steht neben `included_dashboards` und erscheint nur, wenn es etwas anzubieten gibt. In einer gemeinsamen Liste hätte ein fehlender Haken zwei Bedeutungen („nicht mehr sichern“ und „noch nicht hier“), und die Regel „standardmäßig alles angehakt“ würde ungewollt Dashboards anlegen.

### D2: Anlegen über die registrierten WebSocket-Befehle von HA
Ein neues Modul `importer.py` ruft die Handler von `lovelace/dashboards/create` und `lovelace/config/save` aus `hass.data["websocket_api"]` direkt auf, also dieselben Befehle wie die Oberfläche. HA prüft dabei Pfad und Felder, registriert die Seite sofort und feuert `lovelace_updated`. Als Verbindung dient ein eigenes Minimalobjekt mit `user.is_admin`, `send_result`, `send_error` und `async_handle_exception`, nicht `ActiveConnection`, dessen Konstruktor sich zwischen HA-Versionen ändert. Das Eingabeschema des Befehls wird angewendet und das Ergebnis mit Zeitlimit abgewartet.

In einem Vorabtest mit der installierten HA-Version (2026.10.4) hat das funktioniert, auch für Pfade ohne Bindestrich (`allow_single_word`).

*Alternativen:*
- `.storage` direkt schreiben: verworfen. HA würde die Datei aus dem Speicher überschreiben, und es wäre ein Neustart nötig.
- Eine zweite `DashboardsCollection`: verworfen. Zwei Instanzen überschreiben sich gegenseitig die Liste.
- Verbindung zur eigenen WebSocket-API über das Netz: verworfen, bräuchte ein zusätzliches Zugriffstoken.

### D3: Sonderfall Standard-Dashboard
`lovelace` ist als Seite immer registriert, `create` scheitert daher mit „URL already in use“. Existiert kein Dashboard `lovelace`, wird sein Inhalt mit `lovelace/config/save` ohne `url_path` gespeichert. HA wandelt es beim nächsten Neustart selbst in ein normales Dashboard um. Titel und Icon vergibt dabei HA, die Werte aus dem Repository werden nicht übernommen.

### D4: Ermitteln der Kandidaten
Kandidaten sind Dateien direkt unter `dashboards/` mit Endung `.yaml` und einem gültigen Pfadnamen (Kleinbuchstaben, Ziffern, `-`, `_`). Ausgenommen sind Pfade aus der Dashboard-Liste und Pfade, unter denen HA bereits eine Seite registriert hat (`async_panel_exists`; für `lovelace` stattdessen: bereits vorhandenes Dashboard, auch im YAML-Modus). Die Prüfung der Seiten deckt auch Dashboards ab, die noch nicht auf der Platte stehen.

Der GitHub-Client erhält eine Methode, die Blobs liest (`GET /git/blobs/{sha}`). Beim Öffnen werden nur Dateiliste und `dashboards.yaml` geladen, mit 10 s Gesamtzeitlimit. Schlägt das fehl, erscheint das Formular ohne `add_dashboards` und mit einer Fehlermeldung; Speichern bleibt möglich.

### D5: Erst alles prüfen, dann anlegen
Beim Speichern werden zuerst alle angehakten Dateien geladen und mit `yaml.safe_load` geprüft (Mapping, als JSON darstellbar). Erst wenn alle gültig sind, wird angelegt. HA-spezifische Tags wie `!include` oder `!secret` werden als ungültig gemeldet.

Scheitert danach ein Anlegen, bleiben bereits angelegte Dashboards bestehen, und das Formular erscheint mit neu ermittelten Listen, den bisherigen Eingaben und dem Fehler. Ein Zurückrollen durch Löschen ist ausgeschlossen: Das Löschen in HA würde die Datei bei der nächsten Sicherung auch aus dem Repository entfernen.

### D6: Schutz vor Löschen durch eine veraltete Liste
Das Speichern der Optionen lädt die Integration neu; dabei geht der Zeitpunkt der letzten Änderung verloren. Eine Sicherung in den ersten 10 s danach („Beheben“, `sync_now`) läse eine Liste ohne das neue Dashboard, hielte es für gelöscht und entfernte seine Datei. Deshalb setzt `async_setup` den Zeitpunkt der letzten Änderung auf „jetzt“, wenn ausstehende Änderungen wiederhergestellt werden. Die vorhandene Wartezeit greift dann auch nach dem Neuladen.

### D7: `dashboards.yaml` zusammenführen
Der neue Index besteht aus den eingeschlossenen Dashboards und den vorhandenen Einträgen, deren Datei nach dem Commit im Repository liegt und deren Pfad nicht eingeschlossen ist. Berechnet wird er je Commit-Versuch aus dem dabei gelesenen Repository-Stand, damit auch die Wiederholung nach einem Konflikt stimmt. Dafür nimmt `async_commit_files` neben festen Inhalten eine Funktion für den Index entgegen. Ist der vorhandene Index nicht lesbar, wird er wie bisher neu geschrieben und eine Warnung protokolliert.

### D8: Herkunft und Hinweis im vorhandenen Zustand speichern
Der Store der Integration (`dashboard_sync.state`) erhält zwei zusätzliche Einträge: die Liste `imported` (Kennzeichnung) und die Zuordnung `import_unconfirmed` von Pfad zu Titel (offener Hinweis). Der Titel wird gespeichert, weil HA die Dashboard-Liste erst nach 10 s auf die Platte schreibt und der Hinweis sonst nach dem Neuladen nur den Pfad nennen könnte; aus demselben Grund ergänzt das Formular gerade angelegte Dashboards daraus. Fehlen sie in bestehenden Daten, gelten sie als leer; eine Migration ist nicht nötig. Der Options Flow trägt neue Dashboards über den Manager ein. Ist die Integration nicht geladen, wird `add_dashboards` nicht angeboten. Eine Sicherung, die ein Dashboard als gelöscht überträgt, entfernt es aus beiden Listen; ausgeschlossene gelöschte Dashboards entfernt der Abgleich der Dashboard-Liste.

Die Kennzeichnung ist der sprachneutrale Zusatz „· GitHub“ in der Beschriftung, z. B. „Garten (dashboard-garten) · GitHub“; der Hilfetext erklärt ihn. Beschriftungen dynamischer Auswahllisten werden von HA nicht übersetzt.

Der Hinweis ist ein dritter Reparatur-Eintrag `import_notice` (Severity `warning`, fixable) mit fester ID, der wie `sync_pending` beim Start aus dem Zustand neu angelegt wird. Sein Beheben-Ablauf ist ein Bestätigungsschritt, der `import_unconfirmed` leert; er löst keine Sicherung aus.

*Alternativen:*
- Sicherung bis zur Bestätigung zurückhalten: verworfen, die Rücksicherung soll nicht unterbunden werden.
- Bestätigungsschritt im Optionsformular: verworfen, er wäre nur einmal beim Hinzufügen zu sehen und nicht dort, wo die übrigen Sicherungshinweise stehen.

### D9: Zuerst 0.2.1, nach dem Archivieren 0.3.0
Bis der Change getestet und archiviert ist, trägt der Stand auf `main` eine Patch-Version (0.2.1), die nur als Vorabversion erscheint. Mit dem Archivieren folgt 0.3.0; das löst das normale Release aus, und die Funktion erscheint in Home Assistant als Update.

## Risks / Trade-offs

- [HA ändert die internen Befehle] → Zugriff nur in `importer.py`; Tests laufen gegen die echte Lovelace-Integration. Fehlt ein Befehl, meldet das Formular einen Fehler, die Sicherung ist nicht betroffen.
- [Importierter Inhalt verweist auf fehlende Karten oder Entitäten] → HA zeigt an diesen Stellen Fehlerkarten; Hinweis im Hilfetext und in der README.
- [Inhalt aus dem Repository landet in HA] → Nur nach ausdrücklichem Haken durch einen Administrator, nur als Daten (`safe_load`).
- [Optionen öffnen langsamer] → Zeitlimit von 10 s, wenige kleine Anfragen.
- [Gerade in HA gelöschtes Dashboard wird bis zur nächsten Sicherung angeboten] → Gewollt nutzbar als Rückgängig; Haken ist nicht gesetzt.
- [Neuinstallation: Existiert ein Dashboard auf beiden Seiten, überschreibt die erste Sicherung wie bisher die Datei] → Der alte Stand bleibt im Git-Verlauf; Hinweis in der README.
