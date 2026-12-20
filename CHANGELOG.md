# Changelog

## 0.2.0
- New sensors: **Energy cumulative PV1 / PV2 / PV3** (lifetime energy per solar string).
- Register map cross-checked against the Lux Power Modbus RTU protocol V20 (2025-03-27):
  - Battery BMS current now uses the documented 0.01 A scale (was 0.1 A).
  - Power factor decodes the protocol's negative encoding (values above 1000).
  - Fault and warning text tables corrected to the official bit definitions
    (e.g. fault bit 20 is "EPS connection fault"; added generator/sync faults).
  - Added status code 0x60 (off-grid + AC-coupled charge).
  - Added US split-phase registers 193-204: grid voltage L1-N / L2-N and per-leg power.
  - Number limits follow the spec: charge/discharge current 0-140 A, on-grid cut-off SOC 10-90 %,
    AC charge start SOC 0-90 %.

## 0.1.0
- Initial release: inverter and per-battery sensors, optional write controls
  (switches, numbers, schedules), TCP / RTU-over-TCP / serial connections,
  `read_registers` debug service, diagnostics.
