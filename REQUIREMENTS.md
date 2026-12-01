# Simple Christmas Scheduler — Requirements

## Integration

- A running Home Assistant instance with access to `custom_components`, or
  installation through HACS.
- The integration must be installed at
  `custom_components/simple_christmas_scheduler`. HACS places it there
  automatically. Restart Home Assistant after installation or updates.
- No additional Python packages are required.
- The Home Assistant **Sun** integration is optional. It is required only for
  sunrise and sunset triggers; fixed-time schedules work without it.
- Only one integration instance is supported.

## Lovelace dashboard

- The included
  `custom_components/simple_christmas_scheduler/lovelace.yaml` dashboard card
  requires **Auto-Entities**. Install it through HACS under **Frontend** and
  ensure its dashboard resource is available.
- The other cards used (`vertical-stack`, `markdown`, `grid`, `tile`, and
  `entities`) are built into Home Assistant.
- The YAML is a card to add to an existing dashboard, not a complete dashboard
  configuration.

See the [German requirements](REQUIREMENTS.de.md) for the original version.
