# acepro2-mmu — Complete Command Reference

This document lists every function the driver exposes. There are three
layers:

1. G-code commands (typed in the console, in macros, or by the slicer).
2. G-code macros (shortcuts defined in config/ace.cfg).
3. Driver IPC methods (the JSON methods the Klipper shim sends to the
   Rust driver daemon over stdio; also the same methods the ace2-mcp
   troubleshooting server speaks over serial directly).

The G-code command surface is the stable contract: the Rust port keeps
it 1:1 with the Python implementation it replaces.

---

## 1. G-code commands

All commands are registered by the driver when the [ace] section loads.
Errors are reported via the printer's gcode error mechanism (pause or
abort depending on context).

### ACE_CHANGE_TOOL — full toolchange
    ACE_CHANGE_TOOL TOOL=<0-3|-1>

Loads filament from slot TOOL into the toolhead (0-3), or unloads the
current filament back to the ACE (TOOL=-1). Performs the full sequence:
pre-toolchange park and heat (_ACE_PRE_TOOLCHANGE), unload the current
slot (retract to the ACE, with CUT_TIP if the filament was at the
nozzle), feed the new slot until the extruder sensor trips, seat the tip
at the nozzle using toolhead_sensor_to_nozzle, enable feed assist, then
restore (_ACE_POST_TOOLCHANGE). Persists the current slot in
save_variables (ace_current_index, ace_filament_pos). If the requested
slot is empty, runs _ACE_ON_EMPTY_ERROR and aborts. No-op (with a
message) if the requested slot is already loaded.

Examples:
    ACE_CHANGE_TOOL TOOL=0     ; load slot 0
    ACE_CHANGE_TOOL TOOL=-1    ; unload back to the ACE

### ACE_FEED — feed filament from the ACE
    ACE_FEED INDEX=<0-3> LENGTH=<mm> [SPEED=<mm/s>]

Feeds LENGTH mm from slot INDEX at SPEED mm/s (default feed_speed). This
is the raw unit move — no toolhead coordination.

Example:
    ACE_FEED INDEX=2 LENGTH=200 SPEED=50

### ACE_RETRACT — retract filament back into the ACE
    ACE_RETRACT INDEX=<0-3> LENGTH=<mm> [SPEED=<mm/s>]

Retracts LENGTH mm of filament back into slot INDEX at SPEED mm/s
(default retract_speed).

Example:
    ACE_RETRACT INDEX=1 LENGTH=100 SPEED=40

### ACE_CHANGE_SPOOL — unload a slot and retract from the tube
    ACE_CHANGE_SPOOL INDEX=<0-3>

If INDEX is the currently loaded tool, unloads it first
(ACE_CHANGE_TOOL TOOL=-1), then retracts the bowden length back into the
ACE so a spool can be swapped.

### ACE_ENABLE_FEED_ASSIST — start feed assist
    ACE_ENABLE_FEED_ASSIST INDEX=<0-3>

Arms the ACE's feed assist on slot INDEX, which pushes filament to
relieve tension while the printer's extruder pulls. Used during printing
after a toolchange (the driver re-enables it on reconnect for the saved
index).

### ACE_DISABLE_FEED_ASSIST — stop feed assist
    ACE_DISABLE_FEED_ASSIST [INDEX=<0-3>]

Stops feed assist. INDEX defaults to the currently active assist slot if
omitted.

### ACE_START_DRYING — start the dryer
    ACE_START_DRYING TEMP=<C> [DURATION=<minutes>]

Starts the ACE dryer at TEMP (must be above 0 and at most
max_dryer_temperature) for DURATION minutes (default 240). Confirms with
a response on success.

Example:
    ACE_START_DRYING TEMP=55 DURATION=240

### ACE_STOP_DRYING — stop the dryer
    ACE_STOP_DRYING

Stops the dryer. Note there is a cooldown period before the unit fully
stops.

### ACE_GET_TEMP — read internal temperatures (ACE 2 Pro only)
    ACE_GET_TEMP

Reports the six temperature/humidity floats from GET_TEMP: box 1, box 2,
PTC 1, PTC 2, environment temperature, and environment humidity.

### ACE_GET_CURRENT_INDEX — current slot
    ACE_GET_CURRENT_INDEX

Responds with -1 (nothing loaded), 0, 1, 2, or 3.

### ACE_SET_SLOT — inventory management
    ACE_SET_SLOT INDEX=<0-3> COLOR=<R,G,B> MATERIAL=<name> TEMP=<C>
    ACE_SET_SLOT INDEX=<0-3> EMPTY=1

Sets the persistent inventory entry for a slot (color as three
comma-separated decimal values, material name, print temperature), or
marks the slot empty. Saved to save_variables immediately.

Examples:
    ACE_SET_SLOT INDEX=0 COLOR=255,0,0 MATERIAL=PLA TEMP=210
    ACE_SET_SLOT INDEX=1 EMPTY=1

### ACE_QUERY_SLOTS — read inventory
    ACE_QUERY_SLOTS

Responds with the full inventory as JSON:
    [{"status":"ready","color":[255,0,0],"material":"PLA","temp":210},
     {"status":"empty","color":[0,0,0],"material":"","temp":0}, ...]

