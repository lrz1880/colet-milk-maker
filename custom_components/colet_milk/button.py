"""Action buttons of the Gizwits milk maker."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, DP_BREW, DP_DRAIN, DP_HOT, DP_MIXED, DP_YIELD
from .coordinator import GizwitsCoordinator
from .entity import GizwitsMilkEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: GizwitsCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            GizwitsStartBrewButton(coordinator),
            GizwitsStopBrewButton(coordinator),
            GizwitsWarmWaterButton(coordinator),
            GizwitsDrainButton(coordinator),
        ]
    )


class GizwitsButton(GizwitsMilkEntity, ButtonEntity):
    """A button that sends one write request."""

    def __init__(self, coordinator: GizwitsCoordinator, key: str) -> None:
        super().__init__(coordinator, key)

    def _int_attr(self, datapoint: str) -> int | None:
        value = self.attrs.get(datapoint)
        if value is None or isinstance(value, bool):
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    async def async_press(self) -> None:
        await self.coordinator.async_control(self._build_payload())

    def _build_payload(self) -> dict[str, Any]:
        raise NotImplementedError


class GizwitsStartBrewButton(GizwitsButton):
    """Same write as the app's main button: Brew + current mixed and yield."""

    def __init__(self, coordinator: GizwitsCoordinator) -> None:
        super().__init__(coordinator, "start_brew")

    def _build_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {DP_BREW: True}
        for datapoint in (DP_MIXED, DP_YIELD):
            value = self._int_attr(datapoint)
            if value is not None:
                payload[datapoint] = value
        return payload


class GizwitsStopBrewButton(GizwitsButton):
    """Cancel brewing (app: pressing while brewing writes Brew:false)."""

    def __init__(self, coordinator: GizwitsCoordinator) -> None:
        super().__init__(coordinator, "stop_brew")

    def _build_payload(self) -> dict[str, Any]:
        return {DP_BREW: False}


class GizwitsWarmWaterButton(GizwitsButton):
    """Show the warm-water screen action (app's toHot(): hot + yield)."""

    def __init__(self, coordinator: GizwitsCoordinator) -> None:
        super().__init__(coordinator, "warm_water")

    def _build_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {DP_HOT: True}
        value = self._int_attr(DP_YIELD)
        if value is not None:
            payload[DP_YIELD] = value
        return payload


class GizwitsDrainButton(GizwitsButton):
    """Experimental: the datapoint is writable but the app never sends drain."""

    _attr_entity_registry_enabled_default = False

    def __init__(self, coordinator: GizwitsCoordinator) -> None:
        super().__init__(coordinator, "drain_water")

    def _build_payload(self) -> dict[str, Any]:
        return {DP_DRAIN: True}
