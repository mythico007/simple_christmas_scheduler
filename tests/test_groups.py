"""Tests for linked schedules and conflict detection."""

import asyncio
import copy
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest


@pytest.fixture
def group_modules(monkeypatch):
    for name in (
        "homeassistant", "homeassistant.core", "homeassistant.helpers",
        "homeassistant.helpers.storage", "scheduler_groups_test",
    ):
        module = ModuleType(name)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, name, module)

    class Store:
        def __init__(self, *args):
            self.saved = None

        async def async_load(self):
            return copy.deepcopy(self.saved)

        async def async_save(self, data):
            self.saved = copy.deepcopy(data)

    sys.modules["homeassistant.core"].HomeAssistant = object
    sys.modules["homeassistant.helpers.storage"].Store = Store
    root = Path(__file__).resolve().parents[1] / "custom_components" / "simple_christmas_scheduler"
    for name in ("const", "storage", "conflicts"):
        full_name = f"scheduler_groups_test.{name}"
        spec = importlib.util.spec_from_file_location(full_name, root / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, full_name, module)
        spec.loader.exec_module(module)
    return SimpleNamespace(
        const=sys.modules["scheduler_groups_test.const"],
        storage=sys.modules["scheduler_groups_test.storage"],
        conflicts=sys.modules["scheduler_groups_test.conflicts"],
    )


def test_group_persists_edits_and_detaches_independently(group_modules):
    async def run():
        storage = group_modules.storage.ChristmasSchedulerStorage(None)
        template = group_modules.const.DeviceConfig(
            name="Garden", entity_id="light.one",
            on_type="time", on_time="18:00", off_type="time", off_time="22:00",
        )
        await storage.add_device(template)
        group_id = await storage.add_group(template, ["light.one", "light.two"])
        await storage.update_group(group_id, {"on_time": "19:00"})
        assert [d.on_time for d in storage.get_group(group_id)] == ["19:00", "19:00"]
        await storage.detach_from_group(group_id, "light.one")
        await storage.update_group(group_id, {"on_time": "20:00"})
        detached = next(
            d for d in storage.get_devices()
            if d.entity_id == "light.one" and d.schedule_id != "light.one"
        )
        assert detached.group_id is None and detached.on_time == "19:00"
        await storage.async_load()
        assert len(storage.get_devices()) == 3
        assert storage.get_schedule(detached.schedule_id).on_time == "19:00"
        assert storage.get_group(group_id)[0].on_time == "20:00"
        await storage.remove_group(group_id)
        assert len(storage.get_devices()) == 2
        assert storage.get_schedule("light.one") is not None

    asyncio.run(run())


def test_domain_rename_keeps_existing_storage_key(group_modules):
    assert group_modules.const.DOMAIN == "simple_christmas_scheduler"
    assert group_modules.const.STORAGE_KEY == "christmas_scheduler"


def test_legacy_and_multiple_individual_schedules_keep_distinct_ids(group_modules):
    async def run():
        storage = group_modules.storage.ChristmasSchedulerStorage(None)
        old_data = {
            "devices": [{
                "name": "Window", "entity_id": "light.window",
                "on_type": "time", "on_time": "18:00",
                "off_type": "time", "off_time": "20:00",
            }],
            "christmas_mode_entity": None,
        }
        assert group_modules.const.STORAGE_VERSION == 5
        storage.store.saved = await storage.store._async_migrate_func(1, old_data)
        await storage.async_load()
        legacy = storage.get_schedule("light.window")
        assert legacy.window_name == "Standard" and legacy.extra_windows == []
        await storage.add_device(group_modules.const.DeviceConfig(
            name="Later", entity_id="light.window",
            on_type="time", on_time="21:00", off_type="time", off_time="23:00",
        ))
        schedules = storage.get_devices()
        assert legacy.schedule_id == "light.window"
        assert len({device.schedule_id for device in schedules}) == 2
        await storage.remove_device(schedules[1].schedule_id)
        assert storage.get_schedule("light.window") is not None
        with pytest.raises(NotImplementedError):
            await storage.store._async_migrate_func(99, old_data)

    asyncio.run(run())


def test_group_enable_overrides_individual_member_switches(group_modules):
    async def run():
        storage = group_modules.storage.ChristmasSchedulerStorage(None)
        template = group_modules.const.DeviceConfig(
            name="Garden", entity_id="light.one", enabled=False,
            on_type="time", on_time="18:00", off_type="time", off_time="22:00",
        )
        group_id = await storage.add_group(template, ["light.one", "light.two"])
        members = storage.get_group(group_id)
        assert all(member.group_enabled is False and member.enabled for member in members)

        await storage.update_device(members[0].schedule_id, {"enabled": False})
        await storage.update_group(group_id, {"enabled": True})
        members = storage.get_group(group_id)
        assert [(member.enabled, member.group_enabled) for member in members] == [
            (False, True), (True, True)
        ]
        await storage.update_group(group_id, {"enabled": False})
        assert all(not member.group_enabled for member in storage.get_group(group_id))
        await storage.async_load()
        assert all(not member.group_enabled for member in storage.get_group(group_id))

    asyncio.run(run())


