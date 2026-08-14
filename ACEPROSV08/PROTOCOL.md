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

| ID | Name                   | Purpose                                        |
|----|------------------------|------------------------------------------------|
| 0  | DISCOVER_DEVICE        | Find ACE on the bus, returns 96-bit UID        |
| 1  | ASSIGN_DEVICE_ID       | UID verification + seq counter assignment      |
| 6  | GET_STATUS             | Slots, temps, humidity, dryer, assist count    |
| 7  | GET_INFO               | Firmware version strings                       |
| 8  | FEED_OR_ROLLBACK       | Feed / retract / feed-assist / unwind-assist   |
| 9  | STOP_FEED_OR_ROLLBACK  | Cancel active feed/retract (and assist)        |
| 10 | UPDATE_SPEED           | Change speed on the active operation           |
| 11 | DRYING                 | Start drying (temp + duration); temp=0 stops   |
| 13 | GET_FILAMENT_INFO      | Cached RFID tag metadata for a slot            |
| 19 | SET_FEED_CHECK         | Encoder feed-check thresholds                  |
| 64 | GET_TEMP               | Six float temps/humidity (box, PTC, env)       |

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
