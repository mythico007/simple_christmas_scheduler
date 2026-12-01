"""Tests for conditional schedule fields."""

import asyncio
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import probatio
import pytest


@pytest.fixture
def flow_module(monkeypatch):
    for name in (
        "homeassistant",
        "homeassistant.config_entries",
        "homeassistant.data_entry_flow",
        "homeassistant.helpers",
        "homeassistant.helpers.selector",
        "homeassistant.helpers.entity_registry",
        "homeassistant.helpers.device_registry",
        "scheduler_flow_test",
    ):
        module = ModuleType(name)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, name, module)

    class Required(probatio.Required):
        def __init__(self, *args, visible=None, **kwargs):
            super().__init__(*args, **kwargs)
            self.visible = visible

    class Optional(probatio.Optional):
        def __init__(self, *args, visible=None, **kwargs):
            super().__init__(*args, **kwargs)
            self.visible = visible

    data_entry_flow = sys.modules["homeassistant.data_entry_flow"]
    data_entry_flow.Required = Required
    data_entry_flow.Optional = Optional

    class ConfigFlow:
        def __init_subclass__(cls, **kwargs):
            super().__init_subclass__()

    config_entries = sys.modules["homeassistant.config_entries"]
    config_entries.ConfigFlow = ConfigFlow
    config_entries.OptionsFlow = object

    selector = sys.modules["homeassistant.helpers.selector"]
    class Selector:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs

        def __call__(self, value):
            return value

    for name in (
        "EntitySelector",
        "EntitySelectorConfig",
        "SelectSelector",
        "SelectSelectorConfig",
        "TextSelector",
        "TextSelectorConfig",
        "TimeSelector",
        "AreaSelector",
    ):
        setattr(selector, name, Selector)
    selector.SelectSelectorMode = SimpleNamespace(DROPDOWN="dropdown")

    sys.modules["homeassistant.helpers.entity_registry"].async_get = lambda hass: SimpleNamespace(
        async_get_entity_id=lambda *args: None,
    )
    root = Path(__file__).resolve().parents[1] / "custom_components" / "simple_christmas_scheduler"
    for name in ("const", "conflicts", "entity_cleanup", "config_flow"):
        full_name = f"scheduler_flow_test.{name}"
        spec = importlib.util.spec_from_file_location(full_name, root / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, full_name, module)
        spec.loader.exec_module(module)
    return sys.modules["scheduler_flow_test.config_flow"]


def schedule(**changes):
    values = {
        "name": "Window",
        "window_name": "Standard",
        "entity_id": "light.window",
        "enabled": True,
        "on_type": "time",
        "on_time": "18:00:00",
        "off_type": "time",
        "off_time": "23:00:00",
    }
    return {**values, **changes}


def test_offsets_are_optional_and_suggest_existing_values(flow_module):
    device = flow_module.DeviceConfig(name="Window", entity_id="light.window")
    schema = flow_module._device_schema(device)
    offsets = {
        key.schema: key
        for key in schema.schema
        if key.schema in ("on_offset", "off_offset")
    }
    assert all(type(key).__name__ == "Optional" for key in offsets.values())
    assert offsets["on_offset"].description["suggested_value"] == "-00:30:00"


@pytest.mark.parametrize("direction", ["on", "off"])
def test_time_and_sun_fields_have_complementary_visibility(flow_module, direction):
    schema = flow_module._device_schema()
    markers = {key.schema: key for key in schema.schema}
    clock = markers[f"{direction}_time"]
    offset = markers[f"{direction}_offset"]

    assert isinstance(clock, probatio.Required)
    assert clock.visible == {"field": f"{direction}_type", "value": "time"}
    assert isinstance(offset, probatio.Optional)
    assert offset.visible == {
        "field": f"{direction}_type",
        "operator": "in",
        "value": ["sunrise", "sunset"],
    }


@pytest.mark.parametrize("on_type", ["time", "sunrise", "sunset"])
@pytest.mark.parametrize("off_type", ["time", "sunrise", "sunset"])
def test_visible_schema_accepts_only_relevant_schedule_fields(
    flow_module, on_type, off_type
):
    schema = flow_module._device_schema()
    data = schedule(on_type=on_type, off_type=off_type)
    if on_type != "time":
        data.pop("on_time")
        data["on_offset"] = "-00:30:00"
    if off_type != "time":
        data.pop("off_time")
        data["off_offset"] = "00:15:00"

    def is_visible(marker):
        condition = getattr(marker, "visible", None)
        if condition is None:
            return True
        value = data[condition["field"]]
        if condition.get("operator") == "in":
            return value in condition["value"]
        return value == condition["value"]

    visible_schema = probatio.Schema(
        {key: value for key, value in schema.schema.items() if is_visible(key)}
    )
    assert visible_schema(data) == data
    for direction in ("on", "off"):
        if data[f"{direction}_type"] == "time":
            incomplete = dict(data)
            incomplete.pop(f"{direction}_time")
            with pytest.raises(probatio.Invalid):
                visible_schema(incomplete)


