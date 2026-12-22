# Dashboard Sync

Home-Assistant-Integration, die deine im UI bearbeiteten Dashboards mit einem GitHub-Repository synchronisiert – mit Versionsgeschichte und lesbaren Diffs. Mehrere Home-Assistant-Instanzen können sich ein Repository teilen und bleiben so auf demselben Stand.

- **Von Home Assistant nach GitHub:** Jede gespeicherte Änderung erscheint unter **Einstellungen → System → Reparaturen** als „Dashboard-Sicherung ausstehend“. Nach einer Ruhezeit (Standard: 5 Minuten ohne weitere Änderung) kommen alle Änderungen in **einem** Commit ins Repository. Mit **Beheben** geht es sofort.
- **Von GitHub nach Home Assistant:** Alle 5 Minuten werden Änderungen aus dem Repository übernommen, egal ob sie von einer anderen Instanz oder direkt von GitHub stammen.
- Wurde ein Dashboard an zwei Stellen geändert, [entscheidest du](#konflikte), welche Fassung gilt.
- Schlägt eine Sicherung fehl (z. B. GitHub nicht erreichbar, Token abgelaufen), erscheint „Dashboard-Sicherung fehlgeschlagen“; die Änderungen bleiben vorgemerkt.
- Neue Dashboards werden automatisch gesichert. Einzelne Dashboards kannst du in den Optionen abwählen.
- Dashboards, die nur im Repository liegen, kannst du in den Optionen [in Home Assistant anlegen](#dashboards-aus-dem-repository-hinzufügen).
- Dashboards, die nur im Repository gepflegt werden sollen, zeigt Home Assistant als [Server-Dashboards](#server-dashboards-schreibgeschützt) schreibgeschützt an.
- Als Commit-Autor steht der Name deiner Home-Assistant-Instanz (Einstellungen → System → Allgemein → Name).

## Voraussetzungen

- Home Assistant 2026.11 oder neuer (mit dem eingebauten Marketplace)
- Ein GitHub-Repository für die Sicherung, **möglichst privat**. Es muss mindestens einen Commit haben – lege es beim Erstellen mit einer README an.

## Installation

Die Installation erfolgt über den **Marketplace** von Home Assistant (**Einstellungen → Marketplace**, nur für Administratoren).

[![Im Marketplace öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=qua1ken&repository=ha-dashboard-sync&category=integration)

Ohne Button:

1. **Einstellungen → Marketplace** öffnen und oben rechts **Add from link** wählen.
2. Unter **GitHub link** `qua1ken/ha-dashboard-sync` eintragen und **Add** wählen. Falls der Marketplace nach einer GitHub-Verbindung fragt, diese bestätigen.
3. In **Dashboard Sync** auf **Install** klicken, die Version prüfen und erneut **Install** wählen.

Anschließend öffnet sich die [Einrichtung](#einrichtung). Verlangt der Marketplace einen Neustart, meldet er das unter **Einstellungen → System → Reparaturen**. Updates erscheinen unter **Einstellungen → Updates**.

## Zugriffstoken anlegen

Verwende ein *Fine-grained Personal Access Token*, das nur auf das Sicherungs-Repository zugreifen darf:

1. GitHub → **Settings** → **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**.
2. **Repository access:** *Only select repositories* → dein Sicherungs-Repository.
3. **Repository permissions:** **Contents** auf *Read and write* setzen. Weitere Rechte sind nicht nötig.
4. Ablaufdatum wählen, Token erzeugen und kopieren.

Läuft das Token ab, meldet Home Assistant das unter Reparaturen und bietet an, ein neues Token einzugeben, ohne die Integration neu einzurichten.

## Einrichtung

**Einstellungen → Geräte & Dienste → Integration hinzufügen → Dashboard Sync**

| Feld | Inhalt |
| --- | --- |
| **Repository** | `besitzer/name`, z. B. `anna/ha-dashboards` |
| **Branch** | Ziel-Branch, Standard `main`; muss existieren |
| **Zugriffstoken** | das Token aus dem vorigen Abschnitt |

Die Integration prüft Zugriff und Schreibrecht sofort. Danach werden alle Dashboards einmal vollständig gesichert. Liegt ein Dashboard schon mit anderem Inhalt im Repository, wird nichts überschrieben, sondern [nachgefragt](#konflikte).

## Optionen

**Einstellungen → Geräte & Dienste → Dashboard Sync → Konfigurieren**

- **Diese Dashboards synchronisieren:** Standardmäßig sind alle angehakt, auch später angelegte. Entferne den Haken, um ein Dashboard nicht mehr zu synchronisieren; Dashboard und Datei bleiben dann unabhängig voneinander bestehen. „· GitHub“ kennzeichnet Dashboards, die aus dem Repository hinzugefügt wurden.
- **Aus dem Repository hinzufügen:** Dashboards, die es nur im Repository gibt. Die Auswahl erscheint nur, wenn es solche gibt.
- **Server-Dashboards (schreibgeschützt):** Dashboards mit der Endung `-srv` im Repository. Angehakte zeigt Home Assistant an, abgewählte verschwinden dort; die Datei bleibt immer erhalten. Die Auswahl erscheint nur, wenn es solche gibt.
- **Ruhezeit:** Minuten ohne weitere Änderung, bis ins Repository geschrieben wird (1–1440).

## Mehrere Instanzen synchron halten

1. Installiere Dashboard Sync auf allen Instanzen **in derselben Version**. Versionen bis 0.3.0 sichern nur in eine Richtung und überschreiben fremde Änderungen.
2. Richte überall dasselbe Repository und denselben Branch ein.
3. Dashboards, die auf einer Instanz noch fehlen, hakst du dort unter **Aus dem Repository hinzufügen** an. Neue Dashboards werden nie ungefragt angelegt.

Eine Änderung ist nach der Ruhezeit im Repository und spätestens 5 Minuten später auf den anderen Instanzen. Schneller geht es mit **Beheben** auf der einen und `dashboard_sync.sync_now` auf der anderen Seite.

Verwendet ein Dashboard Entitäten oder benutzerdefinierte Karten, die es nur auf einer Instanz gibt, wähle es auf den anderen ab.

### Konflikte

Wurde ein Dashboard seit dem letzten Abgleich hier **und** im Repository geändert, wird keine Seite überschrieben. Unter **Reparaturen** wählst du die Fassung:

- **Home Assistant behalten:** Sie wird ins Repository geschrieben, die andere bleibt im Git-Verlauf.
- **GitHub übernehmen:** Sie ersetzt das Dashboard in Home Assistant. Die hiesige Fassung geht dabei verloren.

Bis dahin ruht nur dieses Dashboard, alle anderen laufen weiter. Titel und Inhalt werden getrennt verglichen: Ein neuer Titel hier und neue Karten dort sind kein Konflikt. Beim ersten Abgleich, also nach der Einrichtung oder dem Update von 0.3.0 oder älter, gilt jeder Unterschied als Konflikt.

### Löschen

- Löschst du ein Dashboard in Home Assistant, entfernt die nächste Sicherung seine Datei. Wurde sie im Repository inzwischen geändert, bleibt sie erhalten.
- Wird eine Datei im Repository gelöscht, zum Beispiel durch eine andere Instanz, bleibt das Dashboard hier bestehen. Unter **Reparaturen** wählst du **Hier auch löschen** oder **Behalten und wieder sichern**.

### Einen älteren Stand zurückholen

Stelle die Datei auf GitHub auf den gewünschten Stand zurück. Ist das Dashboard in Home Assistant seit dem letzten Abgleich unverändert, wird er spätestens nach 5 Minuten übernommen.

### Zu beachten

- Ist ein Dashboard gerade zum Bearbeiten geöffnet, während ein neuer Stand ankommt, ersetzt dein Speichern diesen neuen Stand. Er bleibt im Git-Verlauf.
- Ist eine Datei im Repository fehlerhaft, bleibt das Dashboard unverändert, und **Reparaturen** nennt den Grund.

## Dashboards aus dem Repository hinzufügen

Zum Beispiel nach einer Neuinstallation, nach versehentlichem Löschen oder um ein Dashboard einer anderen Instanz zu übernehmen:

1. In den Optionen unter **Aus dem Repository hinzufügen** die gewünschten Dashboards anhaken und speichern. Sie sind sofort in Home Assistant vorhanden, mit Titel, Icon und Sichtbarkeit aus `dashboards.yaml`.
2. Unter **Einstellungen → System → Reparaturen** erscheint der Hinweis „Dashboards aus GitHub hinzugefügt“: Diese Dashboards werden ab jetzt in beide Richtungen synchronisiert. Mit **Beheben** bestätigst du ihn. Synchronisiert wird auch ohne Bestätigung.

Zu beachten:

- Benutzerdefinierte Karten und Entitäten, die ein Dashboard verwendet, werden nicht mit angelegt.
- Beim Standard-Dashboard (`lovelace`) wird nur der Inhalt übernommen; Titel und Icon vergibt Home Assistant.
- Ein in Home Assistant gelöschtes Dashboard wird nur bis zur nächsten Sicherung angeboten; danach ist seine Datei aus dem Repository entfernt.

## Server-Dashboards (schreibgeschützt)

Endet der Dateiname eines Dashboards auf `-srv`, wird es nur im Repository gepflegt:

| | Normales Dashboard | Server-Dashboard |
| --- | --- | --- |
| Datei | `dashboards/dashboard-garten.yaml` | `dashboards/garten-srv.yaml` |
| In Home Assistant bearbeiten | ja | nein |
| Richtung | beide | nur GitHub → Home Assistant |
| Kommentare und Formatierung der Datei | gehen verloren, sobald du es in Home Assistant änderst | bleiben erhalten |

So richtest du eins ein:

1. Im Repository eine Datei wie `dashboards/garten-srv.yaml` mit der Dashboard-Konfiguration (`views:` …) anlegen.
2. Optional in `dashboards.yaml` unter `dashboards:` Titel, Icon und Sichtbarkeit eintragen. Ohne Eintrag heißt das Dashboard „Garten“.
   ```yaml
   - url_path: garten-srv
     title: Garten
     icon: mdi:flower
     show_in_sidebar: true
     require_admin: false
   ```
3. In den Optionen unter **Server-Dashboards** anhaken und speichern.

Änderungen im Repository übernimmt Home Assistant alle 5 Minuten oder sofort mit `dashboard_sync.sync_now`. Ist GitHub nicht erreichbar oder die Datei fehlerhaft, bleibt der letzte gültige Stand sichtbar; fehlerhafte Dateien erscheinen unter **Reparaturen**. Löschst du die Datei, verschwindet das Dashboard, bis sie zurückkehrt.

Zu beachten:

- Wer in das Repository schreiben darf, bestimmt den Inhalt dieser Dashboards.
- Beim Bearbeiten meldet Home Assistant „Die grafische Benutzeroberfläche ist im YAML-Modus nicht verfügbar“. Das ist beabsichtigt: Ändere stattdessen die Datei im Repository.
- `!secret` und `!include` sind nicht erlaubt.
- Kommentare in `dashboards.yaml` gehen verloren, sobald eine Sicherung Titel, Icon oder die Liste der Dashboards ändert.
- Die Dashboards werden von Dashboard Sync bereitgestellt. Entfernst oder deaktivierst du die Integration, verschwinden sie aus Home Assistant; die Dateien bleiben.
- Legst du in der Oberfläche selbst ein Dashboard mit der Endung `-srv` an, wird es nicht gesichert. Darauf weist ein Eintrag unter **Reparaturen** hin.

## Dienst

`dashboard_sync.sync_now` gleicht alle angehakten Dashboards sofort in beide Richtungen ab und aktualisiert die Server-Dashboards – z. B. für eine Automation:

```yaml
action: dashboard_sync.sync_now
```

## Aufbau des Repositorys

```
dashboards.yaml              Liste aller Dashboards im Repository: url_path, Titel, Icon, Sidebar, Admin-only
dashboards/
  lovelace.yaml              Standard-Dashboard
  dashboard-energie.yaml     ein YAML pro Dashboard, benannt nach dem url_path
  garten-srv.yaml            Server-Dashboard, wird von der Integration nie geändert
```

## Hinweise

- **Datenschutz:** Dashboards können interne Adressen, Namen oder Kamera-Links enthalten. Nutze ein privates Repository.
- **Schreibzugriff:** Wer in das Repository schreiben darf, kann alle angehakten Dashboards und die Server-Dashboards in Home Assistant ändern.
- **Token:** Home Assistant speichert das Token in seiner Konfiguration (`.storage`); es ist damit auch in HA-Backups enthalten. Gib ihm daher nur die oben genannten Rechte.
- **YAML-Dashboards** (in `configuration.yaml` definiert) werden nicht gesichert – sie sind bereits Dateien.

## Entwicklung

```bash
uv venv --python 3.14 .venv
uv pip install --python .venv -r requirements_test.txt
.venv/bin/pytest
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

### Versionen und Releases

Release Notes stehen in `release-notes/<Version>.md`. Fehlt die Datei, erzeugt GitHub sie automatisch.

Die Version steht in `manifest.json` und `pyproject.toml`. Kommt eine neue Version auf `main`, veröffentlicht der Workflow `release.yml` sie nach erfolgreichen Tests automatisch, mit der Version als Tag (ohne `v`):

- **Minor- und Major-Versionen** (`x.y.0`) als normales Release, das alle als Update erhalten.
- **Patch-Versionen** (`x.y.1`, `x.y.2`, …) als Vorabversion zum Testen. Home Assistant bietet sie nur an, wenn für Dashboard Sync die Entität **Pre-release** aktiviert und eingeschaltet ist (**Einstellungen → Geräte & Dienste → Marketplace**).
