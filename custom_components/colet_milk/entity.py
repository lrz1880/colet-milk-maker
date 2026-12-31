"""Base entity for the Gizwits milk maker integration."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import GizwitsCoordinator


def as_bool(value: Any) -> bool | None:
    """Convert a datapoint value to bool without treating None as False."""
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip().lower() not in ("", "0", "false", "off", "none")
    return bool(value)


class GizwitsMilkEntity(CoordinatorEntity[GizwitsCoordinator]):
    """Common base: device info, unique ids, online gating."""

    _attr_has_entity_name = True
    _requires_online = True

    def __init__(self, coordinator: GizwitsCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.did}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = self._build_device_info()

    def _build_device_info(self) -> DeviceInfo:
        c = self.coordinator
        detail = (c.data or {}).get("detail") or {}
        parts = []
        if detail.get("mcu_soft_version"):
            parts.append(f"MCU {detail['mcu_soft_version']}")
        if detail.get("wifi_soft_version"):
            parts.append(f"Wi-Fi {detail['wifi_soft_version']}")
        info = DeviceInfo(
            identifiers={(DOMAIN, c.did)},
            name=c.device_name,
            manufacturer=MANUFACTURER,
            model=c.model,
        )
        if parts:
            info["sw_version"] = " / ".join(parts)
        return info

    @property
    def attrs(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        attrs = data.get("attrs")
        return attrs if isinstance(attrs, dict) else {}

    @property
    def available(self) -> bool:
        if not super().available:
            return False
        if not self._requires_online:
            return True
        return bool((self.coordinator.data or {}).get("online"))
