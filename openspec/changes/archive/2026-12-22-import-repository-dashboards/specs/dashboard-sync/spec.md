# Spec Delta

## ADDED Requirements

### Requirement: Nur im Repository vorhandene Dashboards anbieten
Die Optionen SHALL alle Dashboards, deren Datei unter `dashboards/` im Repository liegt und die in Home Assistant nicht existieren, in einer eigenen Auswahl anbieten, getrennt von der Auswahl der zu sichernden Dashboards. Standardmäßig MUST keines davon angehakt sein.

#### Scenario: Dashboard nur im Repository
- **WHEN** das Repository `dashboards/dashboard-garten.yaml` enthält, es in Home Assistant kein Dashboard `dashboard-garten` gibt und der Nutzer die Optionen öffnet
- **THEN** wird es mit Titel und Pfad unter „Aus dem Repository hinzufügen“ angeboten und ist nicht angehakt

#### Scenario: Keine Metadaten vorhanden
- **WHEN** ein solches Dashboard in `dashboards.yaml` nicht aufgeführt ist
- **THEN** wird es mit einem aus dem Pfad abgeleiteten Titel angeboten

#### Scenario: Nichts hinzuzufügen
- **WHEN** alle Dashboards des Repositorys in Home Assistant existieren
- **THEN** zeigen die Optionen die Auswahl „Aus dem Repository hinzufügen“ nicht an

#### Scenario: Pfad in Home Assistant belegt
- **WHEN** der Pfad einer Datei im Repository in Home Assistant bereits durch ein YAML-Dashboard oder eine andere Seite belegt ist
- **THEN** wird das Dashboard nicht angeboten

#### Scenario: Repository nicht lesbar
- **WHEN** GitHub beim Öffnen der Optionen nicht erreichbar ist oder das Token ablehnt
- **THEN** öffnen sich die Optionen mit einem Hinweis auf den Fehler, und die übrigen Einstellungen lassen sich ändern und speichern

### Requirement: Dashboard aus dem Repository anlegen
Speichert der Nutzer die Optionen mit angehakten Dashboards aus dem Repository, SHALL die Integration jedes davon mit dem Inhalt seiner Datei und den Metadaten aus `dashboards.yaml` in Home Assistant anlegen. Die Dashboards MUST ohne Neustart nutzbar sein. Nicht angehakte Dashboards MUST in Home Assistant und im Repository unverändert bleiben.

#### Scenario: Dashboard hinzufügen
- **WHEN** der Nutzer `dashboard-garten` anhakt und speichert
- **THEN** existiert das Dashboard in Home Assistant mit Inhalt, Titel, Icon, Sidebar-Sichtbarkeit und Admin-Beschränkung aus dem Repository

#### Scenario: Danach wird es gesichert
- **WHEN** ein hinzugefügtes Dashboard in Home Assistant geändert und gespeichert wird
- **THEN** wird es wie jedes andere eingeschlossene Dashboard gesichert und erscheint in den Optionen unter „Diese Dashboards sichern“ angehakt

#### Scenario: Standard-Dashboard hinzufügen
- **WHEN** `lovelace` nur im Repository existiert, der Nutzer es anhakt und speichert
- **THEN** zeigt das Standard-Dashboard in Home Assistant den Inhalt aus dem Repository

#### Scenario: Sicherung direkt nach dem Hinzufügen
- **WHEN** unmittelbar nach dem Hinzufügen eine Sicherung ausgelöst wird
- **THEN** bleibt die Datei des Dashboards im Repository erhalten

### Requirement: Herkunft aus dem Repository kennzeichnen
Die Optionen SHALL Dashboards, die über „Aus dem Repository hinzufügen“ angelegt wurden, in der Auswahl der zu sichernden Dashboards als aus GitHub stammend kennzeichnen. Die Kennzeichnung MUST Neustarts, Änderungen und Sicherungen überstehen und entfallen, wenn das Dashboard in Home Assistant gelöscht wird.

#### Scenario: Hinzugefügtes Dashboard in der Liste
- **WHEN** der Nutzer `dashboard-garten` aus dem Repository hinzugefügt hat und die Optionen erneut öffnet
- **THEN** steht es angehakt unter „Diese Dashboards sichern“ und ist als aus GitHub stammend gekennzeichnet

#### Scenario: In Home Assistant angelegtes Dashboard
- **WHEN** ein Dashboard in Home Assistant selbst angelegt wurde
- **THEN** trägt es keine Kennzeichnung

