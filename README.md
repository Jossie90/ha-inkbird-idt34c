# INKBIRD for Home Assistant, with IDT-34c login

A copy of Home Assistant's own INKBIRD integration (2026.12.4) that bundles a
patched [`inkbird-ble`](https://github.com/Bluetooth-Devices/inkbird-ble) 1.7.1.
It uses Home Assistant's Bluetooth stack, so any ESPHome Bluetooth proxy with
active connections works as a relay.

Tested with a real IDT-34c-B:

- Installed through HACS and working in a live Home Assistant, connected through
  an ESPHome Bluetooth proxy.
- Over a PC's Bluetooth adapter: login, probe 1, unplugged probes and battery.

## What is different

- Logs in to the IDT-34c-B after connecting. Without this, the thermometer
  drops the connection and no temperatures appear
  ([issue 266](https://github.com/Bluetooth-Devices/inkbird-ble/issues/266)).
- Reads the temperatures itself, within 20 seconds, if the thermometer does not
  push them.
- Offers the thermometer automatically when it is switched on.
- Makes the sensors "unavailable" after a minute without a reading, instead of
  keeping the last temperature. It keeps trying to reconnect.
- Shows four probes instead of six. An unplugged probe is "unknown".

## Install

Needs Home Assistant 2026.12 or newer.

1. With HACS: open the three-dot menu, choose Custom repositories, add
   `https://github.com/Jossie90/ha-inkbird-idt34c` with type Integration, then
   download it. Without HACS: copy `custom_components/inkbird` to
   `config/custom_components/inkbird`.
2. Restart Home Assistant. A log warning about an untested custom integration
   `inkbird` is expected: it shows this copy is in use.
3. Make sure your proxy allows active connections:

   ```yaml
   esp32_ble_tracker:
   bluetooth_proxy:
     active: true
   ```

4. Close the INKBIRD app on your phone. The thermometer accepts one connection
   at a time.
5. Switch the thermometer on and go to Settings > Devices & services. Add the
   discovered IDT-34c-B, or use Add integration > INKBIRD.

This replaces the built-in INKBIRD integration. Other INKBIRD devices keep
working, and existing entries are kept.

## If no temperatures appear

Add this to `configuration.yaml`, restart, and look for `Logged in to`:

```yaml
logger:
  logs:
    custom_components.inkbird: debug
```

- `rejected the login`: press the button on the thermometer while its Bluetooth
  icon and arrows are flashing.
- `login failed`: the thermometer did not answer. The log lines above it show
  what it sent.
- Not discovered: check the name it advertises, for example with nRF Connect.
  Only `IDT-34c-B` is recognised.

## Going back

Remove it in HACS, or delete `config/custom_components/inkbird`, and restart. Do
this once the fix is in an official release, because this copy does not follow
changes to the built-in integration.

## Credits and licence

The integration comes from
[Home Assistant Core](https://github.com/home-assistant/core) (Apache 2.0, see
`LICENSE`), changed to use the bundled library and to discover the IDT-34c-B.
The library in `custom_components/inkbird/inkbird_ble` comes from
[inkbird-ble](https://github.com/Bluetooth-Devices/inkbird-ble) (MIT, see the
`LICENSE` in that folder), with
[this change](https://github.com/Jossie90/inkbird-ble/tree/fix/idt-34c-b-login).
