"""海顿云家 API 客户端：HTTP 读取 + 零依赖 MQTT 写入。"""
from __future__ import annotations

import asyncio
import json
import logging
import socket
import ssl
import struct
import time
import uuid
from collections.abc import Awaitable, Callable

import aiohttp

from .const import (
    CODE_TYPE_LOGIN,
    COMPANY_ID,
    DEVICE_HOST,
    MQTT_HOST,
    MQTT_PORT,
    PROJECT_ID,
    TOKEN_REFRESH_MARGIN,
    TOKEN_TTL,
    USER_HOST,
    WRITE_POINTS,
)

_LOGGER = logging.getLogger(__name__)


class HaidunError(Exception):
    """API 调用失败。"""


class HaidunAuthError(HaidunError):
    """认证失败（token 与 refresh_token 均失效）。"""


# ---------------------------------------------------------------- MQTT 底层

def _encode_len(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n % 128
        n //= 128
        if n > 0:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def _str(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack(">H", len(b)) + b


class MqttLite:
    """极简 MQTT 3.1.1 客户端（CONNECT + PUBLISH QoS1），零第三方依赖。"""

    def __init__(self, host, port, client_id, username, password, timeout=15):
        self.host = host
        self.port = port
        self.client_id = client_id
        self.username = username
        self.password = password
        self.timeout = timeout
        self.sock = None
        self.pid = 0

    def connect(self):
        raw = socket.create_connection((self.host, self.port), timeout=self.timeout)
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        self.sock = ctx.wrap_socket(raw, server_hostname=self.host)
        self.sock.settimeout(self.timeout)

        flags = 0x02
        if self.username:
            flags |= 0x80
        if self.password:
            flags |= 0x40
        payload = _str(self.client_id)
        if self.username:
            payload += _str(self.username)
        if self.password:
            payload += _str(self.password)
        body = _str("MQTT") + bytes([4, flags]) + struct.pack(">H", 60) + payload
        self.sock.sendall(bytes([0x10]) + _encode_len(len(body)) + body)

        hdr = self._recv_exact(2)
        if hdr[0] != 0x20:
            raise HaidunError(f"MQTT CONNACK 异常: 0x{hdr[0]:02x}")
        data = self._recv_exact(hdr[1])
        rc = data[1] if len(data) > 1 else -1
        if rc != 0:
            raise HaidunError(f"MQTT 连接被拒绝 rc={rc}")

    def _recv_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise HaidunError("MQTT 连接被关闭")
            buf += chunk
        return buf

    def _read_packet(self):
        hdr = self._recv_exact(2)
        mult, rl = 1, 0
        b = hdr[1]
        while b & 0x80:
            rl += (b & 0x7F) * mult
            mult *= 128
            b = self._recv_exact(1)[0]
        rl += b * mult
        body = self._recv_exact(rl) if rl else b""
        return hdr[0], body

    def publish(self, topic: str, payload: bytes, qos: int = 1):
        if isinstance(payload, str):
            payload = payload.encode("utf-8")
        self.pid = (self.pid % 65535) + 1
        var = _str(topic)
        if qos > 0:
            var += struct.pack(">H", self.pid)
        body = var + payload
        self.sock.sendall(bytes([0x30 | (qos << 1)]) + _encode_len(len(body)) + body)
        if qos > 0:
            deadline = time.time() + self.timeout
            while time.time() < deadline:
                t, b = self._read_packet()
                if t & 0xF0 == 0x40:
                    return True
            raise HaidunError("MQTT PUBACK 超时")
        return True

    def close(self):
        try:
            self.sock.sendall(b"\xe0\x00")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


# ---------------------------------------------------------------- API 客户端

class HaidunApi:
    def __init__(self, session: aiohttp.ClientSession, token: str, refresh_token: str):
        self._session = session
        self.token = token
        self.refresh_token = refresh_token
        self._token_time = time.time()
        # 刷新成功后的回调，用于立刻把新 token 落盘（避免断电丢失）
        self.on_token_refresh: Callable[[], Awaitable[None]] | None = None

    # ---- 内部
    def _headers(self, auth: str | None = None) -> dict:
        return {
            "Content-Type": "application/json; charset=utf-8",
            "App-Project-Id": PROJECT_ID,
            "Accept-Language": "zh_CN",
            "User-Agent": "okhttp/4.9.1",
            "Authorization": auth if auth is not None else self.token,
        }

    async def _post(
        self, base: str, path: str, body: dict, auth: str | None = None, anonymous: bool = False
    ) -> dict:
        headers = self._headers(auth)
        if anonymous:
            headers.pop("Authorization", None)
        try:
            async with self._session.post(
                base + path,
                data=json.dumps(body, ensure_ascii=False),
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                text = await resp.text()
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise HaidunError(f"请求 {path} 失败: {err}") from err
        try:
            return json.loads(text)
        except ValueError as err:
            raise HaidunError(f"{path} 返回非 JSON: {text[:200]}") from err

    # ---- token
    def token_stale(self) -> bool:
        return (time.time() - self._token_time) > (TOKEN_TTL - TOKEN_REFRESH_MARGIN)

    async def async_refresh_token(self) -> None:
        """用 refresh_token 换取新 token。"""
        try:
            async with self._session.get(
                USER_HOST + "/appLogin/v2/refreshAccessToken",
                headers=self._headers(self.refresh_token),
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                data = await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as err:
            raise HaidunAuthError(f"刷新 token 请求失败: {err}") from err

        if not isinstance(data, dict) or data.get("status") != 0:
            raise HaidunAuthError(f"刷新 token 失败: {data}")
        payload = data.get("data") or {}
        new_token = payload.get("token")
        if not new_token:
            raise HaidunAuthError("刷新 token 未返回 token")
        self.token = new_token
        self.refresh_token = payload.get("refresh_token") or self.refresh_token
        self._token_time = time.time()
        _LOGGER.debug("海顿云家 token 已刷新")

        # refresh_token 可能每次轮换，必须立刻落盘，否则重启后手里只剩失效的旧令牌
        if self.on_token_refresh is not None:
            try:
                await self.on_token_refresh()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("保存海顿云家 token 失败")

    async def _ensure_token(self) -> None:
        if self.token_stale():
            await self.async_refresh_token()

    # ---- 短信验证码登录（配置流程用，不依赖已有 token）
    async def async_send_code(self, phone: str, code_type: int = CODE_TYPE_LOGIN) -> None:
        """给手机号发验证码。code_type 必须是 7（APP 登录页），用 2 会一直提示验证码无效。"""
        data = await self._post(
            USER_HOST,
            "/code/v2/getCode",
            {"userName": phone, "companyId": COMPANY_ID, "type": code_type},
            anonymous=True,
        )
        if data.get("status") != 0:
            raise HaidunError(str(data.get("message") or data)[:200])

    async def async_login_with_code(self, phone: str, code: str) -> None:
        """用手机号 + 短信验证码换 token / refreshToken。"""
        data = await self._post(
            USER_HOST,
            "/appLogin/v2/quickLogin",
            {"userName": phone, "code": code, "companyId": COMPANY_ID},
            anonymous=True,
        )
        status = data.get("status")
        if status != 0:
            message = str(data.get("message") or data)
            if status in (200104, 200105, 200106):
                raise HaidunAuthError(message)
            raise HaidunError(message)

        payload = data.get("data") or {}
        token = payload.get("token")
        refresh_token = payload.get("refreshToken") or payload.get("refresh_token")
        if not token or not refresh_token:
            raise HaidunAuthError(f"登录未返回令牌: {str(payload)[:200]}")
        self.token = token
        self.refresh_token = refresh_token
        self._token_time = time.time()
        _LOGGER.debug("海顿云家 短信登录成功")

    # ---- 业务
    async def async_family_list(self) -> list:
        await self._ensure_token()
        data = await self._post(USER_HOST, "/family/list", {})
        if data.get("status") != 0:
            raise HaidunError(f"获取家庭列表失败: {data.get('message')}")
        return data.get("data") or []

    async def async_device_list(self, family_id: str) -> list:
        await self._ensure_token()
        data = await self._post(DEVICE_HOST, "/family/v2/device/list", {"familyId": family_id})
        if data.get("status") != 0:
            raise HaidunError(f"获取设备列表失败: {data.get('message')}")
        return (data.get("data") or {}).get("rows") or []

    async def async_detail(self, device_id: str) -> dict:
        await self._ensure_token()
        data = await self._post(DEVICE_HOST, "/device/v2/detail", {"deviceId": device_id})
        if data.get("status") != 0:
            # token 可能被服务端提前作废，强制刷新后重试一次
            await self.async_refresh_token()
            data = await self._post(DEVICE_HOST, "/device/v2/detail", {"deviceId": device_id})
            if data.get("status") != 0:
                raise HaidunError(f"获取设备详情失败: {data.get('message')}")
        return data.get("data") or {}

    async def async_write_points(
        self, product_id: str, gateway_uid: str, mac: str, points: dict[str, object]
    ) -> None:
        """通过 MQTT 下发点位。points: {点位名: 目标值}"""
        cmd = []
        for name, value in points.items():
            meta = WRITE_POINTS.get(name)
            if not meta or meta[0] is None:
                raise HaidunError(f"点位 {name} 不支持写入")
            idx, ptype = meta
            cmd.append({"i": idx, "n": name, "t": ptype, "v": value})

        body = {
            "method": "command",
            "common": {
                "productId": product_id,
                "uid": gateway_uid,
                "timestamp": int(time.time() * 1000),
                "serial": uuid.uuid4().hex.upper(),
            },
            "data": [{"mac": mac, "cmd": 99, "command": cmd}],
        }
        topic = f"{product_id}/{gateway_uid}/download/point/data"
        payload = json.dumps(body, ensure_ascii=False)
        await self._ensure_token()
        await asyncio.get_running_loop().run_in_executor(
            None, self._publish_sync, topic, payload
        )

    def _publish_sync(self, topic: str, payload: str) -> None:
        client = MqttLite(
            MQTT_HOST,
            MQTT_PORT,
            "ha-" + uuid.uuid4().hex[:10],
            "app/" + self.token,
            self.token,
        )
        try:
            client.connect()
            client.publish(topic, payload, qos=1)
            _LOGGER.debug("MQTT 下发成功: %s", payload[:200])
        finally:
            client.close()