def test_fixed_times_do_not_require_offsets(flow_module):
    data = schedule(on_offset="ignored")
    assert flow_module.ChristmasSchedulerOptionsFlow._validate_schedule(data) == {}
    device = flow_module.ChristmasSchedulerOptionsFlow._make_device(data)
    assert device.on_offset == "-00:30:00"
    assert device.off_offset == "00:00:00"


def test_required_time_and_optional_sun_offset(flow_module):
    validate = flow_module.ChristmasSchedulerOptionsFlow._validate_schedule
    assert validate(schedule(on_time=None)) == {"on_time": "time_required"}
    assert validate(schedule(on_type="sunset", on_time=None, on_offset="")) == {}
    assert validate(schedule(on_type="sunrise", on_offset="00:60:00")) == {
        "on_offset": "invalid_offset"
    }
    device = flow_module.ChristmasSchedulerOptionsFlow._make_device(
        schedule(on_type="sunset", on_offset="-00:30:00")
    )
    assert device.on_offset == "-00:30:00"


@pytest.mark.parametrize(
    ("input_values", "expected"),
    [
        (
            {"on_type": "time", "on_time": "17:30:00", "off_type": "sunrise"},
            {"on_time": "17:30:00", "on_offset": "-00:45:00",
             "off_time": "22:15:00", "off_offset": "00:00:00"},
        ),
        (
            {"on_type": "sunset", "off_type": "time", "off_time": "23:00:00",
             "on_offset": "00:10:00"},
            {"on_time": "17:45:00", "on_offset": "00:10:00",
             "off_time": "23:00:00", "off_offset": "00:20:00"},
        ),
    ],
)
def test_editing_preserves_hidden_fields(flow_module, input_values, expected):
    device = flow_module.DeviceConfig(
        name="Window", entity_id="light.window", on_time="17:45:00",
        on_offset="-00:45:00", off_time="22:15:00", off_offset="00:20:00",
    )
    saved = {}

    async def update_device(entity_id, updates):
        saved.update(updates)

    storage = SimpleNamespace(
        get_device=lambda entity_id: device,
        get_schedule=lambda entity_id: device,
        get_devices=lambda: [device],
        update_device=update_device,
    )
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow._editing_entity = device.entity_id
    flow.async_create_entry = lambda **kwargs: kwargs
    data = schedule(**input_values)
    for direction in ("on", "off"):
        if data[f"{direction}_type"] != "time":
            data.pop(f"{direction}_time", None)
    asyncio.run(flow.async_step_edit_device_config(data))

    assert {key: saved[key] for key in expected} == expected


@pytest.mark.parametrize("operation", ["add", "edit", "remove"])
def test_saving_changes_options_so_home_assistant_reloads(flow_module, operation):
    from unittest.mock import AsyncMock

    storage = SimpleNamespace(
        get_devices=lambda: [] if operation == "add" else [
            flow_module.DeviceConfig(name="Window", entity_id="light.window")
        ],
        get_device=lambda entity_id: flow_module.DeviceConfig(
            name="Window", entity_id="light.window"
        ),
        get_schedule=lambda entity_id: flow_module.DeviceConfig(
            name="Window", entity_id="light.window"
        ),
        add_device=AsyncMock(),
        update_device=AsyncMock(),
        remove_device=AsyncMock(),
    )
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(
        data={"simple_christmas_scheduler": {"entry": {"storage": storage}}}
    )
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow._editing_entity = "light.window"
    flow.async_create_entry = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    step, data = {
        "add": (flow.async_step_add_device, schedule()),
        "edit": (flow.async_step_edit_device_config, schedule()),
        "remove": (flow.async_step_remove_device, {"entity_id": "light.window"}),
    }[operation]

    first = asyncio.run(step(data))
    if operation == "add":
        assert first["step_id"] == "single_draft_actions"
        first = asyncio.run(flow.async_step_save_single())
    assert first["data"] != flow.config_entry.options
    flow.config_entry.options = first["data"]
    second = asyncio.run(step(data))
    if operation == "add":
        second = asyncio.run(flow.async_step_save_single())
    assert second["data"] != first["data"]


@pytest.mark.parametrize("kind", ["single", "group", "detach_last", "detach_remaining"])
def test_removing_schedule_cleans_only_its_switch(flow_module, monkeypatch, kind):
    from unittest.mock import AsyncMock, Mock

    member = flow_module.DeviceConfig(
        name="Garden", entity_id="light.one", schedule_id="schedule_id",
        group_id="group" if kind != "single" else None,
    )
    storage = SimpleNamespace(
        get_devices=lambda: [member],
        get_group=lambda group_id: [member] if kind == "detach_remaining" else [],
        remove_device=AsyncMock(return_value=True), remove_group=AsyncMock(return_value=True),
        detach_from_group=AsyncMock(return_value=True),
    )
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow._editing_group = "group"
    flow.async_create_entry = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_abort = lambda **kwargs: kwargs
    cleanup = Mock()
    monkeypatch.setattr(flow_module, "remove_schedule_switch", cleanup)

    async def run():
        if kind == "single":
            await flow.async_step_remove_device({"entity_id": "schedule_id"})
            cleanup.assert_called_once_with(flow.hass, "entry", "schedule_id")
        elif kind == "group":
            await flow.async_step_remove_group({"group_id": "group"})
            cleanup.assert_called_once_with(flow.hass, "entry", group_id="group")
        else:
            storage.get_group = lambda group_id: [member]
            async def detach(group_id, entity_id):
                if kind == "detach_last":
                    storage.get_group = lambda group_id: []
                return True
            storage.detach_from_group = AsyncMock(side_effect=detach)
            await flow.async_step_detach_group_member({"entity_id": "light.one"})
            if kind == "detach_last":
                cleanup.assert_called_once_with(flow.hass, "entry", group_id="group")
            else:
                cleanup.assert_not_called()

    asyncio.run(run())


