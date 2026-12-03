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


def _save_tokens(hass: HomeAssistant, entry: ConfigEntry, api: HaidunApi) -> None:
    """把刷新后的 token 立刻写回 config entry。

    服务端每次刷新都可能轮换 refresh_token，只在关机时保存的话，
    一旦断电/强制重启，丢掉的旧 refresh_token 可能已失效，集成只能重新配。
    """
    if api.token == entry.data.get(CONF_TOKEN) and api.refresh_token == entry.data.get(
        CONF_REFRESH_TOKEN
    ):
        return
    data = dict(entry.data)
    data[CONF_TOKEN] = api.token
    data[CONF_REFRESH_TOKEN] = api.refresh_token
    hass.config_entries.async_update_entry(entry, data=data)
    _LOGGER.debug("海顿云家 token 已写回配置")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    session = async_get_clientsession(hass)
    api = HaidunApi(session, entry.data[CONF_TOKEN], entry.data[CONF_REFRESH_TOKEN])

    async def _on_refresh() -> None:
        _save_tokens(hass, entry, api)

    # 首次刷新就可能轮换令牌，回调要在首次拉取之前挂上
    api.on_token_refresh = _on_refresh
    coordinator = HaidunCoordinator(hass, api, entry)

    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # 卸载/关机时再兜底保存一次
    entry.async_on_unload(lambda: _save_tokens(hass, entry, api))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok
