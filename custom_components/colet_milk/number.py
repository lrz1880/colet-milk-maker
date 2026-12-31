"""Numeric settings of the Gizwits milk maker."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DOMAIN,
    DP_MIXED,
    DP_YIELD,
    MIXED_MAX,
    MIXED_MIN,
    MIXED_STEP,
    YIELD_MAX,
    YIELD_MIN,
    YIELD_STEP,
)
from .coordinator import GizwitsCoordinator
from .entity import GizwitsMilkEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: GizwitsCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([GizwitsVolumeNumber(coordinator), GizwitsMixedRatioNumber(coordinator)])


def _as_number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class _GizwitsNumber(GizwitsMilkEntity, NumberEntity):
    _attr_mode = NumberMode.BOX
    _datapoint = ""
    _step = 1

    def __init__(self, coordinator: GizwitsCoordinator, key: str) -> None:
        super().__init__(coordinator, key)

    @property
    def native_value(self) -> float | None:
        return _as_number(self.attrs.get(self._datapoint))

    async def async_set_native_value(self, value: float) -> None:
        if self._step > 1:
            rounded = int(round(value / self._step) * self._step)
        else:
            rounded = int(round(value))
        await self.coordinator.async_control({self._datapoint: rounded})


class GizwitsVolumeNumber(_GizwitsNumber):
    """Target volume in mL (app limits 40..240, 10 mL steps)."""

    _datapoint = DP_YIELD
    _step = YIELD_STEP
    _attr_native_min_value = YIELD_MIN
    _attr_native_max_value = YIELD_MAX
    _attr_native_step = YIELD_STEP
    _attr_native_unit_of_measurement = UnitOfVolume.MILLILITERS
    _attr_icon = "mdi:cup-water"

    def __init__(self, coordinator: GizwitsCoordinator) -> None:
        super().__init__(coordinator, "volume")


class GizwitsMixedRatioNumber(_GizwitsNumber):
    """Formula concentration in g/100mL, raw ``mixed`` value (9..39)."""

    _datapoint = DP_MIXED
    _step = MIXED_STEP
    _attr_native_min_value = MIXED_MIN
    _attr_native_max_value = MIXED_MAX
    _attr_native_step = MIXED_STEP
    _attr_native_unit_of_measurement = "g/100mL"
    _attr_icon = "mdi:baby-bottle-outline"

    def __init__(self, coordinator: GizwitsCoordinator) -> None:
        super().__init__(coordinator, "formula_concentration")