def test_failed_schedule_deletion_does_not_remove_switch(flow_module, monkeypatch):
    from unittest.mock import AsyncMock, Mock

    device = flow_module.DeviceConfig(name="Garden", entity_id="light.one")
    storage = SimpleNamespace(get_devices=lambda: [device], remove_device=AsyncMock(return_value=False))
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_abort = lambda **kwargs: kwargs
    cleanup = Mock()
    monkeypatch.setattr(flow_module, "remove_schedule_switch", cleanup)
    result = asyncio.run(flow.async_step_remove_device({"entity_id": "light.one"}))
    assert result["reason"] == "device_not_found"
    cleanup.assert_not_called()


@pytest.mark.parametrize(
    ("existing_type", "existing_on", "existing_off", "expected_step"),
    [
        ("time", "19:00", "21:00", "conflict"),
        ("sunset", None, "21:00", "confirm_sun_overlap"),
        ("time", "23:00", "23:30", None),
    ],
)
def test_group_creation_checks_each_device_and_requires_sun_confirmation(
    flow_module, existing_type, existing_on, existing_off, expected_step
):
    from unittest.mock import AsyncMock

    existing = flow_module.DeviceConfig(
        name="Existing", entity_id="light.two", on_type=existing_type,
        on_time=existing_on, off_type="time", off_time=existing_off,
    )
    storage = SimpleNamespace(get_devices=lambda: [existing], add_group=AsyncMock())
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_create_entry = lambda **kwargs: kwargs
    data = schedule(on_time="18:00", off_time="22:00")
    data.pop("entity_id")
    data["entity_ids"] = ["light.one", "light.two"]

    async def run():
        result = await flow.async_step_add_group(data)
        if expected_step == "conflict":
            assert result["step_id"] == f"group_{expected_step}"
            storage.add_group.assert_not_awaited()
            retry = await flow.async_step_conflict({})
            assert retry["step_id"] == "add_group"
            fields = {key.schema: key for key in retry["data_schema"].schema}
            assert fields["entity_ids"].default() == ["light.one", "light.two"]
        else:
            assert result["step_id"] == "group_draft_actions"
            storage.add_group.assert_not_awaited()
            result = await flow.async_step_save_group()
            if expected_step:
                assert result["step_id"] == f"group_{expected_step}"
                await flow.async_step_confirm_sun_overlap({"confirm": True})
            storage.add_group.assert_awaited_once()
            assert storage.add_group.await_args.args[1] == ["light.one", "light.two"]

    asyncio.run(run())


def test_group_edit_updates_all_members_through_storage(flow_module):
    from unittest.mock import AsyncMock

    members = [
        flow_module.DeviceConfig(
            name="Garden", entity_id=entity_id, schedule_id=entity_id,
            group_id="group", on_type="time", on_time="18:00", off_time="22:00",
        )
        for entity_id in ("light.one", "light.two")
    ]
    storage = SimpleNamespace(get_devices=lambda: members, update_group=AsyncMock())
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow._editing_group = "group"
    flow.async_create_entry = lambda **kwargs: kwargs
    data = schedule(name="Garden", on_time="19:00", off_time="22:00")
    data.pop("entity_id")
    asyncio.run(flow.async_step_edit_group_config(data))
    storage.update_group.assert_awaited_once()
    assert storage.update_group.await_args.args[0] == "group"
    assert storage.update_group.await_args.args[1]["on_time"] == "19:00"


def test_sun_warning_declined_does_not_save(flow_module):
    from unittest.mock import AsyncMock

    existing = flow_module.DeviceConfig(name="Old", entity_id="light.one")
    storage = SimpleNamespace(get_devices=lambda: [existing], add_group=AsyncMock())
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_abort = lambda **kwargs: kwargs
    data = schedule(on_time="18:00", off_time="22:00")
    data.pop("entity_id")
    data["entity_ids"] = ["light.one"]

    async def run():
        assert (await flow.async_step_add_group(data))["step_id"] == "group_draft_actions"
        assert (await flow.async_step_save_group())["step_id"] == "group_confirm_sun_overlap"
        result = await flow.async_step_confirm_sun_overlap({"confirm": False})
        assert result["reason"] == "conflict_not_confirmed"
        storage.add_group.assert_not_awaited()

    asyncio.run(run())


