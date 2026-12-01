"""Config and options flows for Simple Christmas Scheduler."""

from __future__ import annotations

from dataclasses import replace
import copy
from datetime import time
import re
from typing import Any
from uuid import uuid4

import probatio

from homeassistant import config_entries, data_entry_flow
from homeassistant.helpers import device_registry as dr, entity_registry as er, selector

from .conflicts import schedule_conflict
from .entity_cleanup import remove_schedule_switch
from .const import (
    CONF_ENABLED,
    CONF_ENTITY_ID,
    CONF_NAME,
    CONF_OFF_OFFSET,
    CONF_OFF_TIME,
    CONF_OFF_TYPE,
    CONF_ON_OFFSET,
    CONF_ON_TIME,
    CONF_ON_TYPE,
    DEFAULT_OFF_OFFSET,
    DEFAULT_OFF_TIME,
    DEFAULT_ON_OFFSET,
    DEFAULT_ON_TIME,
    DEFAULT_ON_TYPE,
    DOMAIN,
    TYPE_TIME,
    TYPE_SUNRISE,
    TYPE_SUNSET,
    VALID_TRIGGER_TYPES,
    DeviceConfig,
    TimeWindow,
    schedule_windows,
)

_OFFSET_PATTERN = re.compile(r"^-?\d{1,2}:\d{2}:\d{2}$")
_PRESET_TEMPLATES = [
    {
        "id": "preset:sunset_evening", "name": "🌇 − 00:30 → 23:00",
        "on_type": TYPE_SUNSET, "on_offset": "-00:30:00",
        "off_type": TYPE_TIME, "off_time": "23:00:00",
    },
    {
        "id": "preset:fixed_evening", "name": "18:00 → 23:00",
        "on_type": TYPE_TIME, "on_time": "18:00:00",
        "off_type": TYPE_TIME, "off_time": "23:00:00",
    },
    {
        "id": "preset:sunset_sunrise", "name": "🌇 → 🌅",
        "on_type": TYPE_SUNSET, "on_offset": "00:00:00",
        "off_type": TYPE_SUNRISE, "off_offset": "00:00:00",
    },
]


def _validate_offset(value: str) -> bool:
    """Check that an offset is a signed HH:MM:SS duration."""
    if not _OFFSET_PATTERN.fullmatch(value):
        return False
    _, minutes, seconds = value.lstrip("-").split(":")
    return int(minutes) < 60 and int(seconds) < 60


def _device_schema(
    device: DeviceConfig | None = None, *, group: bool = False, edit_group: bool = False,
    entity_ids: list[str] | None = None,
    include_entities: list[str] | None = None,
) -> probatio.Schema:
    defaults = device or DeviceConfig(name="", entity_id="")
    entity_field = (
        probatio.Required(CONF_ENTITY_ID, default=defaults.entity_id)
        if device is not None and defaults.entity_id
        else probatio.Required(CONF_ENTITY_ID)
    )
    fields = {
            entity_field: selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["light", "switch"])
            ),
            probatio.Required(CONF_NAME, default=defaults.name): str,
            probatio.Required("window_name", default=defaults.window_name): str,
            probatio.Required(CONF_ENABLED, default=defaults.enabled): bool,
            probatio.Required(CONF_ON_TYPE, default=defaults.on_type): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=sorted(VALID_TRIGGER_TYPES),
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key="trigger_type",
                )
            ),
            data_entry_flow.Required(
                CONF_ON_TIME,
                description={"suggested_value": defaults.on_time or DEFAULT_ON_TIME},
                visible={"field": CONF_ON_TYPE, "value": TYPE_TIME},
            ): selector.TimeSelector(),
            data_entry_flow.Optional(
                CONF_ON_OFFSET,
                description={"suggested_value": defaults.on_offset or DEFAULT_ON_OFFSET},
                visible={
                    "field": CONF_ON_TYPE,
                    "operator": "in",
                    "value": [TYPE_SUNRISE, TYPE_SUNSET],
                },
            ): str,
            probatio.Required(CONF_OFF_TYPE, default=defaults.off_type): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=sorted(VALID_TRIGGER_TYPES),
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key="trigger_type",
                )
            ),
            data_entry_flow.Required(
                CONF_OFF_TIME,
                description={"suggested_value": defaults.off_time or DEFAULT_OFF_TIME},
                visible={"field": CONF_OFF_TYPE, "value": TYPE_TIME},
            ): selector.TimeSelector(),
            data_entry_flow.Optional(
                CONF_OFF_OFFSET,
                description={"suggested_value": defaults.off_offset or DEFAULT_OFF_OFFSET},
                visible={
                    "field": CONF_OFF_TYPE,
                    "operator": "in",
                    "value": [TYPE_SUNRISE, TYPE_SUNSET],
                },
            ): str,
        }
    if group:
        fields.pop(entity_field)
        if not edit_group:
            entity_ids_field = (
                probatio.Required("entity_ids", default=entity_ids)
                if entity_ids is not None else probatio.Required("entity_ids")
            )
            config = {"domain": ["light", "switch"], "multiple": True}
            if include_entities is not None:
                config["include_entities"] = include_entities
            fields[entity_ids_field] = selector.EntitySelector(
                selector.EntitySelectorConfig(**config)
            )
    return probatio.Schema(fields)


