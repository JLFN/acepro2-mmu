// acepro2-mmu — Rust driver daemon for the Anycubic ACE 2 Pro
// Copyright (C) 2026  acepro2-mmu contributors
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, version 3 of the License.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.
//
// This module is a copy of ace2.rs from the ace2-mcp-rs project
// (https://github.com/JLFN/ace2-mcp-rs), itself a Rust port of
// `ace2_protocol.py` from the acepro-mmu Klipper driver project.

// Protocol data module: constants document the full wire surface even
// when the daemon does not exercise every one (kept 1:1 with the
// reference port for maintenance parity).
#![allow(dead_code)]

//! ACE 2 Pro wire protocol — Rust port of `ace2_protocol.py` from the
//! acepro-mmu Klipper driver project.
//!
//! Physical : CH340/CH343 USB-RS485 adapter, 230400 baud, 8N1
//! Frame    : [FF AA][flags][seq_lo seq_hi][cmd][len][protobuf][CRC16_lo CRC16_hi][FE]
//! CRC      : CRC-16/KERMIT as defined by the firmware (poly 0x8408,
//!            init 0xFFFF, reflected, no final xor) over flags..payload
//! Payload  : Protocol Buffers proto3, package ace_com
//!
//! Pure data: no serial, no threading. The Python module in the
//! acepro-mmu project (tests: CRC 0x6F91 over "123456789", framing
//! round-trips, protobuf round-trips) is the behavioral authority.

use std::collections::HashMap;

// ---- Wire constants ---------------------------------------------------------

pub const BAUD: u32 = 230_400;
pub const PREAMBLE: [u8; 2] = [0xFF, 0xAA];
pub const END_MARKER: u8 = 0xFE;
pub const FLAG_REQUEST: u8 = 0x00;
pub const FLAG_RESPONSE: u8 = 0x80;

// ---- Commands (subset we use) ----------------------------------------------

pub const CMD_DISCOVER_DEVICE: u8 = 0;
pub const CMD_ASSIGN_DEVICE_ID: u8 = 1;
pub const CMD_GET_STATUS: u8 = 6;
pub const CMD_GET_INFO: u8 = 7;
pub const CMD_FEED_OR_ROLLBACK: u8 = 8;
pub const CMD_STOP_FEED_OR_ROLLBACK: u8 = 9;
pub const CMD_UPDATE_SPEED: u8 = 10;
pub const CMD_DRYING: u8 = 11;
pub const CMD_GET_FILAMENT_INFO: u8 = 13;
pub const CMD_SET_FEED_CHECK: u8 = 19;
pub const CMD_GET_TEMP: u8 = 64;

// ---- Additional commands documented by the firmware analysis ---------------
// Source: hakimio ACE 2 Pro firmware behavior analysis
// (https://gist.github.com/hakimio/4916ff69add458fdc51aeea76f21efb9), the
// analysis PROTOCOL.md derives from. Constants name the full documented
// surface. Commands without a published protobuf field schema (all but the
// IAP trio below) are NOT wired into the daemon; use the raw frame path
// (ace2-mcp raw tool) for experiments.

/// IAP_UPGRADE: OTA start — payload UpgradeRequest {size, crc, version}.
/// Field layout inferred from the analysis (Go struct order), NOT
/// verified against a live unit. Flashing with a wrong layout is
/// dangerous; do not wire a high-level flasher until verified.
pub const CMD_IAP_UPGRADE: u8 = 2;
/// IAP_FIRMWARE: OTA data chunk — payload FirmwareRequest {address, firmware}.
pub const CMD_IAP_FIRMWARE: u8 = 3;
/// IAP_UPGRADE_FINISH: OTA complete; ACE verifies and reboots.
pub const CMD_IAP_UPGRADE_FINISH: u8 = 4;
/// IAP_VERSION: query boot/app version strings (11-byte version struct).
pub const CMD_IAP_VERSION: u8 = 5;
/// SET_DRY_TEMP: set the dryer PID target (field 1 = temp C; the ACE
/// applies a +7 C headroom offset). Does not start or stop the dryer —
/// send CMD_DRYING with temp 0 to stop.
pub const CMD_SET_DRY_TEMP: u8 = 12;
/// SET_RFID_ENABLE: enable/disable per-slot RFID reading.
pub const CMD_SET_RFID_ENABLE: u8 = 14;
/// LINEAR_KEY_CALIBRATE: optical slot-sensor calibration (manufacturing/
/// maintenance command; payload {id, type}).
pub const CMD_LINEAR_KEY_CALIBRATE: u8 = 15;
/// GET_MATERIAL_INFO: read stored material name + status for a slot.
pub const CMD_GET_MATERIAL_INFO: u8 = 16;
/// SET_SLOT_STATUS: write a slot status byte.
pub const CMD_SET_SLOT_STATUS: u8 = 17;
/// SET_MATERIAL_NAME: write a 21-byte material name to a slot.
pub const CMD_SET_MATERIAL_NAME: u8 = 18;
/// SET_PRINTER_STATUS: notify the ACE of the current printer state.
pub const CMD_SET_PRINTER_STATUS: u8 = 20;
/// SET_DRY_POWER: set the dryer heater power level.
pub const CMD_SET_DRY_POWER: u8 = 65;
/// SET_VALVE: control binary actuators.
pub const CMD_SET_VALVE: u8 = 66;
/// GET_FILAMENT_INFO live: real-time RFID read (test/debug; gklib uses
/// CMD 13 GET_RFID_CACHE instead).
pub const CMD_GET_FILAMENT_INFO_LIVE: u8 = 68;
/// FLASH_LED: LED animation pattern control (6-param pattern).
pub const CMD_FLASH_LED: u8 = 70;
/// SET_FAN: fan speed 0-100% (mapped to 5 levels by the ACE).
pub const CMD_SET_FAN: u8 = 71;
/// MOTOR_MOVE: direct motor step command.
pub const CMD_MOTOR_MOVE: u8 = 72;
/// GET_SENSOR_STATE: 17-channel filament sensor bitmask.
pub const CMD_GET_SENSOR_STATE: u8 = 73;
/// DRY_CMD: dry subtask control (raw PID target, no +7 C offset).
pub const CMD_DRY_CMD: u8 = 75;
/// GET_FEED_INFO: per-slot encoder diagnostics, response repeated
/// FeedInfo {steps, length, decoder}.
pub const CMD_GET_FEED_INFO: u8 = 76;
/// MOTOR_TEST: motor self-test.
pub const CMD_MOTOR_TEST: u8 = 77;
/// GET_MOTOR_STATUS: motor/drive status query.
pub const CMD_GET_MOTOR_STATUS: u8 = 78;

