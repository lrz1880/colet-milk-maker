"""Offline tests for the milk maker integration (no cloud or HA runtime required)."""

from __future__ import annotations

import asyncio
import ssl
from unittest.mock import MagicMock, patch

import pytest

from homeassistant.exceptions import HomeAssistantError

from custom_components.colet_milk.api import (
    GizwitsAuthError,
    GizwitsConnectionError,
    GizwitsError,
    create_ssl_context,
)
from custom_components.colet_milk.coordinator import PENDING_WRITE_TTL, GizwitsCoordinator
from custom_components.colet_milk.temperature import (
    TEMPERATURES_BY_COMMAND,
    command_for_option,
    firmware_version_from_code,
    level_to_temperature,
    option_for_level,
    options_for_version,
)

REAL_DID = "test-did-000000"
REAL_ATTRS = {
    "Bottleplace": 1,
    "Brew": 0,
    "TempLevel": 11,
    "boxPlace": 0,
    "drain": 0,
    "errorCode": 7,
    "hot": 0,
    "iswater": 0,
    "mix": 0,
    "mixed": 13,
    "tempCheck": 0,
    "watertank": 0,
    "yield": 180,
}


class FakeClient:
    """Mimics the async client methods used by the coordinator."""

    def __init__(self, latest=None, detail=None, control_error=None):
        self.latest = latest or {"attr": dict(REAL_ATTRS), "updated_at": 1798254236}
        self.detail = detail or {"is_online": True, "mcu_soft_version": None}
        self.control_error = control_error
        self.controls = []
        self.latest_calls = []

    async def async_get_device(self, did):
        return self.detail

    async def async_get_latest(self, did):
        self.latest_calls.append(did)
        return self.latest

    async def async_control(self, did, attrs):
        if self.control_error is not None:
            raise self.control_error
        self.controls.append((did, attrs))
        return {"error_code": 0}


@pytest.mark.parametrize("code,version", [(0, 1), (7, 2), (8, 3), (9, 4), ("7", 2)])
def test_idle_error_code_identifies_firmware_generation(code, version):
    assert firmware_version_from_code(code) == version


def test_transient_completion_code_keeps_learned_generation():
    assert firmware_version_from_code(6, 2) == 2
    assert firmware_version_from_code(6) is None
    assert firmware_version_from_code(None) is None


def test_real_device_is_generation_two_at_48c():
    version = firmware_version_from_code(REAL_ATTRS["errorCode"])
    assert version == 2
    assert level_to_temperature(version, REAL_ATTRS["TempLevel"]) == 48
    assert option_for_level(version, REAL_ATTRS["TempLevel"]) == "48℃"
    assert command_for_option(version, "48℃") == 11


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_every_option_round_trips_through_its_command(version):
    options = options_for_version(version)
    assert options
    for option in options:
        command = command_for_option(version, option)
        assert command is not None
        assert level_to_temperature(version, command) == int(option.removesuffix("℃"))
        assert option_for_level(version, command) == option
    for command in TEMPERATURES_BY_COMMAND[version]:
        temperature = level_to_temperature(version, command)
        assert option_for_level(version, command) == f"{temperature}℃"


def test_invalid_or_unknown_values_are_ignored():
    assert options_for_version(None) == []
    assert command_for_option(None, "48℃") is None
    assert option_for_level(2, "not-a-number") is None
    assert level_to_temperature(2, "not-a-number") is None
    assert level_to_temperature(2, 999) is None
    assert command_for_option(2, "48℃ ") is None
    assert command_for_option(2, "49°C") is None


def test_coordinator_decodes_real_report_and_survives_completion_event():
    async def scenario():
        client = FakeClient()
        coordinator = GizwitsCoordinator(
            MagicMock(), client, did=REAL_DID, device_name="卡伦特冲奶机", model="卡伦特冲奶机"
        )

        data = await coordinator._async_update_data()

        assert data["attrs"] == REAL_ATTRS
        assert data["online"] is True
        assert data["updated_at"] == 1798254236
        assert coordinator.firmware_version == 2
        assert level_to_temperature(coordinator.firmware_version, data["attrs"]["TempLevel"]) == 48
        assert client.latest_calls == [REAL_DID]

        client.latest = {"attr": {**REAL_ATTRS, "errorCode": 6, "mixed": 1}, "updated_at": 1798254237}
        data = await coordinator._async_update_data()

        assert coordinator.firmware_version == 2
        assert data["attrs"]["errorCode"] == 6
        assert level_to_temperature(coordinator.firmware_version, data["attrs"]["TempLevel"]) == 48

    asyncio.run(scenario())


