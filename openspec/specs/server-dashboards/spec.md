# server-dashboards Specification

## Purpose

Stellt Dashboards, die ausschließlich im GitHub-Repository gepflegt werden, in Home Assistant schreibgeschützt bereit und hält sie dort aktuell.

## Requirements

### Requirement: Kennzeichnung über das Suffix
Die Integration SHALL jede Datei direkt unter `dashboards/`, deren Name ohne Endung auf `-srv` endet, als Server-Dashboard behandeln. Regeln für das Hinzufügen und Rücksichern anderer Dashboards aus dem Repository gelten für Server-Dashboards nicht.

#### Scenario: Datei mit Suffix
- **WHEN** das Repository `dashboards/garten-srv.yaml` enthält
- **THEN** ist `garten-srv` ein Server-Dashboard und wird nicht unter „Aus dem Repository hinzufügen“ angeboten

#### Scenario: Suffix nicht am Ende
- **WHEN** das Repository `dashboards/garten-srv-alt.yaml` enthält
- **THEN** wird es wie ein normales Dashboard behandelt

### Requirement: Repository-Dateien bleiben unverändert
Die Integration MUST NOT Dateien von Server-Dashboards im Repository schreiben oder löschen. Ihre Einträge in `dashboards.yaml` MUST erhalten bleiben, solange die Datei existiert.

#### Scenario: Kommentare bleiben erhalten
- **WHEN** eine Datei Kommentare enthält, das Dashboard in Home Assistant aktiv ist und eine vollständige Sicherung läuft
- **THEN** ist die Datei danach Byte für Byte unverändert

#### Scenario: Dashboard aus Home Assistant entfernt
- **WHEN** ein Server-Dashboard abgewählt oder ein gleichnamiges UI-Dashboard in Home Assistant gelöscht wird und danach eine Sicherung läuft
- **THEN** bleibt die Datei im Repository erhalten

### Requirement: Auswahl der Server-Dashboards
Die Optionen SHALL alle Server-Dashboards des Repositorys in einer eigenen Auswahl anbieten. Angehakte Dashboards MUST nach dem Speichern ohne Neustart in Home Assistant vorhanden sein, abgewählte MUST dort verschwinden. Neue Server-Dashboards MUST zunächst nicht angehakt sein. Ohne Server-Dashboards entfällt die Auswahl.

#### Scenario: Aktivieren
- **WHEN** der Nutzer `garten-srv` anhakt und speichert
- **THEN** erscheint das Dashboard in Home Assistant mit dem Inhalt der Datei und mit Titel, Icon, Sidebar-Sichtbarkeit und Admin-Beschränkung aus `dashboards.yaml`

#### Scenario: Keine Metadaten vorhanden
- **WHEN** `garten-srv` in `dashboards.yaml` nicht aufgeführt ist
- **THEN** erhält das Dashboard den aus dem Pfad ohne Suffix abgeleiteten Titel „Garten“

#### Scenario: Abwählen
- **WHEN** der Nutzer den Haken entfernt und speichert
- **THEN** ist das Dashboard in Home Assistant nicht mehr vorhanden und wird in den Optionen weiterhin angeboten

#### Scenario: GitHub beim Öffnen nicht erreichbar
- **WHEN** GitHub beim Öffnen der Optionen nicht erreichbar ist
- **THEN** zeigt die Auswahl die bereits aktiven Server-Dashboards angehakt an, und Speichern anderer Optionen lässt sie aktiv

#### Scenario: Ungültige Datei anhaken
- **WHEN** der Nutzer ein Dashboard anhakt, dessen Datei kein gültiges Dashboard ist
- **THEN** nennt das Formular Dashboard und Grund, und die übrigen Eingaben bleiben erhalten

#### Scenario: Pfad belegt
- **WHEN** unter dem Pfad in Home Assistant bereits ein anderes Dashboard oder eine andere Seite existiert
- **THEN** meldet das Formular den Konflikt und das Vorhandene bleibt unverändert

### Requirement: Schreibschutz in Home Assistant
Home Assistant SHALL aktive Server-Dashboards anzeigen, aber jede Änderung ihres Inhalts und ihrer Metadaten sowie ihr Löschen ablehnen, auch für Administratoren.

