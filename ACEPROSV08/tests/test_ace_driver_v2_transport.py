#!/usr/bin/env python3
"""Integration test for the ACE 2 Pro transport inside extras/ace.py.

Runs without pyserial or a Klipper runtime: the serial module is stubbed
and the BunnyAce instance is built via __new__ with only the attributes
the v2 transport path touches, so we can verify that a request is framed
and written, a response frame is parsed and dispatched to the right
callback, and the status poll keeps _info fresh.

Run from the repo root:

    python3 tests/test_ace_driver_v2_transport.py
"""
import importlib
import json
import os
import queue
import struct
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
EXTRAS = os.path.join(HERE, '..', 'extras')

# ---- Stub pyserial ---------------------------------------------------------

serial_stub = types.ModuleType('serial')


class SerialException(Exception):
    pass


class Serial:
    def __init__(self, *args, **kwargs):
        self._buf = bytearray()

    def write(self, data):
        return len(data)

    def read(self, size=4096):
        return b''

    def flush(self):
        pass

    def reset_input_buffer(self):
        pass

    @property
    def in_waiting(self):
        return 0

    def isOpen(self):
        return True

    def close(self):
        pass


serial_stub.SerialException = SerialException
serial_stub.Serial = Serial
tools = types.ModuleType('serial.tools')
list_ports = types.ModuleType('serial.tools.list_ports')
list_ports.comports = lambda: []
tools.list_ports = list_ports
serial_stub.tools = tools
sys.modules['serial'] = serial_stub
sys.modules['serial.tools'] = tools
sys.modules['serial.tools.list_ports'] = list_ports

# ---- Import extras.ace as a package member ---------------------------------

extras_pkg = types.ModuleType('extras')
extras_pkg.__path__ = [EXTRAS]
sys.modules['extras'] = extras_pkg

ace_mod = importlib.import_module('extras.ace')
proto = importlib.import_module('extras.ace2_protocol')

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  ok  %s' % name)
    else:
        FAIL += 1
        print('  FAIL %s' % name)


class FakeSerial(Serial):
    def __init__(self):
        super().__init__()
        self.written = bytearray()
        self._rx = bytearray()

    def write(self, data):
        self.written.extend(data)
        return len(data)

    def read(self, size=4096):
        if not self._rx:
            return b''
        chunk = bytes(self._rx[:size])
        del self._rx[:size]
        return chunk

    def feed(self, data):
        self._rx.extend(data)


def make_ace():
    obj = ace_mod.BunnyAce.__new__(ace_mod.BunnyAce)
    obj._connected = True
    obj._serial = FakeSerial()
    obj._queue = queue.Queue()
    obj._v2_seq = 0
    obj._v2_callback_map = {}
    obj._v2_rx_buf = bytearray()
    obj._is_v2 = True
    obj._info = {}
    obj.gcode = types.SimpleNamespace(
        respond_info=lambda *a, **k: None)
    obj.reactor = types.SimpleNamespace(
        monotonic=lambda: 0.0, register_timer=lambda *a, **k: None,
        unregister_timer=lambda *a, **k: None)
    obj._serial_disconnect = lambda: None
    return obj


def status_payload():
    """A GET_STATUS response payload: slot 0 ready+identified, slot 1 empty,
    dryer keeping at 55C, temp 24, humidity 45, assist count 2."""
    s0 = proto.pb_uint32(1, proto.SLOT_READY) + proto.pb_uint32(2, proto.FILAMENT_IDENTIFIED)
    s1 = proto.pb_uint32(1, proto.SLOT_READY) + proto.pb_uint32(2, proto.FILAMENT_EMPTY)
    field9 = (proto.pb_varint((9 << 3) | 2) + proto.pb_varint(len(s0)) + s0
              + proto.pb_varint((9 << 3) | 2) + proto.pb_varint(len(s1)) + s1)
    dry = proto.pb_uint32(1, 2) + proto.pb_uint32(2, 55) \
        + proto.pb_uint32(3, 240) + proto.pb_uint32(4, 180)
    field2 = proto.pb_varint((2 << 3) | 2) + proto.pb_varint(len(dry)) + dry
    return (field9 + field2 + proto.pb_uint32(3, 24) + proto.pb_uint32(4, 45)
            + proto.pb_uint32(7, 2))


