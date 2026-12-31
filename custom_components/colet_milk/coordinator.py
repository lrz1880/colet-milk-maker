"""Data update coordinator for one formula maker."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from time import monotonic
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import GizwitsAuthError, GizwitsClient, GizwitsConnectionError, GizwitsError
from .const import DOMAIN, DP_MIXED, DP_TEMP_LEVEL, DP_YIELD, SCAN_INTERVAL
from .temperature import firmware_version_from_code

_LOGGER = logging.getLogger(__name__)

GizwitsData = dict[str, Any]

# Writes to these settings are echoed into the cache until the device confirms
# them. Action flags (Brew/hot/drain) always come from device reports.
_ECHOED_SETTINGS = frozenset({DP_MIXED, DP_TEMP_LEVEL, DP_YIELD})
# Long enough to cover the 1.5 s follow-up read and the next 30 s poll.
PENDING_WRITE_TTL = 45.0


def _control_error_message(err: GizwitsError) -> str:
    if err.code == 9042:
        return "设备当前离线（9042），无法下发控制"
    if err.code == 9041:
        return "请求过于频繁（9041），请稍后再试"
    if err.code == 9025:
        return f"数据点参数无效（{err}）"
    if err.code in (9004, 9006):
        return "机智云授权失效，请检查账号密码并重新配置"
    return f"机智云控制失败：{err}"


def _same_value(reported: Any, expected: Any) -> bool:
    if reported is None or isinstance(reported, bool):
        return False
    try:
        return float(reported) == float(expected)
    except (TypeError, ValueError):
        return False


class GizwitsCoordinator(DataUpdateCoordinator[GizwitsData]):
    """Poll the cloud for one device and send control commands."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: GizwitsClient,
        *,
        did: str,
        device_name: str,
        model: str,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{did[-6:]}",
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        self.did = did
        self.device_name = device_name
        self.model = model
        self._firmware_version: int | None = None
        self._refresh_unsub: CALLBACK_TYPE | None = None
        # datapoint -> (value written, monotonic deadline for confirmation)
        self._pending_writes: dict[str, tuple[Any, float]] = {}

    @property
    def firmware_version(self) -> int | None:
        """Firmware generation used for the temperature table."""
        return self._firmware_version

    async def _async_update_data(self) -> GizwitsData:
        try:
            detail = await self.client.async_get_device(self.did)
            latest = await self.client.async_get_latest(self.did)
        except GizwitsAuthError as err:
            raise ConfigEntryAuthFailed(f"Gizwits authentication failed: {err}") from err
        except (GizwitsConnectionError, GizwitsError) as err:
            raise UpdateFailed(f"Gizwits cloud update failed: {err}") from err

        attrs = latest.get("attr")
        if not isinstance(attrs, dict):
            attrs = {}
        attrs = self._reconcile_pending_writes(attrs)
        self._firmware_version = firmware_version_from_code(
            attrs.get("errorCode"), self._firmware_version
        )
        try:
            updated_at = int(latest.get("updated_at") or 0)
        except (TypeError, ValueError):
            updated_at = 0
        return {
            "attrs": attrs,
            "online": bool(detail.get("is_online")),
            "updated_at": updated_at,
            "detail": detail,
        }

    async def async_control(self, attrs: dict[str, Any]) -> None:
        """Send a write and schedule a follow-up refresh."""
        try:
            await self.client.async_control(self.did, attrs)
        except GizwitsAuthError as err:
            raise HomeAssistantError(f"机智云登录已失效：{err}") from err
        except GizwitsConnectionError as err:
            raise HomeAssistantError(f"无法连接机智云：{err}") from err
        except GizwitsError as err:
            raise HomeAssistantError(_control_error_message(err)) from err
        self._remember_write(attrs)
        self._schedule_follow_up_refresh(1.5)

    def _remember_write(self, attrs: dict[str, Any]) -> None:
        """Echo accepted settings at once so the next action carries them."""
        echoed = {key: attrs[key] for key in _ECHOED_SETTINGS if key in attrs}
        if not echoed:
            return
        expires_at = monotonic() + PENDING_WRITE_TTL
        for key, value in echoed.items():
            self._pending_writes[key] = (value, expires_at)
        if self.data is None:
            return
        current = dict(self.data.get("attrs") or {})
        current.update(echoed)
        self.async_set_updated_data({**self.data, "attrs": current})

    def _reconcile_pending_writes(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Keep a fresh write over stale snapshots until confirmed or expired."""
        if not self._pending_writes:
            return attrs
        now = monotonic()
        merged = dict(attrs)
        for key, (value, expires_at) in list(self._pending_writes.items()):
            if expires_at <= now:
                del self._pending_writes[key]
            elif _same_value(merged.get(key), value):
                del self._pending_writes[key]
            else:
                merged[key] = value
        return merged

    def _schedule_follow_up_refresh(self, delay: float) -> None:
        self.cancel_scheduled_refresh()

        async def _refresh(_now: datetime) -> None:
            self._refresh_unsub = None
            await self.async_request_refresh()

        self._refresh_unsub = async_call_later(self.hass, delay, _refresh)

    def cancel_scheduled_refresh(self) -> None:
        if self._refresh_unsub is not None:
            self._refresh_unsub()
            self._refresh_unsub = None