def test_room_selection_includes_inherited_and_overridden_area(flow_module):
    er = sys.modules["homeassistant.helpers.entity_registry"]
    dr = sys.modules["homeassistant.helpers.device_registry"]

    def entry(entity_id, area_id=None, disabled_by=None, platform="demo"):
        return SimpleNamespace(
            entity_id=entity_id, area_id=area_id, disabled_by=disabled_by,
            platform=platform,
        )

    direct = [entry("light.direct", "room"), entry("switch.scheduler", "room",
                                                    platform="simple_christmas_scheduler")]
    inherited = [
        entry("switch.inherited"), entry("light.other", "other"),
        entry("light.disabled", disabled_by="user"),
    ]
    er.async_get = lambda hass: object()
    dr.async_get = lambda hass: object()
    er.async_entries_for_area = lambda registry, area_id: direct
    dr.async_entries_for_area = lambda registry, area_id: [SimpleNamespace(id="device")]
    er.async_entries_for_device = lambda registry, device_id: inherited
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace()
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    result = asyncio.run(flow.async_step_add_group_room({"area_id": "room"}))
    assert result["step_id"] == "add_group"
    fields = {key.schema: value for key, value in result["data_schema"].schema.items()}
    config = fields["entity_ids"].args[0]
    assert config.kwargs["include_entities"] == ["light.direct", "switch.inherited"]
    assert config.kwargs["multiple"] is True


def test_template_prefills_and_creates_group(flow_module):
    from unittest.mock import AsyncMock

    storage = SimpleNamespace(get_templates=lambda: [], get_devices=lambda: [],
                              add_group=AsyncMock())
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_create_entry = lambda **kwargs: kwargs

    async def run():
        target = await flow.async_step_use_template({"template_id": "preset:fixed_evening"})
        assert target["step_id"] == "template_target"
        form = await flow.async_step_template_target({"target": "group"})
        assert form["step_id"] == "add_group"
        assert flow._template_defaults.on_time == "18:00:00"
        data = schedule(name="Garden", on_time="18:00:00", off_time="23:00:00")
        data.pop("entity_id")
        data["entity_ids"] = ["light.one", "light.two"]
        await flow.async_step_add_group(data)
        await flow.async_step_save_group()
        storage.add_group.assert_awaited_once()

    asyncio.run(run())


def test_save_and_reuse_custom_template(flow_module):
    from unittest.mock import AsyncMock

    device = flow_module.DeviceConfig(
        name="Window", entity_id="light.window", schedule_id="one",
        on_type="time", on_time="19:30", off_type="time", off_time="22:30",
    )
    saved = {
        "id": "custom", "name": "Evening", "on_type": "time", "on_time": "19:30",
        "on_offset": "00:00:00", "off_type": "time", "off_time": "22:30",
        "off_offset": "00:00:00",
    }
    storage = SimpleNamespace(
        get_devices=lambda: [device], get_templates=lambda: [saved],
        add_template=AsyncMock(),
    )
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_create_entry = lambda **kwargs: kwargs

    async def run():
        result = await flow.async_step_save_single_template({"source": "schedule:one"})
        assert result["step_id"] == "single_template_name"
        await flow.async_step_single_template_name({"name": "Evening"})
        storage.add_template.assert_awaited_once_with("Evening", device)
        result = await flow.async_step_use_template({"template_id": "custom"})
        assert result["step_id"] == "template_target"
        assert flow._template_defaults.on_time == "19:30"
        assert flow._template_defaults.off_time == "22:30"

    asyncio.run(run())


@pytest.mark.parametrize(
    ("on_time", "off_time", "expected_step"),
    [("06:00", "08:00", None), ("21:00", "23:00", "conflict")],
)
def test_add_named_window_checks_existing_windows(
    flow_module, on_time, off_time, expected_step
):
    from unittest.mock import AsyncMock

    parent = flow_module.DeviceConfig(
        name="Garden", entity_id="light.one", schedule_id="one",
        on_type="time", on_time="18:00", off_type="time", off_time="22:00",
    )
    storage = SimpleNamespace(
        get_schedule=lambda schedule_id: parent, get_devices=lambda: [parent],
        save_window=AsyncMock(return_value=True),
    )
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow._window_target = ("schedule", "one")
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_create_entry = lambda **kwargs: kwargs
    data = schedule(name="Morgens", on_time=on_time, off_time=off_time)
    data.pop("entity_id")
    data.pop("enabled")

    async def run():
        result = await flow.async_step_add_window(data)
        if expected_step:
            assert result["step_id"] == f"single_{expected_step}"
            storage.save_window.assert_not_awaited()
            retry = await flow.async_step_conflict({})
            assert retry["step_id"] == "single_add_window"
        else:
            storage.save_window.assert_awaited_once()
            assert storage.save_window.await_args.args[2].name == "Morgens"
            assert storage.save_window.await_args.kwargs["adding"] is True

    asyncio.run(run())


def test_group_window_warns_for_uncertain_solar_overlap(flow_module):
    from unittest.mock import AsyncMock

    members = [
        flow_module.DeviceConfig(
            name="Garden", entity_id=entity_id, schedule_id=entity_id, group_id="group",
            on_type="time", on_time="18:00", off_type="time", off_time="22:00",
        )
        for entity_id in ("light.one", "light.two")
    ]
    storage = SimpleNamespace(
        get_group=lambda group_id: members, get_devices=lambda: members,
        save_window=AsyncMock(return_value=True),
    )
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow._window_target = ("group", "group")
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_create_entry = lambda **kwargs: kwargs
    data = schedule(name="Morgens", on_type="sunrise", off_time="10:00")
    data.pop("entity_id")
    data.pop("enabled")
    data.pop("on_time")

    async def run():
        result = await flow.async_step_add_window(data)
        assert result["step_id"] == "group_confirm_sun_overlap"
        storage.save_window.assert_not_awaited()
        await flow.async_step_confirm_sun_overlap({"confirm": True})
        storage.save_window.assert_awaited_once()
        assert storage.save_window.await_args.args[1] == "group"

    asyncio.run(run())


def test_existing_extra_window_blocks_another_schedule(flow_module):
    from unittest.mock import AsyncMock

    parent = flow_module.DeviceConfig(
        name="Garden", entity_id="light.one", schedule_id="one",
        on_type="time", on_time="18:00", off_type="time", off_time="22:00",
        extra_windows=[flow_module.TimeWindow(
            name="Morgens", window_id="morning", on_type="time", on_time="06:00",
            off_type="time", off_time="08:00",
        )],
    )
    storage = SimpleNamespace(get_devices=lambda: [parent], add_device=AsyncMock())
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    data = schedule(entity_id="light.one", on_time="07:00", off_time="09:00")
    result = asyncio.run(flow.async_step_add_device(data))
    assert result["step_id"] == "single_conflict"
    storage.add_device.assert_not_awaited()


def test_multi_window_template_is_applied_to_new_group(flow_module):
    from unittest.mock import AsyncMock

    template = {
        "id": "custom", "name": "All day", "on_type": "time", "on_time": "18:00",
        "on_offset": "00:00:00", "off_type": "time", "off_time": "22:00",
        "off_offset": "00:00:00", "window_name": "Evening",
        "extra_windows": [{
            "name": "Morning", "window_id": "morning", "on_type": "time",
            "on_time": "06:00", "on_offset": "00:00:00", "off_type": "time",
            "off_time": "08:00", "off_offset": "00:00:00",
        }],
    }
    storage = SimpleNamespace(
        get_templates=lambda: [template], get_devices=lambda: [], add_group=AsyncMock()
    )
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_create_entry = lambda **kwargs: kwargs

    async def run():
        await flow.async_step_use_template({"template_id": "custom"})
        data = schedule(name="Garden", window_name="Evening", on_time="18:00", off_time="22:00")
        data.pop("entity_id")
        data["entity_ids"] = ["light.one", "light.two"]
        await flow.async_step_add_group(data)
        await flow.async_step_save_group()
        saved = storage.add_group.await_args.args[0]
        assert saved.window_name == "Evening"
        assert saved.extra_windows[0].name == "Morning"

    asyncio.run(run())


@pytest.mark.parametrize("operation", ["add", "edit", "group_edit"])
def test_main_window_name_is_configurable(flow_module, operation):
    from unittest.mock import AsyncMock

    parent = flow_module.DeviceConfig(
        name="Garden", entity_id="light.one", schedule_id="one",
        group_id="group" if operation == "group_edit" else None,
        on_type="time", on_time="18:00", off_type="time", off_time="22:00",
    )
    storage = SimpleNamespace(
        get_devices=lambda: [] if operation == "add" else [parent],
        get_schedule=lambda _: parent, add_device=AsyncMock(),
        update_device=AsyncMock(), update_group=AsyncMock(),
    )
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow._editing_entity = "one"
    flow._editing_group = "group"
    flow.async_create_entry = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    data = schedule(entity_id="light.one", name="Garden", window_name="  Abends  ",
                    on_time="18:00", off_time="22:00")
    if operation == "add":
        asyncio.run(flow.async_step_add_device(data))
        asyncio.run(flow.async_step_save_single())
        assert storage.add_device.await_args.args[0].window_name == "Abends"
    elif operation == "edit":
        asyncio.run(flow.async_step_edit_device_config(data))
        assert storage.update_device.await_args.args[1]["window_name"] == "Abends"
    else:
        asyncio.run(flow.async_step_edit_group_config(data))
        assert storage.update_group.await_args.args[1]["window_name"] == "Abends"


def test_group_creation_adds_named_windows_before_atomic_save(flow_module):
    from unittest.mock import AsyncMock

    storage = SimpleNamespace(get_devices=lambda: [], add_group=AsyncMock())
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_create_entry = lambda **kwargs: kwargs

    async def run():
        group = schedule(name="Garden", window_name="Abends", on_time="18:00", off_time="22:00")
        group.pop("entity_id")
        group["entity_ids"] = ["light.one", "light.two"]
        menu = await flow.async_step_add_group(group)
        assert menu["step_id"] == "group_draft_actions"
        assert "Abends" in menu["description_placeholders"]["windows"]
        storage.add_group.assert_not_awaited()

        morning = schedule(name="Morgens", on_time="06:00", off_time="08:00")
        for field in ("entity_id", "enabled", "window_name"):
            morning.pop(field)
        menu = await flow.async_step_add_group_window(morning)
        assert menu["step_id"] == "group_draft_actions"
        assert "Morgens" in menu["description_placeholders"]["windows"]
        storage.add_group.assert_not_awaited()

        duplicate = await flow.async_step_add_group_window({**morning, "name": " morgens "})
        assert duplicate["errors"]["name"] == "window_name_duplicate"
        conflict = await flow.async_step_add_group_window(
            {**morning, "name": "Overlap", "on_time": "07:00", "off_time": "09:00"}
        )
        assert conflict["step_id"] == "group_conflict"
        retry = await flow.async_step_conflict({})
        assert retry["step_id"] == "add_group_window"
        assert len(flow._group_draft.extra_windows) == 1

        await flow.async_step_save_group()
        saved, entities = storage.add_group.await_args.args
        assert entities == ["light.one", "light.two"]
        assert saved.window_name == "Abends"
        assert [(w.name, w.on_time, w.off_time) for w in saved.extra_windows] == [
            ("Morgens", "06:00", "08:00")
        ]

    asyncio.run(run())


