"""生活热水 water_heater 实体。"""
from __future__ import annotations

import logging

from homeassistant.components.water_heater import (
    WaterHeaterEntity,
    WaterHeaterEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HaidunCoordinator

_LOGGER = logging.getLogger(__name__)

STATE_OFF = "off"
STATE_HEATING = "heating"
STATE_IDLE = "idle"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: HaidunCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([HaidunWaterHeater(coordinator, entry)])


class HaidunWaterHeater(CoordinatorEntity[HaidunCoordinator], WaterHeaterEntity):
    """卫浴水（生活热水）。"""

    _attr_has_entity_name = True
    _attr_name = "生活热水"
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_supported_features = (
        WaterHeaterEntityFeature.TARGET_TEMPERATURE
        | WaterHeaterEntityFeature.OPERATION_MODE
    )
    _attr_operation_list = [STATE_OFF, STATE_IDLE, STATE_HEATING]
    _attr_min_temp = 35
    _attr_max_temp = 60
    _attr_target_temperature_step = 0.5

    def __init__(self, coordinator: HaidunCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.device_id}_dhw"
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
    def current_temperature(self):
        return self.coordinator.data.get("dhw_current")

    @property
    def target_temperature(self):
        return self.coordinator.data.get("dhw_target")

    @property
    def current_operation(self) -> str:
        d = self.coordinator.data
        if not d.get("panel_on"):
            return STATE_OFF
        cur, trg = d.get("dhw_current"), d.get("dhw_target")
        if d.get("burning") and cur is not None and trg is not None and cur < trg:
            return STATE_HEATING
        return STATE_IDLE

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data
        return {
            "进水温度": d.get("inlet"),
            "水流量": d.get("water_rate"),
            "ECO模式": d.get("eco"),
        }

    async def async_set_temperature(self, **kwargs) -> None:
        temp = kwargs.get(ATTR_TEMPERATURE)
        if temp is None:
            return
        raw = int(round(float(temp) * 10))
        await self.coordinator.async_set_point("PARAM_ID_BOILER_DHW_TRG_TEMP", raw)

    async def async_set_operation_mode(self, operation_mode: str) -> None:
        if operation_mode == STATE_OFF:
            await self.coordinator.async_set_point("PANEL_STATUS", 0)
        else:
            await self.coordinator.async_set_point("PANEL_STATUS", 1)
