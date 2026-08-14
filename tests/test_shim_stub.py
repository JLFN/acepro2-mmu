#!/usr/bin/env python3
"""Stub-based test for the Klipper shim (klippy/ace.py).

Proves the shim loads under a minimal fake Klipper environment and that
its daemon transport works against the real acepro2-mmu binary in mock
mode: spawn -> get_status poll -> _info updated -> response callbacks
run. The command surface itself is a 1:1 port of the reference driver
(ACEPROSV08/extras/ace.py), whose 92-test suite is the behavioral spec.

Run after building the daemon:
    cargo build
    python3 tests/test_shim_stub.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "klippy"))

import ace  # noqa: E402

BIN_CANDIDATES = [
    os.environ.get("ACE2_MMU_BIN", ""),
    os.path.join(os.path.dirname(__file__), "..", "target", "debug", "acepro2-mmu"),
    os.path.join(os.path.dirname(__file__), "..", "bin", "acepro2-mmu"),
]


def find_binary():
    for path in BIN_CANDIDATES:
        if path and os.path.isfile(path) and os.access(path, os.X_OK):
            return os.path.abspath(path)
    raise SystemExit("acepro2-mmu binary not found; build it first (cargo build)")


class FakeReactor:
    NOW = "now"
    NEVER = -1

    def __init__(self):
        self.timers = {}
        self._next = 1

    def register_timer(self, callback, when):
        h = self._next
        self._next += 1
        self.timers[h] = (callback, when)
        return h

    def unregister_timer(self, handle):
        self.timers.pop(handle, None)

    def pause(self, when):
        pass

    def monotonic(self):
        return time.monotonic()

    def step(self):
        # Run each timer once with a float eventtime (writers/responses
        # refresh on next call).
        for cb, _ in list(self.timers.values()):
            cb(self.monotonic())


class FakeSensor:
    class RunoutHelper:
        filament_present = True

    def __init__(self):
        self.runout_helper = self.RunoutHelper()


class FakeEndstop:
    def query_endstop(self, print_time):
        return 1


class FakeGcode:
    def __init__(self):
        self.commands = {}
        self.messages = []

    def register_command(self, name, handler, desc=None):
        self.commands[name] = handler

    def respond_info(self, msg):
        self.messages.append(str(msg))

    def run_script_from_command(self, script):
        pass


class FakePins:
    def parse_pin(self, pin, can_pullup, is_invert):
        return {"chip_name": "mcu", "pin": pin.split(":")[-1]}

    def allow_multi_use_pin(self, name):
        pass

    def setup_pin(self, kind, pin):
        return FakeEndstop()


class FakeQueryEndstops:
    def __init__(self):
        self.registered = []

    def register_endstop(self, endstop, name):
        self.registered.append(name)


class FakeToolhead:
    def get_position(self):
        return [0, 0, 0, 0]

    def move(self, pos, speed):
        pass

    def get_last_move_time(self):
        return 0.0

    def get_status(self, eventtime):
        return {"homed_axes": True}


class FakePrinter:
    def __init__(self, reactor):
        self.reactor = reactor
        self.gcode = FakeGcode()
        self.variables = {}
        self.events = []
        self.objects = {
            "gcode": self.gcode,
            "save_variables": type("SV", (), {"allVariables": self.variables})(),
            "pins": FakePins(),
            "query_endstops": FakeQueryEndstops(),
            "toolhead": FakeToolhead(),
            "print_stats": type("PS", (), {
                "get_status": lambda self, e: {"state": "standby"}})(),
            "idle_timeout": type("IT", (), {
                "get_status": lambda self, e: {"state": "Idle"}})(),
            "gcode_move": type("GM", (), {"reset_last_position": lambda self: None})(),
            "filament_switch_sensor extruder_sensor": FakeSensor(),
            "filament_switch_sensor toolhead_sensor": FakeSensor(),
        }

    def lookup_object(self, name, default=None):
        return self.objects.get(name, default)

    def get_reactor(self):
        return self.reactor

    def register_event_handler(self, event, handler):
        self.events.append(event)

    def load_object(self, config, section):
        if section.startswith("filament_switch_sensor "):
            return FakeSensor()
        return self.objects.get(section)


class FakeConfig:
    class FileConfig:
        def __init__(self):
            self.sections = {}

        def add_section(self, name):
            self.sections.setdefault(name, {})

        def set(self, section, key, value):
            self.sections.setdefault(section, {})[key] = value

    def __init__(self, reactor, printer, values):
        self.reactor = reactor
        self.printer = printer
        self.values = values
        self.fileconfig = self.FileConfig()

    def get_printer(self):
        return self.printer

    def get_name(self):
        return "ace"

    def get(self, key, default=None):
        return self.values.get(key, default)

    def getint(self, key, default=0):
        v = self.values.get(key, default)
        return int(v) if v is not None else default

    def getboolean(self, key, default=False):
        v = self.values.get(key, default)
        if isinstance(v, str):
            return v.strip().lower() in ("1", "yes", "true", "on")
        return bool(v)

    def load_object(self, section):
        return self.printer.load_object(self, section)


def main():
    failures = []

    def check(name, cond, detail=""):
        if cond:
            print("ok   %s" % name)
        else:
            failures.append(name)
            print("FAIL %s %s" % (name, detail))

    # The shim spawns the daemon without arguments; for the stub test we
    # point binary: at a wrapper that execs the real daemon in --mock mode.
    import tempfile
    wrapper = os.path.join(tempfile.gettempdir(), "acepro2-mmu-mock-wrapper.sh")
    with open(wrapper, "w") as f:
        f.write("#!/bin/sh\nexec %s --mock\n" % find_binary())
    os.chmod(wrapper, 0o755)

    reactor = FakeReactor()
    printer = FakePrinter(reactor)
    config = FakeConfig(
        reactor, printer,
        {
            "binary": wrapper,
            "extruder_sensor_pin": "mcu:PA5",
            "toolhead_sensor_pin": "!mcu:PA6",
            "feed_speed": 80,
            "retract_speed": 80,
            "endless_spool": False,
        },
    )

    # load_config returns a BunnyAce (shim loads under Klipper).
    shim = ace.load_config(config)
    check("shim loads", isinstance(shim, ace.BunnyAce))

    # All ACE_* commands registered.
    for cmd in ("ACE_CHANGE_TOOL", "ACE_FEED", "ACE_RETRACT", "ACE_START_DRYING",
                "ACE_STOP_DRYING", "ACE_ENABLE_FEED_ASSIST", "ACE_DISABLE_FEED_ASSIST",
                "ACE_SET_SLOT", "ACE_QUERY_SLOTS", "ACE_SAVE_INVENTORY",
                "ACE_ENABLE_ENDLESS_SPOOL", "ACE_DISABLE_ENDLESS_SPOOL",
                "ACE_ENDLESS_SPOOL_STATUS", "ACE_TEST_RUNOUT_SENSOR",
                "ACE_GET_CURRENT_INDEX", "ACE_GET_TEMP", "ACE_CHANGE_SPOOL",
                "ACE_DEBUG"):
        check("command %s" % cmd, cmd in printer.gcode.commands)

    # Sensors auto-created from the two pins.
    check("extruder sensor created",
          "filament_switch_sensor extruder_sensor" in config.fileconfig.sections)
    check("toolhead sensor created",
          "filament_switch_sensor toolhead_sensor" in config.fileconfig.sections)
    check("endstops registered",
          len(printer.objects["query_endstops"].registered) == 2)

    # Ready + connect: spawns the real daemon --mock.
    shim._handle_ready()
    reactor.step()  # run the connect timer
    deadline = time.time() + 5.0
    while not shim._connected and time.time() < deadline:
        reactor.step()
        time.sleep(0.05)
    check("daemon spawned and connected", shim._connected)
    check("daemon process alive", shim._daemon is not None and shim._daemon.poll() is None)

    # Drive the writer + response timers until _info reflects a real
    # get_status result from the daemon (mock mode: 4 slots, status
    # "ready", temp 24 — the default _info has status "empty").
    deadline = time.time() + 5.0
    got_status = False
    while time.time() < deadline and not got_status:
        reactor.step()
        time.sleep(0.05)
        if (shim._info.get("slots")
                and len(shim._info["slots"]) == 4
                and shim._info["slots"][0]["status"] == "ready"):
            got_status = True
    check("get_status poll populated _info", got_status, str(shim._info)[:200])
    check("mock slot status ready", shim._info["slots"][0]["status"] == "ready",
          str(shim._info["slots"]))
    check("mock temp", shim._info.get("temp") == 24, str(shim._info.get("temp")))

    # An explicit request round-trips through the callback path.
    replies = []

    def cb(self, response):
        replies.append(response)

    shim.send_request({"method": "get_info"}, cb)
    deadline = time.time() + 5.0
    while not replies and time.time() < deadline:
        reactor.step()
        time.sleep(0.05)
    check("explicit get_info callback fired", len(replies) == 1)
    check("get_info result has version",
          replies and "result" in replies[0] and "version" in replies[0]["result"],
          str(replies)[:200])

    shim._handle_disconnect()
    check("disconnect kills daemon",
          shim._daemon.poll() is not None)

    if failures:
        print("\n%d FAILURES: %s" % (len(failures), ", ".join(failures)))
        return 1
    print("\nAll shim stub checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
