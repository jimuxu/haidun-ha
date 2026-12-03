# 海顿云家 Home Assistant 集成

把**海顿（Haidun）壁挂炉**接入 Home Assistant，本地面板与手机 APP 均可同时使用。
数据来自海顿云家 APP 背后的**拓邦云（Topband Cloud）**，控制通过云端 MQTT 下发。

> 适用于"海顿云家"APP 在用的机型（如 L1P 系列冷凝炉）。其他拓邦云白电/热水器理论上可复用同一套点位机制，但未验证。

## 功能

| 能力 | 说明 |
| --- | --- |
| 开关机 | `PANEL_STATUS`，与 APP 状态同步 |
| 采暖温度 | 30–80 °C，0.5 °C 步进 |
| 生活热水温度 | 35–60 °C，0.5 °C 步进 |
| ECO 节能模式 | 开关实体 |
| 实时状态 | 采暖/热水当前温度、室外温度、卫浴进水温度、水压、水流量、燃烧状态、水泵、风机 |
| 故障 | 故障码传感器 + `problem` 类 binary_sensor |
| 能耗 | 燃气 / 用电 / 用水累计值（设备上报时才有） |

无需手机 APP 常驻，token 到期会自动用 `refresh_token` 续期，续期后写回配置条目。

## 实体

集成后每台壁挂炉生成一个设备，包含 13 个实体：

- `climate.<名称>` — 采暖（heat / off，含当前温度、目标温度）
- `water_heater.<名称>_sheng_huo_re_shui` — 生活热水
- `switch.<名称>_eco_mo_shi` — ECO 模式
- `sensor.<名称>_shi_wai_wen_du` / `_xi_tong_shui_ya` / `_wei_yu_jin_shui_wen_du` / `_sheng_huo_re_shui_liu_liang` / `_cai_nuan_wen_cha` / `_gu_zhang_ma` / `_ran_qi_lei_ji` / `_yong_dian_lei_ji` / `_yong_shui_lei_ji`
- `binary_sensor.<名称>_gu_zhang` — 故障

## 安装

### 方式一：HACS（推荐）

1. HACS → 集成 → 右上角 ⋮ → **自定义存储库**
2. 仓库地址填本仓库 URL，类别选 **Integration**
3. 搜索「海顿云家」安装，重启 Home Assistant
4. 设置 → 设备与服务 → 添加集成 → 搜索「海顿云家」

### 方式二：手动

把 `custom_components/haidun/` 整个目录复制到 HA 配置目录下的 `custom_components/`，重启后添加集成。

```bash
# 示例（Docker 部署，配置目录为 /vol1/1000/docker/APP/homeassistant）
cp -r custom_components/haidun /vol1/1000/docker/APP/homeassistant/custom_components/
docker restart homeassistant
```

## 配置

集成用的是 APP 登录后的 `token` + `refresh_token` 两个凭证，**不需要账号密码**。

### 获取凭证

方法 A：抓包（通用）
用抓包工具（如 mitmproxy）抓「海顿云家」APP 的登录请求，从响应体里取：

```json
{ "status": 0, "data": { "token": "...", "refresh_token": "..." } }
```

方法 B：手机号 + 短信验证码（需要你自己调用）
登录流程的关键点是 **验证码用途 `type` 必须为 `7`**（APP 登录页用的就是 7，不是 2，填错会一直提示验证码无效）：

1. `POST {USER_HOST}/appLogin/v2/getCode`，body `{"mobile": "手机号", "type": 7, "areaCode": "86"}`
2. 带着短信码登录，拿到 `token` / `refresh_token`

请求必须带这些头，否则会返回项目不存在：

```
App-Project-Id: a5e2bc76a93b4d599d204441648f1adb
Accept-Language: zh_CN
Content-Type: application/json; charset=utf-8
```

### 续期与更新凭证

- 正常情况下不用管，集成每 2 小时自动续期。
- `refresh_token` 也失效时（例如长期断电、APP 改过密码），
  设置 → 设备与服务 → 海顿云家 → **配置** → 填入新的两个令牌即可，无需删除重装。
- 命令行校验：

```bash
python tools/token.py <refresh_token>                          # 换新 token
python tools/token.py --check <token> <device_id>              # 验证 token 是否可用
```

> ⚠️ 同一份 `refresh_token` 不要在多处同时刷新，否则可能互相顶掉。已经在 HA 里用了就不要再手动跑续期。

## 技术说明

- **读**：`POST /device/v2/detail`，30 秒轮询一次，返回全量点位表 `pointDataMap`
- **写**：TLS MQTT（`tsmart-mqtt.topband-cloud.com:8883`）向 `{productId}/{gatewayUid}/download/point/data` 发 QoS1 命令，payload 内 `cmd: 99` + `command[]` 点位数组
- **零依赖**：MQTT 3.1.1 客户端为手写实现（`api.py` 里的 `MqttLite`），不需要 paho-mqtt
- **令牌**：access token 约 2 小时有效，`refreshAccessToken` 换新并写回 config entry

关键点位（`index`, `type`）：

| 点位 | index | type | 说明 |
| --- | --- | --- | --- |
| `PANEL_STATUS` | 8234 | 1 | 0 关机 / 1 开机 |
| `PARAM_ID_BOILER_CH_TRG_TEMP` | 8193 | 2 | 采暖目标，单位 0.1 °C |
| `PARAM_ID_BOILER_DHW_TRG_TEMP` | 8195 | 2 | 热水目标，单位 0.1 °C |
| `ECO_MODE_ONOFF` | 8239 | 1 | ECO 开关 |
| `SYS_WORK_MODE` | 8270 | 1 | 系统工作模式 |
| `OUTSIDE_MODE_SELECT` | 8241 | 1 | 季节切换 |

## 已知限制

- **纯云端轮询**：设备只与拓邦云建长连接，局域网内没有任何开放端口，因此无法本地直连；断网或云端故障时不可用。
- **写操作有延迟**：MQTT 下发后依赖下一次轮询刷新状态，通常 1–5 秒，不是即时反馈。
- **能耗点位**因机型/固件而异，部分设备不返回，此时对应传感器为 `unknown`。
- 未实现：定时/日程、预约、多采暖回路、故障复位（`RESET_FAULT` 点位 index 需运行时读取，暂未开放）。
- 非官方集成，接口可能随 APP 更新变化。

## 免责声明

本项目与海顿、拓邦无任何关联，为个人逆向研究产物。使用风险自负：
修改壁挂炉参数（尤其采暖水温、开关机）可能影响设备与采暖系统安全，
请自行确认参数合理范围后再操作。

## License

MIT
