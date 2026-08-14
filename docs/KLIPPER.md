# acepro2-mmu — Using it with Klipper (Voron / VzBot)

This guide covers installing the driver on a standard Klipper printer
(Voron, VzBot, or any generic Klipper host) with the Anycubic ACE 2 Pro
as the multi-material unit. The printer is NOT an Anycubic printer; the
ACE 2 Pro is an add-on filament storage / feed-assist / dryer unit.

The driver has two parts:

1. A Rust daemon (acepro2-mmu binary) that owns the ACE 2 Pro serial
   connection, the protobuf protocol, and the connection state machine.
2. A thin Python shim (klippy/ace.py) that Klipper loads; it spawns the
   daemon and binds it to Klipper (commands, sensors, macros).

Klipper loads its module files as Python, so the shim is the only
Python in the project — it is the required Klipper API binding, not
driver logic.

---

## 1. What you need

- Anycubic ACE 2 Pro unit, firmware 1.1.31 or newer.
- CH343 (preferred) or CH340/CH341 USB-to-RS485 adapter.
- A Micro-Fit 3.0 2x3P pigtail connector for the ACE signal port.
- A printer with a spare USB port on the Klipper host and the two
  filament sensors wired (splitter exit + before hotend).

## 2. Wiring

See docs/WIRING.md for the full reference (pinout diagram and photos).
Summary:

- Only 3 of the 6 signal-contacts are wired: GND, and the two data
  contacts used as RS485 A and B through the adapter.
- Never connect the 5V contact or the two NC contacts.
- Adapter GND -> GND, adapter A/485+/D+ -> one data contact,
  adapter B/485-/D- -> the other. Swap A/B if the unit does not answer.
- On the host, the adapter appears as /dev/serial/by-id/usb-1a86_* or
  usb-wch.cn_* (the driver auto-detects it).

## 3. Install the driver