def test_coordinator_does_not_invent_missing_attributes():
    async def scenario():
        client = FakeClient(latest={"attr": None, "updated_at": None}, detail={"is_online": False})
        coordinator = GizwitsCoordinator(MagicMock(), client, did=REAL_DID, device_name="x", model="x")

        data = await coordinator._async_update_data()

        assert data == {
            "attrs": {},
            "online": False,
            "updated_at": 0,
            "detail": {"is_online": False},
        }
        assert coordinator.firmware_version is None

    asyncio.run(scenario())


def test_control_success_schedules_follow_up_refresh():
    async def scenario():
        client = FakeClient()
        coordinator = GizwitsCoordinator(MagicMock(), client, did=REAL_DID, device_name="x", model="x")
        unsub = MagicMock()
        with patch(
            "custom_components.colet_milk.coordinator.async_call_later", return_value=unsub
        ) as call_later:
            await coordinator.async_control({"Brew": 1})

        assert client.controls == [(REAL_DID, {"Brew": 1})]
        assert call_later.call_count == 1
        assert call_later.call_args.args[1] == 1.5
        assert coordinator._refresh_unsub is unsub
        coordinator.cancel_scheduled_refresh()
        unsub.assert_called_once_with()
        assert coordinator._refresh_unsub is None

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "error,message",
    [
        (GizwitsAuthError(9004, "授权失效"), "登录已失效"),
        (GizwitsConnectionError("timeout"), "无法连接机智云"),
        (GizwitsError(9042, "offline"), "设备当前离线"),
        (GizwitsError(9041, "busy"), "频繁"),
        (GizwitsError(9025, "bad attr"), "数据点参数无效"),
        (GizwitsError(1234, "other"), "机智云控制失败"),
    ],
)
def test_control_errors_become_readable_home_assistant_errors(error, message):
    async def scenario():
        client = FakeClient(control_error=error)
        coordinator = GizwitsCoordinator(MagicMock(), client, did=REAL_DID, device_name="x", model="x")
        with patch("custom_components.colet_milk.coordinator.async_call_later") as call_later:
            with pytest.raises(HomeAssistantError, match=message):
                await coordinator.async_control({"Brew": 1})
        assert client.controls == []
        assert call_later.call_count == 0

    asyncio.run(scenario())


def test_ssl_context_keeps_verification_and_legacy_tls12_cipher():
    context = create_ssl_context()

    assert context.maximum_version == ssl.TLSVersion.TLSv1_2
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert "AES128-SHA" in {cipher["name"] for cipher in context.get_ciphers()}


def test_setting_write_updates_cache_immediately_and_notifies_listeners():
    async def scenario():
        client = FakeClient()
        coordinator = GizwitsCoordinator(MagicMock(), client, did=REAL_DID, device_name="x", model="x")
        coordinator.data = await coordinator._async_update_data()
        updates = []
        coordinator.async_add_listener(
            lambda: updates.append(coordinator.data["attrs"]["yield"]), None
        )

        with (
            patch("custom_components.colet_milk.coordinator.monotonic", return_value=1000.0),
            patch("custom_components.colet_milk.coordinator.async_call_later"),
        ):
            await coordinator.async_control({"yield": 210})

        assert client.controls == [(REAL_DID, {"yield": 210})]
        assert coordinator.data["attrs"]["yield"] == 210
        assert updates == [210]
        # Other reported attributes and the cloud snapshot are left untouched.
        assert coordinator.data["attrs"]["mixed"] == 13
        assert coordinator.data["attrs"]["errorCode"] == 7
        assert client.latest["attr"]["yield"] == 180

    asyncio.run(scenario())


