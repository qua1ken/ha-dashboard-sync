# Spec Delta

## MODIFIED Requirements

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
