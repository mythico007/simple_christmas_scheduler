# Versionshistorie — Simple Christmas Scheduler

Die Integrationsversion steht in
`custom_components\simple_christmas_scheduler\manifest.json` und folgt
dem Schema **MAJOR.MINOR.PATCH**:

- **MAJOR:** inkompatible Änderungen.
- **MINOR:** neue, abwärtskompatible Funktionen.
- **PATCH:** Fehlerkorrekturen ohne neue Funktionen.

Bei jeder Veröffentlichung werden die Version im Manifest und dieses Protokoll
gemeinsam aktualisiert. Die Versionsnummer im Manifest ist die einzige Quelle
für die Release-Version; Home Assistant liest sie bei der Installation.
Nach dem Austausch der Dateien muss Home Assistant neu gestartet werden.

Die Konfigurationseintragsversion (`ConfigFlow.VERSION`) und die
Speicherformat-Version (`STORAGE_VERSION`) sind unabhängig davon. Sie werden
nur bei Änderungen des jeweiligen Datenformats samt Migration erhöht.

## 2.0.2

- Kategorie `helpers` und Schema für die ausschließliche Einrichtung über
  Konfigurationseinträge ergänzt.
- Screenshot der Lovelace-Karte in die Dokumentation aufgenommen.

## 2.0.1

- Apache License 2.0 hinzugefügt und AI-tool assistance in der README dokumentiert.

## 2.0.0

- Die Integrations-Domain und der Installationsordner heißen nun
  `simple_christmas_scheduler`. Bestehende Installationen müssen den alten
  Integrations-Eintrag entfernen und die neue Integration erneut hinzufügen.
- Gespeicherte Zeitpläne bleiben durch die unveränderte Storage-ID erhalten.
  Entity-IDs erhalten den neuen Domain-Präfix; manuell konfigurierte Verweise
  müssen gegebenenfalls angepasst werden.

## 1.7.0

- Die Lovelace-Karte zeigt jedes Zeitfenster unter seinem Zeitplan-Schalter
  in einer eigenen Zeile. Das bisherige Attribut `schedule` bleibt erhalten.
- Der globale Weihnachtsmodus wird durch einen integrierten, dauerhaft
  gespeicherten Schalter gesteuert und im Dashboard angezeigt. Ein bisheriger
  externer Helfer wird ersetzt; sein aktueller Zustand wird einmalig übernommen.
  Ist der Helfer nicht verfügbar, startet der neue Schalter ausgeschaltet.
- Das Speicherformat wird auf Version 3 angehoben. Vor dem Update sichern.

## 1.6.0

- Beim Erstellen eines Einzelzeitplans können vor dem Speichern weitere
  benannte Zeitfenster hinzugefügt werden, auch bei Nutzung einer Vorlage.

## 1.5.2

- Konfigurationsdialoge und Auswahlschritte unterscheiden Einzelzeitpläne
  und Gruppenzeitpläne eindeutig, auch bei Zeitfenstern und Vorlagen.
- Zeitplan-Schalter tragen entsprechend unterschiedliche Standardnamen;
  vorhandene Entity-IDs und selbst vergebene Namen bleiben erhalten.

## 1.5.1

- Beim Löschen eines Einzel- oder Gruppenzeitplans wird auch dessen
  Zeitplan-Schalter aus dem Home-Assistant-Entitätsregister entfernt.
  Bereits verwaiste Zeitplan-Schalter werden beim Neuladen bereinigt.

## 1.5.0

- Das erste Zeitfenster lässt sich beim Anlegen und Bearbeiten von Einzel- und
  Gruppenzeitplänen benennen.
- Beim Anlegen von Gruppen können vor dem Speichern weitere benannte
  Zeitfenster hinzugefügt werden.

## 1.4.0

- Einzel- und Gruppenzeitpläne unterstützen mehrere benannte Zeitfenster,
  die gemeinsam über einen Zeitplan-Schalter aktiviert werden.
- Zeitfenster erscheinen in der Vorschau und werden in Vorlagen sowie beim
  Herauslösen von Geräten vollständig übernommen.