How Klipper loads this driver: when the printer config contains an
[ace] section, Klipper auto-loads the module klippy/extras/ace.py
(the shim) — the documented module mechanism is that a config section
named [my_module] loads klippy/extras/my_module.py via its
load_config() function (Klipper Code Overview, "Adding a host
module"). The shim reads the [ace] options, spawns the Rust daemon,
and binds the driver to Klipper. One consequence: every option in the
[ace] section must be one the driver actually reads, or Klipper
refuses to start.

On the Klipper host (the machine running klippy):

1. Build or copy the Rust daemon binary to a path on PATH or
   /usr/local/bin/acepro2-mmu:
       cp acepro2-mmu /usr/local/bin/acepro2-mmu
   (Build from source: bash build/linux/build.sh -p /data/acepro2-mmu)

2. Link the Python shim into Klipper's extras:
       ln -sf /data/acepro2-mmu/klippy/ace.py ~/klipper/klippy/extras/ace.py

3. Install the config:
       ln -sf /data/acepro2-mmu/config/ace.cfg ~/printer_data/config/ace.cfg

4. In printer.cfg add:
       [include ace.cfg]

5. Add the two filament sensor pins to the [ace] section in your
   printer's config (or edit config/ace.cfg):
       extruder_sensor_pin: <your pin at the splitter exit>
       toolhead_sensor_pin: <your pin before the hotend>

6. Restart Klipper (FIRMWARE_RESTART). The klippy log should show the
   daemon starting, the ACE 2 Pro handshake, and "ACE 2 Pro" detected.

## 4. Configuration reference

Every option in config/ace.cfg, with defaults:

| Option | Default | Meaning |
|---|---|---|
| binary | acepro2-mmu | Path to the Rust daemon binary |
| serial | auto-detect | Adapter serial path (usb-1a86_* / usb-wch.cn_*) |
| feed_speed | 80 | Default feed speed mm/s |
| retract_speed | 80 | Default retract speed mm/s |
| toolchange_retract_length | 150 | Retract length for unload (mm) |
| toolchange_load_length | 630 | Feed length for load (mm) |
| bowden_tube_length | 1000 | ACE-to-splitter tube length (mm) |
| max_dryer_temperature | 55 | Dryer temperature cap (C) |
| toolhead_sensor_to_nozzle | 50 | Sensor-to-nozzle distance (mm) |
| extruder_sensor_pin | (required) | Splitter-exit filament sensor pin |
| toolhead_sensor_pin | (required) | Pre-hotend filament sensor pin |
| endless_spool | True | Auto-switch slots on runout |
| feed_check_len | 100 | ACE 2 feed-check pass threshold (1-255) |
| feed_check_error_len | 90 | ACE 2 feed-check evaluation point (1-255) |

A complete, copy-adaptable printer.cfg integration lives in
config/printer.example.cfg (it shows the [include ace.cfg] line and
the two required sensor pins). The driver creates the
[filament_switch_sensor extruder_sensor] and
[filament_switch_sensor toolhead_sensor] sections itself from those
two pins (with pause_on_runout: False) and registers them with
query_endstops — do not add your own sections with those names.

Options that appear in some older copies of this config but are NOT
read by the driver (verified against ACEPROSV08/extras/ace.py, and
Klipper rejects unread [ace] options at load): park_hit_count is
hardcoded to 5 (ace.py sets self.park_hit_count = 5, never reads the
option), and disable_assist_after_toolchange does not exist — the
driver always enables feed assist for the loaded tool after a
toolchange (ace.py _park_to_toolhead).

Tuning notes:

- toolchange_load_length: set so the filament reaches the toolhead
  sensor during a change; start with short ACE_FEED tests.
- feed_check_len: if you get assist errors during buffer-assist cycles,
  lower it (e.g. 80). It widens the slip tolerance without moving the
  evaluation point.

## 5. Usage

Toolchanging (console or slicer):

    T0        ; load slot 0 (also T1, T2, T3)
    TR        ; unload back to the ACE

Or explicitly:

    ACE_CHANGE_TOOL TOOL=2

Manual movement:

    ACE_FEED INDEX=0 LENGTH=200 SPEED=50
    ACE_RETRACT INDEX=0 LENGTH=100 SPEED=40

Feed assist (used automatically after a change):

    ACE_ENABLE_FEED_ASSIST INDEX=0
    ACE_DISABLE_FEED_ASSIST

Dryer:

    ACE_START_DRYING TEMP=55 DURATION=240
    ACE_STOP_DRYING

Inventory (persisted):

    ACE_SET_SLOT INDEX=0 COLOR=255,0,0 MATERIAL=PLA TEMP=210
    ACE_SET_SLOT INDEX=1 EMPTY=1
    ACE_QUERY_SLOTS
    ACE_SAVE_INVENTORY

Endless spool:

    ACE_ENABLE_ENDLESS_SPOOL
    ACE_DISABLE_ENDLESS_SPOOL
    ACE_ENDLESS_SPOOL_STATUS

Diagnostics:

    ACE_GET_CURRENT_INDEX
    ACE_GET_TEMP          ; ACE 2 Pro only: box/PTC/env temps + humidity
    ACE_TEST_RUNOUT_SENSOR
    ACE_DEBUG METHOD=get_status PARAMS={}

See docs/COMMANDS.md for the full reference of every command and macro.

## 6. Troubleshooting

- Daemon does not start: check the binary exists and is executable
  (which acepro2-mmu), and that [ace] binary points at it.
- Unit not detected: check /dev/serial/by-id for usb-1a86_*; if absent,
  reseat the adapter and reload udev rules (CH340 rule in WIRING.md).
- Handshake fails or commands time out: swap the RS485 A and B wires and
  reconnect; confirm firmware 1.1.31 or newer.
- Feed assist errors during printing: lower feed_check_len.
- Sensors not triggering: verify extruder_sensor_pin and
  toolhead_sensor_pin wiring, then run ACE_TEST_RUNOUT_SENSOR.
- Bench-testing without the printer: run the daemon in mock mode —
  acepro2-mmu --mock — and drive it with the IPC-contract test
  (tests/test_ipc_contract.py); or use the ace2-mcp MCP server (same
  protocol) to talk to the unit directly over the adapter.