def _window_schema(window: DeviceConfig | None = None) -> probatio.Schema:
    schema = _device_schema(window, group=True, edit_group=True)
    return probatio.Schema({
        key: value for key, value in schema.schema.items()
        if key.schema not in (CONF_ENABLED, "window_name")
    })


class ChristmasSchedulerConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Create the integration entry."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(
                title=user_input["name"], data={"name": user_input["name"]}
            )
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {probatio.Required("name", default="Simple Christmas Scheduler"): str}
            ),
        )

    @staticmethod
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> ChristmasSchedulerOptionsFlow:
        return ChristmasSchedulerOptionsFlow()


class ChristmasSchedulerOptionsFlow(config_entries.OptionsFlow):
    """Manage global settings and device or linked group schedules."""

    @property
    def storage(self):
        return self.hass.data[DOMAIN][self.config_entry.entry_id]["storage"]

    def _finish_options(self) -> config_entries.FlowResult:
        # Storage changes alone do not trigger config entry update listeners.
        options = dict(self.config_entry.options)
        options["revision"] = options.get("revision", 0) + 1
        return self.async_create_entry(title="", data=options)

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "add_device", "edit_device", "remove_device",
                "add_group", "edit_group", "detach_group_device", "remove_group",
                "edit_group_member_name",
                "add_group_room", "use_template", "save_template", "remove_template",
                "manage_windows",
            ],
        )

    async def async_step_add_device(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate_schedule(user_input)
            defaults = getattr(self, "_single_draft", None) or getattr(self, "_template_defaults", None)
            self._validate_main_window_name(user_input, defaults, errors)
            if not errors:
                device = self._make_device(user_input)
                if defaults:
                    device = replace(
                        device, window_name=user_input.get("window_name", defaults.window_name).strip(),
                        extra_windows=copy.deepcopy(defaults.extra_windows),
                    )
                return await self._save_checked("prepare_single", device, [device.entity_id])
        return self.async_show_form(
            step_id="add_device",
            data_schema=_device_schema(
                getattr(self, "_single_draft", None) or getattr(self, "_template_defaults", None)
            ),
            errors=errors,
        )

    async def async_step_edit_device(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        devices = [device for device in self.storage.get_devices() if not device.group_id]
        if not devices:
            return self.async_abort(reason="no_devices")
        if user_input is not None:
            self._editing_entity = user_input[CONF_ENTITY_ID]
            return await self.async_step_edit_device_config()
        return self.async_show_form(
            step_id="edit_device",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_ENTITY_ID): self._schedule_selector(devices)
                }
            ),
        )

    async def async_step_edit_device_config(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        device = self._get_schedule(self._editing_entity or "")
        if device is None:
            return self.async_abort(reason="device_not_found")
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate_schedule(user_input)
            self._validate_main_window_name(user_input, device, errors)
            if not errors:
                updates = {
                        CONF_NAME: user_input[CONF_NAME],
                        "window_name": user_input.get("window_name", device.window_name).strip(),
                        CONF_ENABLED: user_input[CONF_ENABLED],
                        CONF_ON_TYPE: user_input[CONF_ON_TYPE],
                        CONF_ON_TIME: (
                            _time_string(user_input.get(CONF_ON_TIME))
                            if user_input[CONF_ON_TYPE] == TYPE_TIME
                            else device.on_time
                        ),
                        CONF_ON_OFFSET: (
                            device.on_offset
                            if user_input[CONF_ON_TYPE] == TYPE_TIME
                            else _schedule_offset(user_input, CONF_ON_OFFSET)
                        ),
                        CONF_OFF_TYPE: user_input[CONF_OFF_TYPE],
                        CONF_OFF_TIME: (
                            _time_string(user_input.get(CONF_OFF_TIME))
                            if user_input[CONF_OFF_TYPE] == TYPE_TIME
                            else device.off_time
                        ),
                        CONF_OFF_OFFSET: (
                            device.off_offset
                            if user_input[CONF_OFF_TYPE] == TYPE_TIME
                            else _schedule_offset(user_input, CONF_OFF_OFFSET)
                        ),
                    }
                changed = replace(device, **updates)
                return await self._save_checked(
                    "edit_device", changed, [device.entity_id],
                    exclude={device.schedule_id or device.entity_id}, updates=updates,
                )
        return self.async_show_form(
            step_id="edit_device_config",
            data_schema=_device_schema(device),
            errors=errors,
        )

    async def async_step_remove_device(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        devices = [device for device in self.storage.get_devices() if not device.group_id]
        if not devices:
            return self.async_abort(reason="no_devices")
        if user_input is not None:
            schedule_id = user_input[CONF_ENTITY_ID]
            if not any((device.schedule_id or device.entity_id) == schedule_id for device in devices):
                return self.async_abort(reason="device_not_found")
            if not await self.storage.remove_device(schedule_id):
                return self.async_abort(reason="device_not_found")
            remove_schedule_switch(self.hass, self.config_entry.entry_id, schedule_id)
            return self._finish_options()
        return self.async_show_form(
            step_id="remove_device",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_ENTITY_ID): self._schedule_selector(devices)
                }
            ),
        )

    def _get_schedule(self, schedule_id: str) -> DeviceConfig | None:
        return self.storage.get_schedule(schedule_id)

    @staticmethod
    def _schedule_selector(devices: list[DeviceConfig]):
        return selector.SelectSelector(selector.SelectSelectorConfig(
            options=[
                {
                    "value": device.schedule_id or device.entity_id,
                    "label": (
                        f"{device.name} ({device.entity_id}) — "
                        f"{device.on_time if device.on_type == TYPE_TIME else device.on_type}"
                        f" → {device.off_time if device.off_type == TYPE_TIME else device.off_type}"
                    ),
                }
                for device in devices
            ],
            mode=selector.SelectSelectorMode.DROPDOWN,
        ))

    def _groups(self) -> dict[str, list[DeviceConfig]]:
        groups: dict[str, list[DeviceConfig]] = {}
        for device in self.storage.get_devices():
            if device.group_id:
                groups.setdefault(device.group_id, []).append(device)
        return groups

    def _group_selector(self, groups: dict[str, list[DeviceConfig]]):
        return selector.SelectSelector(selector.SelectSelectorConfig(
            options=[
                {"value": group_id, "label": members[0].name}
                for group_id, members in groups.items()
            ],
            mode=selector.SelectSelectorMode.DROPDOWN,
        ))

    def _group_member_selector(self, members: list[DeviceConfig]):
        return selector.SelectSelector(selector.SelectSelectorConfig(
            options=[
                {
                    "value": member.schedule_id or member.entity_id,
                    "label": (
                        f"{member.display_name or member.entity_id} ({member.entity_id})"
                    ),
                }
                for member in members
            ],
            mode=selector.SelectSelectorMode.DROPDOWN,
        ))

    async def async_step_add_group(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate_schedule(user_input)
            defaults = getattr(self, "_group_draft", None) or getattr(self, "_template_defaults", None)
            self._validate_main_window_name(user_input, defaults, errors)
            entity_ids = list(dict.fromkeys(user_input.get("entity_ids", [])))
            if not entity_ids:
                errors["entity_ids"] = "entities_required"
            elif getattr(self, "_room_entities", None) is not None and not set(
                entity_ids
            ).issubset(self._room_entities):
                errors["entity_ids"] = "entities_not_in_area"
            if not errors:
                device = self._make_device({**user_input, CONF_ENTITY_ID: entity_ids[0]})
                if defaults:
                    device = replace(
                        device, window_name=user_input.get("window_name", defaults.window_name).strip(),
                        extra_windows=copy.deepcopy(defaults.extra_windows),
                    )
                return await self._save_checked("prepare_group", device, entity_ids)
        return self.async_show_form(
            step_id="add_group",
            data_schema=_device_schema(
                getattr(self, "_group_draft", None) or getattr(self, "_template_defaults", None), group=True,
                entity_ids=getattr(self, "_group_entities", None),
                include_entities=getattr(self, "_room_entities", None),
            ),
            errors=errors,
        )

    def _area_entities(self, area_id: str) -> list[str]:
        entity_registry = er.async_get(self.hass)
        device_registry = dr.async_get(self.hass)
        entries = list(er.async_entries_for_area(entity_registry, area_id))
        for device in dr.async_entries_for_area(device_registry, area_id):
            entries.extend(er.async_entries_for_device(entity_registry, device.id))
        return sorted({
            entry.entity_id for entry in entries
            if entry.entity_id.split(".", 1)[0] in ("light", "switch")
            and entry.area_id in (None, area_id)
            and entry.disabled_by is None
            and entry.platform != DOMAIN
        })

    async def async_step_add_group_room(self, user_input=None):
        if user_input is not None:
            self._room_entities = self._area_entities(user_input["area_id"])
            if not self._room_entities:
                return self.async_abort(reason="no_area_devices")
            return await self.async_step_add_group()
        return self.async_show_form(
            step_id="add_group_room",
            data_schema=probatio.Schema({probatio.Required("area_id"): selector.AreaSelector()}),
        )

    def _template_options(self) -> list[dict]:
        return _PRESET_TEMPLATES + self.storage.get_templates()

    async def async_step_use_template(self, user_input=None):
        templates = self._template_options()
        if user_input is not None:
            selected = next(
                (item for item in templates if item["id"] == user_input["template_id"]), None
            )
            if selected is None:
                return self.async_abort(reason="template_not_found")
            self._template_defaults = DeviceConfig(
                name=selected["name"], entity_id="",
                on_type=selected["on_type"],
                on_time=selected.get("on_time", DEFAULT_ON_TIME),
                on_offset=selected.get("on_offset", DEFAULT_OFF_OFFSET),
                off_type=selected["off_type"],
                off_time=selected.get("off_time", DEFAULT_OFF_TIME),
                off_offset=selected.get("off_offset", DEFAULT_OFF_OFFSET),
                window_name=selected.get("window_name", "Standard"),
                extra_windows=[
                    TimeWindow(**item) for item in selected.get("extra_windows", [])
                ],
            )
            return await self.async_step_template_target()
        return self.async_show_form(
            step_id="use_template",
            data_schema=probatio.Schema({
                probatio.Required("template_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            {"value": item["id"], "label": item["name"]}
                            for item in templates
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }),
        )

    async def async_step_template_target(self, user_input=None):
        if user_input is not None:
            target = user_input["target"]
            if target == "group":
                return await self.async_step_add_group()
            if target == "room":
                return await self.async_step_add_group_room()
            if target == "device":
                return await self.async_step_add_device()
            return self.async_abort(reason="invalid_template_target")
        return self.async_show_form(
            step_id="template_target",
            data_schema=probatio.Schema({
                probatio.Required("target"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=["device", "group", "room"],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                        translation_key="template_target",
                    )
                )
            }),
        )

    async def async_step_save_template(self, user_input=None):
        return self.async_show_menu(
            step_id="save_template",
            menu_options=["save_single_template", "save_group_template"],
        )

    async def async_step_save_single_template(self, user_input=None):
        return await self._select_template_source("single", user_input)

    async def async_step_save_group_template(self, user_input=None):
        return await self._select_template_source("group", user_input)

    async def _select_template_source(self, kind, user_input=None):
        devices = [
            device for device in self.storage.get_devices()
            if bool(device.group_id) == (kind == "group")
        ]
        unique = {}
        for device in devices:
            key = f"group:{device.group_id}" if device.group_id else (
                f"schedule:{device.schedule_id or device.entity_id}"
            )
            unique.setdefault(key, device)
        if not unique:
            return self.async_abort(reason="no_groups" if kind == "group" else "no_devices")
        if user_input is not None:
            self._template_source = unique.get(user_input["source"])
            if self._template_source is None:
                return self.async_abort(reason="device_not_found")
            self._template_source_kind = kind
            return await self.async_step_template_name()
        return self.async_show_form(
            step_id=f"save_{kind}_template",
            data_schema=probatio.Schema({
                probatio.Required("source"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            {"value": key, "label": f"{device.name} ({device.entity_id})"}
                            for key, device in unique.items()
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }),
        )

    async def async_step_template_name(self, user_input=None):
        errors = {}
        if user_input is not None:
            name = user_input["name"].strip()
            if name:
                await self.storage.add_template(name, self._template_source)
                return self._finish_options()
            errors["name"] = "name_required"
        return self.async_show_form(
            step_id=f"{self._template_source_kind}_template_name",
            data_schema=probatio.Schema({
                probatio.Required("name", default=self._template_source.name): str
            }),
            errors=errors,
        )

    async def async_step_single_template_name(self, user_input=None):
        return await self.async_step_template_name(user_input)

    async def async_step_group_template_name(self, user_input=None):
        return await self.async_step_template_name(user_input)

    async def async_step_remove_template(self, user_input=None):
        templates = self.storage.get_templates()
        if not templates:
            return self.async_abort(reason="no_templates")
        if user_input is not None:
            if not await self.storage.remove_template(user_input["template_id"]):
                return self.async_abort(reason="template_not_found")
            return self._finish_options()
        return self.async_show_form(
            step_id="remove_template",
            data_schema=probatio.Schema({
                probatio.Required("template_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            {"value": item["id"], "label": item["name"]}
                            for item in templates
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }),
        )

    async def _select_group(self, step: str, user_input: dict[str, Any] | None):
        groups = self._groups()
        if not groups:
            return self.async_abort(reason="no_groups")
        if user_input is not None:
            group_id = user_input["group_id"]
            if group_id not in groups:
                return self.async_abort(reason="group_not_found")
            self._editing_group = group_id
            if step == "edit_group":
                return await self.async_step_edit_group_config()
            if step == "detach_group_device":
                return await self.async_step_detach_group_member()
            if step == "edit_group_member_name":
                return await self.async_step_select_group_member_name()
            if not await self.storage.remove_group(group_id):
                return self.async_abort(reason="group_not_found")
            remove_schedule_switch(self.hass, self.config_entry.entry_id, group_id=group_id)
            return self._finish_options()
        return self.async_show_form(
            step_id=step,
            data_schema=probatio.Schema({
                probatio.Required("group_id"): self._group_selector(groups)
            }),
        )

    async def async_step_edit_group(self, user_input=None):
        return await self._select_group("edit_group", user_input)

    async def async_step_detach_group_device(self, user_input=None):
        return await self._select_group("detach_group_device", user_input)

    async def async_step_edit_group_member_name(self, user_input=None):
        return await self._select_group("edit_group_member_name", user_input)

    async def async_step_remove_group(self, user_input=None):
        return await self._select_group("remove_group", user_input)

    async def async_step_select_group_member_name(self, user_input=None):
        members = self._groups().get(self._editing_group, [])
        if not members:
            return self.async_abort(reason="group_not_found")
        if user_input is not None:
            schedule_id = user_input["schedule_id"]
            if schedule_id not in {
                member.schedule_id or member.entity_id for member in members
            }:
                return self.async_abort(reason="device_not_found")
            self._editing_group_member = schedule_id
            return await self.async_step_set_group_member_display_name()
        return self.async_show_form(
            step_id="select_group_member_name",
            data_schema=probatio.Schema({
                probatio.Required("schedule_id"): self._group_member_selector(members)
            }),
        )

    async def async_step_set_group_member_display_name(self, user_input=None):
        member = self.storage.get_schedule(self._editing_group_member)
        if member is None or member.group_id != self._editing_group:
            return self.async_abort(reason="device_not_found")
        if user_input is not None:
            display_name = user_input.get("display_name", "").strip() or None
            if not await self.storage.update_device(
                self._editing_group_member, {"display_name": display_name}
            ):
                return self.async_abort(reason="device_not_found")
            return self._finish_options()
        return self.async_show_form(
            step_id="set_group_member_display_name",
            data_schema=probatio.Schema({
                probatio.Optional(
                    "display_name", default=member.display_name or ""
                ): selector.TextSelector(selector.TextSelectorConfig())
            }),
        )

    async def async_step_edit_group_config(self, user_input=None):
        members = self._groups().get(self._editing_group, [])
        if not members:
            return self.async_abort(reason="group_not_found")
        device = replace(members[0], enabled=members[0].group_enabled)
        errors = {}
        if user_input is not None:
            errors = self._validate_schedule(user_input)
            self._validate_main_window_name(user_input, device, errors)
            if not errors:
                changed = replace(
                    device,
                    name=user_input[CONF_NAME], enabled=user_input[CONF_ENABLED],
                    window_name=user_input.get("window_name", device.window_name).strip(),
                    on_type=user_input[CONF_ON_TYPE],
                    on_time=(
                        _time_string(user_input.get(CONF_ON_TIME))
                        if user_input[CONF_ON_TYPE] == TYPE_TIME else device.on_time
                    ),
                    on_offset=(
                        device.on_offset if user_input[CONF_ON_TYPE] == TYPE_TIME
                        else _schedule_offset(user_input, CONF_ON_OFFSET)
                    ),
                    off_type=user_input[CONF_OFF_TYPE],
                    off_time=(
                        _time_string(user_input.get(CONF_OFF_TIME))
                        if user_input[CONF_OFF_TYPE] == TYPE_TIME else device.off_time
                    ),
                    off_offset=(
                        device.off_offset if user_input[CONF_OFF_TYPE] == TYPE_TIME
                        else _schedule_offset(user_input, CONF_OFF_OFFSET)
                    ),
                )
                updates = {
                    key: getattr(changed, key)
                    for key in (
                        CONF_NAME, CONF_ENABLED, "window_name", CONF_ON_TYPE, CONF_ON_TIME,
                        CONF_ON_OFFSET, CONF_OFF_TYPE, CONF_OFF_TIME, CONF_OFF_OFFSET,
                    )
                }
                return await self._save_checked(
                    "edit_group", changed, [member.entity_id for member in members],
                    exclude={member.schedule_id or member.entity_id for member in members},
                    updates=updates, group_id=self._editing_group,
                )
        return self.async_show_form(
            step_id="edit_group_config",
            data_schema=_device_schema(device, group=True, edit_group=True), errors=errors,
        )

    async def async_step_detach_group_member(self, user_input=None):
        members = self._groups().get(self._editing_group, [])
        if not members:
            return self.async_abort(reason="group_not_found")
        if user_input is not None:
            entity_id = user_input[CONF_ENTITY_ID]
            if entity_id not in {member.entity_id for member in members}:
                return self.async_abort(reason="device_not_found")
            if not await self.storage.detach_from_group(self._editing_group, entity_id):
                return self.async_abort(reason="device_not_found")
            if not self.storage.get_group(self._editing_group):
                remove_schedule_switch(
                    self.hass, self.config_entry.entry_id, group_id=self._editing_group
                )
            return self._finish_options()
        return self.async_show_form(
            step_id="detach_group_member",
            data_schema=probatio.Schema({
                probatio.Required(CONF_ENTITY_ID): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain=["light", "switch"],
                        include_entities=[member.entity_id for member in members],
                    )
                )
            }),
        )

    def _window_members(self) -> list[DeviceConfig]:
        kind, identifier = self._window_target
        if kind == "group":
            return self.storage.get_group(identifier)
        device = self.storage.get_schedule(identifier)
        return [device] if device is not None and not device.group_id else []

    async def async_step_manage_windows(self, user_input=None):
        return self.async_show_menu(
            step_id="manage_windows",
            menu_options=["manage_single_windows", "manage_group_windows"],
        )

    async def async_step_manage_single_windows(self, user_input=None):
        return await self._select_window_schedule("single", user_input)

    async def async_step_manage_group_windows(self, user_input=None):
        return await self._select_window_schedule("group", user_input)

    async def _select_window_schedule(self, kind, user_input=None):
        schedules = {}
        for device in self.storage.get_devices():
            if bool(device.group_id) != (kind == "group"):
                continue
            key = (
                f"group:{device.group_id}" if device.group_id
                else f"schedule:{device.schedule_id or device.entity_id}"
            )
            schedules.setdefault(key, device)
        if not schedules:
            return self.async_abort(reason="no_groups" if kind == "group" else "no_devices")
        if user_input is not None:
            selected = user_input["schedule"]
            if selected not in schedules:
                return self.async_abort(reason="device_not_found")
            self._window_target = tuple(selected.split(":", 1))
            return await self.async_step_window_actions()
        return self.async_show_form(
            step_id=f"manage_{kind}_windows",
            data_schema=probatio.Schema({
                probatio.Required("schedule"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            {"value": key, "label": f"{device.name} ({device.entity_id})"}
                            for key, device in schedules.items()
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }),
        )

    async def async_step_window_actions(self, user_input=None):
        if not self._window_members():
            return self.async_abort(reason="device_not_found")
        return self.async_show_menu(
            step_id=self._window_step("window_actions"),
            menu_options=["add_window", "select_window_edit", "select_window_remove"],
        )

    def _window_step(self, step):
        return f'{"group" if self._window_target[0] == "group" else "single"}_{step}'

    async def async_step_single_window_actions(self, user_input=None):
        return await self.async_step_window_actions(user_input)

    async def async_step_group_window_actions(self, user_input=None):
        return await self.async_step_window_actions(user_input)

    async def _select_window(self, action: str, user_input=None):
        members = self._window_members()
        if not members:
            return self.async_abort(reason="device_not_found")
        windows = schedule_windows(members[0])
        if action == "select_window_remove" and len(windows) == 1:
            return self.async_abort(reason="only_one_window")
        if user_input is not None:
            window_id = user_input["window_id"]
            if not any(window.window_id == window_id for window in windows):
                return self.async_abort(reason="window_not_found")
            if action == "select_window_remove":
                kind, identifier = self._window_target
                removed = await self.storage.remove_window(
                    members[0].schedule_id or members[0].entity_id,
                    identifier if kind == "group" else None, window_id,
                )
                if not removed:
                    return self.async_abort(reason="window_not_found")
                return self._finish_options()
            self._editing_window = window_id
            return await self.async_step_edit_window()
        return self.async_show_form(
            step_id=self._window_step(action),
            data_schema=probatio.Schema({
                probatio.Required("window_id"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            {"value": window.window_id, "label": window.window_name}
                            for window in windows
                        ],
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }),
        )

    async def async_step_select_window_edit(self, user_input=None):
        return await self._select_window("select_window_edit", user_input)

    async def async_step_select_window_remove(self, user_input=None):
        return await self._select_window("select_window_remove", user_input)

    async def async_step_single_select_window_edit(self, user_input=None):
        return await self.async_step_select_window_edit(user_input)

    async def async_step_group_select_window_edit(self, user_input=None):
        return await self.async_step_select_window_edit(user_input)

    async def async_step_single_select_window_remove(self, user_input=None):
        return await self.async_step_select_window_remove(user_input)

    async def async_step_group_select_window_remove(self, user_input=None):
        return await self.async_step_select_window_remove(user_input)

    async def async_step_add_window(self, user_input=None):
        return await self._window_form("add_window", user_input)

    async def async_step_edit_window(self, user_input=None):
        return await self._window_form("edit_window", user_input)

    async def async_step_single_add_window(self, user_input=None):
        return await self.async_step_add_window(user_input)

    async def async_step_group_add_window(self, user_input=None):
        return await self.async_step_add_window(user_input)

    async def async_step_single_edit_window(self, user_input=None):
        return await self.async_step_edit_window(user_input)

    async def async_step_group_edit_window(self, user_input=None):
        return await self.async_step_edit_window(user_input)

    async def async_step_single_draft_actions(self, user_input=None):
        return self.async_show_menu(
            step_id="single_draft_actions",
            menu_options=["add_single_window", "save_single"],
            description_placeholders={
                "windows": ", ".join(window.window_name for window in schedule_windows(self._single_draft))
            },
        )

    async def async_step_add_single_window(self, user_input=None):
        return await self._window_form("add_single_window", user_input)

    async def async_step_save_single(self, user_input=None):
        return await self._save_checked(
            "add_device", self._single_draft, [self._single_draft.entity_id]
        )

    async def async_step_group_draft_actions(self, user_input=None):
        return self.async_show_menu(
            step_id="group_draft_actions",
            menu_options=["add_group_window", "save_group"],
            description_placeholders={
                "windows": ", ".join(window.window_name for window in schedule_windows(self._group_draft))
            },
        )

    async def async_step_add_group_window(self, user_input=None):
        return await self._window_form("add_group_window", user_input)

    async def async_step_save_group(self, user_input=None):
        return await self._save_checked("add_group", self._group_draft, self._group_entities)

    async def _window_form(self, step: str, user_input=None):
        drafting = step in ("add_group_window", "add_single_window")
        group_draft = step == "add_group_window"
        members = (
            [self._group_draft if group_draft else self._single_draft]
            if drafting else self._window_members()
        )
        if not members:
            return self.async_abort(reason="device_not_found")
        parent = members[0]
        adding = step in ("add_window", "add_group_window", "add_single_window")
        window_id = uuid4().hex if adding else self._editing_window
        current = next(
            (window for window in schedule_windows(parent) if window.window_id == window_id),
            None,
        )
        if not adding and current is None:
            return self.async_abort(reason="window_not_found")
        defaults = (
            DeviceConfig(name="", entity_id=parent.entity_id)
            if adding else replace(current, name=current.window_name)
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = self._validate_schedule(user_input)
            name = user_input[CONF_NAME].strip()
            if not name:
                errors[CONF_NAME] = "name_required"
            elif any(
                window.window_name.casefold() == name.casefold()
                and window.window_id != window_id
                for window in schedule_windows(parent)
            ):
                errors[CONF_NAME] = "window_name_duplicate"
            if not errors:
                window = TimeWindow(
                    name=name, window_id=window_id,
                    on_type=user_input[CONF_ON_TYPE],
                    on_time=(
                        _time_string(user_input.get(CONF_ON_TIME))
                        if user_input[CONF_ON_TYPE] == TYPE_TIME else defaults.on_time
                    ),
                    on_offset=(
                        defaults.on_offset if user_input[CONF_ON_TYPE] == TYPE_TIME
                        else _schedule_offset(user_input, CONF_ON_OFFSET)
                    ),
                    off_type=user_input[CONF_OFF_TYPE],
                    off_time=(
                        _time_string(user_input.get(CONF_OFF_TIME))
                        if user_input[CONF_OFF_TYPE] == TYPE_TIME else defaults.off_time
                    ),
                    off_offset=(
                        defaults.off_offset if user_input[CONF_OFF_TYPE] == TYPE_TIME
                        else _schedule_offset(user_input, CONF_OFF_OFFSET)
                    ),
                )
                if window_id == "main":
                    candidate = replace(
                        parent, window_name=name, on_type=window.on_type,
                        on_time=window.on_time, on_offset=window.on_offset,
                        off_type=window.off_type, off_time=window.off_time,
                        off_offset=window.off_offset,
                    )
                else:
                    extras = [
                        window if item.window_id == window_id else item
                        for item in parent.extra_windows
                    ]
                    if adding:
                        extras.append(window)
                    candidate = replace(parent, extra_windows=extras)
                self._window_form_values = replace(
                    defaults, name=name, on_type=window.on_type, on_time=window.on_time,
                    on_offset=window.on_offset, off_type=window.off_type,
                    off_time=window.off_time, off_offset=window.off_offset,
                )
                kind, identifier = ("draft", None) if drafting else self._window_target
                return await self._save_checked(
                    step, candidate,
                    self._group_entities if group_draft else [member.entity_id for member in members],
                    exclude=set() if drafting else {
                        member.schedule_id or member.entity_id for member in members
                    },
                    updates={"window": window, "schedule_id": parent.schedule_id or parent.entity_id},
                    group_id=identifier if kind == "group" else None,
                )
        return self.async_show_form(
            step_id=step if drafting else self._window_step(step),
            data_schema=_window_schema(defaults), errors=errors,
        )

    async def _save_checked(
        self, operation: str, device: DeviceConfig, entities: list[str], *,
        exclude: set[str] | None = None, updates: dict[str, Any] | None = None,
        group_id: str | None = None, confirmed: bool = False,
    ):
        exclude = exclude or set()
        kind = "group" if group_id or operation in (
            "prepare_group", "add_group", "edit_group", "add_group_window"
        ) else "single"
        uncertain = set()
        candidates = schedule_windows(device)
        for index, first in enumerate(candidates):
            for second in candidates[index + 1:]:
                conflict = schedule_conflict(first, second)
                if conflict == "overlap":
                    self._conflict_return = (operation, device, entities)
                    return self.async_show_form(
                        step_id=f"{kind}_conflict", data_schema=probatio.Schema({}),
                        errors={"base": "schedule_overlap"},
                        description_placeholders={"entities": ", ".join(entities)},
                    )
                if conflict == "uncertain":
                    uncertain.update(entities)
        for existing in self.storage.get_devices():
            if existing.entity_id not in entities or (
                existing.schedule_id or existing.entity_id
            ) in exclude:
                continue
            for candidate in candidates:
                for other in schedule_windows(existing):
                    conflict = schedule_conflict(candidate, other)
                    if conflict == "overlap":
                        self._conflict_return = (operation, device, entities)
                        return self.async_show_form(
                            step_id=f"{kind}_conflict", data_schema=probatio.Schema({}),
                            errors={"base": "schedule_overlap"},
                            description_placeholders={"entities": existing.entity_id},
                        )
                    if conflict == "uncertain":
                        uncertain.add(existing.entity_id)
        if uncertain and not confirmed and operation not in (
            "prepare_group", "add_group_window", "prepare_single", "add_single_window"
        ):
            self._pending_save = (operation, device, entities, exclude, updates, group_id)
            return self.async_show_form(
                step_id=f"{kind}_confirm_sun_overlap",
                data_schema=probatio.Schema({probatio.Required("confirm", default=False): bool}),
                description_placeholders={"entities": ", ".join(sorted(uncertain))},
            )
        if operation in ("prepare_group", "add_group_window"):
            self._group_draft = device
            self._group_entities = entities
            return await self.async_step_group_draft_actions()
        if operation in ("prepare_single", "add_single_window"):
            self._single_draft = device
            return await self.async_step_single_draft_actions()
        if operation == "add_device":
            await self.storage.add_device(device)
        elif operation == "edit_device":
            await self.storage.update_device(device.schedule_id or device.entity_id, updates)
        elif operation == "add_group":
            await self.storage.add_group(device, entities)
        elif operation == "edit_group":
            await self.storage.update_group(group_id, updates)
        elif operation in ("add_window", "edit_window"):
            saved = await self.storage.save_window(
                updates["schedule_id"], group_id, updates["window"],
                adding=operation == "add_window",
            )
            if not saved:
                return self.async_abort(reason="window_not_found")
        else:
            raise ValueError(f"Unknown schedule operation: {operation}")
        return self._finish_options()

    async def async_step_confirm_sun_overlap(self, user_input=None):
        if not user_input or not user_input.get("confirm"):
            return self.async_abort(reason="conflict_not_confirmed")
        operation, device, entities, exclude, updates, group_id = self._pending_save
        return await self._save_checked(
            operation, device, entities, exclude=exclude, updates=updates,
            group_id=group_id, confirmed=True,
        )

    async def async_step_single_confirm_sun_overlap(self, user_input=None):
        return await self.async_step_confirm_sun_overlap(user_input)

    async def async_step_group_confirm_sun_overlap(self, user_input=None):
        return await self.async_step_confirm_sun_overlap(user_input)

    async def async_step_single_conflict(self, user_input=None):
        return await self.async_step_conflict(user_input)

    async def async_step_group_conflict(self, user_input=None):
        return await self.async_step_conflict(user_input)

    async def async_step_conflict(self, user_input=None):
        operation, device, entities = self._conflict_return
        if operation in ("add_window", "edit_window", "add_group_window", "add_single_window"):
            return self.async_show_form(
                step_id=operation if operation in ("add_group_window", "add_single_window")
                else self._window_step(operation),
                data_schema=_window_schema(self._window_form_values),
            )
        is_group = operation in ("add_group", "prepare_group", "edit_group")
        is_edit_group = operation == "edit_group"
        step = {
            "add_device": "add_device",
            "prepare_single": "add_device",
            "edit_device": "edit_device_config",
            "add_group": "add_group",
            "prepare_group": "add_group",
            "edit_group": "edit_group_config",
        }[operation]
        return self.async_show_form(
            step_id=step,
            data_schema=_device_schema(
                device, group=is_group, edit_group=is_edit_group,
                entity_ids=entities if operation in ("add_group", "prepare_group") else None,
                include_entities=(
                    getattr(self, "_room_entities", None)
                    if operation in ("add_group", "prepare_group") else None
                ),
            ),
        )

    @staticmethod
    def _validate_schedule(user_input: dict[str, Any]) -> dict[str, str]:
        errors = {}
        for type_field, time_field, offset_field in (
            (CONF_ON_TYPE, CONF_ON_TIME, CONF_ON_OFFSET),
            (CONF_OFF_TYPE, CONF_OFF_TIME, CONF_OFF_OFFSET),
        ):
            if user_input[type_field] == TYPE_TIME:
                if not user_input.get(time_field):
                    errors[time_field] = "time_required"
            else:
                offset = user_input.get(offset_field)
                if offset and not _validate_offset(offset):
                    errors[offset_field] = "invalid_offset"
        return errors

    @staticmethod
    def _validate_main_window_name(user_input, defaults, errors):
        name = user_input.get("window_name", defaults.window_name if defaults else "Standard").strip()
        if not name:
            errors["window_name"] = "name_required"
        elif defaults and any(
            window.name.casefold() == name.casefold() for window in defaults.extra_windows
        ):
            errors["window_name"] = "window_name_duplicate"

    @staticmethod
    def _make_device(user_input: dict[str, Any]) -> DeviceConfig:
        return DeviceConfig(
            name=user_input[CONF_NAME],
            window_name=user_input.get("window_name", "Standard").strip(),
            entity_id=user_input[CONF_ENTITY_ID],
            enabled=user_input[CONF_ENABLED],
            on_type=user_input[CONF_ON_TYPE],
            on_time=(
                _time_string(user_input.get(CONF_ON_TIME))
                if user_input[CONF_ON_TYPE] == TYPE_TIME
                else DEFAULT_ON_TIME
            ),
            on_offset=(
                DEFAULT_ON_OFFSET
                if user_input[CONF_ON_TYPE] == TYPE_TIME
                else _schedule_offset(user_input, CONF_ON_OFFSET)
            ),
            off_type=user_input[CONF_OFF_TYPE],
            off_time=(
                _time_string(user_input.get(CONF_OFF_TIME))
                if user_input[CONF_OFF_TYPE] == TYPE_TIME
                else DEFAULT_OFF_TIME
            ),
            off_offset=(
                DEFAULT_OFF_OFFSET
                if user_input[CONF_OFF_TYPE] == TYPE_TIME
                else _schedule_offset(user_input, CONF_OFF_OFFSET)
            ),
        )


def _schedule_offset(user_input: dict[str, Any], field: str) -> str:
    value = user_input.get(field)
    return value if value and _validate_offset(value) else DEFAULT_OFF_OFFSET


def _time_string(value: Any) -> str | None:
    if isinstance(value, time):
        return value.strftime("%H:%M:%S")
    if isinstance(value, str):
        return value
    return None
