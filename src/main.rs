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

//! acepro2-mmu daemon: the Rust core of the Klipper ACE 2 Pro driver.
//!
//! The Klipper shim (klippy/extras) spawns this binary and speaks stdio
//! JSON lines with it. stdout carries ONLY JSON responses; everything
//! else goes to stderr.
//!
//! Transport: CH340/CH343 USB-RS485 adapter at 230400 baud, protobuf
//! protocol (src/ace2.rs), DISCOVER/ASSIGN handshake (src/serial.rs).
//! A background thread polls get_status every 0.5 s into a cache (also
//! serving as the keepalive), and reconnects with a 1 s retry when the
//! device drops.
//!
//! IPC contract (pinned by docs/COMMANDS.md section 3 and
//! tests/test_ipc_contract.py): request  {"id":N,"method":M,"params":P}
//! response {"id":N,"response":<v1-dict>} where a query v1-dict is
//! {"result":{...}} and an ack v1-dict is {"code":0,"msg":""} — exactly
//! the shapes the reference Python driver's callbacks consume.

mod ace2;
mod serial;

use std::io::{BufRead, Write};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

use anyhow::{anyhow, Result};
use serde_json::{json, Value};

use crate::ace2::DeviceStatus;
use crate::serial::AceConnection;

const POLL_INTERVAL: Duration = Duration::from_millis(500);
const RECONNECT_INTERVAL: Duration = Duration::from_secs(1);
const ROUND_TRIP_TIMEOUT: Duration = Duration::from_secs(2);

fn log(msg: &str) {
    eprintln!("[acepro2-mmu] {msg}");
}

// ---- Mock ACE (scripted, in-process) ---------------------------------------

/// Scripted ACE 2 Pro for --mock: generates real protobuf payloads so
/// the daemon's decode path is exercised identically to a live unit.
struct MockAce {
    slots: [MockSlot; 4],
    temp: i64,
    humidity: i64,
    feed_assist_count: i64,
    version: String,
    boot_version: String,
    first_request: bool,
    dryer_state: i64,
    dryer_target: i64,
    dryer_remain: i64,
    check_len: u32,
    error_len: u32,
}

#[derive(Clone, Copy)]
struct MockSlot {
    state: i64,
    fil: i64,
    speed: u32,
}

impl MockAce {
    fn new() -> Self {
        MockAce {
            slots: [MockSlot { state: 0, fil: 2, speed: 0 }; 4],
            temp: 24,
            humidity: 45,
            feed_assist_count: 0,
            version: "MOCK-1.1.31".into(),
            boot_version: "MOCK-BOOT".into(),
            first_request: true,
            dryer_state: 0,
            dryer_target: 0,
            dryer_remain: 0,
            check_len: 100,
            error_len: 90,
        }
    }