// FeedOrRollbackRequest.mode values
pub const FEED_MODE_FEED: u32 = 0;
pub const FEED_MODE_ROLLBACK: u32 = 1;
pub const FEED_MODE_FEED_ASSIST: u32 = 2;
pub const FEED_MODE_UNWIND_ASSIST: u32 = 3;

pub const FEED_ASSIST_SPEED: u32 = 10;
pub const UNWIND_ASSIST_SPEED: u32 = 0;

// SlotState / FilamentState values
pub const SLOT_READY: u32 = 0;
pub const SLOT_FEEDING: u32 = 1;
pub const SLOT_ROLLBACK: u32 = 2;
pub const SLOT_ASSISTING: u32 = 3;
pub const SLOT_ROLLBACK_ASSISTING: u32 = 4;
pub const SLOT_PRELOADING: u32 = 5;
pub const SLOT_UPGRADING: u32 = 6;
pub const SLOT_FEED_ERROR: u32 = 129;

pub const FILAMENT_EMPTY: u32 = 0;
pub const FILAMENT_UNKNOWN: u32 = 1;
pub const FILAMENT_IDENTIFIED: u32 = 2;
pub const FILAMENT_IDENTIFYING: u32 = 3;

pub const MAX_PAYLOAD: usize = 100;

// ---- CRC --------------------------------------------------------------------

/// CRC-16/KERMIT as defined by the ACE 2 firmware: poly 0x8408 (reflected
/// 0x1021), init 0xFFFF, no final xor. Identical parameters to the
/// CRC-16/MCRF4XX used by the ACE 1 JSON protocol (0x6F91 over
/// "123456789").
pub fn crc16_kermit(data: &[u8]) -> u16 {
    let mut crc: u16 = 0xFFFF;
    for &byte in data {
        crc ^= byte as u16;
        for _ in 0..8 {
            if crc & 1 != 0 {
                crc = (crc >> 1) ^ 0x8408;
            } else {
                crc >>= 1;
            }
        }
    }
    crc
}

// ---- Minimal protobuf encode/decode ----------------------------------------

pub fn pb_varint(mut value: u64) -> Vec<u8> {
    let mut r = Vec::new();
    while value > 0x7F {
        r.push(((value & 0x7F) as u8) | 0x80);
        value >>= 7;
    }
    r.push((value & 0x7F) as u8);
    r
}

pub fn pb_uint32(field: u32, value: u32) -> Vec<u8> {
    let mut v = pb_varint(((field as u64) << 3) | 0);
    v.extend(pb_varint(value as u64));
    v
}

pub fn pb_bool(field: u32, value: bool) -> Vec<u8> {
    pb_varint(((field as u64) << 3) | 0).into_iter().chain(pb_varint(if value { 1 } else { 0 })).collect()
}

pub fn pb_string(field: u32, value: &str) -> Vec<u8> {
    let data = value.as_bytes();
    let mut v = pb_varint(((field as u64) << 3) | 2);
    v.extend(pb_varint(data.len() as u64));
    v.extend_from_slice(data);
    v
}

