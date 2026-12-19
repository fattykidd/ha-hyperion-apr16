"""Select entities for AudioControl Hyperion APR-16 audio modes and Dirac slots."""

from __future__ import annotations

import logging
from typing import Any

from aiohttp import ClientError
from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HyperionDataUpdateCoordinator
from .dirac import slot_labels

_LOG = logging.getLogger(__name__)
#_LOGGER = logging.getLogger(__name__)

# Map clean UI display names to the exact backend API strings
AUDIO_MODE_MAPPING = {
    "Direct Mode": "dspdirectmode",
    "DTS Neural:X": "dts-nx",
    "Stereo": "2ch",
    "All Channel Stereo": "multich",
    "Dolby Mode": "dolby mode",
    "Native": "native",
    "Dolby Surround": "dolby surround",
}

API_TO_UI_MAPPING = {v: k for k, v in AUDIO_MODE_MAPPING.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Hyperion select entities from a config entry."""
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator = data["coordinator"]
    device = data["device"]

    async_add_entities([
        HyperionAudioModeSelect(coordinator, device, entry),
        HyperionDiracSlotSelect(coordinator, device, entry),
    ])


class HyperionBaseSelect(CoordinatorEntity, SelectEntity):
    """Base class for Hyperion select entities ensuring proper device grouping."""

    def __init__(
        self,
        coordinator: HyperionDataUpdateCoordinator,
        device: Any,
        entry: ConfigEntry,
        key: str,
        name_suffix: str,
    ) -> None:
        """Initialize the select entity."""
        super().__init__(coordinator)
        self._device = device
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_name = f"{entry.title} {name_suffix}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": entry.title,
            "manufacturer": "AudioControl",
            "model": "Hyperion APR-16",
        }


class HyperionAudioModeSelect(HyperionBaseSelect):
    """Representation of the Audio Mode select entity."""

    def __init__(self, coordinator, device, entry) -> None:
        super().__init__(coordinator, device, entry, "audio_mode", "Audio Mode")
        self._attr_options = list(AUDIO_MODE_MAPPING.keys())

    @property
    def current_option(self) -> str | None:
        """Return the selected audio mode option."""
        raw_mode = self.coordinator.data.get("audio_mode", "native")
        return API_TO_UI_MAPPING.get(raw_mode, "Native")

    async def async_select_option(self, option: str) -> None:
        """Change the selected audio mode."""
        try:
            api_value = AUDIO_MODE_MAPPING.get(option, "native")
            await self._device.set_audio_mode(api_value)
            await self.coordinator.async_request_refresh()
        except (ClientError, OSError) as err:
            _LOG.error("Failed to set audio mode to %s: %s", option, err)


class HyperionDiracSlotSelect(HyperionBaseSelect):
    """Representation of the Dirac Filter Slot select entity."""

    def __init__(self, coordinator, device, entry) -> None:
        super().__init__(coordinator, device, entry, "active_slot", "Dirac Filter Slot")
        self._labels: dict[int, str] = {}
        self._refresh_labels()

    def _refresh_labels(self) -> None:
        """Work out the options from the slot names the processor reported."""
        data = self.coordinator.data or {}
        self._labels = slot_labels(data.get("dirac_slot_names") or {}, data.get("active_slot"))
        self._attr_options = list(self._labels.values())

    @property
    def current_option(self) -> str | None:
        """Return the label of the active slot."""
        if not self.coordinator.data:
            return None
        return self._labels.get(self.coordinator.data.get("active_slot"))

    def _handle_coordinator_update(self) -> None:
        """Rebuild the options from the slot names in the new data."""
        self._refresh_labels()
        super()._handle_coordinator_update()

    async def async_select_option(self, option: str) -> None:
        """Switch to the slot with the selected name."""
        slot_index = next((index for index, label in self._labels.items() if label == option), None)
        if slot_index is None:
            _LOG.error("Unknown Dirac slot selected: %s", option)
            return

        try:
            await self._device.async_set_dirac_filter_slot(slot_index)
        except (ClientError, OSError) as err:
            _LOG.error("Failed to switch to Dirac slot %s: %s", option, err)
            return

        # Request an immediate refresh so the coordinator fetches the new live active_slot
        await self.coordinator.async_request_refresh()
