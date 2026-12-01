# Simple Christmas Scheduler

A Home Assistant custom integration for scheduling seasonal lighting. Create
individual or group schedules with multiple named time windows, fixed times,
sunrise, or sunset triggers with optional offsets.

## Features

- Schedule lights and switches individually or in groups.
- Use fixed times or sunrise and sunset triggers.
- Add multiple named time windows to each schedule.
- Preview upcoming actions and the next seven days.
- Create schedules from built-in or saved templates.
- Manage schedules through the integration's options flow.

## Installation with HACS

This repository is not yet listed in the HACS default store. Add it as a
custom repository:

1. In Home Assistant, open **HACS → Integrations → ⋮ → Custom repositories**.
2. Enter `https://github.com/mythico007/simple_christmas_scheduler`.
3. Select **Integration** as the category and add the repository.
4. Install **Simple Christmas Scheduler** and restart Home Assistant.
5. Go to **Settings → Devices & services → Add integration** and select
   **Simple Christmas Scheduler**.

## Version shown in HACS

HACS uses the latest GitHub release as the installed version. When the
integration version is updated in `manifest.json`, the release workflow
publishes a matching GitHub release from the corresponding `CHANGELOG.md`
section.

## Migrating from version 1.x

Version 2.0 changes the integration domain to `simple_christmas_scheduler`.
Back up Home Assistant before upgrading. Remove the old integration entry and
install the integration from
`custom_components/simple_christmas_scheduler`. Remove the old
`custom_components/christmas_scheduler` directory if it remains after the
upgrade, then add the integration again.

Existing schedules are retained using the previous storage key. Entity IDs use
the new domain prefix, so update any manually configured dashboards and
automations as needed.

## Dashboard

An optional Lovelace card is available at
[`custom_components/simple_christmas_scheduler/lovelace.yaml`](custom_components/simple_christmas_scheduler/lovelace.yaml).
Copy its contents into an existing dashboard. The card requires the
**Auto-Entities** Lovelace card, available through HACS under **Frontend**.

![Screenshot of the Simple Christmas Scheduler Lovelace card](docs/images/lovelace_screenshots.png)

See [requirements](REQUIREMENTS.md) and the [changelog](CHANGELOG.md) for
additional details. German documentation is available in
[README.de.md](README.de.md), [REQUIREMENTS.de.md](REQUIREMENTS.de.md), and
[CHANGELOG.de.md](CHANGELOG.de.md).

Report bugs and request features in the
[GitHub issue tracker](https://github.com/mythico007/simple_christmas_scheduler/issues).

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE).

## Acknowledgements

This project was developed with assistance from AI tools.
