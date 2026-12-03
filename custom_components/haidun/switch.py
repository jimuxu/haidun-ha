"""ECO 模式开关。"""
from __future__ import annotations

import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HaidunCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: HaidunCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([HaidunEcoSwitch(coordinator, entry)])


class HaidunEcoSwitch(CoordinatorEntity[HaidunCoordinator], SwitchEntity):
    """ECO 节能模式。"""

    _attr_has_entity_name = True
    _attr_name = "ECO 模式"
    _attr_icon = "mdi:leaf"

    def __init__(self, coordinator: HaidunCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_id}_eco"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, coordinator.device_id)},
            "name": entry.data.get("device_name") or "海顿壁挂炉",
            "manufacturer": "海顿 (Haidun)",
            "model": entry.data.get("model") or "L1P",
        }

    @property
    def available(self) -> bool:
        return super().available and bool(self.coordinator.data.get("online"))

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data.get("eco"))

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_set_point("ECO_MODE_ONOFF", 1)

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_set_point("ECO_MODE_ONOFF", 0)