def test_detection():
    print('device detection helpers')
    check('anycubic path -> ace1',
          ace_mod._guess_version_from_path(
              '/dev/serial/by-id/usb-ANYCUBIC_ACE_1-if00') == 'ace1')
    check('ch340 path -> ace2',
          ace_mod._guess_version_from_path(
              '/dev/serial/by-id/usb-1a86_USB_Single_Serial_5B5F070433-if00') == 'ace2')
    check('wch path -> ace2',
          ace_mod._guess_version_from_path(
              '/dev/serial/by-id/usb-wch.cn_USB_Single_Serial_1') == 'ace2')
    check('unknown path -> None',
          ace_mod._guess_version_from_path('/dev/ttyACM0') is None)
    check('empty path -> None', ace_mod._guess_version_from_path('') is None)


def test_send_request_v2():
    print('send_request_v2 framing')
    ace = make_ace()
    fired = []
    ace._send_request_v2(
        {'method': 'feed_filament',
         'params': {'index': 1, 'length': 1000, 'speed': 50}},
        lambda self, response: fired.append(response))
    packets, _ = proto.parse_stream(bytearray(ace._serial.written))
    check('one frame written', len(packets) == 1)
    p = packets[0]
    check('cmd=8 (FEED_OR_ROLLBACK), seq=1', p['cmd'] == 8 and p['seq'] == 1)
    check('request flag (not response)', p['is_resp'] is False)
    f = proto.pb_decode(p['payload'])
    check('payload index=1 speed=50 length=1000 mode=0',
          proto.pb_first(f, 1) == 1 and proto.pb_first(f, 2) == 50
          and proto.pb_first(f, 3) == 1000 and proto.pb_first(f, 4) == 0)
    check('callback registered under seq 1', 1 in ace._v2_callback_map)
    # seq increments across requests
    ace._send_request_v2({'method': 'get_temp'}, None)
    packets, _ = proto.parse_stream(bytearray(ace._serial.written))
    check('second request seq=2', packets[-1]['seq'] == 2)
    # unsupported method is dropped, nothing written
    before = len(ace._serial.written)
    ace._send_request_v2({'method': 'enable_rfid'}, None)
    check('unsupported method dropped', len(ace._serial.written) == before)


def test_reader_v2_dispatch():
    print('reader_v2 response dispatch')
    ace = make_ace()
    fired = []
    ace._send_request_v2(
        {'method': 'get_status'},
        lambda self, response: fired.append(response))
    # Build a matching GET_STATUS response for seq 1.
    resp = proto.build_packet(proto.CMD_GET_STATUS, status_payload(),
                              seq=1, flags=proto.FLAG_RESPONSE)
    ace._serial.feed(resp)
    ace._reader_v2(0.0)
    check('callback fired once', len(fired) == 1)
    if fired:
        r = fired[0]
        check('v1-shaped result', 'result' in r
              and r['result']['status'] == 'ready'
              and r['result']['slots'][0]['status'] == 'ready'
              and r['result']['slots'][1]['status'] == 'empty')
        check('response id set to seq', r['id'] == 1)
    # Response for an unknown seq is ignored.
    ace._serial.feed(proto.build_packet(proto.CMD_GET_STATUS, status_payload(),
                                        seq=99, flags=proto.FLAG_RESPONSE))
    ace._reader_v2(0.0)
    check('unknown seq ignored', len(fired) == 1)


