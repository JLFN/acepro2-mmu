# Tests

The project's behavioral spec was the reference Python driver's 92-test
suite (ACEPROSV08/, now removed from the deliverable per rule 14 and
kept in git history). Three test surfaces replace it in this repo:

1. Rust tests (cargo test)

   - Unit tests inside src/ace2.rs: the wire protocol (CRC, framing,
     protobuf, decoders) — 6 tests copied 1:1 from the ace2-mcp-rs
     reference port.
   - tests/ipc.rs: integration tests that spawn the built binary with
     --mock and drive the stdio JSON-lines protocol end to end
     (get_status shape, feed ack + state transition, unknown-method
     error, get_temp/get_filament_info shapes, set_dry_temp,
     get_feed_info, firmware_flash round-trip).

2. tests/test_ipc_contract.py — the IPC-contract test.

   Spawns the daemon with --mock and pins the exact v1-dict shapes
   documented in docs/COMMANDS.md section 3 (the Klipper shim,
   klippy/ace.py, is implemented against exactly this contract). Run:

       python3 tests/test_ipc_contract.py

3. tests/test_shim_stub.py — the Klipper shim under a stub environment.

   Loads klippy/ace.py with minimal fake Klipper objects (reactor,
   printer, gcode, pins, sensors), verifies all ACE_* commands are
   registered, the two filament sensors + endstops are auto-created,
   and the shim spawns the real daemon (via a --mock wrapper) and
   round-trips get_status / get_info through the callback path. Run:

       python3 tests/test_shim_stub.py

Both Python tests accept ACE2_MMU_BIN to point at a specific binary and
default to target/debug/acepro2-mmu then bin/acepro2-mmu.
