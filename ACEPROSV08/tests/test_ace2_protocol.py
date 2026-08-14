#!/usr/bin/env python3
"""Standalone tests for the ACE 2 Pro protocol module.

Run from the repo root:

    python3 tests/test_ace2_protocol.py

The module under test is pure data (no serial, no threading), so these
tests run without pyserial or a Klipper runtime.

CRC verification strategy: the ACE 2 "CRC-16/KERMIT" as defined by the
firmware (poly 0x8408, init 0xFFFF, reflected, no final xor) is the same
algorithm as the CRC-16/MCRF4XX used by the ACE 1 Pro JSON protocol
(PROTOCOL.md). The ACE 1 _calc_crc in extras/ace.py is field-tested in
production; both give 0x6F91 over "123456789", verified in-session.
Here we cross-check the bitwise port against two independent
implementations of the same parameters (nibble-based, as in ace.py, and
a 256-entry lookup table).
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO_PATH = os.path.join(HERE, '..', 'extras', 'ace2_protocol.py')

_spec = importlib.util.spec_from_file_location('ace2_protocol', PROTO_PATH)
ace2 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ace2)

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


# ---- Independent CRC references --------------------------------------------

def crc16_nibble_ref(data):
    """Nibble-based CRC, same parameters as extras/ace.py _calc_crc."""
    crc = 0xFFFF
    for byte in data:
        d = byte
        d ^= crc & 0xFF
        d ^= (d & 0x0F) << 4
        crc = ((d << 8) | (crc >> 8)) ^ (d >> 4) ^ (d << 3)
    return crc & 0xFFFF


def crc16_table_ref(data):
    """256-entry lookup table for reflected poly 0x8408, init 0xFFFF."""
    table = []
    for i in range(256):
        crc = i
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ 0x8408
            else:
                crc >>= 1
        table.append(crc & 0xFFFF)
    crc = 0xFFFF
    for byte in data:
        crc = (crc >> 8) ^ table[(crc ^ byte) & 0xFF]
    return crc & 0xFFFF


def test_crc():
    print('CRC')
    samples = [b'', b'\x00', b'\xff', b'123456789', b'\x00\x80\x01\x02\x03\x64']
    for s in samples:
        expected = crc16_nibble_ref(s)
        check('crc16_kermit(%r) == nibble ref (0x%04X)' % (s, expected),
              ace2.crc16_kermit(s) == expected)
        check('crc16_kermit(%r) == table ref (0x%04X)' % (s, expected),
              ace2.crc16_kermit(s) == crc16_table_ref(s))
    # Known value shared with the ACE 1 JSON protocol (verified in-session
    # against extras/ace.py _calc_crc on "123456789" -> 0x6F91).
    check('crc16_kermit(b"123456789") == 0x6F91',
          ace2.crc16_kermit(b'123456789') == 0x6F91)
    check('empty input keeps init 0xFFFF',
          ace2.crc16_kermit(b'') == 0xFFFF)


def test_packet_roundtrip():
    print('packet build/parse round-trip')
    cases = [
        (ace2.CMD_GET_STATUS, b'', 1),
        (ace2.CMD_FEED_OR_ROLLBACK, b'\x08\x01\x10\x32\x18\xe8\x07\x20\x00', 3),
        (ace2.CMD_ASSIGN_DEVICE_ID, b'\x08\x01\x10\x02\x18\x03\x20\x01', 2),
        (ace2.CMD_DRYING, b'\x08\x3c\x10\xf0\x01', 0x1234),
    ]
    for cmd, payload, seq in cases:
        pkt = ace2.build_packet(cmd, payload, seq=seq)
        buf = bytearray(pkt)
        packets, rest = ace2.parse_stream(buf)
        check('cmd=%d seq=%d parsed as single packet' % (cmd, seq),
              len(packets) == 1 and len(rest) == 0)
        if packets:
            p = packets[0]
            check('packet fields cmd/seq/payload',
                  p['cmd'] == cmd and p['seq'] == seq
                  and p['payload'] == payload
                  and p['is_resp'] is False)
    # Response flag
    pkt = ace2.build_packet(ace2.CMD_GET_STATUS, b'', seq=5,
                            flags=ace2.FLAG_RESPONSE)
    packets, _ = ace2.parse_stream(bytearray(pkt))
    check('response flag parsed', packets and packets[0]['is_resp'] is True)


def test_parse_fragmented():
    print('fragmented / streamed input')
    pkt = ace2.build_packet(ace2.CMD_GET_STATUS, b'\x08\x01', seq=7)
    buf = bytearray()
    got = []
    # Feed byte-by-byte; nothing should parse until the frame is complete.
    for i, b in enumerate(pkt):
        buf.append(b)
        packets, buf = ace2.parse_stream(buf)
        if i < len(pkt) - 1:
            check('no packet before frame complete (byte %d)' % i,
                  len(packets) == 0)
        got.extend(packets)
    check('one packet after full frame', len(got) == 1 and got[0]['seq'] == 7)
    # Two back-to-back frames in one buffer.
    p1 = ace2.build_packet(ace2.CMD_GET_INFO, b'', seq=1)
    p2 = ace2.build_packet(ace2.CMD_GET_TEMP, b'', seq=2)
    packets, rest = ace2.parse_stream(bytearray(p1 + p2))
    check('two frames in one buffer', len(packets) == 2
          and [p['seq'] for p in packets] == [1, 2])
    # Garbage prefix is skipped to the preamble.
    packets, rest = ace2.parse_stream(bytearray(b'\xde\xad\xbe\xef' + p1))
    check('garbage prefix skipped', len(packets) == 1 and packets[0]['seq'] == 1)
    # Corrupted CRC: frame is discarded, stream resyncs.
    bad = bytearray(p1)
    bad[9] ^= 0xFF  # flip a payload byte -> CRC mismatch
    packets, rest = ace2.parse_stream(bad + bytearray(p2))
    check('bad-CRC frame discarded, next frame still parsed',
          len(packets) == 1 and packets[0]['seq'] == 2)
    # Wrong end marker: frame discarded.
    bad2 = bytearray(p1)
    bad2[-1] = 0xFD
    packets, rest = ace2.parse_stream(bad2 + bytearray(p2))
    check('bad end-marker frame discarded, next frame still parsed',
          len(packets) == 1 and packets[0]['seq'] == 2)


def test_pb_roundtrip():
    print('protobuf encode/decode round-trip')
    payload = (ace2.pb_uint32(1, 2) + ace2.pb_uint32(2, 50)
               + ace2.pb_uint32(3, 1000) + ace2.pb_uint32(4, 0))
    f = ace2.pb_decode(payload)
    check('uint32 fields decoded', ace2.pb_first(f, 1) == 2
          and ace2.pb_first(f, 2) == 50
          and ace2.pb_first(f, 3) == 1000 and ace2.pb_first(f, 4) == 0)
    # bool
    f = ace2.pb_decode(ace2.pb_bool(3, True))
    check('bool true', ace2.pb_first(f, 3) == 1)
    # string
    f = ace2.pb_decode(ace2.pb_string(1, 'hello'))
    check('string round-trip', ace2._pb_first_str(f, 1) == 'hello')
    # nested message (wire type 2)
    inner = ace2.pb_uint32(1, 0) + ace2.pb_uint32(2, 60)
    outer = ace2.pb_varint((2 << 3) | 2) + ace2.pb_varint(len(inner)) + inner
    f = ace2.pb_decode(outer)
    nested = ace2.pb_decode(f[2][0][1])
    check('nested message', ace2.pb_first(nested, 1) == 0
          and ace2.pb_first(nested, 2) == 60)


def test_encode_mappings():
    print('v1 -> v2 method mappings')
    cases = [
        ({'method': 'get_status'}, ace2.CMD_GET_STATUS, ace2._decode_status),
        ({'method': 'get_info'}, ace2.CMD_GET_INFO, ace2._decode_info),
        ({'method': 'feed_filament', 'params': {'index': 1, 'length': 1000, 'speed': 50}},
         ace2.CMD_FEED_OR_ROLLBACK, ace2._decode_generic),
        ({'method': 'unwind_filament', 'params': {'index': 2, 'length': 3000, 'speed': 25}},
         ace2.CMD_FEED_OR_ROLLBACK, ace2._decode_generic),
        ({'method': 'unwind_assist', 'params': {'index': 0}},
         ace2.CMD_FEED_OR_ROLLBACK, ace2._decode_generic),
        ({'method': 'stop_feed_filament', 'params': {'index': 3}},
         ace2.CMD_STOP_FEED_OR_ROLLBACK, ace2._decode_generic),
        ({'method': 'stop_unwind_filament', 'params': {'index': 3}},
         ace2.CMD_STOP_FEED_OR_ROLLBACK, ace2._decode_generic),
        ({'method': 'start_feed_assist', 'params': {'index': 0}},
         ace2.CMD_FEED_OR_ROLLBACK, ace2._decode_generic),
        ({'method': 'stop_feed_assist', 'params': {'index': 0}},
         ace2.CMD_STOP_FEED_OR_ROLLBACK, ace2._decode_generic),
        ({'method': 'update_speed', 'params': {'index': 1, 'speed': 80}},
         ace2.CMD_UPDATE_SPEED, ace2._decode_generic),
        ({'method': 'update_feeding_speed', 'params': {'index': 1, 'speed': 80}},
         ace2.CMD_UPDATE_SPEED, ace2._decode_generic),
        ({'method': 'update_unwinding_speed', 'params': {'index': 1, 'speed': 25}},
         ace2.CMD_UPDATE_SPEED, ace2._decode_generic),
        ({'method': 'get_temp'}, ace2.CMD_GET_TEMP, ace2._decode_temp),
        ({'method': 'get_filament_info', 'params': {'index': 1}},
         ace2.CMD_GET_FILAMENT_INFO, ace2._decode_filament_info),
        ({'method': 'drying', 'params': {'temp': 55, 'duration': 240}},
         ace2.CMD_DRYING, ace2._decode_generic),
        ({'method': 'drying_stop'}, ace2.CMD_DRYING, ace2._decode_generic),
        ({'method': 'set_feed_check', 'params': {'check_len': 80, 'error_len': 90}},
         ace2.CMD_SET_FEED_CHECK, ace2._decode_generic),
    ]
    for req, cmd, decoder in cases:
        enc = ace2.encode_v1_request(req)
        check('method %s -> cmd %d' % (req.get('method'), cmd),
              enc is not None and enc[0] == cmd and enc[2] is decoder)
    check('unknown method -> None',
          ace2.encode_v1_request({'method': 'enable_rfid'}) is None)

    # Payload field check for feed_filament: index=1, speed=50, length=1000, mode=0
    enc = ace2.encode_v1_request(
        {'method': 'feed_filament',
         'params': {'index': 1, 'length': 1000, 'speed': 50}})
    f = ace2.pb_decode(enc[1])
    check('feed_filament payload fields',
          ace2.pb_first(f, 1) == 1 and ace2.pb_first(f, 2) == 50
          and ace2.pb_first(f, 3) == 1000 and ace2.pb_first(f, 4) == 0)
    # feed assist mode is 2
    enc = ace2.encode_v1_request({'method': 'start_feed_assist', 'params': {'index': 0}})
    f = ace2.pb_decode(enc[1])
    check('start_feed_assist mode=2', ace2.pb_first(f, 4) == 2)
    # rollback mode is 1
    enc = ace2.encode_v1_request(
        {'method': 'unwind_filament', 'params': {'index': 2, 'length': 3000, 'speed': 25}})
    f = ace2.pb_decode(enc[1])
    check('unwind_filament mode=1', ace2.pb_first(f, 4) == 1)


def test_decode_status_shape():
    print('GET_STATUS decode shape')
    # Two slots: slot 0 feeding (state 1, filament 2), slot 1 empty (state 0, fil 0)
    s0 = ace2.pb_uint32(1, ace2.SLOT_FEEDING) + ace2.pb_uint32(2, ace2.FILAMENT_IDENTIFIED)
    s1 = ace2.pb_uint32(1, ace2.SLOT_READY) + ace2.pb_uint32(2, ace2.FILAMENT_EMPTY)
    field9 = (ace2.pb_varint((9 << 3) | 2) + ace2.pb_varint(len(s0)) + s0
              + ace2.pb_varint((9 << 3) | 2) + ace2.pb_varint(len(s1)) + s1)
    dry = ace2.pb_uint32(1, 2) + ace2.pb_uint32(2, 55) \
        + ace2.pb_uint32(3, 240) + ace2.pb_uint32(4, 180)
    field2 = ace2.pb_varint((2 << 3) | 2) + ace2.pb_varint(len(dry)) + dry
    payload = (field9 + field2 + ace2.pb_uint32(3, 24) + ace2.pb_uint32(4, 45)
               + ace2.pb_uint32(7, 2))
    out = ace2._decode_status(payload)
    r = out['result']
    check('device busy while feeding', r['status'] == 'busy')
    check('action=feeding', r['action'] == 'feeding')
    check('slot 0 status feeding, rfid identified',
          r['slots'][0]['status'] == 'feeding' and r['slots'][0]['rfid'] == 2)
    check('slot 1 empty', r['slots'][1]['status'] == 'empty'
          and r['slots'][1]['rfid'] == 0)
    check('temp/humidity/assist count',
          r['temp'] == 24 and r['humidity'] == 45 and r['feed_assist_count'] == 2)
    check('dryer status decoded', r['dryer_status']['status'] == 'keeping'
          and r['dryer_status']['target_temp'] == 55
          and r['dryer_status']['duration'] == 240
          and r['dryer_status']['remain_time'] == 180)
    check('v1 dryer alias present', r['dryer'] is r['dryer_status'])
    # Idle device derives ready.
    s2 = ace2.pb_uint32(1, ace2.SLOT_READY) + ace2.pb_uint32(2, ace2.FILAMENT_IDENTIFIED)
    field9b = ace2.pb_varint((9 << 3) | 2) + ace2.pb_varint(len(s2)) + s2
    out = ace2._decode_status(field9b)
    check('device ready when slots idle', out['result']['status'] == 'ready')
    # Error slot mapping.
    s3 = ace2.pb_uint32(1, 0x83) + ace2.pb_uint32(2, ace2.FILAMENT_IDENTIFIED)
    field9c = ace2.pb_varint((9 << 3) | 2) + ace2.pb_varint(len(s3)) + s3
    out = ace2._decode_status(field9c)
    check('assist_error state mapped', out['result']['slots'][0]['status'] == 'assist_error')


def test_discover_assign():
    print('DISCOVER / ASSIGN')
    pkt = ace2.build_discover_packet(seq=1)
    packets, _ = ace2.parse_stream(bytearray(pkt))
    check('discover cmd=0 seq=1', packets and packets[0]['cmd'] == 0
          and packets[0]['seq'] == 1)
    uids = (0x12345678, 0x9ABCDEF0, 0x0F0E0D0C)
    pkt = ace2.build_assign_id_packet(*uids, dev_id=1, seq=2)
    packets, _ = ace2.parse_stream(bytearray(pkt))
    check('assign cmd=1 seq=2', packets and packets[0]['cmd'] == 1
          and packets[0]['seq'] == 2)
    f = ace2.pb_decode(packets[0]['payload'])
    check('assign uid round-trip',
          ace2.pb_first(f, 1) == uids[0] and ace2.pb_first(f, 2) == uids[1]
          and ace2.pb_first(f, 3) == uids[2] and ace2.pb_first(f, 4) == 1)
    resp = ace2.pb_uint32(1, uids[0]) + ace2.pb_uint32(2, uids[1]) \
        + ace2.pb_uint32(3, uids[2])
    check('parse_discover_response', ace2.parse_discover_response(resp) == uids)


def main():
    test_crc()
    test_packet_roundtrip()
    test_parse_fragmented()
    test_pb_roundtrip()
    test_encode_mappings()
    test_decode_status_shape()
    test_discover_assign()
    print('\n%d passed, %d failed' % (PASS, FAIL))
    sys.exit(1 if FAIL else 0)


if __name__ == '__main__':
    main()
