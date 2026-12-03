"""海顿云家（拓邦云）壁挂炉集成。"""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import HaidunApi
from .const import CONF_REFRESH_TOKEN, CONF_TOKEN, DOMAIN
from .coordinator import HaidunCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.CLIMATE,
    Platform.WATER_HEATER,
    Platform.SWITCH,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    session = async_get_clientsession(hass)
    api = HaidunApi(session, entry.data[CONF_TOKEN], entry.data[CONF_REFRESH_TOKEN])
    coordinator = HaidunCoordinator(hass, api, entry)

    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # token 会轮换，刷新后写回 entry 以便重启后仍可用
    entry.async_on_unload(
        hass.bus.async_listen_once("homeassistant_stop", _persist_token(entry, api))
    )
    return True


def _persist_token(entry: ConfigEntry, api: HaidunApi):
    async def _handler(_event) -> None:
        if api.token != entry.data.get(CONF_TOKEN) or api.refresh_token != entry.data.get(
            CONF_REFRESH_TOKEN
        ):
            data = dict(entry.data)
            data[CONF_TOKEN] = api.token
            data[CONF_REFRESH_TOKEN] = api.refresh_token
            hass = entry.hass
            if hass is not None:
                hass.config_entries.async_update_entry(entry, data=data)
                _LOGGER.debug("海顿云家 token 已写回配置")

    return _handler


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