def test_main_window_name_must_not_collide_with_template_windows(flow_module):
    from unittest.mock import AsyncMock

    storage = SimpleNamespace(get_devices=lambda: [], add_group=AsyncMock())
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    flow._template_defaults = flow_module.DeviceConfig(
        name="Template", entity_id="", extra_windows=[
            flow_module.TimeWindow(name="Morgens", window_id="morning")
        ],
    )
    group = schedule(window_name=" morgens ")
    group.pop("entity_id")
    group["entity_ids"] = ["light.one"]
    result = asyncio.run(flow.async_step_add_group(group))
    assert result["errors"]["window_name"] == "window_name_duplicate"
    result = asyncio.run(flow.async_step_add_group({**group, "window_name": " "}))
    assert result["errors"]["window_name"] == "name_required"
    storage.add_group.assert_not_awaited()


def test_single_creation_adds_multiple_named_windows_before_save(flow_module):
    from unittest.mock import AsyncMock

    storage = SimpleNamespace(get_devices=lambda: [], add_device=AsyncMock())
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_create_entry = lambda **kwargs: kwargs

    async def run():
        initial = schedule(name="Garden", window_name="Abends", on_time="18:00", off_time="22:00")
        menu = await flow.async_step_add_device(initial)
        assert menu["step_id"] == "single_draft_actions"
        assert menu["menu_options"] == ["add_single_window", "save_single"]
        storage.add_device.assert_not_awaited()
        morning = schedule(name="Morgens", on_time="06:00", off_time="08:00")
        for field in ("entity_id", "enabled", "window_name"):
            morning.pop(field)
        menu = await flow.async_step_add_single_window(morning)
        assert "Morgens" in menu["description_placeholders"]["windows"]
        duplicate = await flow.async_step_add_single_window({**morning, "name": " morgens "})
        assert duplicate["errors"]["name"] == "window_name_duplicate"
        conflict = await flow.async_step_add_single_window(
            {**morning, "name": "Overlap", "on_time": "07:00", "off_time": "09:00"}
        )
        assert conflict["step_id"] == "single_conflict"
        retry = await flow.async_step_single_conflict({})
        assert retry["step_id"] == "add_single_window"
        afternoon = {**morning, "name": "Mittags", "on_time": "12:00", "off_time": "14:00"}
        await flow.async_step_add_single_window(afternoon)
        storage.add_device.assert_not_awaited()
        await flow.async_step_save_single()
        device = storage.add_device.await_args.args[0]
        assert device.window_name == "Abends"
        assert [(w.name, w.on_time, w.off_time) for w in device.extra_windows] == [
            ("Morgens", "06:00", "08:00"), ("Mittags", "12:00", "14:00")
        ]

    asyncio.run(run())


def test_single_template_keeps_windows_and_sun_warning_is_confirmed_at_save(flow_module):
    from unittest.mock import AsyncMock

    template = {
        "id": "custom", "name": "Template", "on_type": "time", "on_time": "18:00",
        "on_offset": "00:00:00", "off_type": "time", "off_time": "22:00",
        "off_offset": "00:00:00", "window_name": "Abends",
        "extra_windows": [{
            "name": "Morgens", "window_id": "morning", "on_type": "time",
            "on_time": "06:00", "on_offset": "00:00:00", "off_type": "time",
            "off_time": "08:00", "off_offset": "00:00:00",
        }],
    }
    storage = SimpleNamespace(get_devices=lambda: [], get_templates=lambda: [template],
                              add_device=AsyncMock())
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_create_entry = lambda **kwargs: kwargs

    async def run():
        await flow.async_step_use_template({"template_id": "custom"})
        await flow.async_step_template_target({"target": "device"})
        data = schedule(name="Garden", window_name="Abends", on_time="18:00", off_time="22:00")
        menu = await flow.async_step_add_device(data)
        assert "Morgens" in menu["description_placeholders"]["windows"]
        window = schedule(name="Sonne", on_type="sunrise", off_time="10:00")
        for field in ("entity_id", "enabled", "window_name", "on_time"):
            window.pop(field)
        assert (await flow.async_step_add_single_window(window))["step_id"] == "single_draft_actions"
        assert (await flow.async_step_save_single())["step_id"] == "single_confirm_sun_overlap"
        storage.add_device.assert_not_awaited()
        await flow.async_step_single_confirm_sun_overlap({"confirm": True})
        saved = storage.add_device.await_args.args[0]
        assert [window.name for window in saved.extra_windows] == ["Morgens", "Sonne"]

    asyncio.run(run())


