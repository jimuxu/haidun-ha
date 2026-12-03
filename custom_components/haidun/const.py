"""海顿云家（拓邦云）壁挂炉集成 —— 常量定义。"""

DOMAIN = "haidun"

# 云端配置
PROJECT_ID = "a5e2bc76a93b4d599d204441648f1adb"
COMPANY_ID = "e358fff916ae453b80fe4be4e260c70c"
USER_HOST = "https://tsmart-user-api.topband-cloud.com/tsmart-user-api"
DEVICE_HOST = "https://tsmart-device-api.topband-cloud.com/tsmart-device-api"
MQTT_HOST = "tsmart-mqtt.topband-cloud.com"
MQTT_PORT = 8883

# 短信验证码用途：7 = APP 登录页（≠2，用错会一直提示验证码无效）
CODE_TYPE_LOGIN = 7
CODE_COOLDOWN = 60  # 秒，两次发码的最小间隔

# token 有效期（APK 硬编码 7170000ms），提前 10 分钟刷新
TOKEN_TTL = 7170
TOKEN_REFRESH_MARGIN = 600

# 轮询间隔（秒）
DEFAULT_SCAN_INTERVAL = 30

# 可写点位：(pointIndex, pointType)
WRITE_POINTS = {
    "PANEL_STATUS": (8234, 1),
    "PARAM_ID_BOILER_CH_TRG_TEMP": (8193, 2),
    "PARAM_ID_BOILER_DHW_TRG_TEMP": (8195, 2),
    "ECO_MODE_ONOFF": (8239, 1),
    "SYS_WORK_MODE": (8270, 1),
    "OUTSIDE_MODE_SELECT": (8241, 1),
    "RESET_FAULT": (None, 1),  # index 运行时从 detail 读
}

# 温度类点位需要除以 10
TEMP_DIV = 10.0

CONF_TOKEN = "token"
CONF_REFRESH_TOKEN = "refresh_token"
CONF_PHONE = "phone"
CONF_DEVICE_ID = "device_id"
CONF_GATEWAY_UID = "gateway_uid"
CONF_PRODUCT_ID = "product_id"
CONF_MAC = "mac"
CONF_DEVICE_NAME = "device_name"
CONF_FAMILY_ID = "family_id"
CONF_MODEL = "model"
