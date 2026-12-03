"""数据协调器：轮询设备点位并处理写入。"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import HaidunApi, HaidunAuthError, HaidunError
from .const import (
    CONF_DEVICE_ID,
    CONF_GATEWAY_UID,
    CONF_MAC,
    CONF_PRODUCT_ID,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


def _num(point_map: dict, key: str, div: float = 1.0) -> float | None:
    item = point_map.get(key)
    if not item:
        return None
    try:
        return round(float(item.get("value")) / div, 2)
    except (TypeError, ValueError):
        return None


def _raw(point_map: dict, key: str) -> Any:
    item = point_map.get(key)
    return item.get("value") if item else None


def _int(point_map: dict, key: str) -> int | None:
    v = _raw(point_map, key)
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


class HaidunCoordinator(DataUpdateCoordinator[dict]):
    """每 30 秒拉取一次设备详情。"""

    def __init__(self, hass: HomeAssistant, api: HaidunApi, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}-{entry.data[CONF_DEVICE_ID]}",
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.api = api
        self.entry = entry
        self.device_id: str = entry.data[CONF_DEVICE_ID]
        self.gateway_uid: str = entry.data[CONF_GATEWAY_UID]
        self.product_id: str = entry.data[CONF_PRODUCT_ID]
        self.mac: str = entry.data[CONF_MAC]

    async def _async_update_data(self) -> dict:
        try:
            detail = await self.api.async_detail(self.device_id)
        except HaidunAuthError as err:
            # 交给 HA 弹出"重新认证"，用户直接用手机号+验证码重登
            raise ConfigEntryAuthFailed(str(err)) from err
        except HaidunError as err:
            raise UpdateFailed(str(err)) from err

        pm = detail.get("pointDataMap") or {}
        if not pm:
            raise UpdateFailed("设备未返回点位数据")

        data = {
            "online": detail.get("online") in (1, True, "1"),
            "panel_on": _int(pm, "PANEL_STATUS") == 1,
            "ch_current": _num(pm, "PARAM_ID_BOILER_CH_CUR_TEMP", 10),
            "ch_target": _num(pm, "PARAM_ID_BOILER_CH_TRG_TEMP", 10),
            "dhw_current": _num(pm, "PARAM_ID_BOILER_DHW_CUR_TEMP", 10),
            "dhw_target": _num(pm, "PARAM_ID_BOILER_DHW_TRG_TEMP", 10),
            "outdoor": _num(pm, "PARAM_ID_BOILER_OUTDOOR_TEMP", 10),
            "inlet": _num(pm, "BATH_INLET_TEMPERATURE", 10),
            "pressure": _num(pm, "PARAM_ID_BOILER_WATER_PRESSURE", 10),
            "water_rate": _num(pm, "PARAM_ID_BOILER_WATER_RATE", 10),
            "fault_code": _int(pm, "FAULT_CODE"),
            "eco": _int(pm, "ECO_MODE_ONOFF") == 1,
            "sys_mode": _int(pm, "SYS_WORK_MODE"),
            "season": _int(pm, "OUTSIDE_MODE_SELECT"),
            "burning": _int(pm, "PANEL_STATUS") == 1 and _int(pm, "SYS_WORK_MODE") in (1,),
            "pump": _int(pm, "PUMP_RUN_STATUS") == 1,
            "fan": _int(pm, "FAN_PRESS_STATUS") == 1,
            "gas": _num(pm, "GAS_CONSUMPTION"),
            "electric": _num(pm, "ELECTRIC_POWER"),
            "water": _num(pm, "WATER_CONSUMPTION"),
            "ch_diff": _num(pm, "CH_DIFF_TEMP", 10),
            "raw_count": len(pm),
            "updated": _raw(pm, "PANEL_STATUS") and pm.get("PANEL_STATUS", {}).get("time"),
        }

        # 恢复出厂后的温度保护：目标温度异常时仍上报但不崩
        return data

    async def async_set_point(self, name: str, value: Any) -> None:
        """写单个点位并立即刷新数据。"""
        await self.api.async_write_points(self.product_id, self.gateway_uid, self.mac, {name: value})
        await self.async_request_refresh()

    async def async_set_points(self, points: dict[str, Any]) -> None:
        await self.api.async_write_points(self.product_id, self.gateway_uid, self.mac, points)
        await self.async_request_refresh()
