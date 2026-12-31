"""Constants for the Gizwits milk maker integration."""

from datetime import timedelta

DOMAIN = "colet_milk"
MANUFACTURER = "Gizwits"

# Public application identifier used by the vendor Android app (from its APK).
# Only the AppID is needed for the user-token OpenAPI endpoints this
# integration calls; no AppSecret or product secret is embedded here.
APP_ID = "1b7299db43b045288b43e4d39e4c97a4"

# Product key of the "卡伦特冲奶机" (Kalunte formula maker).
PRODUCT_KEY = "7f65d22016714defb440e89fc3576042"

REGIONS: dict[str, str] = {
    "cn": "https://api.gizwits.com",
    "us": "https://usapi.gizwits.com",
    "eu": "https://euapi.gizwits.com",
}
DEFAULT_REGION = "cn"

CONF_DID = "did"
CONF_NAME = "name"
CONF_MODEL = "model"
CONF_REGION = "region"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"

# The vendor app's SMS-code sign-in actually calls registerUser/userLogin with
# this fixed password (assets/widget/html/login.html). It is only the initial
# default; users who changed their password enter their own.
DEFAULT_APP_PASSWORD = "123456"

SCAN_INTERVAL = timedelta(seconds=30)
REQUEST_TIMEOUT = 15

# Writable datapoints of the product.
DP_BREW = "Brew"
DP_HOT = "hot"
DP_DRAIN = "drain"
DP_MIXED = "mixed"
DP_YIELD = "yield"
DP_TEMP_LEVEL = "TempLevel"
DP_ERROR_CODE = "errorCode"

# App limits for the two numeric settings (values are sent as-is to the cloud;
# the vendor app displays the raw `yield` value in mL and `mixed` in g/100ml).
YIELD_MIN = 40
YIELD_MAX = 240
YIELD_STEP = 10
MIXED_MIN = 9
MIXED_MAX = 39
MIXED_STEP = 1

# (datapoint name, translation key)
RUNNING_SENSORS: tuple[tuple[str, str], ...] = (
    (DP_BREW, "brewing"),
    (DP_HOT, "heating"),
    (DP_DRAIN, "draining"),
)

# `alert` datapoints are 1 while the condition is active.
# Names and conditions follow the vendor app's error text.
ALERT_SENSORS: tuple[tuple[str, str], ...] = (
    ("tempCheck", "alert_temp_check"),
    ("Bottleplace", "alert_bottle_place"),
    ("boxPlace", "alert_box_place"),
    ("watertank", "alert_water_tank"),
    ("mix", "alert_mix"),
    ("iswater", "alert_cooling_water"),
)
