# dashboard-sync Specification

## Purpose

Sichert UI-verwaltete Home-Assistant-Dashboards automatisch und mit Versionsgeschichte in ein GitHub-Repository und zeigt in Home Assistant an, ob eine Sicherung aussteht oder fehlgeschlagen ist. Dashboards, die nur im Repository liegen, lassen sich in Home Assistant anlegen.

## Requirements

### Requirement: Einrichtung über die Oberfläche
Die Integration SHALL über die Home-Assistant-Oberfläche eingerichtet werden, mit Angabe von Repository (`owner/name`), Branch und Zugriffstoken. Die Einrichtung MUST den Zugriff auf Repository und Branch prüfen und bei Fehlern abbrechen, ohne die Integration anzulegen.

#### Scenario: Gültige Zugangsdaten
- **WHEN** der Nutzer ein erreichbares Repository, einen vorhandenen Branch und ein Token mit Schreibrecht angibt
- **THEN** wird die Integration angelegt und ist aktiv

#### Scenario: Ungültiges Token
- **WHEN** das angegebene Token abgelehnt wird
- **THEN** zeigt die Einrichtung den Fehler „Token ungültig“ an und legt keine Integration an

#### Scenario: Repository oder Branch nicht gefunden
- **WHEN** das Repository oder der Branch für das Token nicht existiert
- **THEN** zeigt die Einrichtung einen entsprechenden Fehler an und legt keine Integration an

### Requirement: Ausschlussliste
Die Integration SHALL alle UI-verwalteten Dashboards sichern, ausgenommen die, die der Nutzer in den Optionen abgewählt und damit ausgeschlossen hat, und die mit dem Suffix `-srv`. Die Optionen MUST alle übrigen aktuell vorhandenen UI-verwalteten Dashboards zur Auswahl anbieten. Ein angehaktes Dashboard MUST bedeuten, dass es gesichert wird; standardmäßig MUST jedes Dashboard angehakt sein.

#### Scenario: Standardmäßig alle angehakt
- **WHEN** der Nutzer die Optionen öffnet, ohne je ein Dashboard abgewählt zu haben
- **THEN** sind alle angebotenen Dashboards angehakt

#### Scenario: Dashboard abwählen
- **WHEN** der Nutzer den Haken bei einem Dashboard entfernt und speichert
- **THEN** ist dieses Dashboard ausgeschlossen, alle anderen werden weiterhin gesichert, und beim nächsten Öffnen der Optionen ist nur dieses Dashboard nicht angehakt

#### Scenario: Dashboard wieder anhaken
- **WHEN** der Nutzer ein ausgeschlossenes Dashboard wieder anhakt und speichert
- **THEN** ist es nicht mehr ausgeschlossen und seine nächste Änderung wird gesichert

#### Scenario: Alle Dashboards abgewählt
- **WHEN** der Nutzer alle Haken entfernt und speichert
- **THEN** sind alle angebotenen Dashboards ausgeschlossen

#### Scenario: Bestehende Ausschlüsse nach dem Update
- **WHEN** vor dem Update Dashboards ausgeschlossen waren und der Nutzer danach die Optionen öffnet
- **THEN** sind genau diese Dashboards nicht angehakt und bleiben ausgeschlossen

#### Scenario: Neues Dashboard ist automatisch eingeschlossen
- **WHEN** der Nutzer ein neues Dashboard anlegt und speichert
- **THEN** wird es gesichert, ohne dass die Optionen geändert werden müssen, und erscheint dort angehakt

#### Scenario: Dashboard entsteht bei geöffneten Optionen
- **WHEN** ein Dashboard angelegt wird, während das Optionsformular geöffnet ist, und der Nutzer das Formular danach speichert
- **THEN** wird das neue Dashboard nicht ausgeschlossen

#### Scenario: Ausgeschlossenes Dashboard wird ignoriert
- **WHEN** ein ausgeschlossenes Dashboard gespeichert wird
- **THEN** entsteht weder ein Hinweis „Sync ausstehend“ noch ein Commit für dieses Dashboard

#### Scenario: Ausschluss lässt vorhandene Datei bestehen
- **WHEN** ein bereits gesichertes Dashboard nachträglich ausgeschlossen wird
- **THEN** bleibt seine Datei im Repository unverändert erhalten

#### Scenario: Suffix für Server-Dashboards
- **WHEN** in der Oberfläche ein Dashboard mit dem Pfad `garten-srv` angelegt oder gespeichert wird
- **THEN** wird es weder gesichert noch unter „Diese Dashboards sichern“ angeboten

### Requirement: YAML-Dashboards sind nicht Teil der Sicherung
Dashboards, die in der Konfiguration von Home Assistant im YAML-Modus definiert sind, SHALL weder gesichert noch in den Optionen zur Auswahl angeboten werden.

#### Scenario: YAML-Dashboard vorhanden
- **WHEN** ein Dashboard im YAML-Modus konfiguriert ist
- **THEN** erscheint es nicht in den Optionen und wird nicht ins Repository geschrieben

### Requirement: Hinweis „Sync ausstehend“
Sobald ein eingeschlossenes Dashboard gespeichert wird, SHALL die Integration einen Reparatur-Eintrag „Sync ausstehend“ anzeigen, der die betroffenen Dashboards nennt. Der Eintrag MUST verschwinden, sobald die Sicherung erfolgreich war.

