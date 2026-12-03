"""配置流程：填入 token / refresh_token，自动发现设备。"""
from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import HaidunApi, HaidunAuthError, HaidunError
from .const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_FAMILY_ID,
    CONF_GATEWAY_UID,
    CONF_MAC,
    CONF_MODEL,
    CONF_PRODUCT_ID,
    CONF_REFRESH_TOKEN,
    CONF_TOKEN,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


class HaidunConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """两阶段配置：凭证 → 选择设备。"""

    VERSION = 1

    def __init__(self) -> None:
        self._api: HaidunApi | None = None
        self._devices: list[dict] = []
        self._family_id: str = ""

    async def _fetch_devices(self, token: str, refresh_token: str) -> None:
        session = async_get_clientsession(self.hass)
        self._api = HaidunApi(session, token, refresh_token)
        families = await self._api.async_family_list()
        if not families:
            raise HaidunError("账号下没有家庭")
        self._family_id = families[0]["id"]
        self._devices = await self._api.async_device_list(self._family_id)
        if not self._devices:
            raise HaidunError("家庭下没有设备")

    async def async_step_user(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                await self._fetch_devices(
                    user_input[CONF_TOKEN].strip(), user_input[CONF_REFRESH_TOKEN].strip()
                )
            except HaidunAuthError:
                errors["base"] = "auth"
            except HaidunError as err:
                _LOGGER.warning("配置验证失败: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("配置过程异常")
                errors["base"] = "unknown"
            else:
                self._token = user_input[CONF_TOKEN].strip()
                self._refresh_token = user_input[CONF_REFRESH_TOKEN].strip()
                if len(self._devices) == 1:
                    return await self._create_entry(self._devices[0])
                return await self.async_step_select()

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_TOKEN): str,
                    vol.Required(CONF_REFRESH_TOKEN): str,
                }
            ),
            errors=errors,
        )

    async def async_step_select(self, user_input=None):
        options = {
            str(idx): f"{d.get('deviceName')} ({d.get('model')})"
            for idx, d in enumerate(self._devices)
        }
        if user_input is not None:
            idx = int(user_input["device"])
            return await self._create_entry(self._devices[idx])

        return self.async_show_form(
            step_id="select",
            data_schema=vol.Schema({vol.Required("device"): vol.In(options)}),
        )

    async def _create_entry(self, device: dict):
        device_id = device.get("id")
        await self.async_set_unique_id(device_id)
        self._abort_if_unique_id_configured()

        gateway = device.get("gateway") or {}
        gateway_uid = device.get("gatewayUid") or gateway.get("uid") or device_id

        data = {
            CONF_TOKEN: self._token,
            CONF_REFRESH_TOKEN: self._refresh_token,
            CONF_DEVICE_ID: device_id,
            CONF_GATEWAY_UID: gateway_uid,
            CONF_PRODUCT_ID: device.get("productId"),
            CONF_MAC: device.get("extAddr") or "",
            CONF_DEVICE_NAME: device.get("deviceName") or "壁挂炉",
            CONF_MODEL: device.get("model") or "",
            CONF_FAMILY_ID: self._family_id,
        }
        return self.async_create_entry(title=data[CONF_DEVICE_NAME], data=data)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return HaidunOptionsFlow(config_entry)


class HaidunOptionsFlow(config_entries.OptionsFlow):
    """更新 token（长期运行后 refresh_token 可能失效）。"""

    def __init__(self, config_entry) -> None:
        self._entry = config_entry

    async def async_step_init(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                session = async_get_clientsession(self.hass)
                api = HaidunApi(
                    session,
                    user_input[CONF_TOKEN].strip(),
                    user_input[CONF_REFRESH_TOKEN].strip(),
                )
                await api.async_detail(self._entry.data[CONF_DEVICE_ID])
            except HaidunAuthError:
                errors["base"] = "auth"
            except Exception:  # noqa: BLE001
                errors["base"] = "cannot_connect"
            else:
                data = dict(self._entry.data)
                data[CONF_TOKEN] = user_input[CONF_TOKEN].strip()
                data[CONF_REFRESH_TOKEN] = user_input[CONF_REFRESH_TOKEN].strip()
                self.hass.config_entries.async_update_entry(self._entry, data=data)
                return self.async_create_entry(title="", data={})

        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_TOKEN, default=self._entry.data.get(CONF_TOKEN, "")): str,
                    vol.Required(
                        CONF_REFRESH_TOKEN,
                        default=self._entry.data.get(CONF_REFRESH_TOKEN, ""),
                    ): str,
                }
            ),
            errors=errors,
        )
