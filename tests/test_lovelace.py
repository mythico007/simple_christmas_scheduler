"""Verify the dynamic Lovelace schedule rows."""

import json
from pathlib import Path

from jinja2 import Environment, StrictUndefined
import yaml


def render_rows(integration_entities, areas, area_entities, names, attributes):
    path = (
        Path(__file__).resolve().parents[1]
        / "custom_components"
        / "simple_christmas_scheduler"
        / "lovelace.yaml"
    )
    dashboard = yaml.safe_load(path.read_text(encoding="utf-8"))
    card = next(card for card in dashboard["cards"] if card["type"] == "custom:auto-entities")
    env = Environment(undefined=StrictUndefined)
    env.filters["to_json"] = lambda value: json.dumps(value, ensure_ascii=False)
    template = env.from_string(card["filter"]["template"])
    rendered = template.render(
        integration_entities=lambda domain: integration_entities,
        areas=lambda: list(areas),
        area_name=areas.get,
        area_entities=lambda area: area_entities.get(area, []),
        entity_name=names.get,
        state_attr=lambda entity, key: attributes.get(entity, {}).get(key),
    )
    return json.loads(rendered)


def test_window_rows_are_separate_and_global_switch_is_shown_once():
    attrs = {
        "switch.mode": {"scheduler_role": "christmas_mode"},
        "switch.group": {"schedule_windows": [
            {"name": "Abends", "schedule": "18:00 → 23:00"},
            {"name": "Morgens | Balkon", "schedule": "06:00 → 08:00"},
        ]},
        "switch.single": {"schedule_windows": [
            {"name": "Standard", "schedule": "🌇 -00:30:00 → 23:00"},
        ]},
    }
    rows = render_rows(
        ["switch.mode", "switch.group", "switch.single", "sensor.other"],
        {"living": "Wohnzimmer"}, {"living": ["switch.group", "switch.mode"]},
        {"switch.group": "Garten"}, attrs,
    )
    assert rows == [
        {"type": "section", "label": "Weihnachtsmodus"},
        {"entity": "switch.mode"},
        {"type": "section", "label": "Wohnzimmer"},
        {"entity": "switch.group"},
        {"type": "text", "icon": "mdi:clock-outline", "name": "Abends", "text": "18:00 → 23:00"},
        {"type": "text", "icon": "mdi:clock-outline", "name": "Morgens | Balkon", "text": "06:00 → 08:00"},
        {"type": "section", "label": "Kein Raum zugewiesen"},
        {"entity": "switch.single"},
        {"type": "text", "icon": "mdi:clock-outline", "name": "Standard", "text": "🌇 -00:30:00 → 23:00"},
    ]


def test_window_rows_support_older_or_unavailable_switches():
    rows = render_rows(
        ["switch.old", "switch.unavailable"], {}, {}, {},
        {"switch.old": {"schedule": "18:00 → 23:00"}},
    )
    assert rows == [
        {"type": "section", "label": "Kein Raum zugewiesen"},
        {"entity": "switch.old"},
        {"type": "text", "icon": "mdi:clock-outline", "name": "Zeitplan", "text": "18:00 → 23:00"},
        {"entity": "switch.unavailable"},
    ]


def test_global_switch_is_shown_when_no_schedules_exist():
    rows = render_rows(
        ["switch.mode"], {}, {}, {},
        {"switch.mode": {"scheduler_role": "christmas_mode"}},
    )
    assert rows == [
        {"type": "section", "label": "Weihnachtsmodus"},
        {"entity": "switch.mode"},
    ]


def test_group_members_are_listed_directly_after_the_group_switch():
    attributes = {
        "switch.group": {
            "scheduler_role": "group_schedule",
            "scheduler_group_id": "garden",
            "schedule_windows": [{"name": "Abends", "schedule": "18:00 → 23:00"}],
        },
        "switch.member_b": {
            "scheduler_role": "group_member_schedule",
            "scheduler_group_id": "garden",
        },
        "switch.member_a": {
            "scheduler_role": "group_member_schedule",
            "scheduler_group_id": "garden",
        },
        "switch.other_group": {
            "scheduler_role": "group_schedule",
            "scheduler_group_id": "other",
        },
    }
    rows = render_rows(
        list(attributes),
        {"living": "Wohnzimmer"},
        {"living": list(attributes)},
        {
            "switch.group": "Garden",
            "switch.member_a": "Tree left",
            "switch.member_b": "Tree right",
            "switch.other_group": "Balcony",
        },
        attributes,
    )
    switches = [row["entity"] for row in rows if "entity" in row]
    assert switches == [
        "switch.other_group", "switch.group", "switch.member_a", "switch.member_b"
    ]


def test_group_members_follow_the_group_switch_area():
    attributes = {
        "switch.group": {
            "scheduler_role": "group_schedule",
            "scheduler_group_id": "garden",
        },
        "switch.member": {
            "scheduler_role": "group_member_schedule",
            "scheduler_group_id": "garden",
        },
        "switch.other": {},
    }
    rows = render_rows(
        list(attributes),
        {"living": "Wohnzimmer", "bedroom": "Schlafzimmer"},
        {"living": ["switch.group"], "bedroom": ["switch.member", "switch.other"]},
        {"switch.group": "Garden", "switch.member": "Tree", "switch.other": "Lamp"},
        attributes,
    )
    assert rows == [
        {"type": "section", "label": "Schlafzimmer"},
        {"entity": "switch.other"},
        {"type": "section", "label": "Wohnzimmer"},
        {"entity": "switch.group"},
        {"entity": "switch.member"},
    ]
