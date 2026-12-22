# Design

## Context

`DashboardSyncManager` merkt geänderte Dashboards vor und schreibt sie nach der Ruhezeit. `async_commit_files` vergleicht nur Blob-SHAs und überschreibt jede Abweichung, nach einem Ref-Konflikt auch den gerade fremd gepushten Stand. Außerdem schreibt jede Sicherung alle Metadaten der Instanz in `dashboards.yaml`. Beides ist mit mehreren schreibenden Seiten unvereinbar.

`ServerDashboards` fragt GitHub bereits alle 5 Minuten ab, aber nur für `-srv`-Dateien.

Geprüft mit HA 2026.10.4: `lovelace/config/save`, `lovelace/dashboards/update` und `lovelace/dashboards/delete` funktionieren über `importer._async_call`, auch für `lovelace`. Speichern löst `lovelace_updated` aus, also auch eigene Schreibvorgänge. Inhalte liegen sofort auf der Platte, Metadaten erst nach 10 s.

## Goals / Non-Goals

**Goals:**
- Kein Stand geht unbemerkt verloren, auch nicht bei Absturz oder gleichzeitigem Push.
- Instanzen beruhigen sich: Ein übernommener Stand löst keinen neuen Commit aus.

**Non-Goals:**
- Zusammenführen innerhalb eines Dashboards.
- Schutz vor älteren Versionen der Integration im selben Repository.

## Decisions

### D1: Drei-Wege-Vergleich mit gemeinsamem Stand
Je Dashboard wird gespeichert: Blob-SHA der Datei, Prüfsumme der lokalen Konfiguration (Blob-SHA von `render_dashboard`) und die Metadaten. Eine Seite gilt als geändert, wenn sie vom gemeinsamen Stand abweicht. Zwei Prüfsummen sind nötig, weil von Hand bearbeitete Dateien anders formatiert sind als die erzeugten.

| lokal | Repository | Ergebnis |
| --- | --- | --- |
| gleich | gleich | nichts |
| geändert | gleich | ins Repository schreiben |
| gleich | geändert | in Home Assistant übernehmen |
| geändert | geändert, inhaltlich gleich | nur gemeinsamen Stand aktualisieren |
| geändert | geändert | Konflikt |
| gelöscht | gleich | Datei löschen |
| gelöscht | geändert | Datei behalten, gemeinsamen Stand vergessen |
| vorhanden | gelöscht | nachfragen |
| gelöscht | gelöscht | gemeinsamen Stand vergessen |

Ohne gemeinsamen Stand: nur lokal → schreiben; nur im Repository → anbieten wie bisher; beide gleich → gemeinsamen Stand anlegen; beide verschieden → Konflikt.

Inhalt und Metadaten werden getrennt verglichen, damit Titel hier und Karten dort kein Konflikt sind. Ist einer von beiden ein Konflikt, gilt das ganze Dashboard als Konflikt. „Inhaltlich gleich“ vergleicht die geparsten Daten, nicht den Text. Die Entscheidung ist eine reine Funktion ohne Home Assistant und GitHub, damit jede Zeile einzeln testbar ist.

Alternative: Zeitstempel vergleichen. Verworfen, weil Uhren abweichen und „neuer“ nicht heißt, dass die andere Änderung enthalten ist.

### D2: Kein blindes Überschreiben
Entscheidung und Commit beruhen auf demselben Commit-SHA. Meldet GitHub beim Ref-Update einen Konflikt, wird der ganze Abgleich mit frischem Stand wiederholt, nicht nur der Commit (höchstens drei Versuche, danach „Sync fehlgeschlagen“). Eine von GitHub gekürzte Dateiliste ist ein Fehler, sonst sähen fehlende Dateien wie Löschungen aus.

### D3: Gemeinsamer Stand erst nach dem Speichern
Der gemeinsame Stand wird erst fortgeschrieben, wenn beide Seiten ihn dauerhaft haben: nach dem Schreiben ins Repository mit dem Erfolg des Commits, nach dem Übernehmen erst, wenn der gelesene Stand auf der Platte (nach `SETTLE_SECONDS`) dem Repository entspricht. Sonst gälte nach einem Absturz der alte lokale Stand als neue Änderung und würde den neueren im Repository überschreiben. Bricht der Ablauf vorher ab, wiederholt der nächste Abgleich ihn gefahrlos.

Übernommen wird ebenso erst nach `SETTLE_SECONDS` seit der letzten lokalen Änderung. Unmittelbar vor dem Schreiben wird der lokale Stand erneut geprüft.

