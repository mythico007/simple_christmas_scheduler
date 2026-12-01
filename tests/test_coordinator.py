"""Regression tests for scheduling and dispatch."""

import asyncio
import copy
from datetime import datetime, timedelta, timezone
import importlib.util
import inspect
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock

import pytest


@pytest.fixture
def scheduler(monkeypatch):
    for name in (
        "homeassistant",
        "homeassistant.config_entries",
        "homeassistant.core",
        "homeassistant.exceptions",
        "homeassistant.helpers",
        "homeassistant.helpers.event",
        "homeassistant.helpers.sun",
        "homeassistant.helpers.update_coordinator",
        "homeassistant.util",
        "homeassistant.util.dt",
        "scheduler_timer_test",
        "scheduler_timer_test.storage",
    ):
        module = ModuleType(name)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, name, module)

    class Coordinator:
        @classmethod
        def __class_getitem__(cls, item):
            return cls

        def __init__(self, hass, logger, **kwargs):
            self.hass = hass
            self.data = None

        def async_set_updated_data(self, data):
            self.data = data

    sys.modules["homeassistant.config_entries"].ConfigEntry = object
    core = sys.modules["homeassistant.core"]
    core.HomeAssistant = object
    core.Event = object
    def callback(func):
        func._hass_callback = True
        return func

    core.callback = callback
    sys.modules["homeassistant.exceptions"].HomeAssistantError = RuntimeError
    sys.modules["homeassistant.helpers.update_coordinator"].DataUpdateCoordinator = Coordinator
    sys.modules["scheduler_timer_test.storage"].ChristmasSchedulerStorage = object

    timers = []

    def track_timer(hass, action, target):
        if not inspect.iscoroutinefunction(action) and not getattr(
            action, "_hass_callback", False
        ):
            raise RuntimeError("Home Assistant would execute this action in a worker")
        timer = SimpleNamespace(action=action, target=target, cancelled=False)
        timers.append(timer)

        def cancel():
            timer.cancelled = True

        return cancel

    event = sys.modules["homeassistant.helpers.event"]
    event.async_track_point_in_time = track_timer
    listeners = []

    def track_state_change(*args):
        listener = SimpleNamespace(removed=False)
        listeners.append(listener)

        def cancel():
            if listener.removed:
                raise ValueError("listener already removed")
            listener.removed = True

        return cancel

    event.async_track_state_change_event = track_state_change
    clock = SimpleNamespace(now=datetime(2026, 11, 30, 17, tzinfo=timezone(timedelta(hours=1))))
    sys.modules["homeassistant.util.dt"].now = lambda: clock.now
    sys.modules["homeassistant.util.dt"].as_local = lambda value: value.astimezone(
        clock.now.tzinfo
    )
    sys.modules["homeassistant.util.dt"].as_utc = lambda value: value.astimezone(
        timezone.utc
    )
    sun_events = []

    def next_sun_event(hass, event, point):
        next_event = next((value for value in sun_events if value > point), None)
        if next_event is None:
            raise ValueError("No solar event")
        return next_event

    sys.modules["homeassistant.helpers.sun"].get_astral_event_next = next_sun_event

    root = Path(__file__).resolve().parents[1] / "custom_components" / "simple_christmas_scheduler"
    for name in ("const", "preview", "coordinator"):
        full_name = f"scheduler_timer_test.{name}"
        spec = importlib.util.spec_from_file_location(full_name, root / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, full_name, module)
        spec.loader.exec_module(module)
    const = sys.modules["scheduler_timer_test.const"]
    module = sys.modules["scheduler_timer_test.coordinator"]
    device = const.DeviceConfig(
        name="Window", entity_id="light.window",
        on_type="time", on_time="18:00", off_type="time", off_time="23:00",
    )
    mode = SimpleNamespace(enabled=True, state="on")
    storage = SimpleNamespace(
        get_devices=lambda: [device], get_mode_enabled=lambda: mode.enabled
    )
    hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda entity_id: SimpleNamespace(state=mode.state)),
        services=SimpleNamespace(async_call=AsyncMock()),
        async_create_task=asyncio.create_task,
    )
    coordinator = module.ChristmasSchedulerCoordinator(hass, None, storage)
    return SimpleNamespace(
        coordinator=coordinator, device=device, clock=clock, mode=mode,
        timers=timers, hass=hass, listeners=listeners, sun_events=sun_events,
    )


