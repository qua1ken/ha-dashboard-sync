# Proposal

## Why

Manche Dashboards sollen ausschließlich im Repository gepflegt werden und in Home Assistant nicht veränderbar sein, andere weiterhin in der Oberfläche. Kommentare eignen sich nicht als Kennzeichen, weil Home Assistant UI-Dashboards als JSON speichert und Kommentare beim nächsten Abgleich auch aus der Datei verschwinden. Der Dateiname ist dagegen stabil und auf beiden Seiten sichtbar.

## What Changes

- Dashboards, deren Pfad auf `-srv` endet (z. B. `dashboards/garten-srv.yaml`), sind **Server-Dashboards**: Das Repository ist maßgeblich, übertragen wird nur von GitHub nach Home Assistant.
- Die Optionen erhalten eine eigene Auswahl „Server-Dashboards (schreibgeschützt)“. Angehakte Dashboards erscheinen in Home Assistant, abgewählte verschwinden dort; die Datei bleibt in beiden Fällen unverändert. Neue sind zunächst nicht angehakt.
- Home Assistant zeigt sie schreibgeschützt an: Bearbeiten, Umbenennen und Löschen sind gesperrt.
- Änderungen im Repository werden alle 5 Minuten und beim Dienst `sync_now` übernommen, ohne Neustart. Ist GitHub nicht erreichbar oder eine Datei fehlerhaft, bleibt der letzte gültige Stand aktiv, auch nach einem Neustart.
- Fehlerhafte Dateien meldet ein Reparatur-Eintrag mit Dashboard und Grund.
- Dashboard Sync schreibt oder löscht nie eine Datei `dashboards/*-srv.yaml`. Kommentare und Formatierung bleiben erhalten.
- Ein in der Oberfläche angelegtes Dashboard mit dem Suffix `-srv` wird nicht gesichert; ein Reparatur-Eintrag weist darauf hin.
- Server-Dashboards erscheinen nicht unter „Diese Dashboards sichern“ und „Aus dem Repository hinzufügen“, und der Hinweis zur Rücksicherung entfällt für sie.

**Nicht Teil dieser Änderung:**
- Ein frei wählbares Suffix oder Abrufintervall.
- Sofortige Übernahme per Webhook.
- `!include` und `!secret` in Server-Dashboards.
- Umwandeln eines vorhandenen Dashboards in ein Server-Dashboard oder zurück (möglich durch Umbenennen der Datei im Repository und erneutes Anhaken).

## Capabilities

### New Capabilities
- `server-dashboards`: Dashboards mit dem Suffix `-srv`, die im Repository gepflegt und in Home Assistant schreibgeschützt bereitgestellt und aktuell gehalten werden.

### Modified Capabilities
- `dashboard-sync`: Dashboards mit dem Suffix `-srv` sind von der Sicherung ausgenommen; die Regel zu YAML-Dashboards gilt nur für die in der Konfiguration von Home Assistant definierten.

## Impact

- **Code:** neues Modul für Server-Dashboards; Options Flow, Sicherungsablauf, Kandidatensuche, Reparatur-Einträge, Dienst `sync_now`, Texte (de, en), README.
- **Home Assistant:** Nutzt interne Klassen und Daten der Lovelace-Integration, weil es keine offizielle Schnittstelle gibt. Wird Dashboard Sync entfernt oder nicht geladen, fehlen die Server-Dashboards in Home Assistant.
- **GitHub:** eine kleine Anfrage alle 5 Minuten, solange mindestens ein Server-Dashboard aktiv ist. Keine weiteren Rechte nötig.
- **Verhältnis zu `import-repository-dashboards`:** Dessen Code ist bereits auf `main` und wird mitgenutzt. Beide Changes lassen sich unabhängig voneinander testen und in beliebiger Reihenfolge archivieren.