def test_group_member_display_name_persists_per_device(group_modules):
    async def run():
        storage = group_modules.storage.ChristmasSchedulerStorage(None)
        template = group_modules.const.DeviceConfig(
            name="Garden", entity_id="light.one",
            on_type="time", on_time="18:00", off_type="time", off_time="22:00",
        )
        group_id = await storage.add_group(template, ["light.one", "light.two"])
        members = storage.get_group(group_id)
        await storage.update_device(members[0].schedule_id, {"display_name": "Tree left"})
        await storage.update_device(members[1].schedule_id, {"display_name": "  "})
        await storage.async_load()

        assert [member.display_name for member in storage.get_group(group_id)] == [
            "Tree left", None
        ]
        with pytest.raises(ValueError, match="display_name"):
            await storage.update_group(group_id, {"display_name": "Shared name"})

    asyncio.run(run())


def test_legacy_group_enabled_state_migrates_to_group_switch(group_modules):
    async def run():
        storage = group_modules.storage.ChristmasSchedulerStorage(None)
        storage.store.saved = {
            "devices": [
                {"name": "Garden", "entity_id": "light.one", "schedule_id": "one",
                 "group_id": "group", "enabled": False},
                {"name": "Garden", "entity_id": "light.two", "schedule_id": "two",
                 "group_id": "group", "enabled": False},
            ],
            "templates": [],
        }
        await storage.async_load()
        assert [
            (member.enabled, member.group_enabled) for member in storage.get_group("group")
        ] == [(True, False), (True, False)]

    asyncio.run(run())


@pytest.mark.parametrize(
    ("helper_state", "expected"),
    [(None, False), ("unknown", False), ("unavailable", False), ("off", False), ("on", True)],
)
def test_old_global_helper_state_is_migrated_once(group_modules, helper_state, expected):
    async def run():
        states = {"input_boolean.christmas": SimpleNamespace(state=helper_state)} if helper_state else {}
        hass = SimpleNamespace(states=SimpleNamespace(get=states.get))
        storage = group_modules.storage.ChristmasSchedulerStorage(hass)
        old_data = {"devices": [], "christmas_mode_entity": "input_boolean.christmas"}
        storage.store.saved = await storage.store._async_migrate_func(2, old_data)
        await storage.async_load()
        assert storage.get_mode_enabled() is expected
        assert storage.data["christmas_mode_entity"] is None
        states["input_boolean.christmas"] = SimpleNamespace(state="on" if not expected else "off")
        await storage.async_load()
        assert storage.get_mode_enabled() is expected
        await storage.set_mode_enabled(not expected)
        await storage.async_load()
        assert storage.get_mode_enabled() is (not expected)

    asyncio.run(run())


def test_new_mode_defaults_to_enabled_without_a_helper(group_modules):
    async def run():
        storage = group_modules.storage.ChristmasSchedulerStorage(None)
        await storage.async_load()
        assert storage.get_mode_enabled() is True
        await storage.set_mode_enabled(False)
        await storage.async_load()
        assert storage.get_mode_enabled() is False

    asyncio.run(run())


def test_custom_template_persists_without_device_binding(group_modules):
    async def run():
        storage = group_modules.storage.ChristmasSchedulerStorage(None)
        schedule = group_modules.const.DeviceConfig(
            name="Garden", entity_id="light.one", on_type="time", on_time="18:30",
            off_type="time", off_time="22:00", group_id="group",
        )
        await storage.add_template("Abends", schedule)
        await storage.async_load()
        template = storage.get_templates()[0]
        assert template["name"] == "Abends" and template["on_time"] == "18:30"
        assert "entity_id" not in template and "group_id" not in template
        assert await storage.remove_template(template["id"])
        assert storage.get_templates() == []

    asyncio.run(run())


