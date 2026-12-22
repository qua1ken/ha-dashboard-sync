# Spec Delta

## MODIFIED Requirements

### Requirement: Ausschlussliste
Die Integration SHALL alle UI-verwalteten Dashboards in beide Richtungen mit dem Repository abgleichen, ausgenommen die, die der Nutzer in den Optionen abgewählt und damit ausgeschlossen hat, und die mit dem Suffix `-srv`. Die Optionen MUST alle übrigen aktuell vorhandenen UI-verwalteten Dashboards zur Auswahl anbieten. Ein angehaktes Dashboard MUST bedeuten, dass es abgeglichen wird; standardmäßig MUST jedes Dashboard angehakt sein.

#### Scenario: Standardmäßig alle angehakt
- **WHEN** der Nutzer die Optionen öffnet, ohne je ein Dashboard abgewählt zu haben
- **THEN** sind alle angebotenen Dashboards angehakt

#### Scenario: Dashboard abwählen
- **WHEN** der Nutzer den Haken bei einem Dashboard entfernt und speichert
- **THEN** ist dieses Dashboard ausgeschlossen, alle anderen werden weiterhin abgeglichen, und beim nächsten Öffnen der Optionen ist nur dieses Dashboard nicht angehakt

#### Scenario: Dashboard wieder anhaken
- **WHEN** der Nutzer ein ausgeschlossenes Dashboard wieder anhakt und speichert
- **THEN** ist es nicht mehr ausgeschlossen und wird wieder abgeglichen, einschließlich der Änderungen, die in der Zwischenzeit auf einer der beiden Seiten entstanden sind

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

#### Scenario: Ausgeschlossenes Dashboard im Repository geändert
- **WHEN** die Datei eines ausgeschlossenen Dashboards im Repository geändert oder gelöscht wird
- **THEN** bleibt das Dashboard in Home Assistant unverändert und es erscheint kein Hinweis

#### Scenario: Ausschluss lässt vorhandene Datei bestehen
- **WHEN** ein bereits gesichertes Dashboard nachträglich ausgeschlossen wird
- **THEN** bleibt seine Datei im Repository unverändert erhalten

#### Scenario: Suffix für Server-Dashboards
- **WHEN** in der Oberfläche ein Dashboard mit dem Pfad `garten-srv` angelegt oder gespeichert wird
- **THEN** wird es weder gesichert noch unter „Diese Dashboards synchronisieren“ angeboten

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

#### Scenario: Übernommener Stand
- **WHEN** eine Änderung aus dem Repository in Home Assistant übernommen wurde
- **THEN** entsteht dafür weder ein Commit noch ein Hinweis „Sync ausstehend“

#### Scenario: Keine inhaltliche Änderung
- **WHEN** ein Dashboard gespeichert wurde, sein Inhalt aber dem Stand im Repository entspricht
- **THEN** wird kein Commit erzeugt und der Hinweis „Sync ausstehend“ trotzdem entfernt

### Requirement: Gelöschte Dashboards
Wird ein bereits gesichertes, eingeschlossenes Dashboard in Home Assistant gelöscht, SHALL die nächste Sicherung seine Datei aus dem Repository entfernen und es aus `dashboards.yaml` streichen. Wurde die Datei im Repository seit dem letzten Abgleich geändert, MUST sie erhalten bleiben.

#### Scenario: Dashboard gelöscht
- **WHEN** der Nutzer das Dashboard `handy` in Home Assistant löscht
- **THEN** entfernt die nächste Sicherung `dashboards/handy.yaml` aus dem Repository

#### Scenario: Im Repository inzwischen geändert
- **WHEN** der Nutzer das Dashboard `handy` löscht, während eine andere Instanz es geändert hat
- **THEN** bleibt `dashboards/handy.yaml` erhalten und wird unter „Aus dem Repository hinzufügen“ angeboten

### Requirement: Dashboard aus dem Repository anlegen
Speichert der Nutzer die Optionen mit angehakten Dashboards aus dem Repository, SHALL die Integration jedes davon mit dem Inhalt seiner Datei und den Metadaten aus `dashboards.yaml` in Home Assistant anlegen. Die Dashboards MUST ohne Neustart nutzbar sein. Nicht angehakte Dashboards MUST in Home Assistant und im Repository unverändert bleiben.

#### Scenario: Dashboard hinzufügen
- **WHEN** der Nutzer `dashboard-garten` anhakt und speichert
- **THEN** existiert das Dashboard in Home Assistant mit Inhalt, Titel, Icon, Sidebar-Sichtbarkeit und Admin-Beschränkung aus dem Repository

#### Scenario: Danach wird es gesichert
- **WHEN** ein hinzugefügtes Dashboard in Home Assistant geändert und gespeichert wird
- **THEN** wird es wie jedes andere eingeschlossene Dashboard abgeglichen und erscheint in den Optionen unter „Diese Dashboards synchronisieren“ angehakt

#### Scenario: Standard-Dashboard hinzufügen
- **WHEN** `lovelace` nur im Repository existiert, der Nutzer es anhakt und speichert
- **THEN** zeigt das Standard-Dashboard in Home Assistant den Inhalt aus dem Repository