@pytest.mark.parametrize("clock", ["18:00", "18:00:00"])
def test_fixed_time_preserves_local_timezone(scheduler, clock):
    scheduler.device.on_time = clock
    target = scheduler.coordinator._next_time(scheduler.device, True, scheduler.clock.now)
    assert target == scheduler.clock.now.replace(hour=18)
    assert target.utcoffset() == timedelta(hours=1)


def test_fixed_time_dispatches_on_then_off(scheduler):
    async def run():
        await scheduler.coordinator.async_setup()
        assert scheduler.timers[-1].target == scheduler.clock.now.replace(hour=18)
        for hour in (18, 23):
            timer = scheduler.timers[-1]
            assert not timer.cancelled
            scheduler.clock.now = scheduler.clock.now.replace(hour=hour)
            await timer.action(scheduler.clock.now)
        assert scheduler.coordinator.next_event == (
            scheduler.clock.now + timedelta(days=1)
        ).replace(hour=18)

    asyncio.run(run())
    assert [call.args[:3] for call in scheduler.hass.services.async_call.call_args_list] == [
        ("homeassistant", "turn_on", {"entity_id": "light.window"}),
        ("homeassistant", "turn_off", {"entity_id": "light.window"}),
    ]


def test_disabling_mode_cancels_timer_and_clears_next_event(scheduler):
    scheduler.device.on_time = "18:00:00"
    scheduler.device.off_time = "23:00:00"

    async def run():
        await scheduler.coordinator.async_setup()
        scheduler.mode.enabled = False
        await scheduler.coordinator.async_schedule_next()
        assert scheduler.timers[-1].cancelled
        assert scheduler.coordinator.next_event is None
        assert scheduler.coordinator.data["next_event"] is None
        assert scheduler.coordinator.data["schedule_preview"] == {"next": [], "week": []}
        scheduler.mode.enabled = True
        await scheduler.coordinator.async_schedule_next()
        assert scheduler.coordinator.next_event == scheduler.clock.now.replace(hour=18)
        assert not scheduler.timers[-1].cancelled

    asyncio.run(run())


def test_shutdown_is_idempotent_and_ignores_queued_reschedule(scheduler):
    async def run():
        await scheduler.coordinator.async_setup()
        scheduler.coordinator._handle_external_change(None)
        await scheduler.coordinator.async_shutdown()
        await scheduler.coordinator.async_shutdown()
        await asyncio.sleep(0)
        await scheduler.coordinator.async_schedule_next()
        assert all(listener.removed for listener in scheduler.listeners)
        assert scheduler.timers[-1].cancelled
        assert len(scheduler.timers) == 1

    asyncio.run(run())


def test_scheduled_event_is_not_dispatched_when_global_mode_is_off(scheduler):
    async def run():
        await scheduler.coordinator.async_setup()
        timer = scheduler.timers[-1]
        scheduler.mode.enabled = False
        scheduler.clock.now = timer.target
        await timer.action(timer.target)
        scheduler.hass.services.async_call.assert_not_awaited()
        assert scheduler.coordinator.next_event is None

    asyncio.run(run())


@pytest.mark.parametrize("trigger", ["sunrise", "sunset"])
@pytest.mark.parametrize("offset", ["00:30:00", "-00:30:00"])
def test_sun_offset_uses_actual_solar_events(scheduler, trigger, offset):
    scheduler.device.on_type = trigger
    scheduler.device.on_offset = offset
    scheduler.sun_events.extend([
        scheduler.clock.now.replace(hour=17, minute=15),
        scheduler.clock.now.replace(hour=17, minute=13) + timedelta(days=1),
    ])

    async def run():
        await scheduler.coordinator.async_setup()
        if offset.startswith("-"):
            expected = scheduler.clock.now.replace(hour=16, minute=43) + timedelta(days=1)
        else:
            expected = scheduler.clock.now.replace(hour=17, minute=45)
            scheduler.clock.now = scheduler.clock.now.replace(hour=17, minute=20)
            await scheduler.coordinator.async_schedule_next()
        assert scheduler.coordinator.next_event == expected

    # Keep the fixed off time from being the next event in this test.
    scheduler.device.off_time = None
    asyncio.run(run())