/// Length-delimited (wire type 2) field over raw bytes.
pub fn pb_bytes(field: u32, data: &[u8]) -> Vec<u8> {
    let mut v = pb_varint(((field as u64) << 3) | 2);
    v.extend(pb_varint(data.len() as u64));
    v.extend_from_slice(data);
    v
}

#[derive(Debug, Clone)]
pub enum PbValue {
    Varint(u64),
    Fixed64(f64),
    Bytes(Vec<u8>),
    Fixed32(f32),
}

pub type PbFields = HashMap<u32, Vec<(u8, PbValue)>>;

fn pb_decode_varint(data: &[u8], pos: usize) -> Option<(u64, usize)> {
    let mut result: u64 = 0;
    let mut shift = 0;
    let mut p = pos;
    while p < data.len() {
        let b = data[p];
        p += 1;
        result |= ((b & 0x7F) as u64) << shift;
        if b & 0x80 == 0 {
            return Some((result, p));
        }
        shift += 7;
        if shift >= 64 {
            return None;
        }
    }
    None
}

pub fn pb_decode(data: &[u8]) -> PbFields {
    let mut fields: PbFields = HashMap::new();
    let mut pos = 0;
    let n = data.len();
    while pos < n {
        let (tag, np) = match pb_decode_varint(data, pos) {
            Some(x) => x,
            None => break,
        };
        pos = np;
        let fnum = (tag >> 3) as u32;
        let wtype = (tag & 7) as u8;
        match wtype {
            0 => {
                let (val, np) = match pb_decode_varint(data, pos) {
                    Some(x) => x,
                    None => break,
                };
                pos = np;
                fields.entry(fnum).or_default().push((0, PbValue::Varint(val)));
            }
            1 => {
                if pos + 8 > n {
                    break;
                }
                let val = f64::from_le_bytes(data[pos..pos + 8].try_into().unwrap());
                pos += 8;
                fields.entry(fnum).or_default().push((1, PbValue::Fixed64(val)));
            }
            2 => {
                let (ln, np) = match pb_decode_varint(data, pos) {
                    Some(x) => x,
                    None => break,
                };
                pos = np;
                let len = ln as usize;
                if pos + len > n {
                    break;
                }
                let val = data[pos..pos + len].to_vec();
                pos += len;
                fields.entry(fnum).or_default().push((2, PbValue::Bytes(val)));
            }
            5 => {
                if pos + 4 > n {
                    break;
                }
                let val = f32::from_le_bytes(data[pos..pos + 4].try_into().unwrap());
                pos += 4;
                fields.entry(fnum).or_default().push((5, PbValue::Fixed32(val)));
            }
            _ => break,
        }
    }
    fields
}

pub fn pb_first(fields: &PbFields, num: u32) -> Option<&PbValue> {
    fields.get(&num).and_then(|v| v.first()).map(|(_, val)| val)
}

pub fn pb_varint_of(val: Option<&PbValue>) -> i64 {
    match val {
        Some(PbValue::Varint(x)) => *x as i64,
        _ => 0,
    }
}

pub fn pb_str_of(val: Option<&PbValue>) -> String {
    match val {
        Some(PbValue::Bytes(b)) => String::from_utf8_lossy(b).into_owned(),
        _ => String::new(),
    }
}

pub fn pb_float_of(val: Option<&PbValue>) -> f64 {
    match val {
        Some(PbValue::Fixed64(x)) => *x,
        Some(PbValue::Fixed32(x)) => *x as f64,
        _ => 0.0,
    }
}

// ---- Packet build / parse ---------------------------------------------------

pub struct Packet {
    pub cmd: u8,
    pub seq: u16,
    pub flags: u8,
    pub is_resp: bool,
    pub payload: Vec<u8>,
}

pub fn build_packet(cmd: u8, payload: &[u8], seq: u16, flags: u8) -> Vec<u8> {
    let plen = payload.len().min(MAX_PAYLOAD);
    let mut inner = vec![flags, (seq & 0xFF) as u8, ((seq >> 8) & 0xFF) as u8, cmd, plen as u8];
    inner.extend_from_slice(&payload[..plen]);
    let crc = crc16_kermit(&inner);
    let mut out = Vec::with_capacity(inner.len() + 5);
    out.extend_from_slice(&PREAMBLE);
    out.extend_from_slice(&inner);
    out.push((crc & 0xFF) as u8);
    out.push(((crc >> 8) & 0xFF) as u8);
    out.push(END_MARKER);
    out
}

fn find_preamble(buf: &[u8]) -> Option<usize> {
    buf.windows(2).position(|w| w == PREAMBLE)
}