- Bestehende Zeitpläne werden als Zeitfenster „Standard“ migriert. Das
  Speicherformat wird auf Version 2 angehoben; vor einem Downgrade sichern.

## 1.3.0

- Vorschau der nächsten Ein- und Ausschaltaktionen oder der nächsten sieben
  Tage im Dashboard; Sonnenzeiten werden für jeden Tag berechnet.
- Vordefinierte Vorlagen und eigene Vorlagen aus bestehenden Zeitplänen.
- Gruppenzeitpläne anhand eines Raums anlegen und die Geräte daraus auswählen.
- Lovelace-Karte und Word-Anleitung um die neuen Funktionen ergänzt.

## 1.2.0

- Gruppenzeitpläne für mehrere Geräte anlegen und gemeinsam bearbeiten.
- Geräte mit ihrem bisherigen Zeitplan aus einer Gruppe herauslösen.
- Mehrere Zeitpläne pro Gerät unterstützen; feste Überschneidungen werden
  abgelehnt und bei möglichen Überschneidungen mit Sonnenzeiten wird gewarnt.
- Bestehende Einzelzeitpläne und deren Schalter bleiben erhalten.

## 1.1.3

- Zeitgesteuerte Aktionen werden im Home-Assistant-Eventloop statt in einem
  Worker-Thread ausgeführt und können ihre Geräte wieder schalten.
- Listener werden beim Entladen nur einmal entfernt; bereits vorgemerkte
  Neuplanungen starten den Scheduler nach dem Entladen nicht erneut.
- Sonnenzeitpläne berücksichtigen den tatsächlichen Sonnenzeitpunkt auch
  nach dem Ereignis bei positivem Versatz und an Folgetagen.

## 1.1.2

- Änderungen an Zeitplänen und Weihnachtsmodus lösen nun zuverlässig das
  Neuladen der Integration aus. Zuvor konnten Timer und Zeitplan-Schalter
  nach dem Speichern unverändert bleiben.
- Feste Schaltzeiten akzeptieren sowohl `HH:MM` als auch `HH:MM:SS`.
- Bei gesperrtem Weihnachtsmodus wird kein veralteter nächster Schaltzeitpunkt
  mehr angezeigt.

## 1.1.1

- Statussensoren erhalten bei einer Neuanlage sprachunabhängige Entity-IDs,
  passend zur mitgelieferten Lovelace-Karte. Deutsche Anzeigenamen bleiben erhalten.
- Statussensoren verwenden nun die Home-Assistant-Basisklasse `SensorEntity`.
- Bereits registrierte Entity-IDs bleiben unverändert. Falls diese noch vom
  übersetzten Namen abgeleitet sind, müssen sie in den Entitätseinstellungen
  einmalig auf `sensor.christmas_scheduler_next_event`,
  `sensor.christmas_scheduler_active_devices` und
  `sensor.christmas_scheduler_last_action` geändert werden. Die Ziel-IDs dürfen
  nicht bereits von anderen Entitäten belegt sein.

## 1.1.0

### Neu

- Automatische Anzeige des eingestellten Zeitplans unter den Lovelace-Schaltern.
- Bedingt sichtbare Uhrzeit- und Abweichungsfelder im Zeitplan-Dialog.
- Erläuterungen zu Pflichtfeldern und optionalen Sonnen-Abweichungen.

### Korrigiert

- Bei festen Uhrzeiten ist keine Sonnen-Abweichung mehr erforderlich.
- Beim Bearbeiten bleiben die Werte ausgeblendeter Felder erhalten.
- Sichtbar geleerte Sonnen-Abweichungen werden als keine Abweichung gespeichert.

### Kompatibilität

- Der Konfigurationsdialog ist auf Home Assistant Core 2026.11.3 ausgerichtet.
- Bestehende gespeicherte Zeitpläne benötigen keine Datenmigration.

## 1.0.0

- Ausgangsversion der lokalen Integration mit Gerätezeitplänen,
  Sonnenereignissen, festen Uhrzeiten und optionalem Weihnachtsmodus.
