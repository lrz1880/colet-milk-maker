"""Binary sensors of the Gizwits milk maker."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import ALERT_SENSORS, DOMAIN, RUNNING_SENSORS
from .coordinator import GizwitsCoordinator
from .entity import GizwitsMilkEntity, as_bool


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: GizwitsCoordinator = hass.data[DOMAIN][entry.entry_id]
    entities: list[BinarySensorEntity] = [
        GizwitsRunningBinarySensor(coordinator, datapoint, key)
        for datapoint, key in RUNNING_SENSORS
    ]
    entities.extend(
        GizwitsAlertBinarySensor(coordinator, datapoint, key)
        for datapoint, key in ALERT_SENSORS
    )
    entities.append(GizwitsOnlineBinarySensor(coordinator))
    async_add_entities(entities)


class GizwitsRunningBinarySensor(GizwitsMilkEntity, BinarySensorEntity):
    """Brew / heat / drain running flags."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator: GizwitsCoordinator, datapoint: str, key: str) -> None:
        super().__init__(coordinator, key)
        self._datapoint = datapoint

    @property
    def is_on(self) -> bool | None:
        return as_bool(self.attrs.get(self._datapoint))


class GizwitsAlertBinarySensor(GizwitsMilkEntity, BinarySensorEntity):
    """Device alerts; the vendor app treats a truthy alert datapoint as active."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: GizwitsCoordinator, datapoint: str, key: str) -> None:
        super().__init__(coordinator, key)
        self._datapoint = datapoint

    @property
    def is_on(self) -> bool | None:
        return as_bool(self.attrs.get(self._datapoint))


class GizwitsOnlineBinarySensor(GizwitsMilkEntity, BinarySensorEntity):
    """Cloud-reported online state; stays available while offline."""

    _requires_online = False
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = None

    def __init__(self, coordinator: GizwitsCoordinator) -> None:
        super().__init__(coordinator, "online")

    @property
    def is_on(self) -> bool | None:
        data = self.coordinator.data
        return None if data is None else bool(data.get("online"))
