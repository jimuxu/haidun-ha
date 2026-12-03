"""故障状态 binary_sensor。"""
from __future__ import annotations

import logging

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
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
    async_add_entities([HaidunFaultSensor(coordinator, entry)])


class HaidunFaultSensor(CoordinatorEntity[HaidunCoordinator], BinarySensorEntity):
    """设备故障（故障码非 0 时触发）。"""

    _attr_has_entity_name = True
    _attr_name = "故障"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: HaidunCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_id}_fault"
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
        code = self.coordinator.data.get("fault_code")
        return bool(code and code != 0)

    @property
    def extra_state_attributes(self):
        return {"故障码": self.coordinator.data.get("fault_code")}