    fn command(&mut self, cmd: u8, payload: &[u8]) -> Vec<u8> {
        match cmd {
            ace2::CMD_GET_STATUS => self.status_payload(),
            ace2::CMD_GET_INFO => {
                let mut p = ace2::pb_string(1, &self.version);
                p.extend(ace2::pb_string(2, &self.boot_version));
                p.extend(ace2::pb_bool(3, self.first_request));
                self.first_request = false;
                p
            }
            ace2::CMD_FEED_OR_ROLLBACK => {
                let f = ace2::pb_decode(payload);
                let index = ace2::pb_varint_of(ace2::pb_first(&f, 1)) as usize;
                let speed = ace2::pb_varint_of(ace2::pb_first(&f, 2)) as u32;
                let mode = ace2::pb_varint_of(ace2::pb_first(&f, 4));
                if index < 4 {
                    let slot = &mut self.slots[index];
                    slot.speed = speed;
                    match mode as u32 {
                        ace2::FEED_MODE_FEED => slot.state = 1, // feeding
                        ace2::FEED_MODE_ROLLBACK => slot.state = 2, // rollback
                        ace2::FEED_MODE_FEED_ASSIST => {
                            slot.state = 3; // assisting
                            self.feed_assist_count += 1;
                        }
                        ace2::FEED_MODE_UNWIND_ASSIST => slot.state = 4,
                        _ => {}
                    }
                }
                ace2::pb_uint32(1, 0)
            }
            ace2::CMD_STOP_FEED_OR_ROLLBACK => {
                let f = ace2::pb_decode(payload);
                let index = ace2::pb_varint_of(ace2::pb_first(&f, 1)) as usize;
                if index < 4 {
                    let slot = &mut self.slots[index];
                    if slot.state == 3 && self.feed_assist_count > 0 {
                        self.feed_assist_count -= 1;
                    }
                    slot.state = 0;
                    slot.speed = 0;
                }
                ace2::pb_uint32(1, 0)
            }
            ace2::CMD_UPDATE_SPEED => {
                let f = ace2::pb_decode(payload);
                let index = ace2::pb_varint_of(ace2::pb_first(&f, 1)) as usize;
                let speed = ace2::pb_varint_of(ace2::pb_first(&f, 2)) as u32;
                if index < 4 {
                    self.slots[index].speed = speed;
                }
                ace2::pb_uint32(1, 0)
            }
            ace2::CMD_DRYING => {
                let f = ace2::pb_decode(payload);
                let temp = ace2::pb_varint_of(ace2::pb_first(&f, 1));
                let duration = ace2::pb_varint_of(ace2::pb_first(&f, 2));
                if temp == 0 {
                    self.dryer_state = 0; // free
                    self.dryer_target = 0;
                    self.dryer_remain = 0;
                } else {
                    self.dryer_state = 2; // keeping
                    self.dryer_target = temp;
                    self.dryer_remain = duration;
                }
                ace2::pb_uint32(1, 0)
            }
            ace2::CMD_SET_FEED_CHECK => {
                let f = ace2::pb_decode(payload);
                self.check_len = ace2::pb_varint_of(ace2::pb_first(&f, 1)) as u32;
                self.error_len = ace2::pb_varint_of(ace2::pb_first(&f, 2)) as u32;
                ace2::pb_uint32(1, 0)
            }
            ace2::CMD_GET_TEMP => {
                let mut p = pb_fixed64(1, 31.5);
                p.extend(pb_fixed64(2, 32.0));
                p.extend(pb_fixed64(3, 55.2));
                p.extend(pb_fixed64(4, 54.8));
                p.extend(pb_fixed64(5, 23.5));
                p.extend(pb_fixed64(6, 42.0));
                p
            }
            ace2::CMD_GET_FILAMENT_INFO => {
                let f = ace2::pb_decode(payload);
                let index = ace2::pb_varint_of(ace2::pb_first(&f, 1)) as u32;
                self.filament_info_payload(index)
            }
            _ => ace2::pb_uint32(1, 0),
        }
    }

    fn status_payload(&self) -> Vec<u8> {
        let mut field9 = Vec::new();
        for slot in &self.slots {
            let mut sd = ace2::pb_uint32(1, slot.state as u32);
            sd.extend(ace2::pb_uint32(2, slot.fil as u32));
            field9.extend(pb_bytes(9, &sd));
        }
        let mut dry = ace2::pb_uint32(1, self.dryer_state as u32);
        dry.extend(ace2::pb_uint32(2, self.dryer_target as u32));
        dry.extend(ace2::pb_uint32(3, self.dryer_remain as u32));
        dry.extend(ace2::pb_uint32(4, self.dryer_remain as u32));
        let mut p = field9;
        p.extend(pb_bytes(2, &dry));
        p.extend(ace2::pb_uint32(3, self.temp as u32));
        p.extend(ace2::pb_uint32(4, self.humidity as u32));
        p.extend(ace2::pb_uint32(7, self.feed_assist_count as u32));
        p
    }