def test_single_new_window_checks_existing_schedule_on_same_device(flow_module):
    from unittest.mock import AsyncMock

    existing = flow_module.DeviceConfig(
        name="Existing", entity_id="light.window", schedule_id="existing",
        on_type="time", on_time="06:00", off_type="time", off_time="08:00",
    )
    storage = SimpleNamespace(get_devices=lambda: [existing], add_device=AsyncMock())
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs

    async def run():
        assert (await flow.async_step_add_device(schedule()))["step_id"] == "single_draft_actions"
        window = schedule(name="Morgens", on_time="07:00", off_time="09:00")
        for field in ("entity_id", "enabled", "window_name"):
            window.pop(field)
        assert (await flow.async_step_add_single_window(window))["step_id"] == "single_conflict"
        assert not flow._single_draft.extra_windows
        storage.add_device.assert_not_awaited()

    asyncio.run(run())


def test_group_draft_with_sun_window_requires_confirmation_only_at_save(flow_module):
    from unittest.mock import AsyncMock

    storage = SimpleNamespace(get_devices=lambda: [], add_group=AsyncMock())
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_create_entry = lambda **kwargs: kwargs

    async def run():
        group = schedule(name="Garden", window_name="Abends", on_time="18:00", off_time="22:00")
        group.pop("entity_id")
        group["entity_ids"] = ["light.one"]
        await flow.async_step_add_group(group)
        morning = schedule(name="Morgens", on_type="sunrise", off_time="10:00")
        for field in ("entity_id", "enabled", "window_name", "on_time"):
            morning.pop(field)
        assert (await flow.async_step_add_group_window(morning))["step_id"] == "group_draft_actions"
        assert (await flow.async_step_save_group())["step_id"] == "group_confirm_sun_overlap"
        storage.add_group.assert_not_awaited()
        await flow.async_step_confirm_sun_overlap({"confirm": True})
        assert storage.add_group.await_args.args[0].extra_windows[0].name == "Morgens"

    asyncio.run(run())


def test_edit_window_updates_only_selected_group_window(flow_module):
    from unittest.mock import AsyncMock

    window = flow_module.TimeWindow(
        name="Morning", window_id="morning", on_type="time", on_time="06:00",
        off_type="time", off_time="08:00",
    )
    parent = flow_module.DeviceConfig(
        name="Garden", entity_id="light.one", schedule_id="one", group_id="group",
        on_type="time", on_time="18:00", off_type="time", off_time="22:00",
        extra_windows=[window],
    )
    storage = SimpleNamespace(
        get_group=lambda group_id: [parent], get_devices=lambda: [parent],
        save_window=AsyncMock(return_value=True),
    )
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow._window_target = ("group", "group")
    flow._editing_window = "morning"
    flow.async_create_entry = lambda **kwargs: kwargs
    data = schedule(name="Morning", on_time="07:00", off_time="09:00")
    data.pop("entity_id")
    data.pop("enabled")
    asyncio.run(flow.async_step_edit_window(data))
    stored = storage.save_window.await_args.args[2]
    assert stored.window_id == "morning" and stored.on_time == "07:00"
    assert storage.save_window.await_args.kwargs["adding"] is False


def test_window_management_menu_selects_group_and_removes_window(flow_module):
    from unittest.mock import AsyncMock

    parent = flow_module.DeviceConfig(
        name="Garden", entity_id="light.one", schedule_id="one", group_id="group",
        on_type="time", on_time="18:00", off_type="time", off_time="22:00",
        extra_windows=[flow_module.TimeWindow(
            name="Morning", window_id="morning", on_type="time", on_time="06:00",
            off_type="time", off_time="08:00",
        )],
    )
    storage = SimpleNamespace(
        get_devices=lambda: [parent], get_group=lambda group_id: [parent],
        remove_window=AsyncMock(return_value=True),
    )
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_create_entry = lambda **kwargs: kwargs

    async def run():
        menu = await flow.async_step_manage_group_windows({"schedule": "group:group"})
        assert menu["step_id"] == "group_window_actions"
        form = await flow.async_step_select_window_remove()
        assert form["step_id"] == "group_select_window_remove"
        await flow.async_step_group_select_window_remove({"window_id": "morning"})
        storage.remove_window.assert_awaited_once_with("one", "group", "morning")

    asyncio.run(run())