/// Pull all complete frames out of `buf`, leaving the leftover bytes in
/// place. Frames with bad CRC or desync are discarded (same behavior as
/// the Python `parse_stream`).
pub fn parse_stream(buf: &mut Vec<u8>) -> Vec<Packet> {
    let mut packets = Vec::new();
    loop {
        if buf.len() < 10 {
            // preamble(2) + header(5) + crc(2) + end(1)
            break;
        }
        match find_preamble(buf) {
            None => {
                // Preserve the trailing byte in case the next chunk starts
                // mid-preamble (matches the Python `del buf[:-1]`).
                if buf.len() > 1 {
                    buf.drain(..buf.len() - 1);
                }
                break;
            }
            Some(idx) => {
                if idx > 0 {
                    buf.drain(..idx);
                    continue;
                }
            }
        }
        let plen = buf[6] as usize;
        if plen > MAX_PAYLOAD {
            buf.drain(..2);
            continue;
        }
        let total = 2 + 5 + plen + 2 + 1;
        if buf.len() < total {
            break;
        }
        if buf[total - 1] != END_MARKER {
            buf.drain(..2);
            continue;
        }
        let crc_r = (buf[7 + plen] as u16) | ((buf[8 + plen] as u16) << 8);
        if crc_r != crc16_kermit(&buf[2..7 + plen]) {
            buf.drain(..2);
            continue;
        }
        let flags = buf[2];
        let seq = (buf[3] as u16) | ((buf[4] as u16) << 8);
        let cmd = buf[5];
        packets.push(Packet {
            cmd,
            seq,
            flags,
            is_resp: flags & 0x80 != 0,
            payload: buf[7..7 + plen].to_vec(),
        });
        buf.drain(..total);
    }
    packets
}

// ---- Decoded response shapes -----------------------------------------------

#[derive(Debug, Clone, serde::Serialize)]
pub struct SlotStatus {
    pub status: String,
    pub rfid: u32,
}

#[derive(Debug, Clone, serde::Serialize)]
pub struct DryerStatus {
    pub status: String,
    pub target_temp: i64,
    pub duration: i64,
    pub remain_time: i64,
}

#[derive(Debug, Clone, serde::Serialize)]
pub struct DeviceStatus {
    pub status: String,
    pub action: String,
    pub slots: Vec<SlotStatus>,
    pub temp: i64,
    pub humidity: i64,
    pub feed_assist_count: i64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub dryer_status: Option<DryerStatus>,
}

#[derive(Debug, Clone, serde::Serialize)]
pub struct InfoStatus {
    pub version: String,
    pub boot_version: String,
    pub first_request: bool,
}

#[derive(Debug, Clone, serde::Serialize)]
pub struct TempStatus {
    pub box1_temp: f64,
    pub box2_temp: f64,
    pub ptc1_temp: f64,
    pub ptc2_temp: f64,
    pub env_temp: f64,
    pub env_humidity: f64,
}

#[derive(Debug, Clone, serde::Serialize)]
pub struct FilamentInfo {
    pub index: i64,
    pub sku: String,
    #[serde(rename = "type")]
    pub type_name: String,
    pub brand: String,
    pub color: Vec<i64>,
    pub colors: Vec<Vec<i64>>,
    pub extruder_temp: TempRange,
    pub hotbed_temp: TempRange,
    pub diameter: f64,
    pub total: i64,
    pub remainder: i64,
    pub code: i64,
    pub rfid: u32,
}

#[derive(Debug, Clone, serde::Serialize)]
pub struct TempRange {
    pub min: i64,
    pub max: i64,
}

#[derive(Debug, Clone, serde::Serialize)]
pub struct GenericResponse {
    pub code: i64,
    pub msg: String,
}

// ---- Slot status mapping ----------------------------------------------------

fn slot_status_to_v1(slot_state: i64, fil_state: i64) -> String {
    if fil_state == FILAMENT_EMPTY as i64 {
        return "empty".into();
    }
    if slot_state == SLOT_FEEDING as i64 {
        return "feeding".into();
    }
    if slot_state == SLOT_PRELOADING as i64 {
        return "preload".into();
    }
    if slot_state == SLOT_ROLLBACK as i64 {
        return "unwinding".into();
    }
    if slot_state == SLOT_ASSISTING as i64 || slot_state == SLOT_ROLLBACK_ASSISTING as i64 {
        return "assisting".into();
    }
    match slot_state {
        129 => "feed_error",
        130 => "rollback_error",
        131 => "assist_error",
        132 => "preload_error",
        133 => "stuck",
        134 => "tangled",
        135 => "motor_error",
        _ => {
            if slot_state >= SLOT_FEED_ERROR as i64 {
                "error"
            } else {
                "ready"
            }
        }
    }
    .into()
}

// ---- Decoders ---------------------------------------------------------------

