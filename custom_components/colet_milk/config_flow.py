"""Config flow for the Gizwits milk maker integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from .api import (
    GizwitsAuthError,
    GizwitsClient,
    GizwitsConnectionError,
    GizwitsError,
    async_create_session,
)
from .const import (
    CONF_DID,
    CONF_MODEL,
    CONF_NAME,
    CONF_PASSWORD,
    CONF_REGION,
    CONF_USERNAME,
    DEFAULT_APP_PASSWORD,
    DEFAULT_REGION,
    DOMAIN,
    PRODUCT_KEY,
    REGIONS,
)

_LOGGER = logging.getLogger(__name__)

REGION_LABELS: dict[str, str] = {
    "cn": "中国 (api.gizwits.com)",
    "us": "美国 (usapi.gizwits.com)",
    "eu": "欧洲 (euapi.gizwits.com)",
}


class GizwitsMilkConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Ask for the Gizwits account, then let the user pick a bound device."""

    VERSION = 1

    def __init__(self) -> None:
        self._username = ""
        self._password = ""
        self._region = DEFAULT_REGION
        self._devices: dict[str, dict[str, Any]] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            username = str(user_input[CONF_USERNAME]).strip()
            password = str(user_input[CONF_PASSWORD])
            region = str(user_input.get(CONF_REGION) or DEFAULT_REGION)
            if region not in REGIONS:
                region = DEFAULT_REGION
            client = GizwitsClient(async_create_session(), username, password, region)
            try:
                await client.async_login()
                devices = await client.async_get_bindings()
            except GizwitsAuthError as err:
                _LOGGER.warning("Gizwits rejected the credentials: %s", err)
                errors["base"] = "invalid_auth"
            except GizwitsConnectionError as err:
                _LOGGER.warning(
                    "Cannot connect to Gizwits (%s): %s", REGIONS.get(region, region), err
                )
                errors["base"] = "cannot_connect"
            except GizwitsError as err:
                _LOGGER.warning("Gizwits API error during config flow: %s", err)
                errors["base"] = "api_error"
            except Exception:  # noqa: BLE001 - HA config flow must not crash
                _LOGGER.exception("Unexpected error while contacting Gizwits")
                errors["base"] = "unknown"
            else:
                supported = {
                    str(device["did"]): device
                    for device in devices
                    if isinstance(device, dict)
                    and device.get("product_key") == PRODUCT_KEY
                    and device.get("did")
                    and not device.get("is_disabled")
                }
                if not supported:
                    errors["base"] = "no_devices"
                else:
                    self._username = username
                    self._password = password
                    self._region = region
                    self._devices = supported
                    return await self.async_step_pick_device()
            finally:
                await client.async_close()

        schema = vol.Schema(
            {
                vol.Required(CONF_USERNAME): selector.TextSelector(),
                vol.Required(CONF_PASSWORD, default=DEFAULT_APP_PASSWORD): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                ),
                vol.Required(CONF_REGION, default=DEFAULT_REGION): vol.In(REGION_LABELS),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_pick_device(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        if user_input is not None:
            did = str(user_input[CONF_DID])
            device = self._devices.get(did)
            if device is None:
                return await self.async_step_user()
            await self.async_set_unique_id(did)
            self._abort_if_unique_id_configured()
            product_name = str(device.get("product_name") or "卡伦特冲奶机")
            alias = str(device.get("dev_alias") or "").strip()
            mac = str(device.get("mac") or "")
            title = product_name if not mac else f"{product_name} ({mac[-4:]})"
            return self.async_create_entry(
                title=title,
                data={
                    CONF_USERNAME: self._username,
                    CONF_PASSWORD: self._password,
                    CONF_REGION: self._region,
                    CONF_DID: did,
                    CONF_NAME: alias or product_name,
                    CONF_MODEL: product_name,
                },
            )

        options: dict[str, str] = {}
        for did, device in self._devices.items():
            product_name = str(device.get("product_name") or "卡伦特冲奶机")
            alias = str(device.get("dev_alias") or "").strip()
            state = "在线" if device.get("is_online") else "离线"
            suffix = f"（{alias}）" if alias else ""
            options[did] = f"{product_name}{suffix} · …{did[-6:]} · {state}"
        schema = vol.Schema({vol.Required(CONF_DID): vol.In(options)})
        return self.async_show_form(step_id="pick_device", data_schema=schema)
