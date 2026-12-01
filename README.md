# Christmas Scheduler

Eine Home-Assistant-Integration zum Planen saisonaler Beleuchtung. Sie
unterstützt einzelne Geräte und Gerätegruppen, mehrere benannte Zeitfenster,
feste Uhrzeiten und Sonnenaufgang/-untergang mit optionalem Versatz.

## Installation mit HACS

1. Öffne in Home Assistant **HACS → Integrationen**.
2. Suche nach **Christmas Scheduler** und installiere die Integration.
3. Starte Home Assistant neu.
4. Öffne **Einstellungen → Geräte & Dienste → Integration hinzufügen** und
   wähle **Christmas Scheduler**.

Falls das Repository noch nicht im HACS-Standardverzeichnis verfügbar ist,
füge die GitHub-Repository-URL in HACS über **⋮ → Benutzerdefinierte
Repositories** als Typ **Integration** hinzu.

## Verwendung

Nach dem Hinzufügen findest du die Zeitplanverwaltung in den Optionen des
Integrations-Eintrags. Dort lassen sich Einzel- und Gruppenzeitpläne,
Zeitfenster und Vorlagen verwalten. Zeitpläne können Geräte anhand fester
Uhrzeiten oder Sonnenereignissen schalten. Die Integration benötigt keine
zusätzlichen Python-Pakete; für Sonnenereignisse wird die Home-Assistant-
Integration **Sun** benötigt.

Eine optionale Dashboard-Karte liegt unter
[`custom_components/christmas_scheduler/lovelace.yaml`](custom_components/christmas_scheduler/lovelace.yaml).
Kopiere ihren Inhalt in ein Lovelace-Dashboard. Die Karte verwendet
**Auto-Entities**, das separat über HACS im Bereich **Frontend** installiert
werden muss.

Weitere Anforderungen und Hinweise stehen in
[REQUIREMENTS.md](REQUIREMENTS.md); Änderungen je Version in
[CHANGELOG.md](CHANGELOG.md).

Fehler und Funktionswünsche kannst du im
[GitHub-Issue-Tracker](https://github.com/mythico007/simple_christmas_scheduler/issues)
melden.