pub fn decode_status(payload: &[u8]) -> DeviceStatus {
    let f = pb_decode(payload);
    let mut slots = Vec::new();
    if let Some(list) = f.get(&9) {
        for (_, sd) in list {
            if let PbValue::Bytes(sd) = sd {
                let sf = pb_decode(sd);
                let state = pb_varint_of(pb_first(&sf, 1));
                let fil = pb_varint_of(pb_first(&sf, 2));
                let rfid = if fil == FILAMENT_IDENTIFIED as i64 {
                    2
                } else if fil != FILAMENT_EMPTY as i64 {
                    1
                } else {
                    0
                };
                slots.push(SlotStatus {
                    status: slot_status_to_v1(state, fil),
                    rfid,
                });
            }
        }
    }
    let busy = slots.iter().any(|s| matches!(s.status.as_str(), "feeding" | "preload" | "unwinding" | "assisting"));
    let action = if slots.iter().any(|s| s.status == "feeding") {
        "feeding"
    } else if slots.iter().any(|s| s.status == "unwinding") {
        "unwinding"
    } else {
        ""
    };
    let mut dryer_status = None;
    if let Some(PbValue::Bytes(d)) = f.get(&2).and_then(|l| l.first()).map(|(_, v)| v) {
        let df = pb_decode(d);
        let state = pb_varint_of(pb_first(&df, 1));
        let names = ["free", "starting", "keeping", "stopping", "ptc_error", "ntc_error"];
        let name = names.get(state as usize).copied().unwrap_or("free").to_string();
        dryer_status = Some(DryerStatus {
            status: name,
            target_temp: pb_varint_of(pb_first(&df, 2)),
            duration: pb_varint_of(pb_first(&df, 3)),
            remain_time: pb_varint_of(pb_first(&df, 4)),
        });
    }
    DeviceStatus {
        status: if busy { "busy" } else { "ready" }.into(),
        action: action.into(),
        slots,
        temp: pb_varint_of(pb_first(&f, 3)),
        humidity: pb_varint_of(pb_first(&f, 4)),
        feed_assist_count: pb_varint_of(pb_first(&f, 7)),
        dryer_status,
    }
}

pub fn decode_info(payload: &[u8]) -> InfoStatus {
    let f = pb_decode(payload);
    InfoStatus {
        version: pb_str_of(pb_first(&f, 1)),
        boot_version: pb_str_of(pb_first(&f, 2)),
        first_request: pb_varint_of(pb_first(&f, 3)) != 0,
    }
}

pub fn decode_temp(payload: &[u8]) -> TempStatus {
    let f = pb_decode(payload);
    TempStatus {
        box1_temp: pb_float_of(pb_first(&f, 1)),
        box2_temp: pb_float_of(pb_first(&f, 2)),
        ptc1_temp: pb_float_of(pb_first(&f, 3)),
        ptc2_temp: pb_float_of(pb_first(&f, 4)),
        env_temp: pb_float_of(pb_first(&f, 5)),
        env_humidity: pb_float_of(pb_first(&f, 6)),
    }
}

pub fn decode_generic(payload: &[u8]) -> GenericResponse {
    let f = pb_decode(payload);
    GenericResponse {
        code: pb_varint_of(pb_first(&f, 1)),
        msg: String::new(),
    }
}

pub fn decode_filament_info(payload: &[u8]) -> FilamentInfo {
    let f = pb_decode(payload);
    let sku = pb_str_of(pb_first(&f, 3));
    let typ = pb_str_of(pb_first(&f, 4));
    let mut colors: Vec<Vec<i64>> = Vec::new();
    let mut primary_rgb = vec![0, 0, 0];
    if let Some(list) = f.get(&5) {
        for (i, (_, c_data)) in list.iter().enumerate() {
            if let PbValue::Bytes(cd) = c_data {
                let cf = pb_decode(cd);
                let rgba = pb_varint_of(pb_first(&cf, 1)) & 0xFFFFFFFF;
                let r = ((rgba >> 24) & 0xFF) as i64;
                let g = ((rgba >> 16) & 0xFF) as i64;
                let b = ((rgba >> 8) & 0xFF) as i64;
                let a = (rgba & 0xFF) as i64;
                colors.push(vec![r, g, b, a]);
                if i == 0 {
                    primary_rgb = vec![r, g, b];
                }
            }
        }
    }
    if colors.is_empty() {
        colors = vec![vec![0, 0, 0, 255]];
    }
    let ex = decode_range(&f, 6);
    let bd = decode_range(&f, 7);
    let diam_raw = pb_varint_of(pb_first(&f, 8));
    let diameter = if diam_raw > 0 {
        diam_raw as f64 / 100.0
    } else {
        1.75
    };
    FilamentInfo {
        index: pb_varint_of(pb_first(&f, 1)),
        sku: sku.clone(),
        type_name: typ.clone(),
        brand: String::new(),
        color: primary_rgb,
        colors,
        extruder_temp: ex,
        hotbed_temp: bd,
        diameter,
        total: pb_varint_of(pb_first(&f, 9)),
        remainder: pb_varint_of(pb_first(&f, 11)),
        code: pb_varint_of(pb_first(&f, 12)),
        rfid: if sku.is_empty() && typ.is_empty() { 1 } else { 2 },
    }
}