def test_sun_offset_after_restart_and_processed_event(scheduler):
    scheduler.device.on_type = "sunset"
    scheduler.device.on_offset = "00:30:00"
    scheduler.device.off_time = None
    scheduler.sun_events.extend([
        scheduler.clock.now.replace(hour=17, minute=15),
        scheduler.clock.now.replace(hour=17, minute=13) + timedelta(days=1),
    ])
    scheduler.clock.now = scheduler.clock.now.replace(hour=17, minute=20)

    async def run():
        await scheduler.coordinator.async_setup()
        assert scheduler.coordinator.next_event == scheduler.clock.now.replace(minute=45)
        scheduler.clock.now = scheduler.clock.now.replace(minute=45)
        await scheduler.timers[-1].action(scheduler.clock.now)
        assert scheduler.coordinator.next_event == (
            scheduler.clock.now + timedelta(days=1)
        ).replace(minute=43)

    asyncio.run(run())
    scheduler.hass.services.async_call.assert_awaited_once()


def test_multiple_schedules_for_one_entity_dispatch_and_touch_in_order(scheduler):
    first = scheduler.device
    first.schedule_id = "first"
    first.off_time = "19:00"
    second = copy.copy(first)
    second.schedule_id = "second"
    second.on_time = "19:00"
    second.off_time = "20:00"
    scheduler.coordinator.storage.get_devices = lambda: [first, second]

    async def run():
        await scheduler.coordinator.async_setup()
        for hour in (18, 19, 20):
            scheduler.clock.now = scheduler.clock.now.replace(hour=hour)
            await scheduler.timers[-1].action(scheduler.clock.now)

    asyncio.run(run())
    assert [call.args[1] for call in scheduler.hass.services.async_call.call_args_list] == [
        "turn_on", "turn_off", "turn_on", "turn_off",
    ]


def test_preview_shows_one_group_and_seven_days_of_fixed_events(scheduler):
    first = scheduler.device
    first.group_id = "group"
    first.schedule_id = "one"
    second = copy.copy(first)
    second.entity_id = "light.second"
    second.schedule_id = "two"
    scheduler.coordinator.storage.get_devices = lambda: [first, second]

    async def run():
        await scheduler.coordinator.async_setup()
        preview = scheduler.coordinator.data["schedule_preview"]
        assert len(preview["next"]) == 2
        assert len(preview["week"]) == 14
        assert preview["next"][0]["time"] == scheduler.clock.now.replace(hour=18).isoformat()
        assert preview["next"][0]["entities"] == ["light.second", "light.window"]
        first.enabled = second.enabled = False
        await scheduler.coordinator.async_schedule_next()
        assert scheduler.coordinator.data["schedule_preview"] == {"next": [], "week": []}

    asyncio.run(run())


def test_group_switch_takes_precedence_over_member_switches(scheduler):
    first = scheduler.device
    first.entity_id = "light.one"
    first.schedule_id = "one"
    first.group_id = "group"
    first.group_enabled = False
    second = copy.copy(first)
    second.entity_id = "light.two"
    second.schedule_id = "two"
    second.enabled = False
    scheduler.coordinator.storage.get_devices = lambda: [first, second]

    async def run():
        await scheduler.coordinator.async_setup()
        assert scheduler.coordinator.next_event is None
        assert scheduler.coordinator.data["schedule_preview"] == {"next": [], "week": []}

        first.group_enabled = second.group_enabled = True
        await scheduler.coordinator.async_schedule_next()
        preview = scheduler.coordinator.data["schedule_preview"]["next"]
        assert all(event["entities"] == ["light.one"] for event in preview)
        assert scheduler.coordinator.next_event is not None

    asyncio.run(run())


def test_week_preview_uses_each_days_solar_time(scheduler):
    scheduler.device.on_type = "sunset"
    scheduler.device.on_offset = "00:30:00"
    scheduler.device.off_time = None
    scheduler.sun_events.extend(
        scheduler.clock.now.replace(hour=17, minute=15) + timedelta(days=day, minutes=-day)
        for day in range(9)
    )

    async def run():
        await scheduler.coordinator.async_setup()
        events = scheduler.coordinator.data["schedule_preview"]["week"]
        assert len(events) == 7
        assert events[0]["time"].endswith("17:45:00+01:00")
        assert events[1]["time"].endswith("17:44:00+01:00")

    asyncio.run(run())