def test_group_windows_detach_and_template_survive_reload(group_modules):
    async def run():
        storage = group_modules.storage.ChristmasSchedulerStorage(None)
        const = group_modules.const
        parent = const.DeviceConfig(
            name="Garden", entity_id="light.one", on_type="time", on_time="18:00",
            off_type="time", off_time="22:00",
        )
        group_id = await storage.add_group(parent, ["light.one", "light.two"])
        members = storage.get_group(group_id)
        morning = const.TimeWindow(
            name="Morgens", window_id="morning", on_type="time", on_time="06:00",
            off_type="time", off_time="08:00",
        )
        assert await storage.save_window(members[0].schedule_id, group_id, morning, adding=True)
        assert all(m.extra_windows[0].name == "Morgens" for m in storage.get_group(group_id))
        await storage.detach_from_group(group_id, "light.one")
        await storage.save_window(
            storage.get_group(group_id)[0].schedule_id, group_id,
            const.TimeWindow(
                name="Frueh", window_id="morning", on_type="time", on_time="05:00",
                off_type="time", off_time="08:00",
            ),
            adding=False,
        )
        detached = next(item for item in storage.get_devices() if item.entity_id == "light.one")
        assert detached.extra_windows[0].name == "Morgens"
        assert storage.get_group(group_id)[0].extra_windows[0].name == "Frueh"
        await storage.add_template("Complete", detached)
        await storage.async_load()
        assert storage.get_templates()[0]["extra_windows"][0]["on_time"] == "06:00"
        assert storage.get_schedule(detached.schedule_id).extra_windows[0].name == "Morgens"
        assert await storage.remove_window(detached.schedule_id, None, "main")
        promoted = storage.get_schedule(detached.schedule_id)
        assert promoted.window_name == "Morgens" and promoted.on_time == "06:00"
        assert not await storage.remove_window(detached.schedule_id, None, "main")

    asyncio.run(run())


def test_new_group_persists_named_windows_for_all_members(group_modules):
    async def run():
        storage = group_modules.storage.ChristmasSchedulerStorage(None)
        const = group_modules.const
        parent = const.DeviceConfig(
            name="Garden", entity_id="light.one", window_name="Abends",
            on_type="time", on_time="18:00", off_type="time", off_time="22:00",
            extra_windows=[const.TimeWindow(
                name="Morgens", window_id="morning", on_type="time", on_time="06:00",
                off_type="time", off_time="08:00",
            )],
        )
        group_id = await storage.add_group(parent, ["light.one", "light.two"])
        await storage.async_load()
        assert [(d.window_name, d.extra_windows[0].name) for d in storage.get_group(group_id)] == [
            ("Abends", "Morgens"), ("Abends", "Morgens")
        ]
        await storage.update_group(group_id, {"window_name": "Abend"})
        await storage.async_load()
        assert all(d.window_name == "Abend" for d in storage.get_group(group_id))

    asyncio.run(run())


def test_new_individual_schedule_persists_all_windows(group_modules):
    async def run():
        storage = group_modules.storage.ChristmasSchedulerStorage(None)
        const = group_modules.const
        device = const.DeviceConfig(
            name="Garden", entity_id="light.one", window_name="Abends",
            on_type="time", on_time="18:00", off_type="time", off_time="22:00",
            extra_windows=[const.TimeWindow(
                name="Morgens", window_id="morning", on_type="time", on_time="06:00",
                off_type="time", off_time="08:00",
            )],
        )
        await storage.add_device(device)
        await storage.async_load()
        saved = storage.get_schedule("light.one")
        assert saved.window_name == "Abends"
        assert [(window.name, window.on_time) for window in saved.extra_windows] == [
            ("Morgens", "06:00")
        ]

    asyncio.run(run())


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (("18:00", "22:00"), ("21:00", "23:00"), "overlap"),
        (("18:00", "22:00"), ("22:00", "23:00"), None),
        (("22:00", "02:00"), ("01:00", "03:00"), "overlap"),
        (("22:00", "02:00"), ("02:00", "04:00"), None),
        (("22:00", "02:00"), ("21:00", "23:00"), "overlap"),
    ],
)
def test_daily_intervals_handle_midnight_and_boundaries(
    group_modules, first, second, expected
):
    device = group_modules.const.DeviceConfig
    a = device(name="a", entity_id="light.a", on_type="time", on_time=first[0],
               off_type="time", off_time=first[1])
    b = device(name="b", entity_id="light.a", on_type="time", on_time=second[0],
               off_type="time", off_time=second[1])
    assert group_modules.conflicts.schedule_conflict(a, b) == expected


def test_solar_overlap_is_uncertain(group_modules):
    device = group_modules.const.DeviceConfig
    solar = device(name="solar", entity_id="light.a", on_type="sunset")
    fixed = device(name="fixed", entity_id="light.a", on_type="time",
                   on_time="18:00", off_time="22:00")
    assert group_modules.conflicts.schedule_conflict(solar, fixed) == "uncertain"
    assert group_modules.conflicts.schedule_conflict(solar, copy.copy(solar)) == "overlap"
