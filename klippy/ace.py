# acepro2-mmu — Klipper shim for the Anycubic ACE 2 Pro
# Copyright (C) 2026  acepro2-mmu contributors
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, version 3 of the License.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
# This is the mandated Klipper binding: Klipper loads klippy/extras as
# Python, so this thin shim stays in klippy/extras and spawns the Rust
# daemon (acepro2-mmu), which owns the serial connection, the protobuf
# protocol, the poll cache and the reconnect loop. IPC is stdio JSON
# lines; the v1-dict shapes are pinned by docs/COMMANDS.md section 3
# and tests/test_ipc_contract.py. Port of ACEPROSV08/extras/ace.py
# minus the serial/protocol layer.

import json
import logging
import os
import queue
import shutil
import subprocess
import threading
import time
import traceback

# /dev/serial/by-id vendor prefixes of the CH340/CH343 USB-to-RS485
# adapters used to talk to the ACE 2 Pro (1a86 = WCH CH340/CH343,
# wch.cn = WCH with udev-friendly ID). The ACE 2 Pro is the only
# supported model: this project does not support the ACE Pro (1st gen).
ACE2_ID_PREFIXES = ('usb-1a86_', 'usb-wch.cn_')


def _find_ace2_port(by_id='/dev/serial/by-id'):
    """Return the first by-id entry that looks like an ACE 2 Pro
    USB-to-RS485 adapter, or None."""
    try:
        entries = os.listdir(by_id)
    except OSError:
        return None
    for name in sorted(entries):
        if name.startswith(ACE2_ID_PREFIXES):
            return os.path.join(by_id, name)
    return None


def _default_status_callback(self, response):
    """Plain (self, response) callback used for the get_status poll."""
    if response is not None and 'result' in response:
        self._info = response['result']


