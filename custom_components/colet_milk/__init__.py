"""The Gizwits milk maker integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

from .api import (
    GizwitsAuthError,
    GizwitsClient,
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
    DEFAULT_REGION,
    DOMAIN,
)
from .coordinator import GizwitsCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up a formula maker from a config entry."""
    data = entry.data
    # Home Assistant's shared session uses default TLS settings that cannot
    # handshake with api.gizwits.com, so this integration owns its session.
    client = GizwitsClient(
        async_create_session(),
        data[CONF_USERNAME],
        data[CONF_PASSWORD],
        data.get(CONF_REGION, DEFAULT_REGION),
    )
    try:
        await client.async_login()
    except GizwitsAuthError as err:
        await client.async_close()
        raise ConfigEntryAuthFailed(f"Gizwits login failed: {err}") from err
    except GizwitsError as err:
        await client.async_close()
        raise ConfigEntryNotReady(f"Gizwits cloud not reachable: {err}") from err

    coordinator = GizwitsCoordinator(
        hass,
        client,
        did=data[CONF_DID],
        device_name=data.get(CONF_NAME) or "冲奶机",
        model=data.get(CONF_MODEL) or "卡伦特冲奶机",
    )
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        await client.async_close()
        raise
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        coordinator: GizwitsCoordinator | None = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        if coordinator is not None:
            coordinator.cancel_scheduled_refresh()
            await coordinator.async_shutdown()
            await coordinator.client.async_close()
    return unload_ok
