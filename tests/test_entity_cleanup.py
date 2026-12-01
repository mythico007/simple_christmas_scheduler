"""Tests for removing obsolete schedule entities from the registry."""

import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest


@pytest.fixture
def cleanup(monkeypatch):
    for name in (
        "homeassistant", "homeassistant.helpers", "homeassistant.helpers.entity_registry",
        "scheduler_cleanup_test",
    ):
        module = ModuleType(name)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, name, module)

    registry_module = sys.modules["homeassistant.helpers.entity_registry"]
    registry_module.async_get = lambda hass: hass.registry
    registry_module.async_entries_for_config_entry = lambda registry, entry_id: [
        entry for entry in registry.entries.values() if entry.config_entry_id == entry_id
    ]
    root = Path(__file__).resolve().parents[1] / "custom_components" / "simple_christmas_scheduler"
    for name in ("const", "entity_cleanup"):
        full_name = f"scheduler_cleanup_test.{name}"
        spec = importlib.util.spec_from_file_location(full_name, root / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, full_name, module)
        spec.loader.exec_module(module)
    return sys.modules["scheduler_cleanup_test.entity_cleanup"]


class Registry:
    def __init__(self, entries):
        self.entries = {entry.entity_id: entry for entry in entries}

    def async_get_entity_id(self, domain, platform, unique_id):
        return next((
            entry.entity_id for entry in self.entries.values()
            if (entry.domain, entry.platform, entry.unique_id) == (domain, platform, unique_id)
        ), None)

    def async_get(self, entity_id):
        return self.entries.get(entity_id)

    def async_remove(self, entity_id):
        self.entries.pop(entity_id)


def entry(entity_id, unique_id, *, platform="simple_christmas_scheduler", config_entry_id="entry"):
    return SimpleNamespace(
        entity_id=entity_id, domain=entity_id.split(".")[0], unique_id=unique_id,
        platform=platform, config_entry_id=config_entry_id,
    )


def test_removing_schedule_uses_unique_id_not_user_changed_entity_id(cleanup):
    registry = Registry([
        entry("switch.renamed", "light.one_schedule"),
        entry("switch.other", "light.two_schedule"),
        entry("light.one", "physical", platform="hue"),
        entry("sensor.simple_christmas_scheduler_next_event", "next_event"),
    ])
    hass = SimpleNamespace(registry=registry)
    cleanup.remove_schedule_switch(hass, "entry", "light.one")
    assert set(registry.entries) == {
        "switch.other", "light.one", "sensor.simple_christmas_scheduler_next_event"
    }


def test_removal_does_not_touch_other_config_entries(cleanup):
    registry = Registry([entry("switch.other", "light.one_schedule", config_entry_id="other")])
    cleanup.remove_schedule_switch(SimpleNamespace(registry=registry), "entry", "light.one")
    assert "switch.other" in registry.entries


def test_reconcile_removes_only_orphaned_schedule_switches(cleanup):
    registry = Registry([
        entry("switch.orphan", "old_schedule"),
        entry("switch.group_orphan", "group_old_schedule"),
        entry("switch.kept", "light.one_schedule"),
        entry("switch.group_kept", "group_g1_schedule"),
        entry("switch.group_member_kept", "group_member_id2_schedule"),
        entry("switch.other_entry", "unused_schedule", config_entry_id="other"),
        entry("switch.other_platform", "other_schedule", platform="other"),
        entry("switch.extra", "unrelated"),
        entry("sensor.status", "next_event"),
    ])
    devices = [
        SimpleNamespace(entity_id="light.one", schedule_id=None, group_id=None),
        SimpleNamespace(entity_id="light.two", schedule_id="id2", group_id="g1"),
    ]
    cleanup.remove_orphaned_schedule_switches(SimpleNamespace(registry=registry), "entry", devices)
    assert set(registry.entries) == {
        "switch.kept", "switch.group_kept", "switch.other_entry",
        "switch.group_member_kept", "switch.other_platform", "switch.extra", "sensor.status",
    }