### ACE_SAVE_INVENTORY — persist inventory
    ACE_SAVE_INVENTORY

Writes the current inventory to save_variables (it is also saved
automatically on every ACE_SET_SLOT).

### ACE_ENABLE_ENDLESS_SPOOL — enable automatic runout switching
    ACE_ENABLE_ENDLESS_SPOOL

Enables endless spool mode (persisted). On runout the driver retracts
the empty slot, feeds the next available slot (round-robin from the
current one), enables feed assist, and continues printing.

### ACE_DISABLE_ENDLESS_SPOOL — disable automatic runout switching
    ACE_DISABLE_ENDLESS_SPOOL

Disables endless spool mode (persisted). Runout then pauses the print
(standard behavior).

### ACE_ENDLESS_SPOOL_STATUS — endless spool state
    ACE_ENDLESS_SPOOL_STATUS

Reports enabled/disabled state, whether a runout was detected, and
whether a switch is in progress.

### ACE_TEST_RUNOUT_SENSOR — sensor diagnostics
    ACE_TEST_RUNOUT_SENSOR

Reports the extruder sensor states (runout helper and endstop), endless
spool state, and whether a runout would currently trigger. Use when
sensors are misbehaving.

### ACE_DEBUG — raw driver method call
    ACE_DEBUG METHOD=<method> PARAMS=<json>

Sends an arbitrary driver IPC method (section 3 below) with JSON
parameters and prints the response. For diagnostics.

Example:
    ACE_DEBUG METHOD=get_status PARAMS={}

---

## 2. G-code macros (config/ace.cfg)

| Macro | What it does |
|---|---|
| T0 / T1 / T2 / T3 | Shortcut for ACE_CHANGE_TOOL TOOL=0..3 |
| TR | Unload: ACE_CHANGE_TOOL TOOL=-1 |
| CUT_TIP | Cuts the filament tip at the purge position (cutter hotend) |
| _ACE_PRE_TOOLCHANGE | Auto-run before a change: home, park, heat for purge |
| _ACE_POST_TOOLCHANGE | Auto-run after a change: lower Z, restore gcode state |
| _ACE_ON_EMPTY_ERROR | Auto-run on empty slot: report, pause if printing |

The underscore-prefixed macros are internal and called automatically by
ACE_CHANGE_TOOL; you can override them in your own config to customize
the toolchange (for example the park position X125 Y360 or the purge
temperature variable_purge_temp_min 240).

---

## 3. Driver IPC methods (Rust daemon / ace2-mcp)

These are the v1-dict methods. The Klipper shim sends them to the Rust
daemon as JSON lines:
    {"id": 1, "method": "feed_filament", "params": {"index": 0, "length": 100, "speed": 50}}
and receives:
    {"id": 1, "response": {"code": 0, "msg": ""}}
or for queries:
    {"id": 1, "response": {"result": { ... }}}

The daemon binary (acepro2-mmu) accepts --serial <path> (default:
auto-detect the CH340/CH343 adapter by-id) and --mock (run against an
in-process scripted ACE for bench-testing without hardware). stdout
carries only JSON responses; logs go to stderr. Unknown methods and
disconnected-device errors return {"code": -1, "msg": "..."}.

The same methods are what the ace2-mcp troubleshooting server executes
over serial, so a unit can be bench-tested before it is connected to the
printer.

| Method | Params | Response result |
|---|---|---|
| get_status | - | status, action, slots[], temp, humidity, feed_assist_count, dryer_status |
| get_info | - | version, boot_version, first_request |
| feed_filament | index, length, speed | code |
| unwind_filament | index, length, speed | code |
| stop_feed_filament | index | code |
| stop_unwind_filament | index | code |
| start_feed_assist | index | code |
| stop_feed_assist | index | code |
| update_speed / update_feeding_speed / update_unwinding_speed | index, speed | code |
| drying | temp, duration | code |
| drying_stop | - | code |
| set_dry_temp | temp | code |
| set_feed_check | check_len, error_len | code |
| get_temp | - | box1_temp, box2_temp, ptc1_temp, ptc2_temp, env_temp, env_humidity |
| get_filament_info | index | index, sku, type, brand, color, colors, extruder_temp, hotbed_temp, diameter, total, remainder, code, rfid |
| get_feed_info | - | [steps, length, decoder] per slot |
| firmware_flash | path, version | flashed, size, crc16, chunks, version |

firmware_flash runs the IAP update sequence (announce, 64-byte chunks
at the 0x08024000 staging base, finalize — the ACE reboots), using the
field layout verified by the hakimio OTA updater. path is a raw .bin
image on the Klipper host; version is the target version string. The
daemon stands its poll thread aside during the flash so it cannot
reconnect mid-update. Use only a known-good image; the daemon never
ships one.

Slot status strings (get_status slots[].status): ready, feeding, preload,
unwinding, assisting, empty, feed_error, rollback_error, assist_error,
preload_error, stuck, tangled, motor_error, error.

Dryer status strings: free, starting, keeping, stopping, ptc_error,
ntc_error.
