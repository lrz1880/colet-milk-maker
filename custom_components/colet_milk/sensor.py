"""Sensors of the Gizwits milk maker."""

from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, DP_TEMP_LEVEL
from .coordinator import GizwitsCoordinator
from .entity import GizwitsMilkEntity
from .temperature import level_to_temperature


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: GizwitsCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            GizwitsWaterTemperatureSensor(coordinator),
            GizwitsLastReportSensor(coordinator),
            GizwitsFirmwareGenerationSensor(coordinator),
        ]
    )


class GizwitsWaterTemperatureSensor(GizwitsMilkEntity, SensorEntity):
    """Target water temperature decoded from TempLevel and firmware generation."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_suggested_display_precision = 0

    def __init__(self, coordinator: GizwitsCoordinator) -> None:
        super().__init__(coordinator, "water_temperature")

    @property
    def native_value(self) -> int | None:
        return level_to_temperature(
            self.coordinator.firmware_version, self.attrs.get(DP_TEMP_LEVEL)
        )

    @property
    def extra_state_attributes(self) -> dict[str, int | None]:
        return {
            "firmware_generation": self.coordinator.firmware_version,
            "temp_level": self.attrs.get(DP_TEMP_LEVEL),
        }


class GizwitsLastReportSensor(GizwitsMilkEntity, SensorEntity):
    """Timestamp of the last datapoint report stored by the cloud."""

    _requires_online = False
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: GizwitsCoordinator) -> None:
        super().__init__(coordinator, "last_report")

    @property
    def native_value(self) -> datetime | None:
        data = self.coordinator.data or {}
        try:
            timestamp = int(data.get("updated_at") or 0)
        except (TypeError, ValueError):
            return None
        if timestamp <= 0:
            return None
        return datetime.fromtimestamp(timestamp, tz=timezone.utc)


class GizwitsFirmwareGenerationSensor(GizwitsMilkEntity, SensorEntity):
    """Firmware generation learned from the idle errorCode value."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:chip"

    def __init__(self, coordinator: GizwitsCoordinator) -> None:
        super().__init__(coordinator, "firmware_generation")

    @property
    def native_value(self) -> int | None:
        return self.coordinator.firmware_version

    @property
    def extra_state_attributes(self) -> dict[str, int | None]:
        return {"raw_error_code": self.attrs.get("errorCode")}