def test_week_preview_respects_daylight_saving_time(scheduler):
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        zone = ZoneInfo("Europe/Berlin")
    except ZoneInfoNotFoundError:
        pytest.skip("Time zone data unavailable")
    scheduler.clock.now = datetime(2026, 3, 28, 17, tzinfo=zone)

    async def run():
        await scheduler.coordinator.async_setup()
        events = scheduler.coordinator.data["schedule_preview"]["week"]
        on_times = [event["time"] for event in events if event["action"] == "on"]
        assert on_times[0].endswith("18:00:00+01:00")
        assert on_times[1].endswith("18:00:00+02:00")

    asyncio.run(run())


def test_preview_reuses_calculations_without_sharing_processed_state(scheduler):
    first = scheduler.device
    first.schedule_id = "one"
    second = copy.copy(first)
    second.entity_id = "light.second"
    second.schedule_id = "two"
    scheduler.coordinator.storage.get_devices = lambda: [first, second]
    original = scheduler.coordinator._next_time
    calls = []

    def counting_next(device, is_on, now):
        calls.append((device.entity_id, is_on, now))
        return original(device, is_on, now)

    scheduler.coordinator._next_time = counting_next
    scheduler.coordinator._build_preview(scheduler.clock.now)
    assert len(calls) == 16

    scheduler.coordinator._processed.add(("one", "light.window", "on", "2026-11-30"))
    preview = scheduler.coordinator._build_preview(scheduler.clock.now)
    ons = {event["entities"][0]: event["time"] for event in preview["next"]
           if event["action"] == "on"}
    assert ons["light.second"].startswith("2026-11-30")
    assert ons["light.window"].startswith("2026-12-01")


def test_one_schedule_dispatches_morning_and_evening_windows(scheduler):
    const = sys.modules["scheduler_timer_test.const"]
    device = scheduler.device
    device.window_name = "Abends"
    device.extra_windows = [const.TimeWindow(
        name="Morgens", window_id="morning", on_type="time", on_time="06:00",
        off_type="time", off_time="08:00",
    )]
    scheduler.clock.now = scheduler.clock.now.replace(hour=5)

    async def run():
        await scheduler.coordinator.async_setup()
        preview = scheduler.coordinator.data["schedule_preview"]["next"]
        assert len(preview) == 4
        assert {event["window"] for event in preview} == {"Morgens", "Abends"}
        for hour in (6, 8, 18, 23):
            scheduler.clock.now = scheduler.clock.now.replace(hour=hour)
            await scheduler.timers[-1].action(scheduler.clock.now)

    asyncio.run(run())
    assert [call.args[1] for call in scheduler.hass.services.async_call.call_args_list] == [
        "turn_on", "turn_off", "turn_on", "turn_off",
    ]


def test_touching_windows_switch_off_before_switching_on(scheduler):
    const = sys.modules["scheduler_timer_test.const"]
    scheduler.device.on_time = "06:00"
    scheduler.device.off_time = "08:00"
    scheduler.device.extra_windows = [const.TimeWindow(
        name="Day", window_id="day", on_type="time", on_time="08:00",
        off_type="time", off_time="10:00",
    )]
    scheduler.clock.now = scheduler.clock.now.replace(hour=5)

    async def run():
        await scheduler.coordinator.async_setup()
        for hour in (6, 8, 10):
            scheduler.clock.now = scheduler.clock.now.replace(hour=hour)
            await scheduler.timers[-1].action(scheduler.clock.now)

    asyncio.run(run())
    assert [call.args[1] for call in scheduler.hass.services.async_call.call_args_list] == [
        "turn_on", "turn_off", "turn_on", "turn_off",
    ]


def test_group_preview_lists_each_window_once(scheduler):
    const = sys.modules["scheduler_timer_test.const"]
    first = scheduler.device
    first.group_id = "group"
    first.schedule_id = "one"
    first.extra_windows = [const.TimeWindow(
        name="Morning", window_id="morning", on_type="time", on_time="06:00",
        off_type="time", off_time="08:00",
    )]
    second = copy.deepcopy(first)
    second.entity_id = "light.second"
    second.schedule_id = "two"
    scheduler.coordinator.storage.get_devices = lambda: [first, second]

    async def run():
        await scheduler.coordinator.async_setup()
        preview = scheduler.coordinator.data["schedule_preview"]["next"]
        assert len(preview) == 4
        assert all(event["entities"] == ["light.second", "light.window"] for event in preview)

    asyncio.run(run())