    fn filament_info_payload(&self, index: u32) -> Vec<u8> {
        let rgba: u64 = 0xE60012FF; // ACE red, ARGB
        let color = ace2::pb_uint32(1, rgba as u32);
        let mut ex = ace2::pb_uint32(1, 190);
        ex.extend(ace2::pb_uint32(2, 230));
        let mut bd = ace2::pb_uint32(1, 45);
        bd.extend(ace2::pb_uint32(2, 60));
        let mut p = ace2::pb_uint32(1, index);
        p.extend(ace2::pb_string(3, &format!("MOCK-SKU-{index}")));
        p.extend(ace2::pb_string(4, "PLA"));
        p.extend(pb_bytes(5, &color));
        p.extend(pb_bytes(6, &ex));
        p.extend(pb_bytes(7, &bd));
        p.extend(ace2::pb_uint32(8, 175)); // 1.75 mm
        p.extend(ace2::pb_uint32(9, 1000));
        p.extend(ace2::pb_uint32(11, 750));
        p.extend(ace2::pb_uint32(12, 0));
        p
    }
}

/// Encode a fixed64 (wire type 1) protobuf field — used by the mock to
/// emit the GET_TEMP float fields the firmware sends.
fn pb_fixed64(field: u32, value: f64) -> Vec<u8> {
    let mut v = ace2::pb_varint(((field as u64) << 3) | 1);
    v.extend_from_slice(&value.to_le_bytes());
    v
}

/// Encode a length-delimited (wire type 2) protobuf field over raw bytes.
fn pb_bytes(field: u32, data: &[u8]) -> Vec<u8> {
    let mut v = ace2::pb_varint(((field as u64) << 3) | 2);
    v.extend(ace2::pb_varint(data.len() as u64));
    v.extend_from_slice(data);
    v
}

// ---- Transport -------------------------------------------------------------

enum Transport {
    /// Real serial connection; None while disconnected and retrying.
    Real(Option<AceConnection>),
    /// In-process scripted ACE.
    Mock(MockAce),
}

struct Shared {
    transport: Mutex<Transport>,
    status: Mutex<Option<DeviceStatus>>,
}

fn try_connect() -> Result<AceConnection> {
    let path = match serial::auto_detect_port() {
        Some(p) => p,
        None => return Err(anyhow!("no ACE 2 Pro adapter found under /dev/serial/by-id")),
    };
    let mut conn = AceConnection::open(&path, ace2::BAUD)?;
    match conn.handshake() {
        Ok(uid) => log(&format!(
            "connected to {path}: handshake {}",
            if uid.is_some() {
                "discover+assign ok"
            } else {
                "no discover response; proceeding without assignment"
            }
        )),
        Err(e) => log(&format!("handshake on {path} failed: {e}; proceeding")),
    }
    Ok(conn)
}

/// One poll cycle: refresh the cached status, (re)connecting the real
/// transport when needed. Returns true when a status was refreshed.
fn poll_once(shared: &Shared) -> bool {
    let mut guard = shared.transport.lock().unwrap();
    match &mut *guard {
        Transport::Mock(m) => {
            let st = ace2::decode_status(&m.command(ace2::CMD_GET_STATUS, &[]));
            *shared.status.lock().unwrap() = Some(st);
            true
        }
        Transport::Real(slot) => {
            if slot.is_none() {
                match try_connect() {
                    Ok(c) => *slot = Some(c),
                    Err(e) => {
                        log(&format!("reconnect failed: {e}"));
                        return false;
                    }
                }
            }
            let conn = slot.as_mut().unwrap();
            match conn.command(ace2::CMD_GET_STATUS, &[], ROUND_TRIP_TIMEOUT) {
                Ok(payload) => {
                    let st = ace2::decode_status(&payload);
                    *shared.status.lock().unwrap() = Some(st);
                    true
                }
                Err(e) => {
                    log(&format!("status poll failed ({}); reconnecting", e));
                    *slot = None;
                    false
                }
            }
        }
    }
}

fn poll_loop(shared: Arc<Shared>) {
    loop {
        let ok = poll_once(&shared);
        thread::sleep(if ok {
            POLL_INTERVAL
        } else {
            RECONNECT_INTERVAL
        });
    }
}

// ---- Command dispatch ------------------------------------------------------

