# acepro2-mmu

[![GitHub](https://img.shields.io/badge/github-JLFN_acepro2_mmu-blue)](https://github.com/JLFN/acepro2-mmu)
[![License](https://img.shields.io/badge/license-GPL--3.0-green)](LICENSE)

Rust-core Klipper driver for the Anycubic ACE 2 Pro multi-material unit
on generic Klipper printers (Voron, VzBot, and others). The ACE 2 Pro is
an add-on filament storage / feed-assist / dryer unit; this project
integrates it with your Klipper printer as a 4-slot MMU.

The driver is written in Rust, as much as Klipper allows: a Rust daemon
owns the ACE 2 Pro serial connection, the protobuf protocol, and the
connection state machine; a thin Python shim (the required Klipper API
binding) spawns the daemon and exposes the driver to Klipper.

Features

- 4-slot multi-material toolchanging (T0-T3, ACE_CHANGE_TOOL)
- Endless spool: automatic slot switching on runout
- Feed assist during printing
- Dryer control (ACE_START_DRYING / ACE_STOP_DRYING)
- Persistent inventory (material, color, temperature per slot)
- Dual runout sensors (splitter exit + toolhead)
- ACE 2 Pro temperatures and humidity (ACE_GET_TEMP)
- ACE 2 Pro encoder feed-check tuning (set_feed_check)
- All firmware (config + macros) in this branch — no Python branch needed
- Bench troubleshooting companion: the ace2-mcp MCP server speaks the
  same protocol directly over the adapter

Requirements

- Anycubic ACE 2 Pro, firmware 1.1.31 or newer
- CH343 (preferred) or CH340/CH341 USB-to-RS485 adapter
- Micro-Fit 3.0 2x3P pigtail for the ACE signal port
- A Klipper printer (Voron, VzBot, ...) with two filament sensor pins

Quick start

1. Wire the unit: see docs/WIRING.md (3 of 6 contacts: GND + two data
   contacts used as RS485 A/B; 5V and NC never connected).
2. Install: build/install the Rust daemon, link klippy/ace.py into
   klippy/extras, include config/ace.cfg — see docs/KLIPPER.md.
3. Use: T0-T3 for toolchanges, ACE_START_DRYING for the dryer,
   ACE_QUERY_SLOTS for inventory — see docs/COMMANDS.md.

Documentation

- docs/KLIPPER.md — installation, full config reference, usage, troubleshooting
- docs/COMMANDS.md — every command, macro, and driver method
- docs/WIRING.md — physical connection, pinout, photos
- docs/PROTOCOL.md — the ACE 2 Pro wire protocol

License

GPL-3.0. This project derives from ACEPROSV08 (szkrisz/ACEPROSV08) and
hakimio/U1-Ace (ace2 branch) — both GPL-3.0 — plus the hakimio ACE 2 Pro
firmware analysis (gist 4916ff69add458fdc51aeea76f21efb9).
