"""配置流程：手机号 + 短信验证码登录（也支持直接粘贴 token）。"""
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
    CONF_PHONE,
    CONF_PRODUCT_ID,
    CONF_REFRESH_TOKEN,
    CONF_TOKEN,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)


class HaidunConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """手机号验证码登录 → 选择设备。"""

    VERSION = 1

    def __init__(self) -> None:
        self._api: HaidunApi | None = None
        self._devices: list[dict] = []
        self._family_id: str = ""
        self._phone: str = ""
        self._reauth_entry: config_entries.ConfigEntry | None = None

    # ---------------------------------------------------------------- 入口
    async def async_step_user(self, user_input=None):
        return self.async_show_menu(step_id="user", menu_options=["phone", "manual"])

    # ---------------------------------------------------------------- 手机号
    async def async_step_phone(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            phone = str(user_input[CONF_PHONE]).strip()
            self._phone = phone
            self._api = HaidunApi(async_get_clientsession(self.hass), "", "")
            try:
                await self._api.async_send_code(phone)
            except HaidunError as err:
                _LOGGER.warning("发送验证码失败: %s", err)
                errors["base"] = "send_code_failed"
            else:
                return await self.async_step_code()

        return self.async_show_form(
            step_id="phone",
            data_schema=vol.Schema({vol.Required(CONF_PHONE, default=self._phone): str}),
            errors=errors,
        )

    async def async_step_code(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            code = str(user_input["code"]).strip()
            try:
                await self._api.async_login_with_code(self._phone, code)
                await self._fetch_devices()
            except HaidunAuthError as err:
                _LOGGER.warning("验证码登录失败: %s", err)
                errors["base"] = "invalid_code"
            except HaidunError as err:
                _LOGGER.warning("登录后拉取设备失败: %s", err)
                errors["base"] = "cannot_connect"
            else:
                if len(self._devices) == 1:
                    return await self._finish(self._devices[0])
                return await self.async_step_select()

        return self.async_show_form(
            step_id="code",
            data_schema=vol.Schema({vol.Required("code"): str}),
            description_placeholders={"phone": self._phone},
            errors=errors,
        )

    # ---------------------------------------------------------------- 手动 token
    async def async_step_manual(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            token = str(user_input[CONF_TOKEN]).strip()
            refresh_token = str(user_input[CONF_REFRESH_TOKEN]).strip()
            self._api = HaidunApi(async_get_clientsession(self.hass), token, refresh_token)
            try:
                await self._fetch_devices()
            except HaidunAuthError:
                errors["base"] = "auth"
            except HaidunError as err:
                _LOGGER.warning("配置验证失败: %s", err)
                errors["base"] = "cannot_connect"
            else:
                if len(self._devices) == 1:
                    return await self._finish(self._devices[0])
                return await self.async_step_select()

        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_TOKEN): str,
                    vol.Required(CONF_REFRESH_TOKEN): str,
                }
            ),
            errors=errors,
        )

    # ---------------------------------------------------------------- 多设备
    async def async_step_select(self, user_input=None):
        options = {
            str(idx): f"{d.get('deviceName')} ({d.get('model')})"
            for idx, d in enumerate(self._devices)
        }
        if user_input is not None:
            return await self._finish(self._devices[int(user_input["device"])])

        return self.async_show_form(
            step_id="select",
            data_schema=vol.Schema({vol.Required("device"): vol.In(options)}),
        )

    # ---------------------------------------------------------------- 内部
    async def _fetch_devices(self) -> None:
        families = await self._api.async_family_list()
        if not families:
            raise HaidunError("账号下没有家庭")
        self._family_id = families[0]["id"]
        self._devices = await self._api.async_device_list(self._family_id)
        if not self._devices:
            raise HaidunError("家庭下没有设备")

    async def _finish(self, device: dict):
        device_id = device.get("id")
        await self.async_set_unique_id(device_id)
        self._abort_if_unique_id_configured()

        gateway = device.get("gateway") or {}
        data = {
            CONF_TOKEN: self._api.token,
            CONF_REFRESH_TOKEN: self._api.refresh_token,
            CONF_PHONE: self._phone,
            CONF_DEVICE_ID: device_id,
            CONF_GATEWAY_UID: device.get("gatewayUid") or gateway.get("uid") or device_id,
            CONF_PRODUCT_ID: device.get("productId"),
            CONF_MAC: device.get("extAddr") or "",
            CONF_DEVICE_NAME: device.get("deviceName") or "壁挂炉",
            CONF_MODEL: device.get("model") or "",
            CONF_FAMILY_ID: self._family_id,
        }

        if self._reauth_entry is not None:
            self.hass.config_entries.async_update_entry(self._reauth_entry, data=data)
            await self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
            return self.async_abort(reason="reauth_successful")

        return self.async_create_entry(title=data[CONF_DEVICE_NAME], data=data)

    # ---------------------------------------------------------------- 重新认证
    async def async_step_reauth(self, entry_data):
        self._reauth_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        self._phone = entry_data.get(CONF_PHONE, "")
        return await self.async_step_phone()

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return HaidunOptionsFlow(config_entry)


