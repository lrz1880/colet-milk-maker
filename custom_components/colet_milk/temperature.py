"""Temperature-level tables of the vendor app.

The ``TempLevel`` datapoint is a small command code. Its meaning (target
temperature in °C) depends on the device firmware generation, which the app
derives from the idle ``errorCode`` datapoint:

    errorCode 0 -> generation 1, 7 -> 2, 8 -> 3, 9 -> 4

``errorCode == 6`` is a transient "brewing finished" event, so it must not
reset a previously learned generation.

The tables below are copied from ``assets/widget/html/popup.html`` of the
supplied APK, function ``show(version)``. Generation 4 contains a vendor
quirk: 45 °C is listed twice, both with command 4 (44 °C is also command 4).
The first temperature per command wins, so command 4 is shown as 44 °C and no
separate 45 °C option is offered. Command 5 has no app entry and is omitted.
"""

from __future__ import annotations

from typing import Any

FIRMWARE_VERSION_BY_CODE: dict[int, int] = {0: 1, 7: 2, 8: 3, 9: 4}

# version -> tuple of (temperature °C, TempLevel command), in app order.
_TEMP_COMMAND_PAIRS: dict[int, tuple[tuple[int, int], ...]] = {
    1: (
        (40, 3), (41, 4), (42, 0), (43, 6), (44, 1), (45, 8), (46, 2), (47, 10),
        (48, 11), (49, 12), (50, 13), (51, 14), (52, 15), (53, 16), (54, 17), (55, 18),
    ),
    2: (
        (45, 8), (46, 9), (47, 10), (48, 11), (49, 12), (50, 13), (51, 14),
        (52, 15), (53, 16), (54, 17), (55, 18), (60, 19), (70, 20),
    ),
    3: (
        (37, 0), (38, 1), (39, 2), (40, 3), (41, 4), (42, 5), (43, 6), (44, 7),
        (45, 8), (46, 9), (47, 10), (48, 11), (49, 12), (50, 13), (51, 14),
        (52, 15), (53, 16), (54, 17), (55, 18), (60, 19), (70, 20),
    ),
    4: (
        (40, 0), (41, 1), (42, 2), (43, 3), (44, 4), (45, 4), (46, 6), (47, 7),
        (48, 8), (49, 9), (50, 10), (51, 11), (52, 12), (53, 13), (54, 14),
        (55, 15), (60, 16), (70, 17), (75, 18), (85, 19), (95, 20),
    ),
}


def _build() -> dict[int, dict[int, int]]:
    result: dict[int, dict[int, int]] = {}
    for version, pairs in _TEMP_COMMAND_PAIRS.items():
        mapping: dict[int, int] = {}
        for temperature, command in pairs:
            mapping.setdefault(command, temperature)
        result[version] = mapping
    return result


TEMPERATURES_BY_COMMAND: dict[int, dict[int, int]] = _build()


def firmware_version_from_code(value: Any, fallback: int | None = None) -> int | None:
    """Map a reported ``errorCode`` value to the firmware generation."""
    try:
        code = int(value)
    except (TypeError, ValueError):
        return fallback
    return FIRMWARE_VERSION_BY_CODE.get(code, fallback)


def _table(version: int | None) -> dict[int, int]:
    return TEMPERATURES_BY_COMMAND.get(version, {}) if version is not None else {}


def level_to_temperature(version: int | None, level: Any) -> int | None:
    """Return the target temperature for a TempLevel command, or None."""
    try:
        return _table(version).get(int(level))
    except (TypeError, ValueError):
        return None


def option_for_level(version: int | None, level: Any) -> str | None:
    temperature = level_to_temperature(version, level)
    return None if temperature is None else f"{temperature}℃"


def options_for_version(version: int | None) -> list[str]:
    """Return select options (ascending temperature) for a generation."""
    table = _table(version)
    return [f"{temperature}℃" for _, temperature in sorted(table.items(), key=lambda item: item[1])]


def command_for_option(version: int | None, option: str) -> int | None:
    for command, temperature in _table(version).items():
        if f"{temperature}℃" == option:
            return command
    return None