### D4: Eigene Schreibvorgänge erkennen
Ereignisse aus eigenen Schreibvorgängen dürfen keine Sicherung und keinen Hinweis auslösen. Während des Übernehmens gemeldete Pfade werden nicht vorgemerkt; ändert der Nutzer danach etwas, weicht der Stand ab und wird normal erkannt.

### D5: Ein gemeinsamer Abruf
Alle 5 Minuten fragt ein Abruf den neuesten Commit ab, für normale und Server-Dashboards zusammen. Ist er unverändert und nichts offen, bleibt es bei dieser einen Anfrage. Sonst werden Dateiliste, Index und nur geänderte Dateien geladen. Der Abruf übernimmt Änderungen und erkennt Konflikte; ins Repository geschrieben wird weiterhin nach der Ruhezeit, über „Beheben“ oder `sync_now`. Diese drei gleichen in beide Richtungen ab.

Beim Laden der Integration wird einmal vollständig verglichen. Das erfasst auch Änderungen während einer Ausschlusszeit oder während die Integration deaktiviert war. Lokale Abweichungen werden dabei vorgemerkt und nicht sofort geschrieben.

Verbindungsfehler beim Abruf werden nur einmal protokolliert, ein abgelehntes Token startet die erneute Anmeldung.

### D6: Konflikte und Löschungen als Reparatur-Einträge
Je Dashboard ein Eintrag (`conflict_<url_path>`, `deleted_<url_path>`) mit Auswahlmenü. Beide werden bei jedem Abgleich neu berechnet und nicht gespeichert; löst sich die Ursache auf, verschwindet der Eintrag. Betroffene Dashboards zählen nicht als „Sync ausstehend“ und halten andere nicht auf.

Die Auswahl gilt nur für den Stand im Repository, der beim Öffnen des Eintrags vorlag. Hat er sich geändert, wird nichts überschrieben und der Eintrag neu angezeigt.

- „Home Assistant“ schreibt den lokalen Stand; der andere bleibt im Git-Verlauf.
- „GitHub“ übernimmt den Stand aus dem Repository. Der lokale Stand geht verloren, darauf weist der Text hin.
- „Hier auch löschen“ löscht das Dashboard ohne Commit.
- „Behalten“ schreibt es wieder ins Repository.

### D7: Index nur für eigene Änderungen
In `dashboards.yaml` werden nur Einträge geändert, deren Metadaten diese Instanz geändert hat oder die fehlen. Alle anderen bleiben, solange ihre Datei existiert.

### D8: Fehlerhafte Dateien
Lässt sich eine geänderte Datei nicht lesen oder nicht übernehmen, bleibt das Dashboard in Home Assistant unverändert, die Datei wird nicht überschrieben und ein Reparatur-Eintrag nennt den Grund. Der bestehende Eintrag für Server-Dashboards wird dafür verallgemeinert. Wurde auch lokal geändert, ist es ein Konflikt; „GitHub“ steht dann nicht zur Wahl.

### D9: Version
0.3.1 als Vorabversion, 0.4.0 nach Archivieren und Freigabe.

## Risks / Trade-offs

- [Ein Dashboard ist im Editor geöffnet, während ein neuer Stand übernommen wird] → Speichert der Nutzer danach seine ältere Fassung, gilt das als neue Änderung und ersetzt die fremde. Sie bleibt im Git-Verlauf; steht in der README.
- [Instanz mit älterer Version im selben Repository] → README und Release Notes fordern, alle zu aktualisieren.
- [Zweite Instanz mit vielen abweichenden Dashboards] → Ein Eintrag je Dashboard; einmaliger Aufwand, dafür geht nichts verloren.
- [Entitäten und Custom Cards unterscheiden sich je Instanz] → Solche Dashboards abwählen; steht in der README.
- [Interne Befehle von Home Assistant ändern sich] → Fehler werden als Reparatur-Eintrag gemeldet, der Stand im Repository bleibt unberührt; Tests laufen gegen die echte Lovelace-Integration.
- [Verzögerung] → Eine Änderung erreicht andere Instanzen nach Ruhezeit plus höchstens 5 Minuten.

## Migration Plan

Beim ersten Start fehlt der gemeinsame Stand. Für gleiche Dashboards wird er still angelegt, abweichende ohne vorgemerkte Änderung erscheinen als Konflikt. Vorgemerkte Dashboards werden ebenso behandelt, weil unklar ist, worauf ihre Änderung beruht. Zurück auf 0.3.0 ist möglich: Die alte Version ignoriert das zusätzliche Feld, sichert dann aber wieder nur in eine Richtung.

## Open Questions

Keine.