@pytest.mark.parametrize("kind", ["single", "group"])
def test_window_management_separates_schedule_types_and_routes_forms(flow_module, kind):
    single = flow_module.DeviceConfig(
        name="Same name", entity_id="light.one", schedule_id="one",
        on_type="time", on_time="18:00", off_type="time", off_time="22:00",
    )
    group = flow_module.DeviceConfig(
        name="Same name", entity_id="light.two", schedule_id="two", group_id="g1",
        on_type="time", on_time="18:00", off_type="time", off_time="22:00",
    )
    storage = SimpleNamespace(
        get_devices=lambda: [single, group],
        get_schedule=lambda _: single,
        get_group=lambda _: [group],
    )
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_show_form = lambda **kwargs: kwargs

    async def run():
        menu = await flow.async_step_manage_windows()
        assert menu["menu_options"] == ["manage_single_windows", "manage_group_windows"]
        select = getattr(flow, f"async_step_manage_{kind}_windows")
        form = await select()
        assert form["step_id"] == f"manage_{kind}_windows"
        selector = next(iter(form["data_schema"].schema.values()))
        options = selector.args[0].kwargs["options"]
        assert [option["value"] for option in options] == [
            "schedule:one" if kind == "single" else "group:g1"
        ]
        menu = await select({"schedule": options[0]["value"]})
        assert menu["step_id"] == f"{kind}_window_actions"
        form = await flow.async_step_add_window()
        assert form["step_id"] == f"{kind}_add_window"
        assert callable(getattr(flow, f"async_step_{kind}_add_window"))
        form = await flow.async_step_select_window_edit()
        assert form["step_id"] == f"{kind}_select_window_edit"
        form = await getattr(flow, f"async_step_{kind}_select_window_edit")({"window_id": "main"})
        assert form["step_id"] == f"{kind}_edit_window"
        assert callable(getattr(flow, f"async_step_{kind}_edit_window"))

    asyncio.run(run())


def test_group_member_name_can_be_configured(flow_module):
    from unittest.mock import AsyncMock

    member = flow_module.DeviceConfig(
        name="Garden", entity_id="light.tree", schedule_id="schedule-tree",
        group_id="garden",
    )
    storage = SimpleNamespace(
        get_devices=lambda: [member],
        get_schedule=lambda schedule_id: member if schedule_id == "schedule-tree" else None,
        update_device=AsyncMock(return_value=True),
    )
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_form = lambda **kwargs: kwargs
    flow.async_create_entry = lambda **kwargs: kwargs

    async def run():
        select = await flow.async_step_edit_group_member_name({"group_id": "garden"})
        assert select["step_id"] == "select_group_member_name"
        form = await flow.async_step_select_group_member_name({"schedule_id": "schedule-tree"})
        assert form["step_id"] == "set_group_member_display_name"
        result = await flow.async_step_set_group_member_display_name(
            {"display_name": "Tree left"}
        )
        assert result["data"] == {"revision": 1}
        storage.update_device.assert_awaited_once_with(
            "schedule-tree", {"display_name": "Tree left"}
        )

    asyncio.run(run())


@pytest.mark.parametrize("kind", ["single", "group"])
def test_template_source_selection_separates_schedule_types(flow_module, kind):
    single = flow_module.DeviceConfig(name="Single", entity_id="light.one", schedule_id="one")
    group = flow_module.DeviceConfig(name="Group", entity_id="light.two", group_id="g1")
    storage = SimpleNamespace(get_devices=lambda: [single, group])
    flow = flow_module.ChristmasSchedulerOptionsFlow()
    flow.hass = SimpleNamespace(data={"simple_christmas_scheduler": {"entry": {"storage": storage}}})
    flow.config_entry = SimpleNamespace(entry_id="entry", options={})
    flow.async_show_menu = lambda **kwargs: kwargs
    flow.async_show_form = lambda **kwargs: kwargs

    async def run():
        menu = await flow.async_step_save_template()
        assert menu["menu_options"] == ["save_single_template", "save_group_template"]
        select = getattr(flow, f"async_step_save_{kind}_template")
        form = await select()
        assert form["step_id"] == f"save_{kind}_template"
        selector = next(iter(form["data_schema"].schema.values()))
        options = selector.args[0].kwargs["options"]
        assert [option["value"] for option in options] == [
            "schedule:one" if kind == "single" else "group:g1"
        ]
        form = await select({"source": options[0]["value"]})
        assert form["step_id"] == f"{kind}_template_name"
        assert callable(getattr(flow, f"async_step_{kind}_template_name"))

    asyncio.run(run())


@pytest.mark.parametrize("language", ["de", "en"])
def test_type_specific_steps_have_complete_translations(flow_module, language):
    root = Path(__file__).resolve().parents[1] / "custom_components" / "simple_christmas_scheduler"
    base = json.loads((root / "strings.json").read_text(encoding="utf-8"))
    translated = json.loads((root / "translations" / f"{language}.json").read_text(encoding="utf-8"))
    for kind in ("single", "group"):
        for suffix in (
            "window_actions", "select_window_edit", "select_window_remove",
            "add_window", "edit_window", "confirm_sun_overlap", "conflict",
            "template_name",
        ):
            step = f"{kind}_{suffix}"
            assert callable(getattr(flow_module.ChristmasSchedulerOptionsFlow, f"async_step_{step}"))
            assert step in translated["options"]["step"]
            original = base["options"]["step"][step]
            local = translated["options"]["step"][step]
            assert original.get("menu_options", {}).keys() <= local.get("menu_options", {}).keys()
            assert original.get("data", {}).keys() <= local.get("data", {}).keys()
        assert f"{kind}_schedule" in translated["entity"]["switch"]
    for menu in ("manage_windows", "save_template"):
        assert base["options"]["step"][menu]["menu_options"].keys() <= (
            translated["options"]["step"][menu]["menu_options"].keys()
        )