def test_status_poll_callback():
    print('status poll keeps _info fresh')
    ace = make_ace()
    ace._writer_v2(0.0)  # empty queue -> get_status poll
    packets, _ = proto.parse_stream(bytearray(ace._serial.written))
    check('poll sent', packets and packets[-1]['cmd'] == proto.CMD_GET_STATUS)
    resp = proto.build_packet(proto.CMD_GET_STATUS, status_payload(),
                              seq=packets[-1]['seq'],
                              flags=proto.FLAG_RESPONSE)
    ace._serial.feed(resp)
    ace._reader_v2(0.0)
    check('_info updated by default callback',
          ace._info.get('status') == 'ready'
          and ace._info.get('temp') == 24
          and ace._info.get('dryer_status', {}).get('target_temp') == 55)


def test_full_roundtrip():
    print('full request -> response round-trip')
    ace = make_ace()
    fired = []
    ace._send_request_v2(
        {'method': 'drying', 'params': {'temp': 55, 'duration': 240}},
        lambda self, response: fired.append(response))
    req_packets, _ = proto.parse_stream(bytearray(ace._serial.written))
    seq = req_packets[-1]['seq']
    # Generic ack response: code=0 in field 1.
    ack = proto.pb_uint32(1, 0)
    resp = proto.build_packet(proto.CMD_DRYING, ack, seq=seq,
                              flags=proto.FLAG_RESPONSE)
    ace._serial.feed(resp)
    ace._reader_v2(0.0)
    check('drying ack delivered', len(fired) == 1 and fired[0].get('code') == 0)


def test_v1_transport_regression():
    """The ACE 1 JSON transport must still work after the v2 refactor."""
    print('ACE 1 JSON transport regression')
    ace = make_ace()
    ace._is_v2 = False
    ace.lock = False
    ace.send_time = 0.0
    ace.read_buffer = bytearray()
    ace._request_id = 0
    ace._callback_map = {}

    # Writer poll: queued request first, then a get_status poll.
    fired = []
    ace._queue.put([{'method': 'drying', 'params': {'temp': 55, 'duration': 240}},
                    lambda self, response: fired.append(response)])
    ace._writer(0.0)
    packets = bytes(ace._serial.written)
    check('queued request written as JSON frame', packets[:2] == b'\xff\xaa'
          and packets[-1:] == b'\xfe')
    plen = struct.unpack('<H', packets[2:4])[0]
    req = json.loads(packets[4:4 + plen].decode('utf-8'))
    check('v1 request carries id + method', req['method'] == 'drying'
          and 'id' in req and req['params']['temp'] == 55)

    # Respond with the v1 JSON shape: {id, result}.
    payload = json.dumps({'id': req['id'], 'result': {'status': 'ready'}}).encode('utf-8')
    crc = ace._calc_crc(payload)
    resp = (b'\xff\xaa' + struct.pack('<H', len(payload)) + payload
            + struct.pack('<H', crc) + b'\xfe')
    ace._serial.feed(resp)
    ace._reader(0.0)
    check('v1 callback fired', len(fired) == 1)
    check('v1 lock released after response', ace.lock is False)

    # Status poll keeps _info fresh over v1.
    ace._serial.written = bytearray()
    ace._writer(0.0)
    packets = bytes(ace._serial.written)
    plen = struct.unpack('<H', packets[2:4])[0]
    poll = json.loads(packets[4:4 + plen].decode('utf-8'))
    check('v1 get_status poll sent', poll['method'] == 'get_status')
    payload = json.dumps({'id': poll['id'],
                          'result': {'status': 'busy', 'slots': []}}).encode('utf-8')
    crc = ace._calc_crc(payload)
    resp = (b'\xff\xaa' + struct.pack('<H', len(payload)) + payload
            + struct.pack('<H', crc) + b'\xfe')
    ace._serial.feed(resp)
    ace._reader(0.0)
    check('v1 _info updated by status poll',
          ace._info.get('status') == 'busy')


def main():
    test_detection()
    test_send_request_v2()
    test_reader_v2_dispatch()
    test_status_poll_callback()
    test_full_roundtrip()
    test_v1_transport_regression()
    print('\n%d passed, %d failed' % (PASS, FAIL))
    sys.exit(1 if FAIL else 0)


if __name__ == '__main__':
    main()
