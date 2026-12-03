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

集成**不需要抓包**，直接填手机号收验证码即可，token 由集成自己换取和续期。

### 手机号登录（推荐）

1. 设置 → 设备与服务 → 添加集成 → 搜「海顿云家」
2. 选 **手机号 + 验证码登录**，填手机号 → 提交
3. 手机会收到短信验证码，填进去 → 提交
4. 账号下只有一台设备会直接完成；多台会让你选

凭证失效时不用删集成：HA 会弹出「需要重新认证」，或手动进
设置 → 设备与服务 → 海顿云家 → **配置** → 手机号 + 验证码重新登录，
实体 ID 与历史数据都不受影响。

### 手动填写 token（备选）

老版本或想复用已有凭证时，选「手动填写 token」，填入：

```json
{ "token": "...", "refresh_token": "..." }
```

请求头需要 `App-Project-Id: a5e2bc76a93b4d599d204441648f1adb`，否则报项目不存在。

### 对接细节（给二次开发者）

| 用途 | 请求 | body |
| --- | --- | --- |
| 发验证码 | `POST /tsmart-user-api/code/v2/getCode` | `{"userName":"手机号","companyId":"e358fff916ae453b80fe4be4e260c70c","type":7}` |
| 验证码登录 | `POST /tsmart-user-api/appLogin/v2/quickLogin` | `{"userName":"手机号","code":"1234","companyId":"e358fff916ae453b80fe4be4e260c70c"}` |
| 换 token | `GET /tsmart-user-api/appLogin/v2/refreshAccessToken` | 把 refresh_token 放进 `Authorization` 头 |

> 关键坑：验证码用途 `type` 必须是 **7**（APP 登录页用的值）。用 2（"快捷登录"）会一直提示验证码无效——这是最初接入时踩了最久的坑。

## 凭证是怎么保活的

这套集成**没有任何需要维持的长连接会话**，所以断电、断网、Wi-Fi 重连都不会"掉线"：

- **读**：每 30 秒发一次普通 HTTP POST，无状态。某次失败只是下个周期重试，不需要重新登录。
- **写**：只在你要改温度/开关机时，临时建立一次 TLS MQTT 连接、发一条命令、立刻断开。不常驻，也就无所谓保活。
- **token**：本地计时，接近过期（约 1 小时 49 分）时调用 `refreshAccessToken` 换新，成功后**立刻写回 config entry**（v1.0.1 起），下次重启直接可用。
- 实测服务端签发的 access token 存活时间比 APK 里硬编码的 2 小时更长（放过 7 小时仍返回正常），所以刷新动作其实很少触发。

会真正让集成失效的只有三种情况：

1. 你在手机 APP 里**改了密码**，或手动退出登录 —— 服务端吊销整条令牌链；
2. `refresh_token` 每次刷新都可能轮换，如果恰好在新令牌还没落盘时断电（v1.0.1 之前只在关机时保存，风险更大）；
3. 同一份 `refresh_token` 在别处被重复刷新，旧的可能被顶掉。

出现第 1 种情况时，HA 会报「认证失效，请重新配置」，此时去 **设置 → 设备与服务 → 海顿云家 → 配置**，填入新的两个令牌即可，实体 ID 和历史数据都不受影响。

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