#### Scenario: Speichern abgelehnt
- **WHEN** ein Administrator versucht, den Inhalt eines Server-Dashboards zu speichern
- **THEN** lehnt Home Assistant das ab, und Inhalt und Datei bleiben unverändert

#### Scenario: Umbenennen oder löschen abgelehnt
- **WHEN** ein Administrator versucht, ein Server-Dashboard in Home Assistant umzubenennen oder zu löschen
- **THEN** lehnt Home Assistant das ab

### Requirement: Aktualisierung aus dem Repository
Die Integration SHALL Änderungen an aktiven Server-Dashboards und ihren Metadaten spätestens alle 5 Minuten sowie beim Dienst `sync_now` ohne Neustart übernehmen. Wird die Datei im Repository gelöscht, MUST das Dashboard aus Home Assistant verschwinden und wieder erscheinen, sobald die Datei zurückkehrt.

#### Scenario: Datei geändert
- **WHEN** `dashboards/garten-srv.yaml` im Repository geändert wird
- **THEN** zeigt Home Assistant nach spätestens 5 Minuten den neuen Inhalt

#### Scenario: Metadaten geändert
- **WHEN** Titel oder Icon von `garten-srv` in `dashboards.yaml` geändert werden
- **THEN** zeigt die Seitenleiste sie nach spätestens 5 Minuten an

#### Scenario: Sofort aktualisieren
- **WHEN** der Dienst `sync_now` aufgerufen wird
- **THEN** werden die aktiven Server-Dashboards sofort aktualisiert

#### Scenario: Datei gelöscht
- **WHEN** die Datei eines aktiven Server-Dashboards im Repository gelöscht wird
- **THEN** verschwindet das Dashboard aus Home Assistant, und seine Aktivierung bleibt für den Fall gespeichert, dass die Datei zurückkehrt

### Requirement: Letzter gültiger Stand bleibt aktiv
Kann ein aktives Server-Dashboard nicht aktualisiert werden, SHALL Home Assistant den letzten gültigen Stand weiter anzeigen, auch nach einem Neustart. Eine fehlerhafte Datei MUST als Reparatur-Eintrag mit Dashboard und Grund gemeldet werden, der verschwindet, sobald die Datei wieder gültig ist.

#### Scenario: GitHub nicht erreichbar
- **WHEN** GitHub bei der Aktualisierung nicht erreichbar ist
- **THEN** bleiben alle Server-Dashboards unverändert verfügbar

#### Scenario: Neustart ohne Verbindung
- **WHEN** Home Assistant ohne Verbindung zu GitHub neu startet
- **THEN** sind die aktiven Server-Dashboards mit ihrem letzten gültigen Stand vorhanden

#### Scenario: Fehlerhafte Änderung
- **WHEN** eine Datei im Repository ungültiges YAML, keine Dashboard-Konfiguration oder `!include` bzw. `!secret` enthält
- **THEN** bleibt der letzte gültige Stand sichtbar und ein Reparatur-Eintrag nennt Dashboard und Grund

#### Scenario: Fehler behoben
- **WHEN** die Datei im Repository korrigiert und danach übernommen wurde
- **THEN** zeigt Home Assistant den neuen Stand und der Reparatur-Eintrag verschwindet

### Requirement: Hinweis auf das reservierte Suffix
Existiert in Home Assistant ein in der Oberfläche angelegtes Dashboard mit dem Suffix `-srv`, SHALL ein Reparatur-Eintrag es nennen und darauf hinweisen, dass es nicht gesichert wird. Der Eintrag MUST verschwinden, wenn es kein solches Dashboard mehr gibt.

#### Scenario: Dashboard mit reserviertem Suffix
- **WHEN** der Nutzer in der Oberfläche ein Dashboard `test-srv` anlegt
- **THEN** erscheint der Reparatur-Eintrag mit dessen Namen

#### Scenario: Dashboard entfernt
- **WHEN** der Nutzer dieses Dashboard in Home Assistant löscht
- **THEN** verschwindet der Eintrag
