"""Tests for the schedule displayed by a scheduler switch."""

import importlib.util
import asyncio
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest


@pytest.fixture
def switch_module(monkeypatch):
    """Load the switch with minimal Home Assistant stand-ins."""
    for name in (
        "homeassistant",
        "homeassistant.components",
        "homeassistant.components.switch",
        "homeassistant.config_entries",
        "homeassistant.core",
        "homeassistant.helpers",
        "homeassistant.helpers.entity_platform",
        "homeassistant.helpers.entity_registry",
        "scheduler_test",
    ):
        module = ModuleType(name)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, name, module)

    sys.modules["homeassistant.components.switch"].SwitchEntity = type(
        "SwitchEntity", (), {}
    )
    sys.modules["homeassistant.config_entries"].ConfigEntry = object
    sys.modules["homeassistant.core"].HomeAssistant = object
    sys.modules["homeassistant.helpers.entity_platform"].AddEntitiesCallback = object
    registry = sys.modules["homeassistant.helpers.entity_registry"]
    registry.async_get = lambda hass: object()
    registry.async_entries_for_config_entry = lambda registry, entry_id: []

    root = Path(__file__).resolve().parents[1] / "custom_components" / "simple_christmas_scheduler"
    for name in ("const", "entity_cleanup", "switch"):
        full_name = f"scheduler_test.{name}"
        spec = importlib.util.spec_from_file_location(full_name, root / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, full_name, module)
        spec.loader.exec_module(module)
    return sys.modules["scheduler_test.switch"]


def test_switch_displays_current_schedule(switch_module):
    device = SimpleNamespace(
        enabled=True,
        on_type="sunset",
        on_time="18:00:00",
        on_offset="-00:30:00",
        off_type="time",
        off_time="23:00:00",
        off_offset="01:00:00",
    )
    storage = SimpleNamespace(get_schedule=lambda schedule_id: device)
    switch = switch_module.ScheduleSwitch(storage, None, "light.window", "Window")

    assert switch._attr_translation_key == "single_schedule"
    assert switch.extra_state_attributes["schedule"] == "🌇 -00:30:00 → 23:00:00"
    assert switch.extra_state_attributes["schedule_windows"] == [
        {"name": "Standard", "schedule": "🌇 -00:30:00 → 23:00:00"}
    ]
    device.off_type = "sunrise"
    device.off_offset = "00:15:00"
    assert switch.extra_state_attributes["schedule"] == "🌇 -00:30:00 → 🌅 +00:15:00"
    device.on_offset = "-00:00:00"
    assert switch.extra_state_attributes["schedule"] == "🌇 → 🌅 +00:15:00"


def test_switch_without_device_has_no_schedule(switch_module):
    storage = SimpleNamespace(get_schedule=lambda schedule_id: None)
    switch = switch_module.ScheduleSwitch(storage, None, "light.window", "Window")

    assert switch.extra_state_attributes == {}