fn decode_range(f: &PbFields, num: u32) -> TempRange {
    let mut range = TempRange { min: 0, max: 0 };
    if let Some(PbValue::Bytes(d)) = f.get(&num).and_then(|l| l.first()).map(|(_, v)| v) {
        let df = pb_decode(d);
        range.min = pb_varint_of(pb_first(&df, 1));
        range.max = pb_varint_of(pb_first(&df, 2));
    }
    range
}

#[derive(Debug, Clone, serde::Serialize)]
pub struct FeedInfo {
    /// Motor steps commanded.
    pub steps: i64,
    /// Length commanded (mm).
    pub length: i64,
    /// Length measured by the encoder (mm).
    pub decoder: i64,
}

/// Decode GET_FEED_INFO (cmd 76): repeated FeedInfo {steps, length,
/// decoder} per slot — the diagnostic log shape from the firmware
/// analysis (gklib logs "[idx] steps,length,decoder").
pub fn decode_feed_info(payload: &[u8]) -> Vec<FeedInfo> {
    let f = pb_decode(payload);
    let mut out = Vec::new();
    if let Some(list) = f.get(&1) {
        for (_, entry) in list {
            if let PbValue::Bytes(ed) = entry {
                let ef = pb_decode(ed);
                out.push(FeedInfo {
                    steps: pb_varint_of(pb_first(&ef, 1)),
                    length: pb_varint_of(pb_first(&ef, 2)),
                    decoder: pb_varint_of(pb_first(&ef, 3)),
                });
            }
        }
    }
    out
}

// ---- Discovery / assignment ------------------------------------------------

pub fn build_discover_packet(seq: u16) -> Vec<u8> {
    build_packet(CMD_DISCOVER_DEVICE, &[], seq, FLAG_REQUEST)
}

pub fn build_assign_id_packet(uid1: u32, uid2: u32, uid3: u32, dev_id: u32, seq: u16) -> Vec<u8> {
    let mut payload = pb_uint32(1, uid1);
    payload.extend(pb_uint32(2, uid2));
    payload.extend(pb_uint32(3, uid3));
    payload.extend(pb_uint32(4, dev_id));
    build_packet(CMD_ASSIGN_DEVICE_ID, &payload, seq, FLAG_REQUEST)
}

pub fn parse_discover_response(payload: &[u8]) -> (u32, u32, u32) {
    let f = pb_decode(payload);
    (
        pb_varint_of(pb_first(&f, 1)) as u32,
        pb_varint_of(pb_first(&f, 2)) as u32,
        pb_varint_of(pb_first(&f, 3)) as u32,
    )
}

// ---- Build request payloads for the tools ----------------------------------

pub fn feed_or_rollback_payload(index: u32, speed: u32, length: u32, mode: u32) -> Vec<u8> {
    let mut p = pb_uint32(1, index);
    p.extend(pb_uint32(2, speed));
    p.extend(pb_uint32(3, length));
    p.extend(pb_uint32(4, mode));
    p
}

pub fn drying_payload(temp: u32, duration: u32) -> Vec<u8> {
    let mut p = pb_uint32(1, temp);
    p.extend(pb_uint32(2, duration));
    p
}

pub fn set_feed_check_payload(check_len: u32, error_len: u32) -> Vec<u8> {
    let mut p = pb_uint32(1, check_len);
    p.extend(pb_uint32(2, error_len));
    p
}

// ---- IAP firmware-flash payloads ------------------------------------------
// Field layout verified from the hakimio OTA updater
// (https://gist.github.com/hakimio/39c71fa7174e699c6470b7c79323b189), a
// working implementation of the sequence reverse-engineered from gklib
// 2.7.0.9. The ACE flashes into an OTA staging area at 0x08024000.

/// ACE 2 OTA staging base — CMD 3 accepts the first chunk only when the
/// address equals this value.
pub const IAP_FLASH_BASE: u32 = 0x0802_4000;
/// Firmware data bytes per IAP_FIRMWARE chunk (gklib: ceil(size / 64)).
pub const IAP_CHUNK_SIZE: usize = 64;
/// Max protobuf payload per UART frame (BuildRequest in gklib).
pub const MAX_FRAME_PAYLOAD: usize = 100;

/// IAP_UPGRADE request: UpgradeRequest {size=1, crc=2, version=3}. The
/// crc is CRC-16/Kermit over the complete firmware image, stored as a
/// uint32 (matches gklib OtaStart).
pub fn iap_upgrade_payload(size: u32, image_crc: u32, version: &str) -> Vec<u8> {
    let mut p = pb_uint32(1, size);
    p.extend(pb_uint32(2, image_crc));
    p.extend(pb_string(3, version));
    p
}

/// IAP_FIRMWARE request: FirmwareRequest {address=1, firmware=2}.
pub fn iap_firmware_payload(address: u32, chunk: &[u8]) -> Vec<u8> {
    let mut p = pb_uint32(1, address);
    p.extend(pb_bytes(2, chunk));
    p
}

#[cfg(test)]
mod tests {
    use super::*;