/// Run one serial round-trip against the transport. Returns the raw
/// response payload, or an error string when disconnected/failed.
fn serial_command(shared: &Shared, cmd: u8, payload: &[u8]) -> std::result::Result<Vec<u8>, String> {
    let mut guard = shared.transport.lock().unwrap();
    match &mut *guard {
        Transport::Mock(m) => Ok(m.command(cmd, payload)),
        Transport::Real(Some(conn)) => conn
            .command(cmd, payload, ROUND_TRIP_TIMEOUT)
            .map_err(|e| format!("serial error: {e}")),
        Transport::Real(None) => Err("ACE not connected (reconnecting)".into()),
    }
}

fn ack_v1(code: i64, msg: &str) -> Value {
    json!({ "code": code, "msg": msg })
}

/// Dispatch one request and return the v1-dict response value.
fn dispatch(shared: &Shared, method: &str, params: &Value) -> Value {
    let p = |key: &str, default: i64| -> i64 {
        params.get(key).and_then(Value::as_i64).unwrap_or(default)
    };

    match method {
        "get_status" => {
            let guard = shared.status.lock().unwrap();
            match guard.as_ref() {
                Some(st) => json!({ "result": st }),
                None => ack_v1(-1, "no status cached (device not connected)"),
            }
        }
        "get_info" => match serial_command(shared, ace2::CMD_GET_INFO, &[]) {
            Ok(payload) => json!({ "result": ace2::decode_info(&payload) }),
            Err(e) => ack_v1(-1, &e),
        },
        "feed_filament" => {
            let payload = ace2::feed_or_rollback_payload(
                p("index", 0) as u32,
                p("speed", 50) as u32,
                p("length", 0) as u32,
                ace2::FEED_MODE_FEED,
            );
            generic_ack(shared, ace2::CMD_FEED_OR_ROLLBACK, &payload)
        }
        "unwind_filament" => {
            let payload = ace2::feed_or_rollback_payload(
                p("index", 0) as u32,
                p("speed", 25) as u32,
                p("length", 0) as u32,
                ace2::FEED_MODE_ROLLBACK,
            );
            generic_ack(shared, ace2::CMD_FEED_OR_ROLLBACK, &payload)
        }
        "stop_feed_filament" | "stop_unwind_filament" => {
            let payload = ace2::pb_uint32(1, p("index", 0) as u32);
            generic_ack(shared, ace2::CMD_STOP_FEED_OR_ROLLBACK, &payload)
        }
        "start_feed_assist" => {
            let payload = ace2::feed_or_rollback_payload(
                p("index", 0) as u32,
                ace2::FEED_ASSIST_SPEED,
                0,
                ace2::FEED_MODE_FEED_ASSIST,
            );
            generic_ack(shared, ace2::CMD_FEED_OR_ROLLBACK, &payload)
        }
        "stop_feed_assist" => {
            let payload = ace2::pb_uint32(1, p("index", 0) as u32);
            generic_ack(shared, ace2::CMD_STOP_FEED_OR_ROLLBACK, &payload)
        }
        "update_speed" | "update_feeding_speed" => {
            let mut payload = ace2::pb_uint32(1, p("index", 0) as u32);
            payload.extend(ace2::pb_uint32(2, p("speed", 50) as u32));
            generic_ack(shared, ace2::CMD_UPDATE_SPEED, &payload)
        }
        "update_unwinding_speed" => {
            let mut payload = ace2::pb_uint32(1, p("index", 0) as u32);
            payload.extend(ace2::pb_uint32(2, p("speed", 25) as u32));
            generic_ack(shared, ace2::CMD_UPDATE_SPEED, &payload)
        }
        "drying" => {
            let mut payload = ace2::drying_payload(p("temp", 0) as u32, p("duration", 0) as u32);
            let auto_roll = params.get("auto_roll").and_then(Value::as_bool).unwrap_or(false);
            payload.extend(ace2::pb_bool(3, auto_roll));
            generic_ack(shared, ace2::CMD_DRYING, &payload)
        }
        "drying_stop" => generic_ack(shared, ace2::CMD_DRYING, &ace2::drying_payload(0, 0)),
        "set_feed_check" => {
            let payload = ace2::set_feed_check_payload(p("check_len", 100) as u32, p("error_len", 90) as u32);
            generic_ack(shared, ace2::CMD_SET_FEED_CHECK, &payload)
        }
        "get_temp" => match serial_command(shared, ace2::CMD_GET_TEMP, &[]) {
            Ok(payload) => json!({ "result": ace2::decode_temp(&payload) }),
            Err(e) => ack_v1(-1, &e),
        },
        "get_filament_info" => {
            let payload = ace2::pb_uint32(1, p("index", 0) as u32);
            match serial_command(shared, ace2::CMD_GET_FILAMENT_INFO, &payload) {
                Ok(resp) => json!({ "result": ace2::decode_filament_info(&resp) }),
                Err(e) => ack_v1(-1, &e),
            }
        }
        _ => ack_v1(-1, &format!("unknown method '{method}'")),
    }
}

