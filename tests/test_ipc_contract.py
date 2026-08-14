#!/usr/bin/env python3
"""IPC-contract test for the acepro2-mmu Rust daemon.

Spawns the built daemon binary with --mock and drives the stdio
JSON-lines protocol, pinning the shapes documented in
docs/COMMANDS.md section 3. The Klipper shim (klippy/ace.py) is
implemented against exactly this contract, so this test is the
behavioral spec the shim and the daemon must both satisfy.

Run after building:
    cargo build
    python3 tests/test_ipc_contract.py
or point ACE2_MMU_BIN at the binary explicitly.
"""

import json
import os
import subprocess
import sys
import time

BIN_CANDIDATES = [
    os.environ.get("ACE2_MMU_BIN", ""),
    os.path.join(os.path.dirname(__file__), "..", "target", "debug", "acepro2-mmu"),
    os.path.join(os.path.dirname(__file__), "..", "bin", "acepro2-mmu"),
]

POLL_SETTLE = 0.7  # seconds; the daemon caches status every 0.5 s


def find_binary():
    for path in BIN_CANDIDATES:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return os.path.abspath(path)
    raise SystemExit(
        "acepro2-mmu binary not found; build it first (cargo build) "
        "or set ACE2_MMU_BIN"
    )


class Daemon:
    def __init__(self):
        self.proc = subprocess.Popen(
            [find_binary(), "--mock"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self.next_id = 1

    def request(self, method, params=None):
        req = {"id": self.next_id, "method": method, "params": params or {}}
        self.next_id += 1
        line = json.dumps(req) + "\n"
        self.proc.stdin.write(line.encode())
        self.proc.stdin.flush()
        deadline = time.time() + 5.0
        while time.time() < deadline:
            out = self.proc.stdout.readline()
            if not out:
                raise AssertionError("daemon exited while waiting for %s" % method)
            resp = json.loads(out.decode())
            if resp.get("id") == req["id"]:
                return resp
        raise AssertionError("timed out waiting for response to %s" % method)

    def response(self, method, params=None):
        return self.request(method, params)["response"]

    def close(self):
        self.proc.kill()
        self.proc.wait()


def main():
    failures = []
    daemon = Daemon()

    def check(name, cond, detail=""):
        if cond:
            print("ok   %s" % name)
        else:
            failures.append(name)
            print("FAIL %s %s" % (name, detail))

    # Query: get_status carries a result with the documented fields.
    r = daemon.response("get_status")
    result = r["result"]
    check("get_status has result", "result" in r)
    for field in ("status", "action", "slots", "temp", "humidity",
                  "feed_assist_count", "dryer_status"):
        check("get_status field %s" % field, field in result)
    check("get_status 4 slots", len(result["slots"]) == 4)
    check("get_status slot status string", isinstance(result["slots"][0]["status"], str))

    # Query: get_info.
    info = daemon.response("get_info")["result"]
    check("get_info fields", all(k in info for k in ("version", "boot_version", "first_request")))

    # Query: get_temp floats.
    temp = daemon.response("get_temp")["result"]
    check("get_temp fields", all(k in temp for k in
                                 ("box1_temp", "box2_temp", "ptc1_temp",
                                  "ptc2_temp", "env_temp", "env_humidity")))

    # Query: get_filament_info.
    fi = daemon.response("get_filament_info", {"index": 1})["result"]
    check("get_filament_info fields", all(k in fi for k in
                                          ("index", "sku", "type", "brand", "color",
                                           "colors", "extruder_temp", "hotbed_temp",
                                           "diameter", "total", "remainder", "code", "rfid")))

    # Ack: feed returns code 0 and leaves the slot busy.
    ack = daemon.response("feed_filament", {"index": 0, "length": 100, "speed": 50})
    check("feed ack code 0", ack.get("code") == 0, str(ack))
    time.sleep(POLL_SETTLE)
    status = daemon.response("get_status")["result"]
    check("slot busy after feed", status["slots"][0]["status"] == "feeding",
          status["slots"][0]["status"])
    ack = daemon.response("stop_feed_filament", {"index": 0})
    check("stop ack code 0", ack.get("code") == 0, str(ack))
    time.sleep(POLL_SETTLE)
    status = daemon.response("get_status")["result"]
    check("slot ready after stop", status["slots"][0]["status"] == "ready",
          status["slots"][0]["status"])

    # Acks: the full motion/dryer surface returns code 0.
    for method, params in [
        ("unwind_filament", {"index": 1, "length": 50, "speed": 25}),
        ("stop_unwind_filament", {"index": 1}),
        ("start_feed_assist", {"index": 2}),
        ("stop_feed_assist", {"index": 2}),
        ("update_speed", {"index": 0, "speed": 60}),
        ("update_feeding_speed", {"index": 0, "speed": 60}),
        ("update_unwinding_speed", {"index": 0, "speed": 30}),
        ("drying", {"temp": 55, "duration": 240}),
        ("drying_stop", {}),
        ("set_dry_temp", {"temp": 50}),
        ("set_feed_check", {"check_len": 120, "error_len": 80}),
    ]:
        ack = daemon.response(method, params)
        check("ack %s" % method, ack.get("code") == 0, str(ack))

    # Query: get_feed_info returns one entry per slot with the
    # documented steps/length/decoder fields.
    feed = daemon.response("get_feed_info")["result"]
    check("get_feed_info 4 entries", len(feed) == 4, str(feed))
    for entry in feed:
        check("get_feed_info fields", all(k in entry for k in ("steps", "length", "decoder")), str(entry))

    # Firmware flash (mock): announce -> chunks -> finish updates the
    # reported version, proving the IAP sequence round-trips.
    import tempfile
    fw_path = os.path.join(tempfile.gettempdir(), "acepro2-mmu-contract-test.bin")
    with open(fw_path, "wb") as f:
        f.write(bytes((i * 7) & 0xFF for i in range(300)))
    before = daemon.response("get_info")["result"]
    check("flash: version before", before["version"] == "MOCK-1.1.31", str(before))
    flash = daemon.response("firmware_flash", {"path": fw_path, "version": "1.2.99"})
    check("flash: result flashed", flash["result"].get("flashed") is True, str(flash))
    check("flash: 5 chunks", flash["result"].get("chunks") == 5, str(flash))
    after = daemon.response("get_info")["result"]
    check("flash: version after", after["version"] == "MOCK-1.2.99", str(after))
    os.unlink(fw_path)

    # Errors: unknown method and malformed JSON.
    err = daemon.response("no_such_method")
    check("unknown method errors", err.get("code") == -1 and "unknown method" in err.get("msg", ""))
    daemon.proc.stdin.write(b"not json\n")
    daemon.proc.stdin.flush()
    out = daemon.proc.stdout.readline()
    malformed = json.loads(out.decode())
    check("malformed request errors", malformed.get("response", {}).get("code") == -1)

    daemon.close()
    if failures:
        print("\n%d FAILURES: %s" % (len(failures), ", ".join(failures)))
        return 1
    print("\nAll IPC-contract checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