def test_group_switch_represents_and_updates_all_members(switch_module):
    from unittest.mock import AsyncMock

    members = [
        SimpleNamespace(
            entity_id=entity_id, schedule_id=entity_id, group_id="group",
            name="Garden", enabled=True, group_enabled=True, on_type="time", on_time="18:00",
            display_name="Light left" if entity_id == "light.one" else None,
            on_offset="00:00:00", off_type="time", off_time="22:00",
            off_offset="00:00:00",
        )
        for entity_id in ("light.one", "light.two")
    ]
    storage = SimpleNamespace(
        get_devices=lambda: members, get_group=lambda group_id: members,
        get_schedule=lambda schedule_id: next(
            (member for member in members if member.schedule_id == schedule_id), None
        ),
        update_group=AsyncMock(),
    )
    coordinator = SimpleNamespace(async_schedule_next=AsyncMock())
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: (
            SimpleNamespace(attributes={"friendly_name": "Light right"})
            if entity_id == "light.two" else None
        )),
        data={
            "simple_christmas_scheduler": {
                "entry": {"storage": storage, "coordinator": coordinator}
            }
        },
    )
    entities = []
    asyncio.run(switch_module.async_setup_entry(
        hass, SimpleNamespace(entry_id="entry"), entities.extend
    ))
    assert len(entities) == 4
    switch = next(entity for entity in entities if isinstance(entity, switch_module.ScheduleSwitch))
    assert switch._attr_translation_key == "group_schedule"
    assert switch.extra_state_attributes["entities"] == ["light.one", "light.two"]
    assert switch.extra_state_attributes["scheduler_role"] == "group_schedule"
    assert switch.extra_state_attributes["scheduler_group_id"] == "group"
    member_switches = [
        entity for entity in entities
        if entity._attr_translation_key == "group_member_schedule"
    ]
    assert [entity._attr_translation_placeholders["name"] for entity in member_switches] == [
        "Light left", "Light right"
    ]
    assert member_switches[0].extra_state_attributes["scheduler_group_id"] == "group"
    switch.async_write_ha_state = lambda: None
    asyncio.run(switch.async_turn_off())
    storage.update_group.assert_awaited_once_with("group", {"enabled": False})
    member_switch = member_switches[0]
    assert member_switch._attr_unique_id.startswith("group_member_")
    storage.update_device = AsyncMock()
    member_switch.async_write_ha_state = lambda: None
    asyncio.run(member_switch.async_turn_off())
    storage.update_device.assert_awaited_once_with("light.one", {"enabled": False})


def test_setup_reconciles_old_switches_before_adding_current_ones(switch_module, monkeypatch):
    from unittest.mock import Mock

    member = SimpleNamespace(
        entity_id="light.one", schedule_id="one", group_id=None, name="Garden",
    )
    storage = SimpleNamespace(get_devices=lambda: [member])
    hass = SimpleNamespace(data={
        "simple_christmas_scheduler": {"entry": {"storage": storage, "coordinator": None}}
    })
    cleanup = Mock()
    monkeypatch.setattr(switch_module, "remove_orphaned_schedule_switches", cleanup)
    entities = []
    asyncio.run(switch_module.async_setup_entry(
        hass, SimpleNamespace(entry_id="entry"), entities.extend
    ))
    cleanup.assert_called_once_with(hass, "entry", [member])
    assert len(entities) == 2
    assert entities[1]._attr_unique_id == "one_schedule"


def test_global_mode_switch_persists_and_reschedules(switch_module):
    from unittest.mock import AsyncMock

    state = SimpleNamespace(enabled=True)

    async def set_enabled(enabled):
        state.enabled = enabled

    storage = SimpleNamespace(
        get_mode_enabled=lambda: state.enabled, set_mode_enabled=AsyncMock(side_effect=set_enabled)
    )
    coordinator = SimpleNamespace(async_schedule_next=AsyncMock())
    switch = switch_module.ChristmasModeSwitch(storage, coordinator)
    switch.async_write_ha_state = lambda: None
    assert switch.is_on
    assert switch.extra_state_attributes["scheduler_role"] == "christmas_mode"

    async def run():
        await switch.async_turn_off()
        assert not switch.is_on
        await switch.async_turn_on()
        assert switch.is_on

    asyncio.run(run())
    assert [call.args[0] for call in storage.set_mode_enabled.await_args_list] == [False, True]
    assert coordinator.async_schedule_next.await_count == 2


def test_switch_displays_all_named_windows(switch_module):
    window = SimpleNamespace(
        name="Morgens", on_type="time", on_time="06:00", on_offset="00:00:00",
        off_type="time", off_time="08:00", off_offset="00:00:00",
    )
    device = SimpleNamespace(
        window_name="Abends", extra_windows=[window], on_type="time", on_time="18:00",
        on_offset="00:00:00", off_type="time", off_time="23:00", off_offset="00:00:00",
    )
    storage = SimpleNamespace(get_schedule=lambda schedule_id: device)
    switch = switch_module.ScheduleSwitch(storage, None, "light.window", "Window")
    assert switch.extra_state_attributes["schedule"] == (
        "Abends: 18:00 → 23:00 | Morgens: 06:00 → 08:00"
    )
    assert switch.extra_state_attributes["schedule_windows"] == [
        {"name": "Abends", "schedule": "18:00 → 23:00"},
        {"name": "Morgens", "schedule": "06:00 → 08:00"},
    ]