def test_stale_snapshot_does_not_override_fresh_write():
    async def scenario():
        client = FakeClient()
        coordinator = GizwitsCoordinator(MagicMock(), client, did=REAL_DID, device_name="x", model="x")
        coordinator.data = await coordinator._async_update_data()

        with (
            patch("custom_components.colet_milk.coordinator.monotonic", return_value=1000.0),
            patch("custom_components.colet_milk.coordinator.async_call_later"),
        ):
            await coordinator.async_control({"yield": 210, "mixed": 18})
            assert coordinator.data["attrs"]["yield"] == 210
            assert coordinator.data["attrs"]["mixed"] == 18

            # The 1.5 s follow-up still gets the pre-write cloud snapshot.
            still_old = await coordinator._async_update_data()
            assert still_old["attrs"]["yield"] == 210
            assert still_old["attrs"]["mixed"] == 18
            assert client.latest["attr"]["yield"] == 180
            assert client.latest["attr"]["mixed"] == 13
            assert set(coordinator._pending_writes) == {"yield", "mixed"}

            # The cloud catches up: the matching report confirms and clears the pending values.
            client.latest = {
                "attr": {**REAL_ATTRS, "yield": 210, "mixed": 18},
                "updated_at": 1798254240,
            }
            confirmed = await coordinator._async_update_data()
            assert confirmed["attrs"]["yield"] == 210
            assert confirmed["attrs"]["mixed"] == 18
            assert coordinator._pending_writes == {}

            # Afterwards external changes (machine buttons / official app) show up immediately.
            client.latest = {
                "attr": {**REAL_ATTRS, "yield": 160, "mixed": 18},
                "updated_at": 1798254270,
            }
            later = await coordinator._async_update_data()
            assert later["attrs"]["yield"] == 160

    asyncio.run(scenario())


def test_unconfirmed_write_expires_back_to_cloud_value():
    async def scenario():
        client = FakeClient()
        coordinator = GizwitsCoordinator(MagicMock(), client, did=REAL_DID, device_name="x", model="x")
        coordinator.data = await coordinator._async_update_data()

        with (
            patch("custom_components.colet_milk.coordinator.monotonic") as clock,
            patch("custom_components.colet_milk.coordinator.async_call_later"),
        ):
            clock.return_value = 1000.0
            await coordinator.async_control({"TempLevel": 10})
            assert coordinator.data["attrs"]["TempLevel"] == 10

            clock.return_value = 1000.0 + PENDING_WRITE_TTL - 0.1
            pending = await coordinator._async_update_data()
            assert pending["attrs"]["TempLevel"] == 10

            # The device never reports 10: after the deadline the real cloud value wins.
            clock.return_value = 1000.0 + PENDING_WRITE_TTL
            expired = await coordinator._async_update_data()
            assert expired["attrs"]["TempLevel"] == 11
            assert coordinator._pending_writes == {}

    asyncio.run(scenario())


def test_action_flags_are_never_echoed_into_cache():
    async def scenario():
        client = FakeClient()
        coordinator = GizwitsCoordinator(MagicMock(), client, did=REAL_DID, device_name="x", model="x")
        coordinator.data = await coordinator._async_update_data()
        coordinator.async_update_listeners = MagicMock()

        with (
            patch("custom_components.colet_milk.coordinator.monotonic", return_value=1000.0),
            patch("custom_components.colet_milk.coordinator.async_call_later"),
        ):
            await coordinator.async_control({"Brew": True, "hot": True, "drain": True})
            assert coordinator.data["attrs"]["Brew"] == 0
            assert coordinator.data["attrs"]["hot"] == 0
            assert coordinator.data["attrs"]["drain"] == 0
            assert coordinator._pending_writes == {}
            coordinator.async_update_listeners.assert_not_called()

            # Warm water carries the volume setting, which is echoed; `hot` is not.
            await coordinator.async_control({"hot": True, "yield": 220})
            assert client.controls[-1] == (REAL_DID, {"hot": True, "yield": 220})
            assert coordinator.data["attrs"]["yield"] == 220
            assert coordinator.data["attrs"]["hot"] == 0
            assert set(coordinator._pending_writes) == {"yield"}

    asyncio.run(scenario())


def test_failed_control_leaves_cache_untouched():
    async def scenario():
        client = FakeClient(control_error=GizwitsError(9042, "offline"))
        coordinator = GizwitsCoordinator(MagicMock(), client, did=REAL_DID, device_name="x", model="x")
        coordinator.data = await coordinator._async_update_data()
        before = dict(coordinator.data["attrs"])

        with patch("custom_components.colet_milk.coordinator.async_call_later") as call_later:
            with pytest.raises(HomeAssistantError, match="设备当前离线"):
                await coordinator.async_control({"yield": 220})

        assert coordinator.data["attrs"] == before
        assert coordinator._pending_writes == {}
        assert call_later.call_count == 0

    asyncio.run(scenario())