    fn crc16_nibble_ref(data: &[u8]) -> u16 {
        let mut crc: u16 = 0xFFFF;
        for &byte in data {
            let mut d = byte as u16;
            d ^= crc & 0xFF;
            d ^= (d & 0x0F) << 4;
            crc = ((d << 8) | (crc >> 8)) ^ (d >> 4) ^ (d << 3);
        }
        crc & 0xFFFF
    }

    fn crc16_table_ref(data: &[u8]) -> u16 {
        let mut table = [0u16; 256];
        for (i, entry) in table.iter_mut().enumerate() {
            let mut crc = i as u16;
            for _ in 0..8 {
                crc = if crc & 1 != 0 { (crc >> 1) ^ 0x8408 } else { crc >> 1 };
            }
            *entry = crc;
        }
        let mut crc: u16 = 0xFFFF;
        for &byte in data {
            crc = (crc >> 8) ^ table[((crc ^ byte as u16) & 0xFF) as usize];
        }
        crc
    }

    #[test]
    fn crc_matches_independent_implementations() {
        let samples: [&[u8]; 5] = [b"", b"\x00", b"\xff", b"123456789", b"\x00\x80\x01\x02\x03\x64"];
        for s in samples {
            assert_eq!(crc16_kermit(s), crc16_nibble_ref(s), "nibble ref for {s:?}");
            assert_eq!(crc16_kermit(s), crc16_table_ref(s), "table ref for {s:?}");
        }
        assert_eq!(crc16_kermit(b"123456789"), 0x6F91);
        assert_eq!(crc16_kermit(b""), 0xFFFF);
    }

    #[test]
    fn packet_roundtrip() {
        let cases: [(u8, &[u8], u16); 4] = [
            (CMD_GET_STATUS, &[], 1),
            (CMD_FEED_OR_ROLLBACK, &[0x08, 0x01, 0x10, 0x32, 0x18, 0xe8, 0x07, 0x20, 0x00], 3),
            (CMD_ASSIGN_DEVICE_ID, &[0x08, 0x01, 0x10, 0x02, 0x18, 0x03, 0x20, 0x01], 2),
            (CMD_DRYING, &[0x08, 0x3c, 0x10, 0xf0, 0x01], 0x1234),
        ];
        for (cmd, payload, seq) in cases {
            let pkt = build_packet(cmd, payload, seq, FLAG_REQUEST);
            let mut buf = pkt.clone();
            let packets = parse_stream(&mut buf);
            assert_eq!(packets.len(), 1, "one packet for cmd {cmd}");
            assert!(buf.is_empty(), "no leftover for cmd {cmd}");
            let p = &packets[0];
            assert_eq!(p.cmd, cmd);
            assert_eq!(p.seq, seq);
            assert_eq!(p.payload, payload);
            assert!(!p.is_resp);
        }
        // Response flag
        let pkt = build_packet(CMD_GET_STATUS, &[], 5, FLAG_RESPONSE);
        let mut buf = pkt.clone();
        let packets = parse_stream(&mut buf);
        assert!(packets[0].is_resp);
    }

    #[test]
    fn parse_fragmented_and_desync() {
        let p1 = build_packet(CMD_GET_INFO, &[], 1, FLAG_REQUEST);
        let p2 = build_packet(CMD_GET_TEMP, &[], 2, FLAG_REQUEST);
        // Byte-by-byte feed: nothing until the frame is complete.
        let mut buf: Vec<u8> = Vec::new();
        let mut got = 0;
        for (i, b) in p1.iter().enumerate() {
            buf.push(*b);
            let packets = parse_stream(&mut buf);
            if i < p1.len() - 1 {
                assert!(packets.is_empty(), "no packet before complete at byte {i}");
            } else {
                got += packets.len();
            }
        }
        assert_eq!(got, 1);
        // Two frames in one buffer.
        let mut buf = p1.clone();
        buf.extend_from_slice(&p2);
        let packets = parse_stream(&mut buf);
        assert_eq!(packets.len(), 2);
        // Garbage prefix skipped.
        let mut buf = vec![0xDE, 0xAD, 0xBE, 0xEF];
        buf.extend_from_slice(&p1);
        let packets = parse_stream(&mut buf);
        assert_eq!(packets.len(), 1);
        assert_eq!(packets[0].seq, 1);
        // Bad CRC frame discarded, next frame still parsed.
        let mut bad = p1.clone();
        bad[9] ^= 0xFF;
        let mut buf = bad;
        buf.extend_from_slice(&p2);
        let packets = parse_stream(&mut buf);
        assert_eq!(packets.len(), 1);
        assert_eq!(packets[0].seq, 2);
        // Wrong end marker discarded.
        let mut bad2 = p1.clone();
        let n = bad2.len();
        bad2[n - 1] = 0xFD;
        let mut buf = bad2;
        buf.extend_from_slice(&p2);
        let packets = parse_stream(&mut buf);
        assert_eq!(packets.len(), 1);
        assert_eq!(packets[0].seq, 2);
    }