class BunnyAce:
    def __init__(self, config):
        self._connected = False
        self._daemon = None
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.gcode = self.printer.lookup_object('gcode')
        self._name = config.get_name()
        if self._name.startswith('ace '):
            self._name = self._name[4:]
        self.variables = self.printer.lookup_object('save_variables').allVariables

        # ACE 2 Pro only: the unit is reached over a CH340/CH343
        # USB-to-RS485 adapter at 230400 baud; the Rust daemon owns the
        # serial side. serial is only passed through for diagnostics /
        # explicit pinning (the daemon auto-detects by-id).
        self.serial_name = config.get('serial', None) or _find_ace2_port() or 'auto'
        self.baud = 230400
        logging.info('ACE: ACE 2 Pro daemon target %s @ %d baud',
                     self.serial_name, self.baud)
        self.binary = config.get('binary', 'acepro2-mmu')

        extruder_sensor_pin = config.get('extruder_sensor_pin', None)
        toolhead_sensor_pin = config.get('toolhead_sensor_pin', None)
        self.feed_speed = config.getint('feed_speed', 50)
        self.retract_speed = config.getint('retract_speed', 50)
        self.toolchange_retract_length = config.getint('toolchange_retract_length', 150)
        self.toolchange_load_length = config.getint('toolchange_load_length', 630)
        self.toolhead_sensor_to_nozzle_length = config.getint('toolhead_sensor_to_nozzle', 0)
        self.bowden_tube_length = config.getint('bowden_tube_length', 1000)

        self.max_dryer_temperature = config.getint('max_dryer_temperature', 55)

        # Endless spool configuration - load from persistent variables if available
        saved_endless_spool_enabled = self.variables.get('ace_endless_spool_enabled', False)

        self.endless_spool_enabled = config.getboolean('endless_spool', saved_endless_spool_enabled)
        self.endless_spool_in_progress = False
        self.endless_spool_runout_detected = False

        # Park-to-toolhead hit count is hardcoded (matches the reference
        # driver; park_hit_count is NOT a config option - Klipper errors
        # on unread [ace] options).
        self.park_hit_count = 5
        self._feed_assist_index = -1
        self.feed_check_len = config.getint('feed_check_len', 100)
        self.feed_check_error_len = config.getint('feed_check_error_len', 90)
        self._last_assist_count = 0
        self._assist_hit_count = 0
        self._park_in_progress = False
        self._park_is_toolchange = False
        self._park_previous_tool = -1
        self._park_index = -1
        self.endstops = {}

        # Default data to prevent exceptions
        self._info = {
            'status': 'ready',
            'dryer': {
                'status': 'stop',
                'target_temp': 0,
                'duration': 0,
                'remain_time': 0
            },
            'temp': 0,
            'enable_rfid': 1,
            'fan_speed': 7000,
            'feed_assist_count': 0,
            'cont_assist_time': 0.0,
            'slots': [
                {'index': 0, 'status': 'empty', 'sku': '', 'type': '', 'color': [0, 0, 0]},
                {'index': 1, 'status': 'empty', 'sku': '', 'type': '', 'color': [0, 0, 0]},
                {'index': 2, 'status': 'empty', 'sku': '', 'type': '', 'color': [0, 0, 0]},
                {'index': 3, 'status': 'empty', 'sku': '', 'type': '', 'color': [0, 0, 0]},
            ]
        }

        # Add inventory for 4 slots - load from persistent variables if available
        saved_inventory = self.variables.get('ace_inventory', None)
        if saved_inventory:
            self.inventory = saved_inventory
        else:
            self.inventory = [
                {"status": "empty", "color": [0, 0, 0], "material": "", "temp": 0} for _ in range(4)
            ]

        self._create_mmu_sensor(config, extruder_sensor_pin, "extruder_sensor")
        self._create_mmu_sensor(config, toolhead_sensor_pin, "toolhead_sensor")
        self.printer.register_event_handler('klippy:ready', self._handle_ready)
        self.printer.register_event_handler('klippy:disconnect', self._handle_disconnect)

        # Register inventory commands
        self.gcode.register_command(
            'ACE_SET_SLOT', self.cmd_ACE_SET_SLOT,
            desc="Set slot inventory: INDEX= COLOR= MATERIAL= TEMP= | Set status to empty with EMPTY=1"
        )
        self.gcode.register_command(
            'ACE_QUERY_SLOTS', self.cmd_ACE_QUERY_SLOTS,
            desc="Query all slot inventory as JSON"
        )
        self.gcode.register_command(
            'ACE_DEBUG', self.cmd_ACE_DEBUG,
            desc='self.cmd_ACE_DEBUG_help')
        self.gcode.register_command(
            'ACE_START_DRYING', self.cmd_ACE_START_DRYING,
            desc=self.cmd_ACE_START_DRYING_help)
        self.gcode.register_command(
            'ACE_STOP_DRYING', self.cmd_ACE_STOP_DRYING,
            desc=self.cmd_ACE_STOP_DRYING_help)
        self.gcode.register_command(
            'ACE_ENABLE_FEED_ASSIST', self.cmd_ACE_ENABLE_FEED_ASSIST,
            desc=self.cmd_ACE_ENABLE_FEED_ASSIST_help)
        self.gcode.register_command(
            'ACE_DISABLE_FEED_ASSIST', self.cmd_ACE_DISABLE_FEED_ASSIST,
            desc=self.cmd_ACE_DISABLE_FEED_ASSIST_help)
        self.gcode.register_command(
            'ACE_CHANGE_TOOL', self.cmd_ACE_CHANGE_TOOL,
            desc=self.cmd_ACE_CHANGE_TOOL_help)
        self.gcode.register_command(
            'ACE_FEED', self.cmd_ACE_FEED,
            desc=self.cmd_ACE_FEED_help)
        self.gcode.register_command(
            'ACE_RETRACT', self.cmd_ACE_RETRACT,
            desc=self.cmd_ACE_RETRACT_help)
        self.gcode.register_command(
            'ACE_GET_CURRENT_INDEX', self.cmd_ACE_GET_CURRENT_INDEX,
            desc=self.cmd_ACE_GET_CURRENT_INDEX_help)
        self.gcode.register_command(
            'ACE_CHANGE_SPOOL', self.cmd_ACE_CHANGE_SPOOL,
            desc=self.cmd_ACE_CHANGE_SPOOL_help)
        self.gcode.register_command(
            'ACE_SAVE_INVENTORY', self.cmd_ACE_SAVE_INVENTORY,
            desc=self.cmd_ACE_SAVE_INVENTORY_help)
        self.gcode.register_command(
            'ACE_ENABLE_ENDLESS_SPOOL', self.cmd_ACE_ENABLE_ENDLESS_SPOOL,
            desc=self.cmd_ACE_ENABLE_ENDLESS_SPOOL_help)
        self.gcode.register_command(
            'ACE_DISABLE_ENDLESS_SPOOL', self.cmd_ACE_DISABLE_ENDLESS_SPOOL,
            desc=self.cmd_ACE_DISABLE_ENDLESS_SPOOL_help)
        self.gcode.register_command(
            'ACE_ENDLESS_SPOOL_STATUS', self.cmd_ACE_ENDLESS_SPOOL_STATUS,
            desc=self.cmd_ACE_ENDLESS_SPOOL_STATUS_help)
        self.gcode.register_command(
            'ACE_TEST_RUNOUT_SENSOR', self.cmd_ACE_TEST_RUNOUT_SENSOR,
            desc=self.cmd_ACE_TEST_RUNOUT_SENSOR_help)
        self.gcode.register_command(
            'ACE_GET_TEMP', self.cmd_ACE_GET_TEMP,
            desc=self.cmd_ACE_GET_TEMP_help)

    # ---- daemon transport ---------------------------------------------------

    def _start_daemon(self):
        """Spawn the Rust daemon (or find it on PATH) and start the
        reader thread. Returns True on success."""
        binary = self.binary
        if not os.path.isabs(binary):
            found = shutil.which(binary)
            if found is None:
                logging.info("ACE: daemon binary '%s' not on PATH", binary)
                return False
            binary = found
        try:
            self._daemon = subprocess.Popen(
                [binary],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=1,
                text=True,
            )
        except Exception as e:
            logging.info("ACE: failed to start daemon: %s", e)
            self._daemon = None
            return False
        self._incoming = queue.Queue()
        self._pending = {}
        self._seq = 0
        self._writer_lock = threading.Lock()
        self._reader_thread = threading.Thread(
            target=self._reader_loop, args=(), daemon=True)
        self._reader_thread.start()
        self._connected = True
        logging.info("ACE: daemon started (%s)", binary)
        return True

    def _reader_loop(self):
        """Reader thread: parse daemon stdout lines and enqueue responses.
        It never touches Klipper APIs; the reactor timer dispatches."""
        try:
            for line in self._daemon.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                self._incoming.put(msg)
        except Exception as e:
            logging.info("ACE: daemon reader ended: %s", e)
        self._daemon_ended()

    def _daemon_ended(self):
        """The daemon process is gone. Drop pending callbacks, mark
        disconnected, and schedule a restart (the daemon itself
        reconnects to the ACE, so this is just process-level restart)."""
        self._connected = False
        self._pending = {}
        self.gcode.respond_info("ACE: daemon exited; reconnecting")
        self.reactor.register_timer(self._connect, self.reactor.NOW)

    def _connect(self, eventtime):
        if self._connected:
            return self.reactor.NEVER
        if self._daemon is not None and self._daemon.poll() is None:
            # Process alive but reader ended (should not happen); wait.
            return eventtime + 1.
        if self._start_daemon():
            self.send_request(
                request={'method': 'set_feed_check',
                         'params': {'check_len': self.feed_check_len,
                                    'error_len': self.feed_check_error_len}},
                callback=None)
            self.send_request(request={'method': 'get_info'},
                              callback=lambda self, response: self.gcode.respond_info(str(response)))
            # Re-enable feed assist for the saved index on reconnect.
            ace_current_index = self.variables.get('ace_current_index', -1)
            if ace_current_index != -1:
                self.gcode.respond_info(
                    'ACE: Re-enabling feed assist on reconnect for index %d'
                    % ace_current_index)
                self._enable_feed_assist(ace_current_index)
            self.writer_timer = self.reactor.register_timer(self._writer, self.reactor.NOW)
            self.response_timer = self.reactor.register_timer(self._process_responses, self.reactor.NOW)
            return self.reactor.NEVER
        return eventtime + 1.

    def _process_responses(self, eventtime):
        """Drain the incoming response queue on the reactor thread and
        invoke the matching callbacks (thread-safe dispatch)."""
        while True:
            try:
                msg = self._incoming.get_nowait()
            except queue.Empty:
                break
            callback = self._pending.pop(msg.get('id'), None)
            if callback is None:
                continue
            response = msg.get('response')
            try:
                if callback:
                    callback(self, response)
            except Exception as e:
                logging.error('ACE: callback error: %s\n%s', e, traceback.format_exc())
        return eventtime + 0.05

    def _writer(self, eventtime):
        try:
            if not self._connected or self._daemon is None:
                return eventtime + 0.5
            if not self._queue.empty():
                task = self._queue.get()
                if task is not None:
                    req, cb = task
                    self._send_request(req, cb)
            else:
                self._send_request(
                    {'method': 'get_status'}, _default_status_callback)
        except Exception as e:
            logging.info('ACE: Write error ' + str(e))
        return eventtime + 0.5

    def _send_request(self, request, callback):
        """Write one v1-style request as a JSON line to the daemon."""
        if not self._connected or self._daemon is None:
            return
        self._seq = (self._seq % 0xFFFFFFFE) + 1
        req_id = self._seq
        line = json.dumps({"id": req_id, "method": request.get('method'),
                           "params": request.get('params') or {}})
        with self._writer_lock:
            try:
                self._daemon.stdin.write(line + "\n")
                self._daemon.stdin.flush()
            except Exception as e:
                logging.error("ACE: daemon write failed, restarting: %s", str(e))
                self._daemon.kill()
                self._daemon_ended()
                return
        if callback is not None:
            self._pending[req_id] = callback

    def _handle_ready(self):
        self.toolhead = self.printer.lookup_object('toolhead')
        self._queue = queue.Queue()
        self._main_queue = queue.Queue()
        self.connect_timer = self.reactor.register_timer(self._connect, self.reactor.NOW)
        # Start endless spool monitoring timer
        if hasattr(self, 'endless_spool_enabled'):
            self.endless_spool_timer = self.reactor.register_timer(
                self._endless_spool_monitor, self.reactor.NOW)
            self.printer.register_event_handler('toolhead:move', self._on_toolhead_move)

    def _handle_disconnect(self):
        if self._daemon is not None:
            try:
                self._daemon.kill()
                self._daemon.wait(timeout=2)
            except Exception:
                pass
        self._connected = False
        if hasattr(self, 'writer_timer'):
            self.reactor.unregister_timer(self.writer_timer)
        if hasattr(self, 'response_timer'):
            self.reactor.unregister_timer(self.response_timer)
        if hasattr(self, 'endless_spool_timer'):
            self.reactor.unregister_timer(self.endless_spool_timer)
        self._queue = None
        self._main_queue = None

    def dwell(self, delay=1.):
        currTs = self.reactor.monotonic()
        self.reactor.pause(currTs + delay)

    def send_request(self, request, callback):
        self._info['status'] = 'busy'
        self._queue.put([request, callback])

    def wait_ace_ready(self):
        while self._info['status'] != 'ready':
            currTs = self.reactor.monotonic()
            self.reactor.pause(currTs + .5)

    def _extruder_move(self, length, speed):
        pos = self.toolhead.get_position()
        pos[3] += length
        self.toolhead.move(pos, speed)
        return pos[3]

    def _endless_spool_monitor(self, eventtime):
        """Monitor for runout detection during printing"""
        if not self.endless_spool_enabled or self._park_in_progress or self.endless_spool_in_progress:
            return eventtime + 0.1

        current_tool = self.variables.get('ace_current_index', -1)
        if current_tool == -1:
            return eventtime + 0.1

        try:
            toolhead = self.printer.lookup_object('toolhead')
            print_stats = self.printer.lookup_object('print_stats', None)

            is_printing = False
            if hasattr(toolhead, 'get_status'):
                toolhead_status = toolhead.get_status(eventtime)
                if 'homed_axes' in toolhead_status and toolhead_status['homed_axes']:
                    is_printing = True
            if print_stats:
                stats = print_stats.get_status(eventtime)
                if stats.get('state') in ['printing']:
                    is_printing = True
            try:
                printer_idle = self.printer.lookup_object('idle_timeout')
                idle_state = printer_idle.get_status(eventtime)['state']
                if idle_state in ['Printing', 'Ready']:
                    is_printing = True
            except Exception:
                is_printing = True

            if current_tool >= 0:
                self._endless_spool_runout_handler()

            if is_printing:
                return eventtime + 0.05
            return eventtime + 0.2
        except Exception as e:
            logging.info('ACE: Endless spool monitor error: %s', str(e))
            return eventtime + 0.1

    def _on_toolhead_move(self, print_time, newpos, oldpos):
        pass

    def _create_mmu_sensor(self, config, pin, name):
        section = "filament_switch_sensor %s" % name
        config.fileconfig.add_section(section)
        config.fileconfig.set(section, "switch_pin", pin)
        config.fileconfig.set(section, "pause_on_runout", "False")
        fs = self.printer.load_object(config, section)

        ppins = self.printer.lookup_object('pins')
        pin_params = ppins.parse_pin(pin, True, True)
        share_name = "%s:%s" % (pin_params['chip_name'], pin_params['pin'])
        ppins.allow_multi_use_pin(share_name)
        mcu_endstop = ppins.setup_pin('endstop', pin)

        query_endstops = self.printer.load_object(config, "query_endstops")
        query_endstops.register_endstop(mcu_endstop, share_name)
        self.endstops[name] = mcu_endstop

    def _check_endstop_state(self, name):
        print_time = self.toolhead.get_last_move_time()
        return bool(self.endstops[name].query_endstop(print_time))

    cmd_ACE_START_DRYING_help = 'Starts ACE Pro dryer'

    def cmd_ACE_START_DRYING(self, gcmd):
        temperature = gcmd.get_int('TEMP')
        duration = gcmd.get_int('DURATION', 240)

        if duration <= 0:
            raise gcmd.error('Wrong duration')
        if temperature <= 0 or temperature > self.max_dryer_temperature:
            raise gcmd.error('Wrong temperature')

        def callback(self, response):
            if 'code' in response and response['code'] != 0:
                raise gcmd.error("ACE Error: " + response['msg'])
            self.gcode.respond_info('Started ACE drying')

        self.send_request(
            request={"method": "drying",
                     "params": {"temp": temperature, "fan_speed": 7000, "duration": duration}},
            callback=callback)

    cmd_ACE_STOP_DRYING_help = 'Stops ACE Pro dryer'

    def cmd_ACE_STOP_DRYING(self, gcmd):
        def callback(self, response):
            if 'code' in response and response['code'] != 0:
                raise gcmd.error("ACE Error: " + response['msg'])
            self.gcode.respond_info('Stopped ACE drying')

        self.send_request(request={"method": "drying_stop"}, callback=callback)

    def _enable_feed_assist(self, index):
        def callback(self, response):
            if 'code' in response and response['code'] != 0:
                raise ValueError("ACE Error: " + response['msg'])
            self._feed_assist_index = index
            self.gcode.respond_info(str(response))

        self.send_request(request={"method": "start_feed_assist", "params": {"index": index}}, callback=callback)
        self.dwell(delay=0.7)

    cmd_ACE_ENABLE_FEED_ASSIST_help = 'Enables ACE feed assist'

    def cmd_ACE_ENABLE_FEED_ASSIST(self, gcmd):
        index = gcmd.get_int('INDEX')
        if index < 0 or index >= 4:
            raise gcmd.error('Wrong index')
        self._enable_feed_assist(index)

    def _disable_feed_assist(self, index):
        def callback(self, response):
            if 'code' in response and response['code'] != 0:
                raise ValueError("ACE Error: " + response['msg'])
            self._feed_assist_index = -1
            self.gcode.respond_info('Disabled ACE feed assist')

        self.send_request(request={"method": "stop_feed_assist", "params": {"index": index}}, callback=callback)
        self.dwell(0.3)

    cmd_ACE_DISABLE_FEED_ASSIST_help = 'Disables ACE feed assist'

    def cmd_ACE_DISABLE_FEED_ASSIST(self, gcmd):
        if self._feed_assist_index != -1:
            index = gcmd.get_int('INDEX', self._feed_assist_index)
        else:
            index = gcmd.get_int('INDEX')
        if index < 0 or index >= 4:
            raise gcmd.error('Wrong index')
        self._disable_feed_assist(index)

    def _feed(self, index, length, speed):
        def callback(self, response):
            if 'code' in response and response['code'] != 0:
                raise ValueError("ACE Error: " + response['msg'])

        self.send_request(
            request={"method": "feed_filament",
                     "params": {"index": index, "length": length, "speed": speed}},
            callback=callback)
        self.dwell(delay=(length / speed) + 0.1)

    cmd_ACE_FEED_help = 'Feeds filament from ACE'

    def cmd_ACE_FEED(self, gcmd):
        index = gcmd.get_int('INDEX')
        length = gcmd.get_int('LENGTH')
        speed = gcmd.get_int('SPEED', self.feed_speed)

        if index < 0 or index >= 4:
            raise gcmd.error('Wrong index')
        if length <= 0:
            raise gcmd.error('Wrong length')
        if speed <= 0:
            raise gcmd.error('Wrong speed')

        self._feed(index, length, speed)

    def _retract(self, index, length, speed):
        def callback(self, response):
            if 'code' in response and response['code'] != 0:
                raise ValueError("ACE Error: " + response['msg'])

        self.send_request(
            request={"method": "unwind_filament",
                     "params": {"index": index, "length": length, "speed": speed}},
            callback=callback)
        self.dwell(delay=(length / speed) + 0.1)

    cmd_ACE_RETRACT_help = 'Retracts filament back to ACE'

    def cmd_ACE_RETRACT(self, gcmd):
        index = gcmd.get_int('INDEX')
        length = gcmd.get_int('LENGTH')
        speed = gcmd.get_int('SPEED', self.retract_speed)

        if index < 0 or index >= 4:
            raise gcmd.error('Wrong index')
        if length <= 0:
            raise gcmd.error('Wrong length')
        if speed <= 0:
            raise gcmd.error('Wrong speed')

        self._retract(index, length, speed)

    def _park_to_toolhead(self, tool):
        sensor_extruder = self.printer.lookup_object("filament_switch_sensor extruder_sensor", None)

        self.wait_ace_ready()

        self._feed(tool, self.toolchange_load_length, self.retract_speed)
        self.variables['ace_filament_pos'] = "bowden"

        self.wait_ace_ready()

        self._enable_feed_assist(tool)

        while not bool(sensor_extruder.runout_helper.filament_present):
            self.dwell(delay=0.1)

        if not bool(sensor_extruder.runout_helper.filament_present):
            raise ValueError("Filament stuck " + str(bool(sensor_extruder.runout_helper.filament_present)))
        else:
            self.variables['ace_filament_pos'] = "spliter"

        while not self._check_endstop_state('toolhead_sensor'):
            self._extruder_move(1, 5)
            self.dwell(delay=0.01)

        self.variables['ace_filament_pos'] = "toolhead"

        self._extruder_move(self.toolhead_sensor_to_nozzle_length, 5)
        self.variables['ace_filament_pos'] = "nozzle"

    cmd_ACE_CHANGE_TOOL_help = 'Changes tool'

    def cmd_ACE_CHANGE_TOOL(self, gcmd):
        tool = gcmd.get_int('TOOL')
        sensor_extruder = self.printer.lookup_object("filament_switch_sensor extruder_sensor", None)

        if tool < -1 or tool >= 4:
            raise gcmd.error('Wrong tool')

        was = self.variables.get('ace_current_index', -1)
        if was == tool:
            gcmd.respond_info('ACE: Not changing tool, current index already ' + str(tool))
            self._enable_feed_assist(tool)
            return

        if tool != -1:
            status = self._info['slots'][tool]['status']
            if status != 'ready':
                self.gcode.run_script_from_command('_ACE_ON_EMPTY_ERROR INDEX=' + str(tool))
                return

        # Temporarily disable endless spool during manual toolchange
        endless_spool_was_enabled = self.endless_spool_enabled
        if endless_spool_was_enabled:
            self.endless_spool_enabled = False
            self.endless_spool_runout_detected = False
        self._park_in_progress = True
        self.gcode.run_script_from_command('_ACE_PRE_TOOLCHANGE FROM=' + str(was) + ' TO=' + str(tool))

        logging.info('ACE: Toolchange ' + str(was) + ' => ' + str(tool))
        if was != -1:
            self._disable_feed_assist(was)
            self.wait_ace_ready()
            if self.variables.get('ace_filament_pos', "spliter") == "nozzle":
                self.gcode.run_script_from_command('CUT_TIP')
                self.variables['ace_filament_pos'] = "toolhead"

            if self.variables.get('ace_filament_pos', "spliter") == "toolhead":
                while bool(sensor_extruder.runout_helper.filament_present):
                    self._extruder_move(-50, 10)
                    self._retract(was, 100, self.retract_speed)
                    self.wait_ace_ready()
                self.variables['ace_filament_pos'] = "bowden"

            self.wait_ace_ready()

            self._retract(was, self.toolchange_retract_length, self.retract_speed)
            self.wait_ace_ready()
            self.variables['ace_filament_pos'] = "spliter"

            if tool != -1:
                self._park_to_toolhead(tool)
        else:
            self._park_to_toolhead(tool)

        gcode_move = self.printer.lookup_object('gcode_move')
        gcode_move.reset_last_position()

        self.gcode.run_script_from_command('_ACE_POST_TOOLCHANGE FROM=' + str(was) + ' TO=' + str(tool))
        self.variables['ace_current_index'] = tool
        gcode_move.reset_last_position()
        # Force save to disk
        self.gcode.run_script_from_command('SAVE_VARIABLE VARIABLE=ace_current_index VALUE=' + str(tool))
        self.gcode.run_script_from_command(
            'SAVE_VARIABLE VARIABLE=ace_filament_pos VALUE="%s"'
            % self.variables['ace_filament_pos'])
        self._park_in_progress = False

        # Re-enable endless spool if it was enabled before
        if endless_spool_was_enabled:
            self.endless_spool_enabled = True

        gcmd.respond_info("Tool %d load" % tool)

    def _find_next_available_slot(self, current_slot):
        """Find the next available slot with filament for endless spool"""
        for i in range(4):
            next_slot = (current_slot + 1 + i) % 4
            if next_slot != current_slot:
                if (self.inventory[next_slot]["status"] == "ready" and
                        self._info['slots'][next_slot]['status'] == 'ready'):
                    return next_slot
        return -1

    def _endless_spool_runout_handler(self):
        """Handle runout detection for endless spool"""
        if not self.endless_spool_enabled or self.endless_spool_in_progress:
            return

        current_tool = self.variables.get('ace_current_index', -1)
        if current_tool == -1:
            return

        try:
            sensor_extruder = self.printer.lookup_object("filament_switch_sensor extruder_sensor", None)
            if sensor_extruder:
                runout_helper_present = bool(sensor_extruder.runout_helper.filament_present)
                endstop_triggered = self._check_endstop_state('extruder_sensor')

                if not runout_helper_present or not endstop_triggered:
                    if not self.endless_spool_runout_detected:
                        self.endless_spool_runout_detected = True
                        self.gcode.respond_info("ACE: Endless spool runout detected, switching immediately")
                        logging.info("ACE: Runout detected - runout_helper=%s, endstop=%s",
                                     runout_helper_present, endstop_triggered)
                        self._execute_endless_spool_change()
        except Exception as e:
            logging.info('ACE: Runout detection error: %s', str(e))

    def _execute_endless_spool_change(self):
        """Execute the endless spool toolchange - simplified for extruder sensor only"""
        if self.endless_spool_in_progress:
            return

        current_tool = self.variables.get('ace_current_index', -1)
        next_tool = self._find_next_available_slot(current_tool)

        if next_tool == -1:
            self.gcode.respond_info("ACE: No available slots for endless spool, pausing print")
            self.gcode.run_script_from_command('PAUSE')
            self.endless_spool_runout_detected = False
            return

        self.endless_spool_in_progress = True
        self.endless_spool_runout_detected = False

        self.gcode.respond_info("ACE: Endless spool changing from slot %d to slot %d"
                                % (current_tool, next_tool))

        # Mark current slot as empty in inventory
        if current_tool >= 0:
            self.inventory[current_tool] = {"status": "empty", "color": [0, 0, 0], "material": "", "temp": 0}
            self.variables['ace_inventory'] = self.inventory
            self.gcode.run_script_from_command(
                "SAVE_VARIABLE VARIABLE=ace_inventory VALUE='%s'" % json.dumps(self.inventory))

        try:
            # Step 1: Disable feed assist on empty slot
            if current_tool != -1:
                self._disable_feed_assist(current_tool)
                self.wait_ace_ready()

            # Step 2: Feed filament from next slot until it reaches extruder sensor
            sensor_extruder = self.printer.lookup_object("filament_switch_sensor extruder_sensor", None)

            self._feed(next_tool, self.toolchange_load_length, self.retract_speed)
            self.wait_ace_ready()

            while not bool(sensor_extruder.runout_helper.filament_present):
                self.dwell(delay=0.1)

            if not bool(sensor_extruder.runout_helper.filament_present):
                raise ValueError("Filament stuck during endless spool change")

            # Step 3: Enable feed assist for new slot
            self._enable_feed_assist(next_tool)

            # Step 4: Update current index and save state
            self.variables['ace_current_index'] = next_tool
            self.gcode.run_script_from_command('SAVE_VARIABLE VARIABLE=ace_current_index VALUE=' + str(next_tool))

            self.endless_spool_in_progress = False

            self.gcode.respond_info("ACE: Endless spool completed, now using slot %d" % next_tool)

        except Exception as e:
            self.gcode.respond_info("ACE: Endless spool change failed: %s" % str(e))
            self.gcode.run_script_from_command('PAUSE')
            self.endless_spool_in_progress = False

    cmd_ACE_ENABLE_ENDLESS_SPOOL_help = 'Enable endless spool feature'

    def cmd_ACE_ENABLE_ENDLESS_SPOOL(self, gcmd):
        self.endless_spool_enabled = True
        self.variables['ace_endless_spool_enabled'] = True
        self.gcode.run_script_from_command('SAVE_VARIABLE VARIABLE=ace_endless_spool_enabled VALUE=True')
        gcmd.respond_info("ACE: Endless spool enabled (immediate switching on runout, saved to persistent variables)")

    cmd_ACE_DISABLE_ENDLESS_SPOOL_help = 'Disable endless spool feature'

    def cmd_ACE_DISABLE_ENDLESS_SPOOL(self, gcmd):
        self.endless_spool_enabled = False
        self.endless_spool_runout_detected = False
        self.endless_spool_in_progress = False
        self.variables['ace_endless_spool_enabled'] = False
        self.gcode.run_script_from_command('SAVE_VARIABLE VARIABLE=ace_endless_spool_enabled VALUE=False')
        gcmd.respond_info("ACE: Endless spool disabled (saved to persistent variables)")

    cmd_ACE_ENDLESS_SPOOL_STATUS_help = 'Show endless spool status'

    def cmd_ACE_ENDLESS_SPOOL_STATUS(self, gcmd):
        status = self.get_status()['endless_spool']
        saved_enabled = self.variables.get('ace_endless_spool_enabled', False)

        gcmd.respond_info("ACE: Endless spool status:")
        gcmd.respond_info("  - Currently enabled: %s" % status['enabled'])
        gcmd.respond_info("  - Saved enabled: %s" % saved_enabled)
        gcmd.respond_info("  - Mode: Immediate switching on runout detection")

        if status['enabled']:
            gcmd.respond_info("  - Runout detected: %s" % status['runout_detected'])
            gcmd.respond_info("  - In progress: %s" % status['in_progress'])

    def cmd_ACE_DEBUG(self, gcmd):
        method = gcmd.get('METHOD')
        params = gcmd.get('PARAMS', '{}')

        try:
            def callback(self, response):
                self.gcode.respond_info(str(response))

            self.send_request(request={"method": method, "params": json.loads(params)}, callback=callback)
        except Exception as e:
            self.gcode.respond_info('Error: ' + str(e))

    def get_status(self, eventtime=None):
        status = self._info.copy()
        status['endless_spool'] = {
            'enabled': self.endless_spool_enabled,
            'runout_detected': self.endless_spool_runout_detected,
            'in_progress': self.endless_spool_in_progress
        }
        return status

    def cmd_ACE_SET_SLOT(self, gcmd):
        idx = gcmd.get_int('INDEX')
        if idx < 0 or idx >= 4:
            raise gcmd.error('Invalid slot index')
        if gcmd.get_int('EMPTY', 0):
            self.inventory[idx] = {"status": "empty", "color": [0, 0, 0], "material": "", "temp": 0}
            self.variables['ace_inventory'] = self.inventory
            self.gcode.run_script_from_command(
                "SAVE_VARIABLE VARIABLE=ace_inventory VALUE='%s'" % json.dumps(self.inventory))
            gcmd.respond_info("Slot %d set to empty" % idx)
            return
        color_str = gcmd.get('COLOR', None)
        material = gcmd.get('MATERIAL', "")
        temp = gcmd.get_int('TEMP', 0)
        if not color_str or not material or temp <= 0:
            raise gcmd.error('COLOR, MATERIAL, and TEMP must be set unless EMPTY=1')
        color = [int(x) for x in color_str.split(',')]
        if len(color) != 3:
            raise gcmd.error('COLOR must be R,G,B')
        self.inventory[idx] = {
            "status": "ready",
            "color": color,
            "material": material,
            "temp": temp
        }
        self.variables['ace_inventory'] = self.inventory
        self.gcode.run_script_from_command(
            "SAVE_VARIABLE VARIABLE=ace_inventory VALUE='%s'" % json.dumps(self.inventory))
        gcmd.respond_info("Slot %d set: color=%s, material=%s, temp=%d"
                          % (idx, color, material, temp))

    def cmd_ACE_QUERY_SLOTS(self, gcmd):
        gcmd.respond_info(json.dumps(self.inventory))

    cmd_ACE_SAVE_INVENTORY_help = 'Manually save current inventory to persistent storage'

    def cmd_ACE_SAVE_INVENTORY(self, gcmd):
        self.variables['ace_inventory'] = self.inventory
        self.gcode.run_script_from_command(
            "SAVE_VARIABLE VARIABLE=ace_inventory VALUE='%s'" % json.dumps(self.inventory))
        gcmd.respond_info("ACE: Inventory saved to persistent storage")

    cmd_ACE_TEST_RUNOUT_SENSOR_help = 'Test and display runout sensor states'

    def cmd_ACE_TEST_RUNOUT_SENSOR(self, gcmd):
        try:
            sensor_extruder = self.printer.lookup_object("filament_switch_sensor extruder_sensor", None)
            if sensor_extruder:
                runout_helper_present = bool(sensor_extruder.runout_helper.filament_present)
                endstop_triggered = self._check_endstop_state('extruder_sensor')

                gcmd.respond_info("ACE: Extruder sensor states:")
                gcmd.respond_info("  - Runout helper filament present: %s" % runout_helper_present)
                gcmd.respond_info("  - Endstop triggered: %s" % endstop_triggered)
                gcmd.respond_info("  - Endless spool enabled: %s" % self.endless_spool_enabled)
                gcmd.respond_info("  - Current tool: %s" % self.variables.get('ace_current_index', -1))
                gcmd.respond_info("  - Runout detected: %s" % self.endless_spool_runout_detected)

                would_trigger = not runout_helper_present or not endstop_triggered
                gcmd.respond_info("  - Would trigger runout: %s" % would_trigger)
            else:
                gcmd.respond_info("ACE: Extruder sensor not found")
        except Exception as e:
            gcmd.respond_info("ACE: Error testing sensor: %s" % str(e))

    cmd_ACE_GET_CURRENT_INDEX_help = 'Get the currently loaded slot index'

    def cmd_ACE_GET_CURRENT_INDEX(self, gcmd):
        current_index = self.variables.get('ace_current_index', -1)
        gcmd.respond_info(str(current_index))

    cmd_ACE_GET_TEMP_help = ('Read ACE 2 Pro internal temperatures and '
                             'humidity (ACE 1 Pro: not available)')

    def cmd_ACE_GET_TEMP(self, gcmd):
        if not self._connected:
            gcmd.respond_info("ACE_GET_TEMP: ACE not connected")
            return

        def callback(self, response):
            if not response or 'result' not in response:
                self.gcode.respond_info("ACE_GET_TEMP: no response from device")
                return
            r = response['result']
            self.gcode.respond_info(
                "ACE 2 Pro temperatures:\n"
                "  Box 1: %.1f C    Box 2: %.1f C\n"
                "  PTC 1: %.1f C    PTC 2: %.1f C\n"
                "  Env:   %.1f C    Humidity: %.1f %%"
                % (r.get('box1_temp', 0.0), r.get('box2_temp', 0.0),
                   r.get('ptc1_temp', 0.0), r.get('ptc2_temp', 0.0),
                   r.get('env_temp', 0.0), r.get('env_humidity', 0.0)))

        self.send_request(request={'method': 'get_temp'}, callback=callback)

    def _on_toolhead_move(self, event):
        """Event handler for toolhead move, used for monitoring extruder movement"""
        if not self.endless_spool_enabled or self._park_in_progress or self.endless_spool_in_progress:
            return
        self._endless_spool_runout_handler()
        if hasattr(event, 'newpos') and hasattr(event, 'oldpos'):
            newpos = event.newpos
            oldpos = event.oldpos
            if len(newpos) > 3 and len(oldpos) > 3:
                e_move = newpos[3] - oldpos[3]
                if e_move > 0 and self.endless_spool_runout_detected:
                    self._endless_spool_check_distance(e_move)

    def _endless_spool_check_distance(self, e_move):
        """Distance tracking during runout is not used in this driver
        (kept for parity with the reference surface)."""
        pass

    cmd_ACE_CHANGE_SPOOL_help = ('Change spool for a specific index - INDEX= '
                                 '(retracts filament from tube, unloads if loaded first)')

    def cmd_ACE_CHANGE_SPOOL(self, gcmd):
        index = gcmd.get_int('INDEX', None)

        if index is None:
            raise gcmd.error('INDEX parameter is required')

        if index < 0 or index >= 4:
            raise gcmd.error('Wrong index - must be 0-3')

        gcmd.respond_info("ACE: Changing spool for index %d" % index)

        current_tool = self.variables.get('ace_current_index', -1)

        if current_tool == index:
            gcmd.respond_info("ACE: Index %d is currently loaded, unloading first..." % index)
            self.gcode.run_script_from_command("ACE_CHANGE_TOOL TOOL=-1")
            gcmd.respond_info("ACE: Tool unloaded")

        slot_status = None
        if hasattr(self, '_info') and self._info and 'slots' in self._info:
            slot_status = self._info['slots'][index]['status']

        inventory_status = self.inventory[index]['status']

        if (slot_status and slot_status != 'empty') or (inventory_status and inventory_status != 'empty'):
            gcmd.respond_info("ACE: Retracting filament from bowden tube for index %d" % index)
            gcmd.respond_info("ACE: Retracting %dmm at %dmm/min" % (self.bowden_tube_length, self.retract_speed))

            try:
                self._retract(index, self.bowden_tube_length, self.retract_speed)
                gcmd.respond_info("ACE: Filament retracted from index %d" % index)
            except Exception as e:
                gcmd.respond_info("ACE: Error during retraction: %s" % str(e))
                raise gcmd.error("Failed to retract filament: %s" % str(e))
        else:
            gcmd.respond_info("ACE: Index %d is already empty, no retraction needed" % index)

        gcmd.respond_info("ACE: Spool change completed for index %d" % index)


def load_config(config):
    return BunnyAce(config)
