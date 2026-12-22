# Design

## Context

Der Options Flow (`DashboardSyncOptionsFlow`) zeigt eine Mehrfachauswahl für `excluded_dashboards` und speichert sie unverändert in den Optionen des Config Entry. `sync.py` liest nur diese Ausschlussliste. Motivation: siehe proposal.md.

## Goals / Non-Goals

**Goals:**
- Umkehrung nur an der Formulargrenze; Speicherformat und Sicherungslogik bleiben gleich.

**Non-Goals:**
- Änderungen an `sync.py` oder am Schema bzw. der Version des Config Entry.

## Decisions

### D1: Gespeichert wird weiterhin die Ausschlussliste
Das Formular zeigt die eingeschlossenen Dashboards, gespeichert wird `excluded_dashboards`. Beim Anzeigen gilt `angehakt = angeboten − ausgeschlossen`, beim Speichern `ausgeschlossen = angeboten − angehakt`.

*Alternative:* Einschlussliste speichern. Verworfen: Später angelegte Dashboards stünden nicht darin und würden stillschweigend nicht gesichert; außerdem wäre eine Migration nötig.

### D2: Eigener Feldschlüssel `included_dashboards`
Das Formularfeld erhält die neue Konstante `CONF_INCLUDED = "included_dashboards"`, die nur im Formular vorkommt. `CONF_EXCLUDED` bleibt der Schlüssel in den Optionen.

*Alternative:* Den Schlüssel `excluded_dashboards` mit neuem Text weiterverwenden. Verworfen: Name und Bedeutung würden sich widersprechen.

### D3: Umkehrung gegen die angezeigte Liste
Der Flow merkt sich beim Anzeigen die angebotenen `url_path`s und rechnet beim Speichern gegen genau diese Liste. Würde die Dashboard-Liste beim Speichern neu gelesen, gälte ein zwischenzeitlich angelegtes Dashboard als abgewählt.

### D4: Leere Auswahl ist gültig
Das Feld bleibt optional. Fehlt es in der Eingabe oder ist es leer, sind alle angebotenen Dashboards ausgeschlossen. Die Vorauswahl wird als `suggested_value` gesetzt, nicht als `default`: Ein `default` würde bei fehlendem Feld wieder alle Dashboards einsetzen.

## Risks / Trade-offs

- [Nutzer sind die alte Bedeutung gewohnt und haken versehentlich falsch an] → Eindeutiger Feldname und Hilfetext; bestehende Ausschlüsse werden korrekt umgekehrt angezeigt.
- [Ausgeschlossene, inzwischen gelöschte Dashboards fallen beim Speichern aus der Liste] → Entspricht dem heutigen Verhalten. Wird später ein Dashboard mit demselben Pfad angelegt, wird es gesichert.
