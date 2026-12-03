"""采暖 climate 实体。"""
from __future__ import annotations

import logging

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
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
    async_add_entities([HaidunClimate(coordinator, entry)])


class HaidunClimate(CoordinatorEntity[HaidunCoordinator], ClimateEntity):
    """壁挂炉采暖。"""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.TURN_ON | ClimateEntityFeature.TURN_OFF
    )
    _attr_min_temp = 30
    _attr_max_temp = 80
    _attr_target_temperature_step = 0.5

    def __init__(self, coordinator: HaidunCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{coordinator.device_id}_climate"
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
        return self.coordinator.data.get("ch_current")

    @property
    def target_temperature(self):
        return self.coordinator.data.get("ch_target")

    @property
    def hvac_mode(self) -> HVACMode:
        return HVACMode.HEAT if self.coordinator.data.get("panel_on") else HVACMode.OFF

    @property
    def hvac_action(self) -> HVACAction:
        d = self.coordinator.data
        if not d.get("panel_on"):
            return HVACAction.OFF
        cur, trg = d.get("ch_current"), d.get("ch_target")
        if cur is not None and trg is not None and cur < trg and d.get("burning"):
            return HVACAction.HEATING
        if d.get("burning"):
            return HVACAction.HEATING
        return HVACAction.IDLE

    @property
    def extra_state_attributes(self):
        d = self.coordinator.data
        return {
            "室外温度": d.get("outdoor"),
            "水压_bar": d.get("pressure"),
            "卫浴进水温度": d.get("inlet"),
            "故障码": d.get("fault_code"),
            "燃烧中": d.get("burning"),
            "水泵运行": d.get("pump"),
        }

    async def async_set_temperature(self, **kwargs) -> None:
        temp = kwargs.get(ATTR_TEMPERATURE)
        if temp is None:
            return
        raw = int(round(float(temp) * 10))
        await self.coordinator.async_set_point("PARAM_ID_BOILER_CH_TRG_TEMP", raw)

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        value = 1 if hvac_mode == HVACMode.HEAT else 0
        await self.coordinator.async_set_point("PANEL_STATUS", value)

    async def async_turn_on(self) -> None:
        await self.async_set_hvac_mode(HVACMode.HEAT)

    async def async_turn_off(self) -> None:
        await self.async_set_hvac_mode(HVACMode.OFF)