fn generic_ack(shared: &Shared, cmd: u8, payload: &[u8]) -> Value {
    match serial_command(shared, cmd, payload) {
        Ok(resp) => {
            let g = ace2::decode_generic(&resp);
            ack_v1(g.code, &g.msg)
        }
        Err(e) => ack_v1(-1, &e),
    }
}

// ---- Main ------------------------------------------------------------------

fn print_usage() {
    eprintln!(
        "acepro2-mmu — Rust driver daemon for the Anycubic ACE 2 Pro\n\
         \n\
         usage: acepro2-mmu [--serial <path>] [--mock]\n\
         \n\
         options:\n\
         \x20 --serial <path>  serial device (default: auto-detect CH340/CH343 by-id)\n\
         \x20 --mock           run against an in-process scripted ACE (no hardware)\n\
         \x20 --help           show this help\n\
         \n\
         speaks stdio JSON lines; stdout carries only responses"
    );
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut serial_path: Option<String> = None;
    let mut mock = false;

    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--serial" => {
                i += 1;
                serial_path = args.get(i).cloned();
            }
            "--mock" => mock = true,
            "--help" | "-h" => {
                print_usage();
                return;
            }
            other => {
                eprintln!("unknown argument: {other}");
                print_usage();
                std::process::exit(2);
            }
        }
        i += 1;
    }

    let transport = if mock {
        log("mock mode: no hardware required");
        Transport::Mock(MockAce::new())
    } else {
        let path = serial_path.clone().unwrap_or_else(|| {
            serial::auto_detect_port()
                .unwrap_or_else(|| "/dev/serial/by-id/<adapter>".into())
        });
        log(&format!("serial mode: target {}", &path));
        Transport::Real(None)
    };
    let shared = Arc::new(Shared {
        transport: Mutex::new(transport),
        status: Mutex::new(None),
    });

    // Seed the cache once so mock-mode queries never race the poll thread.
    poll_once(&shared);
    let poller = Arc::clone(&shared);
    thread::spawn(move || poll_loop(poller));

    log("command server ready on stdio");
    let stdin = std::io::stdin();
    let stdout = std::io::stdout();
    let mut out = stdout.lock();
    let lines = stdin.lock().lines();

    for line in lines {
        let line = match line {
            Ok(l) => l,
            Err(_) => break,
        };
        if line.trim().is_empty() {
            continue;
        }
        let request: Value = match serde_json::from_str(&line) {
            Ok(v) => v,
            Err(e) => {
                let resp = json!({ "id": Value::Null, "response": ack_v1(-1, &format!("malformed request: {e}")) });
                let _ = writeln!(out, "{resp}");
                let _ = out.flush();
                continue;
            }
        };
        let id = request.get("id").cloned().unwrap_or(Value::Null);
        let method = request.get("method").and_then(Value::as_str).unwrap_or("");
        let params = request.get("params").cloned().unwrap_or_else(|| json!({}));
        let v1 = dispatch(&shared, method, &params);
        let resp = json!({ "id": id, "response": v1 });
        if writeln!(out, "{resp}").is_err() || out.flush().is_err() {
            log("stdout closed; exiting");
            break;
        }
    }
    log("stdin closed; exiting");
}
