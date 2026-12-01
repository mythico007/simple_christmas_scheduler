# Voraussetzungen für Simple Christmas Scheduler

## Integration

- Eine laufende Home-Assistant-Instanz mit Zugriff auf das Verzeichnis
  `custom_components`.
- Die Integrationsdateien müssen unter
  `custom_components/simple_christmas_scheduler` liegen. Bei Installation über HACS
  wird dieser Pfad automatisch verwendet. Home Assistant nach der Installation
  oder einem Update neu starten.
- Es sind keine zusätzlichen Python-Pakete erforderlich. Die Integration
  deklariert keine Paketabhängigkeiten.
- Die Integration `Sun` ist optional. Sie wird nur für Auslöser bei
  Sonnenaufgang oder Sonnenuntergang benötigt; feste Uhrzeiten funktionieren
  ohne sie.
- Es wird eine Instanz der Integration unterstützt.

## Lovelace-Dashboard

- Für die mitgelieferte
  `custom_components/simple_christmas_scheduler/lovelace.yaml` wird die
  Lovelace-Karte **Auto-Entities** benötigt. Sie kann über HACS im Bereich
  **Frontend** installiert werden; die Dashboard-Ressource muss anschließend
  verfügbar sein.
- Die übrigen verwendeten Karten (`vertical-stack`, `markdown`, `grid`,
  `tile` und `entities`) gehören zu Home Assistant.
- Die YAML-Karte wird manuell in ein bestehendes Dashboard eingefügt; sie ist
  keine vollständige Dashboard-Konfiguration.
