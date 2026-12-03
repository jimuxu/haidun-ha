#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""海顿云家 token 续期 / 校验小工具（不依赖 Home Assistant）。

用法：
    python token.py <refresh_token>
    python token.py --check <token> <device_id>

说明：
- 海顿云家（拓邦云）的 access token 约 2 小时过期，但 refresh_token 可长期反复换新。
- 本工具调用的是 APP 同款接口 GET /appLogin/v2/refreshAccessToken。
- 注意：每次换新后，旧的 refresh_token 可能立即失效；如果你已经把同一份凭证
  填进 Home Assistant，请不要在外部重复刷新，否则 HA 那边的 refresh_token 会失效。
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

PROJECT_ID = "a5e2bc76a93b4d599d204441648f1adb"
USER_HOST = "https://tsmart-user-api.topband-cloud.com/tsmart-user-api"
DEVICE_HOST = "https://tsmart-device-api.topband-cloud.com/tsmart-device-api"


def _headers(auth: str) -> dict:
    return {
        "Content-Type": "application/json; charset=utf-8",
        "App-Project-Id": PROJECT_ID,
        "Accept-Language": "zh_CN",
        "User-Agent": "okhttp/4.9.1",
        "Authorization": auth,
    }


def _request(url: str, auth: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
    req = urllib.request.Request(
        url, data=data, headers=_headers(auth), method="GET" if data is None else "POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8", "ignore")
    try:
        return json.loads(raw)
    except ValueError:
        return {"_raw": raw}


def refresh(refresh_token: str) -> dict:
    return _request(USER_HOST + "/appLogin/v2/refreshAccessToken", refresh_token)


def check(token: str, device_id: str) -> dict:
    return _request(DEVICE_HOST + "/device/v2/detail", token, {"deviceId": device_id})


def main() -> int:
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2

    if args[0] == "--check":
        if len(args) < 3:
            print("用法: python token.py --check <token> <device_id>")
            return 2
        data = check(args[1], args[2])
        if data.get("status") == 0:
            detail = data.get("data") or {}
            print(f"OK  online={detail.get('online')}  points={len(detail.get('pointDataMap') or {})}")
            return 0
        print("FAIL", json.dumps(data, ensure_ascii=False)[:400])
        return 1

    data = refresh(args[0])
    if data.get("status") != 0:
        print("刷新失败：", json.dumps(data, ensure_ascii=False)[:400])
        return 1
    payload = data.get("data") or {}
    print(json.dumps(
        {"token": payload.get("token"), "refresh_token": payload.get("refresh_token")},
        ensure_ascii=False, indent=2,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
