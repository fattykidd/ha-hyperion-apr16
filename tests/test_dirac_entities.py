"""The Dirac slot sensor, select and buttons follow the names the user gave the slots."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from custom_components.hyperion_apr16.button import HyperionDiracSlotButton
from custom_components.hyperion_apr16.select import HyperionDiracSlotSelect
from custom_components.hyperion_apr16.sensor import HyperionActiveDiracSlotSensor


def coordinator_with(data: dict) -> MagicMock:
    coordinator = MagicMock()
    coordinator.data = data
    coordinator.async_request_refresh = AsyncMock()
    return coordinator


def make_select(data: dict) -> tuple[HyperionDiracSlotSelect, MagicMock, MagicMock]:
    coordinator = coordinator_with(data)
    device = MagicMock()
    device.async_set_dirac_filter_slot = AsyncMock(return_value=True)
    entry = MagicMock(entry_id="entry", title="APR")
    return HyperionDiracSlotSelect(coordinator, device, entry), coordinator, device


def make_sensor(data: dict) -> HyperionActiveDiracSlotSensor:
    return HyperionActiveDiracSlotSensor(coordinator_with(data), MagicMock(), MagicMock(entry_id="entry", title="APR"))


NAMES = {0: "Movies", 1: "Music", 2: "A calibration with a long name", 3: "Late night"}


def test_the_select_offers_every_named_slot() -> None:
    select, _, _ = make_select({"dirac_slot_names": NAMES, "active_slot": 2})

    assert select.options == list(NAMES.values())
    assert select.current_option == "A calibration with a long name"


def test_the_select_picks_up_a_slot_that_was_renamed() -> None:
    select, coordinator, _ = make_select({"dirac_slot_names": NAMES, "active_slot": 1})
    coordinator.data = {"dirac_slot_names": {**NAMES, 1: "Music, re-measured"}, "active_slot": 1}

    select._refresh_labels()

    assert select.current_option == "Music, re-measured"


async def test_choosing_an_option_selects_that_slot() -> None:
    select, coordinator, device = make_select({"dirac_slot_names": NAMES, "active_slot": 0})

    await select.async_select_option("Late night")

    device.async_set_dirac_filter_slot.assert_awaited_once_with(3)
    coordinator.async_request_refresh.assert_awaited_once()


async def test_an_unknown_option_changes_nothing() -> None:
    select, _, device = make_select({"dirac_slot_names": NAMES, "active_slot": 0})

    await select.async_select_option("Not a slot")

    device.async_set_dirac_filter_slot.assert_not_awaited()


async def test_slots_sharing_a_name_can_be_chosen_separately() -> None:
    select, _, device = make_select({"dirac_slot_names": {0: "Same", 1: "Same"}, "active_slot": 0})

    await select.async_select_option("Same (slot 2)")

    device.async_set_dirac_filter_slot.assert_awaited_once_with(1)


def test_without_names_the_select_still_shows_the_active_slot() -> None:
    select, _, _ = make_select({"dirac_slot_names": {}, "active_slot": 1})

    assert select.current_option == "Slot 2"


def test_the_sensor_reports_the_name_of_the_active_slot() -> None:
    assert make_sensor({"dirac_slot_names": NAMES, "active_slot": 2}).native_value == "A calibration with a long name"


def test_the_sensor_falls_back_to_the_slot_number() -> None:
    assert make_sensor({"dirac_slot_names": {}, "active_slot": 4}).native_value == "Slot 5"


def test_the_sensor_is_unknown_when_no_slot_is_active() -> None:
    assert make_sensor({"dirac_slot_names": NAMES, "active_slot": -1}).native_value is None


def test_the_sensor_lists_the_available_slots() -> None:
    attributes = make_sensor({"dirac_slot_names": NAMES, "active_slot": 0}).extra_state_attributes

    assert attributes["available_slots"] == list(NAMES.values())


async def test_a_slot_button_selects_its_slot() -> None:
    device = MagicMock()
    device.async_set_dirac_filter_slot = AsyncMock(return_value=True)
    button = HyperionDiracSlotButton(
        coordinator_with({}), device, MagicMock(entry_id="entry", title="APR"), "Late night", 3
    )

    await button.async_press()

    device.async_set_dirac_filter_slot.assert_awaited_once_with(3)