    #[test]
    fn pb_roundtrip() {
        let payload = [pb_uint32(1, 2), pb_uint32(2, 50), pb_uint32(3, 1000), pb_uint32(4, 0)].concat();
        let f = pb_decode(&payload);
        assert_eq!(pb_varint_of(pb_first(&f, 1)), 2);
        assert_eq!(pb_varint_of(pb_first(&f, 2)), 50);
        assert_eq!(pb_varint_of(pb_first(&f, 3)), 1000);
        assert_eq!(pb_varint_of(pb_first(&f, 4)), 0);
        let f = pb_decode(&pb_bool(3, true));
        assert_eq!(pb_varint_of(pb_first(&f, 3)), 1);
        let f = pb_decode(&pb_string(1, "hello"));
        assert_eq!(pb_str_of(pb_first(&f, 1)), "hello");
    }

    #[test]
    fn decode_status_shape() {
        let s0 = [pb_uint32(1, SLOT_FEEDING), pb_uint32(2, FILAMENT_IDENTIFIED)].concat();
        let s1 = [pb_uint32(1, SLOT_READY), pb_uint32(2, FILAMENT_EMPTY)].concat();
        let mut field9 = pb_varint(((9u64) << 3) | 2);
        field9.extend(pb_varint(s0.len() as u64));
        field9.extend_from_slice(&s0);
        field9.extend(pb_varint(((9u64) << 3) | 2));
        field9.extend(pb_varint(s1.len() as u64));
        field9.extend_from_slice(&s1);
        let dry = [pb_uint32(1, 2), pb_uint32(2, 55), pb_uint32(3, 240), pb_uint32(4, 180)].concat();
        let mut field2 = pb_varint(((2u64) << 3) | 2);
        field2.extend(pb_varint(dry.len() as u64));
        field2.extend_from_slice(&dry);
        let mut payload = field9;
        payload.extend_from_slice(&field2);
        payload.extend_from_slice(&pb_uint32(3, 24));
        payload.extend_from_slice(&pb_uint32(4, 45));
        payload.extend_from_slice(&pb_uint32(7, 2));
        let st = decode_status(&payload);
        assert_eq!(st.status, "busy");
        assert_eq!(st.action, "feeding");
        assert_eq!(st.slots[0].status, "feeding");
        assert_eq!(st.slots[0].rfid, 2);
        assert_eq!(st.slots[1].status, "empty");
        assert_eq!(st.temp, 24);
        assert_eq!(st.humidity, 45);
        assert_eq!(st.feed_assist_count, 2);
        let dry = st.dryer_status.expect("dryer");
        assert_eq!(dry.status, "keeping");
        assert_eq!(dry.target_temp, 55);
        assert_eq!(dry.duration, 240);
        assert_eq!(dry.remain_time, 180);
        // Idle device derives ready.
        let s2 = [pb_uint32(1, SLOT_READY), pb_uint32(2, FILAMENT_IDENTIFIED)].concat();
        let mut field9b = pb_varint(((9u64) << 3) | 2);
        field9b.extend(pb_varint(s2.len() as u64));
        field9b.extend_from_slice(&s2);
        assert_eq!(decode_status(&field9b).status, "ready");
        // Error slot mapping.
        let s3 = [pb_uint32(1, 0x83), pb_uint32(2, FILAMENT_IDENTIFIED)].concat();
        let mut field9c = pb_varint(((9u64) << 3) | 2);
        field9c.extend(pb_varint(s3.len() as u64));
        field9c.extend_from_slice(&s3);
        assert_eq!(decode_status(&field9c).slots[0].status, "assist_error");
    }

    #[test]
    fn discover_assign() {
        let pkt = build_discover_packet(1);
        let mut buf = pkt.clone();
        let packets = parse_stream(&mut buf);
        assert_eq!(packets[0].cmd, CMD_DISCOVER_DEVICE);
        assert_eq!(packets[0].seq, 1);
        let uids = (0x12345678, 0x9ABCDEF0, 0x0F0E0D0C);
        let pkt = build_assign_id_packet(uids.0, uids.1, uids.2, 1, 2);
        let mut buf = pkt.clone();
        let packets = parse_stream(&mut buf);
        assert_eq!(packets[0].cmd, CMD_ASSIGN_DEVICE_ID);
        let f = pb_decode(&packets[0].payload);
        assert_eq!(pb_varint_of(pb_first(&f, 1)) as u32, uids.0);
        assert_eq!(pb_varint_of(pb_first(&f, 2)) as u32, uids.1);
        assert_eq!(pb_varint_of(pb_first(&f, 3)) as u32, uids.2);
        assert_eq!(pb_varint_of(pb_first(&f, 4)), 1);
        let resp = [pb_uint32(1, uids.0), pb_uint32(2, uids.1), pb_uint32(3, uids.2)].concat();
        assert_eq!(parse_discover_response(&resp), uids);
    }
}
