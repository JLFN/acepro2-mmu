Anycubic ACE 2 Pro Protocol
===========================

The ACE 2 Pro is the only supported model in this project. It talks a
custom framed Protocol Buffers protocol over RS485, reached through a
CH340/CH343 USB-to-RS485 adapter. The wire format below is documented
from the hakimio ACE 2 Pro firmware analysis
(https://gist.github.com/hakimio/4916ff69add458fdc51aeea76f21efb9) and
the reference implementation in hakimio/U1-Ace (branch ace2); the
protocol module is extras/ace2_protocol.py (pure data, ported 1:1).

Transport
=========

- Physical: CH340/CH343 USB-to-RS485 adapter, 230400 baud, 8N1.
- Frame: [FF AA][flags][seq_lo seq_hi][cmd][len][protobuf payload]
  [crc16_lo crc16_hi][FE]
- CRC: CRC-16/KERMIT as defined by the firmware - polynomial 0x8408
  (reflected 0x1021), init 0xFFFF, no final xor, computed over
  flags through the end of the payload. This is the same algorithm as
  the CRC-16/MCRF4XX used by the ACE 1 JSON protocol.
- Payload: Protocol Buffers proto3, package ace_com.
- flags: 0x00 for host requests, 0x80 for ACE responses.
- seq: 16-bit little-endian sequence number. After ASSIGN_DEVICE_ID the
  host's chosen seq value is stored and subsequent frames must increment
  it.

Handshake
=========

1. DISCOVER_DEVICE (cmd 0, empty payload) -> ACE replies with its 96-bit
   STM32 UID (3 x uint32, proto fields 1-3).
2. ASSIGN_DEVICE_ID (cmd 1, payload: uid1, uid2, uid3, dev_id = 1) ->
   ACE validates the UID and stores the host seq byte. Failures here are
   non-fatal: the ACE answers status requests without assignment in
   single-unit setups.

Commands
========

The analysis documents 33 commands. The driver wires the subset marked
"wired"; the rest are named in src/ace2.rs and reachable experimentally
through the ace2-mcp raw tool (their protobuf field schemas are not
published in the analysis — see the firmware update section below for
the one exception).

| ID | Hex  | Name                   | Purpose                                        | Wired |
|----|------|------------------------|------------------------------------------------|-------|
| 0  | 0x00 | DISCOVER_DEVICE        | Find ACE on the bus, returns 96-bit UID        | yes   |
| 1  | 0x01 | ASSIGN_DEVICE_ID       | UID verification + seq counter assignment      | yes   |
| 2  | 0x02 | IAP_UPGRADE            | OTA start (size + crc + version string)        | raw   |
| 3  | 0x03 | IAP_FIRMWARE           | OTA data chunk (address + bytes)               | raw   |
| 4  | 0x04 | IAP_UPGRADE_FINISH     | OTA complete; ACE verifies and reboots         | raw   |
| 5  | 0x05 | IAP_VERSION            | Query boot/app version strings                 | raw   |
| 6  | 0x06 | GET_STATUS             | Slots, temps, humidity, dryer, assist count    | yes   |
| 7  | 0x07 | GET_INFO               | Firmware version strings                       | yes   |
| 8  | 0x08 | FEED_OR_ROLLBACK       | Feed / retract / feed-assist / unwind-assist   | yes   |
| 9  | 0x09 | STOP_FEED_OR_ROLLBACK  | Cancel active feed/retract (and assist)        | yes   |
| 10 | 0x0A | UPDATE_SPEED           | Change speed on the active operation           | yes   |
| 11 | 0x0B | DRYING                 | Start drying (temp + duration); temp=0 stops   | yes   |
| 12 | 0x0C | SET_DRY_TEMP           | Dryer PID target (temp+7 C offset); no state change | yes |
| 13 | 0x0D | GET_RFID_CACHE         | Read last-cached RFID data for a slot          | yes   |
| 14 | 0x0E | SET_RFID_ENABLE        | Enable/disable RFID reading per slot           | raw   |
| 15 | 0x0F | LINEAR_KEY_CALIBRATE   | Optical slot-sensor calibration (id, type)     | raw   |
| 16 | 0x10 | GET_MATERIAL_INFO      | Read stored material name + status             | raw   |
| 17 | 0x11 | SET_SLOT_STATUS        | Write slot status byte                         | raw   |
| 18 | 0x12 | SET_MATERIAL_NAME      | Write 21-byte material name                    | raw   |
| 19 | 0x13 | SET_FEED_CHECK         | Encoder feed-check thresholds                  | yes   |
| 20 | 0x14 | SET_PRINTER_STATUS     | Notify ACE of current printer state            | raw   |
| 64 | 0x40 | GET_TEMP               | Six float temps/humidity (box, PTC, env)       | yes   |
| 65 | 0x41 | SET_DRY_POWER          | Set dryer heater power level                   | raw   |
| 66 | 0x42 | SET_VALVE              | Control valves / binary actuators              | raw   |
| 68 | 0x44 | GET_FILAMENT_INFO      | Live RFID read (test/debug; use cmd 13)        | raw   |
| 70 | 0x46 | FLASH_LED              | LED animation pattern control                  | raw   |
| 71 | 0x47 | SET_FAN                | Fan speed 0-100% (mapped to 5 levels)          | raw   |
| 72 | 0x48 | MOTOR_MOVE             | Direct motor step command                      | raw   |
| 73 | 0x49 | GET_SENSOR_STATE       | 17-channel filament sensor bitmask             | raw   |
| 75 | 0x4B | DRY_CMD                | Dry subtask control (raw PID target)           | raw   |
| 76 | 0x4C | GET_FEED_INFO          | Per-slot encoder feed diagnostics              | yes   |
| 77 | 0x4D | MOTOR_TEST             | Motor self-test command                        | raw   |
| 78 | 0x4E | GET_MOTOR_STATUS       | Motor/drive status query                       | raw   |

FEED_OR_ROLLBACK request (cmd 8): proto fields
  field 1 = slot index (0-3)
  field 2 = speed
  field 3 = length in mm (0 for assist modes)
  field 4 = mode: 0 feed, 1 rollback, 2 feed-assist, 3 unwind-assist

SET_FEED_CHECK (cmd 19): check_len (minimum encoder reading to pass) and
error_len (commanded distance at which the check fires), both 1-255.
Defaults from the stock firmware: check_len 100, error_len 90. The ACE
evaluates encoder_count >= check_len at the error_len checkpoint using a
fixed 1.2342 scale factor; lower check_len widens the slip tolerance
during buffer assist.

SET_DRY_TEMP (cmd 12): field 1 = temperature in C. The ACE sets its PID
target to temp + 7 C (headroom offset) and stores temp as the
auto-adjust setpoint. temp = 0 disables the heater. This command does
NOT change the dryer state machine — use DRYING (cmd 11) with temp 0 to
stop a running cycle.

GET_FEED_INFO (cmd 76): per-slot encoder diagnostics. Response is a
repeated FeedInfo message (field 1), each entry {steps, length,
decoder} = motor steps commanded, length commanded (mm), length
measured by the encoder (mm). The stock host firmware logs these as
"[idx] steps,length,decoder" for diagnostics; the ACE itself decides
FEED_ERROR from the encoder check, not from these numbers.

Firmware update (IAP / OTA) and dumping
=======================================

The ACE 2 Pro supports in-application firmware updates over this same
protocol (documented in the firmware analysis: gklib OtaStart /
OtaSendChunk / OtaFinish and the ACE2 MCU IAP task). The sequence:

1. IAP_UPGRADE (cmd 2): announce — UpgradeRequest {size (total image
   bytes), crc (CRC of the full image), version (target version
   string)}. 2 s timeout.
2. IAP_FIRMWARE (cmd 3): send chunks — FirmwareRequest {address (byte
   offset), firmware (chunk bytes)}, repeated until the image is fully
   sent. 2 s timeout per chunk.
3. IAP_UPGRADE_FINISH (cmd 4): finalize with an empty payload; the ACE
   verifies the written image and reboots. 5 s timeout.
4. After the reboot, poll IAP_VERSION (cmd 5) and GET_INFO (cmd 7) to
   confirm the new version is running.

The firmware image is STM32F1, loaded at 0x08008000 (~71.6 KB code
range for V1.1.31).

Dumping the firmware binary back out of the unit is NOT possible over
this protocol: no documented command reads flash contents — GET_INFO
(cmd 7) and IAP_VERSION (cmd 5) return version strings only. The
firmware image has to come from Anycubic.

Obtaining the image (verified 2026-08-14): Anycubic delivers the ACE 2
firmware as a "peripheral" OTA item (filament hub model 40001) to
bound printers over their authenticated cloud, and the printer flashes
the ACE over the bus. The Kobra S1 OTA package (.swu: encrypted ZIP
password from the cloud notification -> update_swu/setup.tar.gz ->
update_ota.tar partition images) carries an obfuscated copy inside
ac_lib.img; the raw image gklib flashes is what the printer stages
from the OTA download. Practical capture paths (per the hakimio OTA
updater): intercept the printer's OTA HTTP(S) download, or SSH into a
Kobra printer and copy the staged file. The package layout, the ZIP
password format, and the extraction are implemented in the hakimio
ace2-ota-update.py gist.

Caveat: the analysis publishes the IAP request fields at the Go-struct
level; the protobuf field numbers were confirmed by the hakimio OTA
updater (a working implementation of this sequence; UpgradeRequest
{size=1, crc=2, version=3}, FirmwareRequest {address=1, firmware=2},
64-byte chunks, staging base 0x08024000). The daemon and the ace2-mcp
server both expose the full sequence as firmware_flash. It is still
experimental: flash only a known-good image — a wrong image can leave
the unit bricked, and the daemon never ships one.

Slot states (from GET_STATUS, per-slot nested message)
======================================================

| Raw  | Meaning                                        |
|------|------------------------------------------------|
| 0x00 | READY (idle)                                   |
| 0x01 | FEEDING                                        |
| 0x02 | ROLLBACK                                       |
| 0x03 | ASSISTING                                      |
| 0x04 | ROLLBACK_ASSISTING                             |
| 0x05 | PRELOADING                                     |
| 0x06 | UPGRADING                                      |
| 0x81 | FEED_ERROR (encoder below check_len)           |
| 0x82 | ROLLBACK_ERROR                                 |
| 0x83 | ASSIST_ERROR (transient watchdog timeout)      |
| 0x84 | PRELOAD_ERROR                                  |
| 0x85 | STUCK_ERROR (jam)                              |
| 0x86 | TANGLED_ERROR                                  |
| 0x87 | MOTOR_ERROR                                    |

The driver maps these to v1-style status strings: empty, feeding,
preload, unwinding, assisting, feed_error, rollback_error, assist_error,
preload_error, stuck, tangled, motor_error, error, ready.

Dryer state machine (GET_STATUS, nested dryer message field 1)
==============================================================

0 free, 1 starting, 2 keeping, 3 stopping, 4 ptc_error, 5 ntc_error.
DRYING (cmd 11) with temp>0 starts a cycle; temp=0 stops it.

Error handling
==============

All error paths terminate in a print pause - there is no silent recovery.
Recovery: pause, resolve the physical issue, resume; or send
STOP_FEED_OR_ROLLBACK (cmd 9) then a fresh FEED_OR_ROLLBACK (cmd 8).

Troubleshooting with the ace2-mcp server
========================================

The companion MCP server (project /data/ace2-mcp-rs) speaks this
protocol directly over the serial adapter and exposes discover, get_info,
get_status, get_temp, get_filament_info, feed, retract, stop, feed_assist,
drying, set_feed_check and raw frame tools for bench-testing a unit
before or instead of installing the Klipper driver.
