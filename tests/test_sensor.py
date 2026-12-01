"""Regression tests for language-independent scheduler sensor registration."""

import asyncio
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest
import yaml


@pytest.fixture
def sensor_module(monkeypatch):
    for name in (
        "homeassistant",
        "homeassistant.components",
        "homeassistant.components.sensor",
        "homeassistant.config_entries",
        "homeassistant.core",
        "homeassistant.helpers",
        "homeassistant.helpers.entity_platform",
        "homeassistant.helpers.update_coordinator",
        "scheduler_sensor_test",
    ):
        module = ModuleType(name)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, name, module)

    class SensorEntity:
        entity_id = None

    class CoordinatorEntity:
        def __init__(self, coordinator):
            self.coordinator = coordinator
            super().__init__()

    sys.modules["homeassistant.components.sensor"].SensorEntity = SensorEntity
    sys.modules["homeassistant.helpers.update_coordinator"].CoordinatorEntity = (
        CoordinatorEntity
    )
    sys.modules["homeassistant.config_entries"].ConfigEntry = object
    sys.modules["homeassistant.core"].HomeAssistant = object
    sys.modules["homeassistant.helpers.entity_platform"].AddEntitiesCallback = object

    root = Path(__file__).resolve().parents[1] / "custom_components" / "simple_christmas_scheduler"
    for name in ("const", "sensor"):
        full_name = f"scheduler_sensor_test.{name}"
        spec = importlib.util.spec_from_file_location(full_name, root / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, full_name, module)
        spec.loader.exec_module(module)
    return sys.modules["scheduler_sensor_test.sensor"]


def test_setup_registers_sensor_entities_matching_lovelace(sensor_module):
    coordinator = SimpleNamespace(data=None)
    hass = SimpleNamespace(
        data={"simple_christmas_scheduler": {"entry": {"coordinator": coordinator}}}
    )
    entities = []
    asyncio.run(
        sensor_module.async_setup_entry(
            hass, SimpleNamespace(entry_id="entry"), entities.extend
        )
    )
    root = Path(__file__).resolve().parents[1] / "custom_components" / "simple_christmas_scheduler"
    dashboard = yaml.safe_load((root / "lovelace.yaml").read_text(encoding="utf-8"))
    expected_ids = {card["entity"] for card in dashboard["cards"][1]["cards"]}

    expected_ids.add("sensor.simple_christmas_scheduler_schedule_preview")
    assert {entity.entity_id for entity in entities} == expected_ids
    assert all(isinstance(entity, sensor_module.SensorEntity) for entity in entities)


def test_sensor_values_remain_available(sensor_module):
    target = datetime(2026, 11, 30, 18, tzinfo=timezone.utc)
    coordinator = SimpleNamespace(data=None)
    sensor = sensor_module.SchedulerSensor(coordinator, "next_event")
    assert sensor.native_value is None

    coordinator.data = {
        "next_event": target,
        "active_devices": 2,
        "last_action": "light.window ON",
    }
    assert sensor.native_value == target.isoformat()
    assert sensor_module.SchedulerSensor(coordinator, "active_devices").native_value == 2
    assert (
        sensor_module.SchedulerSensor(coordinator, "last_action").native_value
        == "light.window ON"
    )


def test_preview_entities_have_translations_and_dashboard_references():
    root = Path(__file__).resolve().parents[1] / "custom_components" / "simple_christmas_scheduler"
    for language in ("de", "en"):
        translations = json.loads(
            (root / "translations" / f"{language}.json").read_text(encoding="utf-8")
        )
        assert "schedule_preview" in translations["entity"]["sensor"]
        period = translations["entity"]["select"]["preview_period"]
        assert set(period["state"]) == {"next", "week"}
    card = (root / "lovelace.yaml").read_text(encoding="utf-8")
    assert "select.simple_christmas_scheduler_preview_period" in card
    assert "sensor.simple_christmas_scheduler_schedule_preview" in card