class HaidunOptionsFlow(config_entries.OptionsFlow):
    """更新凭证：手机号验证码，或直接换 token。"""

    def __init__(self, config_entry) -> None:
        self._entry = config_entry
        self._api: HaidunApi | None = None

    async def async_step_init(self, user_input=None):
        return self.async_show_menu(step_id="init", menu_options=["phone", "manual"])

    async def async_step_phone(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            self._phone = str(user_input[CONF_PHONE]).strip()
            self._api = HaidunApi(async_get_clientsession(self.hass), "", "")
            try:
                await self._api.async_send_code(self._phone)
            except HaidunError as err:
                _LOGGER.warning("发送验证码失败: %s", err)
                errors["base"] = "send_code_failed"
            else:
                return await self.async_step_code()

        return self.async_show_form(
            step_id="phone",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_PHONE, default=self._entry.data.get(CONF_PHONE, "")
                    ): str
                }
            ),
            errors=errors,
        )

    async def async_step_code(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            code = str(user_input["code"]).strip()
            try:
                await self._api.async_login_with_code(self._phone, code)
                await self._api.async_detail(self._entry.data[CONF_DEVICE_ID])
            except HaidunAuthError as err:
                _LOGGER.warning("验证码登录失败: %s", err)
                errors["base"] = "invalid_code"
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("更新凭证失败: %s", err)
                errors["base"] = "cannot_connect"
            else:
                return self._save()

        return self.async_show_form(
            step_id="code",
            data_schema=vol.Schema({vol.Required("code"): str}),
            description_placeholders={"phone": self._phone},
            errors=errors,
        )

    async def async_step_manual(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            token = str(user_input[CONF_TOKEN]).strip()
            refresh_token = str(user_input[CONF_REFRESH_TOKEN]).strip()
            try:
                api = HaidunApi(async_get_clientsession(self.hass), token, refresh_token)
                await api.async_detail(self._entry.data[CONF_DEVICE_ID])
            except HaidunAuthError:
                errors["base"] = "auth"
            except Exception:  # noqa: BLE001
                errors["base"] = "cannot_connect"
            else:
                self._api = api
                return self._save()

        return self.async_show_form(
            step_id="manual",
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

    def _save(self):
        data = dict(self._entry.data)
        data[CONF_TOKEN] = self._api.token
        data[CONF_REFRESH_TOKEN] = self._api.refresh_token
        if self._phone:
            data[CONF_PHONE] = self._phone
        self.hass.config_entries.async_update_entry(self._entry, data=data)
        self.hass.async_create_task(
            self.hass.config_entries.async_reload(self._entry.entry_id)
        )
        return self.async_create_entry(title="", data={})
