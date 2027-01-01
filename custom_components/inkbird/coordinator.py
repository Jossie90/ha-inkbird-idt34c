# Modified from Home Assistant Core 2026.12.4: uses the bundled inkbird_ble.
"""The INKBIRD Bluetooth integration."""

from datetime import datetime, timedelta
import logging
from typing import Any, override

from .inkbird_ble import INKBIRDBluetoothDeviceData, Model, SensorUpdate

from homeassistant.components.bluetooth import (
    BluetoothReachabilityIntent,
    BluetoothScanningMode,
    BluetoothServiceInfo,
    BluetoothServiceInfoBleak,
    async_address_reachability_diagnostics,
    async_ble_device_from_address,
    async_last_service_info,
)
from homeassistant.components.bluetooth.active_update_processor import (
    ActiveBluetoothProcessorCoordinator,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.event import async_call_later, async_track_time_interval

from .const import CONF_DEVICE_DATA, CONF_DEVICE_TYPE, DOMAIN

type INKBIRDConfigEntry = ConfigEntry[INKBIRDActiveBluetoothProcessorCoordinator]

_LOGGER = logging.getLogger(__name__)

FALLBACK_POLL_INTERVAL = timedelta(seconds=180)

# IBS-TH2 broadcasts every ~20-30s and only carries sensor data in the scan
# response, so the default 10s active window misses the device most cycles.
# 30s is the longest active window habluetooth allows (AUTO_WINDOW_MAX_DURATION)
# and spans a full broadcast interval even at the 30s end of the range.
ACTIVE_SCAN_DURATION = 30.0

# A connected IDT-34c-B delivers a reading at least every 20 seconds. Without
# one for this long, the last temperatures must not be shown as if they are live.
READING_TIMEOUT = 60.0


class INKBIRDActiveBluetoothProcessorCoordinator(
    ActiveBluetoothProcessorCoordinator[SensorUpdate]
):
    """Coordinator for INKBIRD Bluetooth devices."""

    _data: INKBIRDBluetoothDeviceData

    def __init__(
        self,
        hass: HomeAssistant,
        entry: INKBIRDConfigEntry,
        device_type: str | None,
        device_data: dict[str, Any] | None,
    ) -> None:
        """Initialize the INKBIRD Bluetooth processor coordinator."""
        self._entry = entry
        self._device_type = device_type
        self._device_data = device_data
        # Advertisements say nothing about the temperatures of an IDT-34c-B, and
        # may stop while it is connected, so only readings make it available.
        self._needs_readings = device_type == Model.IDT_34C_B
        self._has_reading = False
        self._cancel_reading_timeout: CALLBACK_TYPE | None = None
        address = entry.unique_id
        assert address is not None
        super().__init__(
            hass=hass,
            logger=_LOGGER,
            address=address,
            mode=BluetoothScanningMode.ACTIVE,
            update_method=self._async_on_update,
            needs_poll_method=self._async_needs_poll,
            poll_method=self._async_poll_data,
            connectable=False,  # Polling only happens if active scanning is disabled
            scan_duration=ACTIVE_SCAN_DURATION,
        )

    async def async_init(self) -> None:
        """Initialize the coordinator."""
        self._data = INKBIRDBluetoothDeviceData(
            self._device_type,
            self._device_data,
            self.async_set_updated_data,
            self._async_device_data_changed,
        )
        if not self._data.uses_notify:
            self._entry.async_on_unload(
                async_track_time_interval(
                    self.hass, self._async_schedule_poll, FALLBACK_POLL_INTERVAL
                )
            )
            return
        if not (service_info := async_last_service_info(self.hass, self.address)):
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN,
                translation_key="no_advertisement",
                translation_placeholders={
                    "address": self.address,
                    "reason": async_address_reachability_diagnostics(
                        self.hass,
                        self.address.upper(),
                        BluetoothReachabilityIntent.ACTIVE_ADVERTISEMENT,
                    ),
                },
            )
        await self._data.async_start(service_info, service_info.device)
        self._entry.async_on_unload(self._data.async_stop)
        self._entry.async_on_unload(self._async_cancel_reading_timeout)

    @property
    @override
    def available(self) -> bool:
        """Return if the device is available."""
        if self._needs_readings and not self._has_reading:
            return False
        return super().available

    @callback
    @override
    def async_set_updated_data(self, update: SensorUpdate) -> None:
        """Handle a reading received over the connection."""
        if self._needs_readings:
            if not self._has_reading:
                self._has_reading = True
                # An advertisement may have set this. Clear it so that every
                # entity is updated, not only those with a changed value.
                self._available = False
            self._async_cancel_reading_timeout()
            self._cancel_reading_timeout = async_call_later(
                self.hass, READING_TIMEOUT, self._async_reading_timeout
            )
        super().async_set_updated_data(update)

    @callback
    def _async_reading_timeout(self, _: datetime) -> None:
        """Mark the device unavailable because the readings stopped."""
        self._cancel_reading_timeout = None
        self._has_reading = False
        _LOGGER.debug("No reading from %s for %s s", self.name, READING_TIMEOUT)
        for processor in self._processors:
            processor.async_handle_unavailable()

    @callback
    def _async_cancel_reading_timeout(self) -> None:
        """Cancel the reading timeout."""
        if self._cancel_reading_timeout:
            self._cancel_reading_timeout()
            self._cancel_reading_timeout = None

    @callback
    @override
    def _async_handle_unavailable(
        self, service_info: BluetoothServiceInfoBleak
    ) -> None:
        """Handle the advertisements stopping."""
        if self._needs_readings and self._has_reading:
            # Still connected, or the reading timeout is about to handle it.
            self._last_unavailable_time = service_info.time
            self._last_name = service_info.name
            return
        super()._async_handle_unavailable(service_info)

    @override
    async def _async_poll_data(
        self, last_service_info: BluetoothServiceInfoBleak
    ) -> SensorUpdate:
        """Poll the device."""
        return await self._data.async_poll(last_service_info.device)

    @callback
    def _async_needs_poll(
        self, service_info: BluetoothServiceInfoBleak, last_poll: float | None
    ) -> bool:
        return (
            not self.hass.is_stopping
            and self._data.poll_needed(service_info, last_poll)
            and bool(
                async_ble_device_from_address(
                    self.hass, service_info.device.address, connectable=True
                )
            )
        )

    @callback
    def _async_device_data_changed(self, new_device_data: dict[str, Any]) -> None:
        """Handle device data changed."""
        self.hass.config_entries.async_update_entry(
            self._entry, data={**self._entry.data, CONF_DEVICE_DATA: new_device_data}
        )

    @callback
    def _async_on_update(self, service_info: BluetoothServiceInfo) -> SensorUpdate:
        """Handle update callback from the passive BLE processor."""
        update = self._data.update(service_info)
        if (
            self._entry.data.get(CONF_DEVICE_TYPE) is None
            and self._data.device_type is not None
        ):
            device_type_str = str(self._data.device_type)
            self.hass.config_entries.async_update_entry(
                self._entry,
                data={**self._entry.data, CONF_DEVICE_TYPE: device_type_str},
            )
        return update

    @callback
    def _async_schedule_poll(self, _: datetime) -> None:
        """Schedule a poll of the device."""
        # ``self._last_service_info`` only tracks dispatched events, so when
        # the device keeps broadcasting the same payload (HA dedupes the
        # repeats before dispatch) its timestamp stops advancing. Pull the
        # latest service info from the bluetooth manager instead so the
        # recency check in ``poll_needed`` sees every observed advertisement.
        service_info = (
            async_last_service_info(self.hass, self.address, connectable=False)
            or self._last_service_info
        )
        if service_info and self.needs_poll(service_info):
            # Seed ``_last_service_info`` so the debounced poll has a service
            # info to hand to ``_async_poll_data``; the base ``_async_poll``
            # asserts on it.
            self._last_service_info = service_info
            self._debounced_poll.async_schedule_call()
