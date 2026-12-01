# Simple Christmas Scheduler — Changelog

The integration version is defined in
`custom_components/simple_christmas_scheduler/manifest.json` and follows
**MAJOR.MINOR.PATCH**:

- **MAJOR:** incompatible changes.
- **MINOR:** backward-compatible features.
- **PATCH:** bug fixes without new features.

Update the manifest version and this changelog together for each release. The
manifest is the source of truth for the release version. Restart Home Assistant
after replacing the integration files.

The config-entry version (`ConfigFlow.VERSION`) and storage format version
(`STORAGE_VERSION`) are independent. Increase them only when their respective
data formats change and a migration is needed.

## 2.0.2

- Added the `helpers` integration category and config-entry-only setup schema.
- Added a screenshot of the Lovelace card to the documentation.

## 2.0.1

- Added the Apache License 2.0 and documented AI-tool assistance in the README.

## 2.0.0

- Renamed the integration domain and installation directory to
  `simple_christmas_scheduler`. Existing installations must remove the old
  integration entry and add the renamed integration.
- Preserved stored schedules by keeping the existing storage key. Entity IDs
  now use the new domain prefix; manually configured references may need
  updating.

## 1.7.0

- The Lovelace card displays each time window on its own row below its schedule
  switch. The existing `schedule` attribute remains available.
- Replaced the external global Christmas-mode helper with a built-in,
  persistent switch shown on the dashboard. Its previous state is imported
  once; if the helper is unavailable, the new switch starts off.
- Increased the storage format to version 3. Back up before upgrading.

## 1.6.0

- Add more named time windows before saving a new individual schedule,
  including when using a template.

## 1.5.2

- Clarified whether configuration dialogs and selection steps apply to
  individual or group schedules, including windows and templates.
- Schedule switches now have distinct default names for individual and group
  schedules. Existing entity IDs and custom names are preserved.

## 1.5.1

- Removing an individual or group schedule also removes its schedule switch
  from Home Assistant's entity registry.
- Orphaned schedule switches are cleaned up when the integration reloads.

## 1.5.0

- Name the first time window when creating or editing individual and group
  schedules.
- Add more named windows before saving a new group schedule.

## 1.4.0

- Individual and group schedules support multiple named time windows, managed
  together by one schedule switch.
- Windows appear in previews and are preserved in templates and when detaching
  devices from groups.
- Existing schedules migrate to a window named "Default". The storage format
  was increased to version 2; back up before downgrading.

## 1.3.0

- Added previews of upcoming actions and the next seven days; sunrise and
  sunset times are calculated separately for each day.
- Added built-in templates and the ability to save templates from existing
  schedules.
- Added group schedules created by selecting an area and its devices.
- Updated the Lovelace card and Word guide.

## 1.2.0

- Added group schedules for managing multiple devices together.
- Devices can be detached from a group while retaining their previous
  schedules.
- Added multiple schedules per device. Fixed-time overlaps are rejected;
  potential overlaps involving sun triggers produce a warning.
- Existing individual schedules and their switches are preserved.

## 1.1.3

- Run time-triggered actions in the Home Assistant event loop instead of a
  worker thread.
- Ensure listeners and pending reschedules are safely handled when unloading.
- Account for actual sun-event times after the event when applying positive
  offsets and when scheduling following days.

## 1.1.2

- Schedule and Christmas-mode changes now reliably reload the integration.
- Fixed-time triggers accept both `HH:MM` and `HH:MM:SS`.
- A disabled Christmas mode no longer shows a stale next action.

## 1.1.1

- New status sensors receive language-independent entity IDs that match the
  included Lovelace card; German display names remain available.
- Status sensors now use Home Assistant's `SensorEntity` base class.
- Existing entity IDs remain unchanged. If an ID was derived from a translated
  name, it may need to be changed once to
  `sensor.christmas_scheduler_next_event`,
  `sensor.christmas_scheduler_active_devices`, or
  `sensor.christmas_scheduler_last_action`. Make sure the target ID is not
  already assigned to another entity.

## 1.1.0

### Added

- Automatically display the configured schedule below Lovelace switches.
- Show time and offset fields only when relevant.
- Explain required fields and optional sun offsets.

### Fixed

- Sun offsets are no longer required for fixed-time triggers.
- Preserve hidden values when editing schedules.
- Treat cleared, visible sun offsets as no offset.

### Compatibility

- The configuration flow targets Home Assistant Core 2026.11.3.
- Existing schedules require no data migration.

## 1.0.0

- Initial local integration with device schedules, sun events, fixed times, and
  an optional Christmas mode.

See the [German changelog](CHANGELOG.de.md) for the original version.