#### Scenario: Dashboard gespeichert
- **WHEN** der Nutzer ein eingeschlossenes Dashboard speichert
- **THEN** erscheint unter Reparaturen der Eintrag „Sync ausstehend“ mit dem Namen des Dashboards

#### Scenario: Mehrere Dashboards geändert
- **WHEN** vor der Sicherung zwei verschiedene Dashboards gespeichert werden
- **THEN** zeigt der eine Eintrag „Sync ausstehend“ beide Dashboards an

#### Scenario: Sicherung erfolgreich
- **WHEN** die ausstehenden Änderungen erfolgreich übertragen wurden
- **THEN** wird der Eintrag „Sync ausstehend“ entfernt

### Requirement: Sicherung nach Ruhezeit
Die Integration SHALL ausstehende Änderungen automatisch sichern, wenn seit der letzten Dashboard-Änderung die Ruhezeit verstrichen ist. Die Ruhezeit MUST in den Optionen einstellbar sein und standardmäßig 5 Minuten betragen.

#### Scenario: Ruhezeit verstreicht
- **WHEN** ein Dashboard gespeichert wird und danach für die Dauer der Ruhezeit keine weitere Änderung erfolgt
- **THEN** werden die ausstehenden Änderungen gesichert

#### Scenario: Weitere Änderung startet die Ruhezeit neu
- **WHEN** während der laufenden Ruhezeit erneut ein eingeschlossenes Dashboard gespeichert wird
- **THEN** beginnt die Ruhezeit von vorn und es erfolgt bis zu deren Ablauf keine Sicherung

### Requirement: Sofort synchronisieren
Der Eintrag „Sync ausstehend“ SHALL eine Beheben-Aktion anbieten, die die ausstehenden Änderungen sofort sichert, ohne das Ende der Ruhezeit abzuwarten.

#### Scenario: Nutzer klickt „Beheben“
- **WHEN** der Nutzer beim Eintrag „Sync ausstehend“ die Beheben-Aktion bestätigt
- **THEN** werden die ausstehenden Änderungen sofort gesichert und die laufende Ruhezeit verworfen

### Requirement: Ein Commit pro Sicherung
Jede Sicherung SHALL alle ausstehenden Änderungen in genau einem Commit auf den konfigurierten Branch übertragen. Die Commit-Nachricht MUST die betroffenen Dashboards nennen. Autor des Commits MUST der in Home Assistant eingestellte Name der Instanz sein.

#### Scenario: Mehrere Dashboards in einer Sicherung
- **WHEN** zwei Dashboards seit der letzten Sicherung geändert wurden
- **THEN** entsteht genau ein Commit, dessen Nachricht beide Dashboards nennt

#### Scenario: Autor ist die HA-Instanz
- **WHEN** die Instanz in Home Assistant den Namen „Zuhause“ trägt und eine Sicherung erfolgt
- **THEN** ist „Zuhause“ als Autor des Commits eingetragen

#### Scenario: Kein Instanzname gesetzt
- **WHEN** in Home Assistant kein Name für die Instanz eingestellt ist
- **THEN** ist „Home Assistant“ als Autor des Commits eingetragen

#### Scenario: Keine inhaltliche Änderung
- **WHEN** ein Dashboard gespeichert wurde, sein Inhalt aber dem Stand im Repository entspricht
- **THEN** wird kein Commit erzeugt und der Hinweis „Sync ausstehend“ trotzdem entfernt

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

### Requirement: Gelöschte Dashboards
Wird ein bereits gesichertes, eingeschlossenes Dashboard in Home Assistant gelöscht, SHALL die nächste Sicherung seine Datei aus dem Repository entfernen und es aus `dashboards.yaml` streichen.

#### Scenario: Dashboard gelöscht
- **WHEN** der Nutzer das Dashboard `handy` in Home Assistant löscht
- **THEN** entfernt die nächste Sicherung `dashboards/handy.yaml` aus dem Repository

### Requirement: Fehlgeschlagene Sicherung
Schlägt eine Sicherung fehl, SHALL die Integration die Änderungen als ausstehend behalten und einen Reparatur-Eintrag „Sync fehlgeschlagen“ mit dem Grund anzeigen. Dessen Beheben-Aktion MUST einen erneuten Versuch starten.

#### Scenario: GitHub nicht erreichbar
- **WHEN** GitHub bei einer Sicherung nicht erreichbar ist
- **THEN** erscheint „Sync fehlgeschlagen“ mit dem Grund und die Änderungen bleiben ausstehend

#### Scenario: Token abgelaufen
- **WHEN** GitHub das Token bei einer Sicherung ablehnt
- **THEN** erscheint „Sync fehlgeschlagen“ mit dem Hinweis, das Token zu erneuern

#### Scenario: Erneuter Versuch erfolgreich
- **WHEN** der Nutzer bei „Sync fehlgeschlagen“ die Beheben-Aktion bestätigt und die Sicherung gelingt
- **THEN** werden beide Reparatur-Einträge entfernt

### Requirement: Ausstehende Änderungen überstehen einen Neustart
Änderungen, die beim Neustart von Home Assistant noch nicht gesichert waren, SHALL nach dem Neustart weiterhin als ausstehend gelten und gesichert werden.

#### Scenario: Neustart während der Ruhezeit
- **WHEN** Home Assistant neu startet, bevor die Ruhezeit nach einer Dashboard-Änderung abgelaufen ist
- **THEN** wird nach dem Start der Hinweis „Sync ausstehend“ erneut angezeigt und die Änderung nach der Ruhezeit gesichert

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