#### Scenario: Sicherung direkt nach dem Hinzufügen
- **WHEN** unmittelbar nach dem Hinzufügen eine Sicherung ausgelöst wird
- **THEN** bleibt die Datei des Dashboards im Repository erhalten

### Requirement: Herkunft aus dem Repository kennzeichnen
Die Optionen SHALL Dashboards, die über „Aus dem Repository hinzufügen“ angelegt wurden, in der Auswahl der abzugleichenden Dashboards als aus GitHub stammend kennzeichnen. Die Kennzeichnung MUST Neustarts, Änderungen und Sicherungen überstehen und entfallen, wenn das Dashboard in Home Assistant gelöscht wird.

#### Scenario: Hinzugefügtes Dashboard in der Liste
- **WHEN** der Nutzer `dashboard-garten` aus dem Repository hinzugefügt hat und die Optionen erneut öffnet
- **THEN** steht es angehakt unter „Diese Dashboards synchronisieren“ und ist als aus GitHub stammend gekennzeichnet

#### Scenario: In Home Assistant angelegtes Dashboard
- **WHEN** ein Dashboard in Home Assistant selbst angelegt wurde
- **THEN** trägt es keine Kennzeichnung

#### Scenario: Gelöscht und neu angelegt
- **WHEN** ein gekennzeichnetes Dashboard in Home Assistant gelöscht, die Löschung gesichert und danach ein neues mit demselben Pfad in Home Assistant angelegt wird
- **THEN** trägt das neue Dashboard keine Kennzeichnung

### Requirement: Nur im Repository vorhandene Dashboards anbieten
Die Optionen SHALL alle Dashboards, deren Datei unter `dashboards/` im Repository liegt und die in Home Assistant nicht existieren, in einer eigenen Auswahl anbieten, getrennt von der Auswahl der abzugleichenden Dashboards. Standardmäßig MUST keines davon angehakt sein. Ohne Auswahl MUST keines davon angelegt werden.

#### Scenario: Dashboard nur im Repository
- **WHEN** das Repository `dashboards/dashboard-garten.yaml` enthält, es in Home Assistant kein Dashboard `dashboard-garten` gibt und der Nutzer die Optionen öffnet
- **THEN** wird es mit Titel und Pfad unter „Aus dem Repository hinzufügen“ angeboten und ist nicht angehakt

#### Scenario: Neues Dashboard einer anderen Instanz
- **WHEN** eine andere Instanz ein neues Dashboard sichert
- **THEN** wird es hier angeboten, aber nicht automatisch angelegt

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

## ADDED Requirements

### Requirement: Änderungen aus dem Repository übernehmen
Die Integration SHALL Änderungen an Inhalt und Metadaten eingeschlossener Dashboards, die nur im Repository entstanden sind, spätestens alle 5 Minuten sowie beim Dienst `sync_now` ohne Neustart in Home Assistant übernehmen. Die Herkunft der Änderung, andere Instanz oder direkte Bearbeitung auf GitHub, MUST dabei keine Rolle spielen.

#### Scenario: Änderung auf einer anderen Instanz
- **WHEN** Instanz A ein Dashboard ändert und sichert, das auf Instanz B unverändert ist
- **THEN** zeigt Instanz B nach spätestens 5 Minuten den neuen Stand

#### Scenario: Titel geändert
- **WHEN** Titel, Icon, Sidebar-Sichtbarkeit oder Admin-Beschränkung eines Dashboards in `dashboards.yaml` geändert werden
- **THEN** übernimmt Home Assistant sie nach spätestens 5 Minuten

#### Scenario: Verschiedene Teile geändert
- **WHEN** hier nur der Titel und im Repository nur der Inhalt eines Dashboards geändert wurde
- **THEN** gelten nach dem Abgleich auf beiden Seiten der neue Titel und der neue Inhalt

#### Scenario: Nur die Formatierung geändert
- **WHEN** in der Datei nur Kommentare oder Formatierung geändert wurden
- **THEN** bleiben Dashboard und Datei unverändert, bis der Inhalt in Home Assistant geändert wird

#### Scenario: GitHub nicht erreichbar
- **WHEN** GitHub beim Abruf nicht erreichbar ist
- **THEN** bleiben alle Dashboards unverändert und der Abruf wird später wiederholt

#### Scenario: Absturz während der Übernahme
- **WHEN** Home Assistant beendet wird, bevor ein übernommener Stand vollständig gespeichert ist
- **THEN** wird er nach dem Neustart erneut übernommen und der Stand im Repository nicht überschrieben

### Requirement: Fremde Änderungen nicht überschreiben
Eine Sicherung MUST NOT Änderungen im Repository überschreiben, die Home Assistant noch nicht übernommen hat, auch wenn sie erst während der Sicherung entstehen. Das gilt auch für Metadaten in `dashboards.yaml`.

