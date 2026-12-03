"""传感器实体：室外温度、水压、故障码、能耗等。"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfPressure, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HaidunCoordinator

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, kw_only=True)
class HaidunSensorEntityDescription(SensorEntityDescription):
    data_key: str = ""


SENSORS: tuple[HaidunSensorEntityDescription, ...] = (
    HaidunSensorEntityDescription(
        key="outdoor",
        data_key="outdoor",
        name="室外温度",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:thermometer",
    ),
    HaidunSensorEntityDescription(
        key="pressure",
        data_key="pressure",
        name="系统水压",
        device_class=SensorDeviceClass.PRESSURE,
        native_unit_of_measurement=UnitOfPressure.BAR,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:gauge",
    ),
    HaidunSensorEntityDescription(
        key="inlet",
        data_key="inlet",
        name="卫浴进水温度",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:thermometer-water",
    ),
    HaidunSensorEntityDescription(
        key="water_rate",
        data_key="water_rate",
        name="生活热水流量",
        native_unit_of_measurement="L/min",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:water-pump",
    ),
    HaidunSensorEntityDescription(
        key="ch_diff",
        data_key="ch_diff",
        name="采暖温差",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:delta",
    ),
    HaidunSensorEntityDescription(
        key="fault_code",
        data_key="fault_code",
        name="故障码",
        icon="mdi:alert-circle-outline",
    ),
    HaidunSensorEntityDescription(
        key="gas",
        data_key="gas",
        name="燃气累计",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:fire",
    ),
    HaidunSensorEntityDescription(
        key="electric",
        data_key="electric",
        name="用电累计",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:flash",
    ),
    HaidunSensorEntityDescription(
        key="water",
        data_key="water",
        name="用水累计",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:water",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: HaidunCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        HaidunSensor(coordinator, entry, desc) for desc in SENSORS
    )


class HaidunSensor(CoordinatorEntity[HaidunCoordinator], SensorEntity):
    entity_description: HaidunSensorEntityDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: HaidunCoordinator,
        entry: ConfigEntry,
        description: HaidunSensorEntityDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.device_id}_{description.key}"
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
    def native_value(self):
        return self.coordinator.data.get(self.entity_description.data_key)
