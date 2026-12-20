# Fortress Power Modbus for Home Assistant

Local, cloud-free monitoring and control of **Fortress Power** hybrid inverters and
batteries over Modbus. Fortress, LuxPower and EG4 inverters share the same register
layout, so this integration is built on that map. It was written as a more robust
replacement for [poldim/EG4-Inverter-Modbus](https://github.com/poldim/EG4-Inverter-Modbus),
whose register knowledge it builds on (hence the GPL-3.0 license).

> **Status: not yet verified on real Fortress hardware.** It is tested against a
> simulated inverter (45 automated tests, pymodbus 3.8 - 3.16, Home Assistant 2025.1),
> but I could not test on a physical Fortress unit. Read "First run" below - it takes
> two minutes and tells you whether your model matches.

> The register map has been cross-checked against Lux Power's *Modbus RTU Protocol* document
> (V20, 2025-03-27). Items the document doesn't cover, such as the per-battery blocks at
> input registers 5000+, come from community knowledge of the EG4/LuxPower family.

## What it gives you

* **Inverter**: PV power/voltage per string, lifetime energy per string (Energy cumulative PV1/PV2/PV3), battery power/voltage/SOC, grid import/export,
  load, backup (EPS) output, generator, temperatures, status, fault and warning text,
  daily and lifetime energy (ready for the Energy dashboard).
* **Batteries**: every pack the inverter sees becomes its own device with SOC, SOH, voltage,
  current, power, cell voltage/temperature spread, cycle count, firmware and serial.
* **Calculated**: total solar power/energy, signed battery power (+ = discharging) and grid
  power (+ = importing), and a load estimate on firmware that has no load register.
* **Controls** (off until you enable them): AC charge / forced charge / forced discharge
  switches, charge and discharge limits, SOC cut-offs, and the AC-charge and forced-discharge
  time schedules.

## What's different from the older integration

| Problem | How this one handles it |
|---|---|
| pymodbus renamed the unit-id argument (`unit` -> `slave` -> `device_id`) and broke integrations | Detected at runtime; tested on 3.8, 3.9, 3.11 and 3.16 |
| One register range the firmware rejects fails the whole update | Every block is read independently; a rejected block is skipped (and retried every 30 min), everything else keeps working |
| Blocking client, socket torn down on any error | Fully async, serialised client that reconnects on its own |
| A single RS485 timeout turns every entity "unavailable" | Last values are kept for two missed polls |
| Corrupt reads create giant spikes in energy statistics | Lifetime counters that drop or jump are ignored until confirmed 3 times |
| Settings re-read every few seconds | Settings are polled every 60 s; live data every 15 s (configurable) |
| Writes could happen by accident | Writes are **disabled by default**; bit switches are read-modify-write so other flags are never disturbed; every write is read back |

## Installation

**HACS**: Custom repositories -> add `https://github.com/andrewjallen16/fortress-modbus` as *Integration* -> install -> restart.
**Manual**: copy `custom_components/fortress_modbus` into your Home Assistant `config/custom_components/`, restart.

Then *Settings -> Devices & services -> Add integration -> Fortress Power Modbus*.

## Connecting

The inverter has an RS485 port (RJ45) meant for the WiFi/Ethernet dongle. Either:

* **Network gateway** (e.g. Waveshare RS485-to-Ethernet): wire its A/B to the inverter's
  RS485 pins, then enter its IP and port. Gateway in *Modbus TCP* mode -> leave "RTU over TCP"
  off. Gateway in *transparent* mode -> turn "RTU over TCP" **on**.
* **USB RS485 adapter** on the Home Assistant machine: choose serial, e.g. `/dev/ttyUSB0`, 19200 baud (8N1).

Check the RS485 pinout for your exact model in its manual. Running alongside the dongle
generally works; if you see timeouts, unplug the dongle.

## First run: confirm your model matches

Open *Developer tools -> Actions*, run **Fortress Power Modbus: Read registers** with
`input`, address `0`, count `40`. You should recognise the values:

* register 0: status code (e.g. `20` = on-grid PV + battery, `0` = standby)
* register 1: PV1 voltage x10, register 4: battery voltage x10 (532 = 53.2 V)
* register 5: SOC in the low byte, SOH in the high byte

Then compare the sensors with the inverter's LCD or the Fortress app. If something is
off, post the output of `read_registers` for the affected range in an [issue](https://github.com/andrewjallen16/fortress-modbus/issues) - the
register map is a single declarative table in `registers.py`, so fixing a model
difference is usually a one-line change.

## Settings & safety

Options (*Configure* on the integration): update interval, number of batteries
(0 = detect), and **Allow changing inverter settings**. With writes off, the controls
are visible but refuse to change anything. These settings control battery charging and
discharging; wrong values can drain or stress your battery, so change them deliberately.
Register meanings, especially the percentage vs. kW interpretation of power limits,
should be confirmed against your Fortress manual before you rely on them.

## Energy dashboard

Use the *total* energy sensors: Grid import/export total, Solar energy total, Battery
charge/discharge energy total. For the live power graph use *Grid power* and *Battery
power* (positive = import / discharge).

## Troubleshooting

* *Cannot connect*: wrong IP/port, wrong unit ID, A/B wires swapped, or "RTU over TCP" mismatched.
* *Some sensors never appear*: the firmware doesn't expose that register range. The log says
  which range is skipped. Harmless.
* Download diagnostics from the device page when opening an issue.

## Credits & license

GPL-3.0. Register knowledge from the LuxPower/EG4 community and
[poldim/EG4-Inverter-Modbus](https://github.com/poldim/EG4-Inverter-Modbus).
Maintained by [@andrewjallen16](https://github.com/andrewjallen16). Unofficial; not affiliated with Fortress Power, EG4 or LuxPower.
