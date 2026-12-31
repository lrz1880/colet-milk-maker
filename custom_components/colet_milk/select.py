"""Temperature level selection for the Gizwits milk maker."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, DP_TEMP_LEVEL
from .coordinator import GizwitsCoordinator
from .entity import GizwitsMilkEntity
from .temperature import command_for_option, option_for_level, options_for_version


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: GizwitsCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([GizwitsTemperatureLevelSelect(coordinator)])


class GizwitsTemperatureLevelSelect(GizwitsMilkEntity, SelectEntity):
    """Pick a target temperature from the table of the current firmware generation."""

    _attr_icon = "mdi:thermometer"

    def __init__(self, coordinator: GizwitsCoordinator) -> None:
        super().__init__(coordinator, "temperature_level")

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.firmware_version is not None

    @property
    def options(self) -> list[str]:
        return options_for_version(self.coordinator.firmware_version)

    @property
    def current_option(self) -> str | None:
        return option_for_level(
            self.coordinator.firmware_version, self.attrs.get(DP_TEMP_LEVEL)
        )

    async def async_select_option(self, option: str) -> None:
        version = self.coordinator.firmware_version
        command = command_for_option(version, option)
        if command is None:
            raise HomeAssistantError(f"固件代次 {version} 没有温度档位 {option}")
        await self.coordinator.async_control({DP_TEMP_LEVEL: command})
