"""Tests for the selectable preview period."""

import asyncio
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace

import pytest


@pytest.fixture
def select_module(monkeypatch):
    for name in (
        "homeassistant", "homeassistant.components", "homeassistant.components.select",
        "homeassistant.helpers", "homeassistant.helpers.restore_state", "preview_select_test",
    ):
        module = ModuleType(name)
        module.__path__ = []
        monkeypatch.setitem(sys.modules, name, module)

    class Entity:
        async def async_added_to_hass(self):
            pass

    class SelectEntity(Entity):
        pass

    class RestoreEntity(Entity):
        async def async_get_last_state(self):
            return self.saved_state

    sys.modules["homeassistant.components.select"].SelectEntity = SelectEntity
    sys.modules["homeassistant.helpers.restore_state"].RestoreEntity = RestoreEntity
    root = Path(__file__).resolve().parents[1] / "custom_components" / "simple_christmas_scheduler"
    for name in ("const", "select"):
        full_name = f"preview_select_test.{name}"
        spec = importlib.util.spec_from_file_location(full_name, root / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, full_name, module)
        spec.loader.exec_module(module)
    return sys.modules["preview_select_test.select"]


def test_preview_period_restores_and_changes(select_module):
    entity = select_module.PreviewPeriodSelect()
    entity.saved_state = SimpleNamespace(state="week")
    writes = []
    entity.async_write_ha_state = lambda: writes.append(entity._attr_current_option)

    async def run():
        await entity.async_added_to_hass()
        assert entity._attr_current_option == "week"
        await entity.async_select_option("next")
        await entity.async_select_option("invalid")
        assert entity._attr_current_option == "next"
        assert writes == ["next"]

    asyncio.run(run())