#### Scenario: Gelöscht und neu angelegt
- **WHEN** ein gekennzeichnetes Dashboard in Home Assistant gelöscht, die Löschung gesichert und danach ein neues mit demselben Pfad in Home Assistant angelegt wird
- **THEN** trägt das neue Dashboard keine Kennzeichnung

### Requirement: Hinweis auf die Rücksicherung
Nach dem Hinzufügen von Dashboards aus dem Repository SHALL ein Reparatur-Eintrag diese Dashboards nennen und darauf hinweisen, dass Änderungen in Home Assistant zurück nach GitHub gesichert werden und dort den bisherigen Stand ersetzen. Der Eintrag MUST bestehen bleiben, bis der Nutzer ihn bestätigt, auch nach einem Neustart. Er MUST NOT die Sicherung aufhalten.

#### Scenario: Hinweis erscheint
- **WHEN** der Nutzer ein Dashboard aus dem Repository hinzugefügt hat
- **THEN** erscheint unter Reparaturen der Hinweis mit dem Namen des Dashboards

#### Scenario: Hinweis bestätigen
- **WHEN** der Nutzer den Hinweis bestätigt
- **THEN** verschwindet er und erscheint für diese Dashboards nicht erneut, die Kennzeichnung in den Optionen bleibt

#### Scenario: Änderung vor der Bestätigung
- **WHEN** ein hinzugefügtes Dashboard geändert wird, während der Hinweis noch offen ist
- **THEN** wird die Änderung nach der Ruhezeit gesichert und der Hinweis bleibt bestehen

#### Scenario: Weitere Dashboards hinzugefügt
- **WHEN** weitere Dashboards hinzugefügt werden, während der Hinweis noch offen ist
- **THEN** nennt ein einziger Hinweis alle noch nicht bestätigten Dashboards

#### Scenario: Dashboard vor der Bestätigung gelöscht
- **WHEN** alle im Hinweis genannten Dashboards in Home Assistant gelöscht wurden und die Löschung gesichert ist
- **THEN** verschwindet der Hinweis

### Requirement: Fehler beim Hinzufügen
Kann ein angehaktes Dashboard nicht angelegt werden, SHALL die Integration im Optionsformular das betroffene Dashboard und den Grund nennen. Ein bestehendes Dashboard MUST dabei nie überschrieben werden, und die Datei im Repository MUST unverändert bleiben.

#### Scenario: Ungültige Datei
- **WHEN** die Datei eines angehakten Dashboards kein gültiges YAML ist oder keine Dashboard-Konfiguration enthält
- **THEN** nennt das Formular das Dashboard und den Grund, und es wird kein angehaktes Dashboard angelegt

#### Scenario: Pfad zwischenzeitlich belegt
- **WHEN** in Home Assistant ein Dashboard mit demselben Pfad entsteht, während das Formular geöffnet ist
- **THEN** meldet das Formular den Konflikt und das bestehende Dashboard bleibt unverändert

#### Scenario: Eingaben bleiben erhalten
- **WHEN** das Formular wegen eines Fehlers erneut angezeigt wird
- **THEN** sind die übrigen Eingaben des Nutzers weiterhin ausgewählt

## MODIFIED Requirements

### Requirement: Dateiformat im Repository
Jedes gesicherte Dashboard SHALL als YAML-Datei unter `dashboards/<url_path>.yaml` abgelegt werden, das Standard-Dashboard unter `dashboards/lovelace.yaml`. Zusätzlich MUST `dashboards.yaml` die Liste der gesicherten Dashboards mit Titel, Icon, Sidebar-Sichtbarkeit und Admin-Beschränkung enthalten. Vorhandene Einträge von Dashboards, die nicht gesichert werden, deren Datei aber im Repository liegt, MUST erhalten bleiben.

#### Scenario: Dashboard gesichert
- **WHEN** das Dashboard mit dem Pfad `energie` gesichert wird
- **THEN** enthält das Repository die Datei `dashboards/energie.yaml` mit seiner vollständigen Konfiguration als YAML

#### Scenario: Metadaten geändert
- **WHEN** der Nutzer Titel oder Icon eines eingeschlossenen Dashboards ändert
- **THEN** wird `dashboards.yaml` bei der nächsten Sicherung aktualisiert

#### Scenario: Sicherung bei nur im Repository vorhandenem Dashboard
- **WHEN** ein Dashboard nur im Repository existiert, in `dashboards.yaml` eingetragen ist und eine Sicherung anderer Dashboards läuft
- **THEN** bleiben seine Datei und sein Eintrag in `dashboards.yaml` unverändert