#### Scenario: Titel auf einer anderen Instanz geändert
- **WHEN** eine andere Instanz den Titel eines Dashboards geändert hat und diese Instanz danach ein anderes Dashboard sichert
- **THEN** bleibt der geänderte Titel in `dashboards.yaml` erhalten

#### Scenario: Gleichzeitige Sicherung verschiedener Dashboards
- **WHEN** zwei Instanzen gleichzeitig verschiedene Dashboards sichern
- **THEN** enthält das Repository danach beide Änderungen

#### Scenario: Gleichzeitige Sicherung desselben Dashboards
- **WHEN** eine andere Instanz dasselbe Dashboard sichert, während die Sicherung hier läuft
- **THEN** bleibt deren Stand im Repository erhalten und hier wird ein Konflikt gemeldet

### Requirement: Konflikte entscheiden
Wurde ein Dashboard auf beiden Seiten unterschiedlich geändert, SHALL die Integration es nicht weiter abgleichen und einen Reparatur-Eintrag anzeigen, in dem der Nutzer die Fassung aus Home Assistant oder die aus GitHub wählt. Bis dahin MUST beide Fassungen unverändert bleiben. Andere Dashboards MUST weiter abgeglichen werden.

#### Scenario: Beide Seiten geändert
- **WHEN** ein Dashboard hier und auf einer anderen Instanz geändert wurde, bevor sie sich abgleichen konnten
- **THEN** erscheint unter Reparaturen ein Eintrag mit dem Namen des Dashboards, und keine Seite wird überschrieben

#### Scenario: Home Assistant gewählt
- **WHEN** der Nutzer die Fassung aus Home Assistant wählt
- **THEN** wird sie ins Repository geschrieben, der Eintrag verschwindet, und die andere Fassung bleibt im Git-Verlauf

#### Scenario: GitHub gewählt
- **WHEN** der Nutzer die Fassung aus GitHub wählt
- **THEN** ersetzt sie das Dashboard in Home Assistant und der Eintrag verschwindet

#### Scenario: Repository ändert sich vor der Auswahl
- **WHEN** sich die Datei erneut ändert, während der Eintrag geöffnet ist, und der Nutzer danach wählt
- **THEN** wird nichts überschrieben und der Konflikt mit dem neuen Stand erneut angezeigt

#### Scenario: Beide Seiten gleich geändert
- **WHEN** beide Seiten auf denselben Inhalt geändert wurden
- **THEN** entsteht kein Konflikt

#### Scenario: Erster Abgleich mit Unterschieden
- **WHEN** eine Instanz neu eingerichtet oder auf diese Version aktualisiert wird und ein Dashboard vom Stand im Repository abweicht
- **THEN** wird ein Konflikt gemeldet, statt eine Seite zu überschreiben

### Requirement: Im Repository gelöschte Dashboards
Wird die Datei eines abgeglichenen Dashboards im Repository gelöscht, SHALL ein Reparatur-Eintrag fragen, ob es in Home Assistant gelöscht oder behalten werden soll. Bis zur Entscheidung MUST das Dashboard in Home Assistant bestehen bleiben und nicht gesichert werden.

#### Scenario: Auf einer anderen Instanz gelöscht
- **WHEN** eine andere Instanz ein Dashboard löscht und die Löschung sichert
- **THEN** bleibt es hier vorhanden und ein Reparatur-Eintrag nennt es

#### Scenario: Hier auch löschen
- **WHEN** der Nutzer „Hier auch löschen“ wählt
- **THEN** ist das Dashboard in Home Assistant nicht mehr vorhanden und es entsteht kein Commit

#### Scenario: Behalten
- **WHEN** der Nutzer „Behalten“ wählt
- **THEN** wird das Dashboard wieder ins Repository geschrieben

#### Scenario: Datei kehrt zurück
- **WHEN** die Datei vor der Entscheidung wieder im Repository erscheint
- **THEN** verschwindet der Eintrag und das Dashboard wird wieder normal abgeglichen

### Requirement: Fehlerhafte Dateien im Repository
Lässt sich die geänderte Datei eines eingeschlossenen Dashboards nicht übernehmen, SHALL die Integration das Dashboard in Home Assistant und die Datei unverändert lassen und einen Reparatur-Eintrag mit Dashboard und Grund anzeigen. Der Eintrag MUST verschwinden, sobald die Datei übernommen werden konnte.

#### Scenario: Ungültiger Inhalt
- **WHEN** die Datei eines Dashboards auf GitHub so geändert wird, dass sie kein gültiges Dashboard mehr ist
- **THEN** bleibt das Dashboard in Home Assistant unverändert, die Datei wird nicht überschrieben und ein Eintrag nennt den Grund

#### Scenario: Datei korrigiert
- **WHEN** die Datei danach korrigiert wird
- **THEN** übernimmt Home Assistant den neuen Stand und der Eintrag verschwindet

#### Scenario: Auch hier geändert
- **WHEN** ein Dashboard hier geändert wurde und seine Datei im Repository fehlerhaft ist
- **THEN** wird ein Konflikt gemeldet, bei dem nur die Fassung aus Home Assistant zur Wahl steht
