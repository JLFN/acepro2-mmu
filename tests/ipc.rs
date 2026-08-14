//! Integration test: spawn the daemon with --mock and drive the stdio
//! JSON-lines protocol end to end. Pins the IPC contract the Klipper
//! shim depends on (docs/COMMANDS.md section 3).

use std::io::{BufRead, BufReader, Write};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{channel, RecvTimeoutError};
use std::thread;
use std::time::Duration;

use serde_json::{json, Value};

struct Daemon {
    child: Child,
    stdin: ChildStdin,
    rx: std::sync::mpsc::Receiver<String>,
    next_id: u64,
}

impl Daemon {
    fn spawn() -> Daemon {
        let mut child = Command::new(env!("CARGO_BIN_EXE_acepro2-mmu"))
            .arg("--mock")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .expect("spawn daemon --mock");
        let stdin = child.stdin.take().expect("child stdin");
        let stdout = child.stdout.take().expect("child stdout");
        let (tx, rx) = channel();
        thread::spawn(move || {
            let reader = BufReader::new(stdout);
            for line in reader.lines() {
                match line {
                    Ok(l) => {
                        if tx.send(l).is_err() {
                            break;
                        }
                    }
                    Err(_) => break,
                }
            }
        });
        Daemon {
            child,
            stdin,
            rx,
            next_id: 1,
        }
    }

    fn request(&mut self, method: &str, params: Value) -> Value {
        let id = self.next_id;
        self.next_id += 1;
        let req = json!({ "id": id, "method": method, "params": params });
        writeln!(self.stdin, "{req}").expect("write request");
        self.stdin.flush().expect("flush request");
        // Read lines until the matching id arrives (the poll thread does
        // not write to stdout, so every line is a response).
        loop {
            match self.rx.recv_timeout(Duration::from_secs(5)) {
                Ok(line) => {
                    let v: Value = serde_json::from_str(&line).expect("valid json response");
                    if v["id"] == json!(id) {
                        return v;
                    }
                }
                Err(RecvTimeoutError::Timeout) => panic!("timed out waiting for response to {method}"),
                Err(RecvTimeoutError::Disconnected) => panic!("daemon exited while waiting for {method}"),
            }
        }
    }

    fn response(&mut self, method: &str, params: Value) -> Value {
        self.request(method, params)["response"].clone()
    }
}

impl Drop for Daemon {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[test]
fn get_status_returns_v1_result_shape() {
    let mut d = Daemon::spawn();
    let resp = d.response("get_status", json!({}));
    assert!(resp["result"].is_object(), "query responses carry a result: {resp}");
    let result = &resp["result"];
    assert_eq!(result["status"], "ready");
    assert_eq!(result["temp"], 24);
    assert_eq!(result["humidity"], 45);
    let slots = result["slots"].as_array().expect("slots array");
    assert_eq!(slots.len(), 4);
    assert_eq!(slots[0]["status"], "ready");
    assert_eq!(slots[0]["rfid"], 2);
    assert!(result["dryer_status"]["status"].is_string());
    assert!(result["action"].is_string());
    assert!(result["feed_assist_count"].is_number());
}

#[test]
fn feed_ack_and_state_transition() {
    let mut d = Daemon::spawn();
    let ack = d.response("feed_filament", json!({"index": 0, "length": 100, "speed": 50}));
    assert_eq!(ack["code"], 0, "feed ack: {ack}");
    assert!(ack["msg"].is_string());

    // Feed leaves the slot busy in the cached status (poll interval 500 ms).
    thread::sleep(Duration::from_millis(700));
    let resp = d.response("get_status", json!({}));
    assert_eq!(resp["result"]["slots"][0]["status"], "feeding");

    let ack = d.response("stop_feed_filament", json!({"index": 0}));
    assert_eq!(ack["code"], 0);
    thread::sleep(Duration::from_millis(700));
    let resp = d.response("get_status", json!({}));
    assert_eq!(resp["result"]["slots"][0]["status"], "ready");
}

#[test]
fn unknown_method_returns_error_ack() {
    let mut d = Daemon::spawn();
    let resp = d.response("no_such_method", json!({}));
    assert_eq!(resp["code"], -1);
    assert!(resp["msg"].as_str().unwrap().contains("unknown method"));
}

#[test]
fn get_temp_and_filament_info_shapes() {
    let mut d = Daemon::spawn();
    let temp = d.response("get_temp", json!({}));
    let r = &temp["result"];
    assert!(r["box1_temp"].is_f64());
    assert!(r["box2_temp"].is_f64());
    assert!(r["ptc1_temp"].is_f64());
    assert!(r["ptc2_temp"].is_f64());
    assert!(r["env_temp"].is_f64());
    assert!(r["env_humidity"].is_f64());

    let info = d.response("get_filament_info", json!({"index": 2}));
    let r = &info["result"];
    assert_eq!(r["index"], 2);
    assert_eq!(r["diameter"], 1.75);
    assert_eq!(r["sku"], "MOCK-SKU-2");
    assert_eq!(r["type"], "PLA");
    assert_eq!(r["colors"][0].as_array().unwrap().len(), 4);
}

#[test]
fn set_dry_temp_and_feed_info_shapes() {
    let mut d = Daemon::spawn();
    let ack = d.response("set_dry_temp", json!({"temp": 50}));
    assert_eq!(ack["code"], 0, "set_dry_temp ack: {ack}");

    let feed = d.response("get_feed_info", json!({}));
    let r = &feed["result"];
    let entries = r.as_array().expect("feed info array");
    assert_eq!(entries.len(), 4, "one entry per slot");
    for entry in entries {
        assert!(entry["steps"].is_number(), "steps field: {entry}");
        assert!(entry["length"].is_number(), "length field: {entry}");
        assert!(entry["decoder"].is_number(), "decoder field: {entry}");
    }
}

#[test]
fn firmware_flash_updates_mock_version() {
    // Build a small fake image (300 bytes) in a temp dir.
    let dir = std::env::temp_dir().join("acepro2-mmu-ipc-test");
    std::fs::create_dir_all(&dir).unwrap();
    let fw_path = dir.join("test_fw.bin");
    let image: Vec<u8> = (0..300u32).map(|i| ((i * 7) & 0xFF) as u8).collect();
    std::fs::write(&fw_path, &image).unwrap();

    let mut d = Daemon::spawn();
    let before = d.response("get_info", json!({}));
    assert_eq!(before["result"]["version"], "MOCK-1.1.31");

    let flash = d.response(
        "firmware_flash",
        json!({"path": fw_path.to_str().unwrap(), "version": "1.2.99"}),
    );
    assert!(flash["result"]["flashed"] == json!(true), "flash result: {flash}");
    assert_eq!(flash["result"]["size"], 300);
    assert_eq!(flash["result"]["chunks"], 5, "ceil(300 / 64)");
    assert!(flash["result"]["crc16"].as_str().unwrap().starts_with("0x"));

    let after = d.response("get_info", json!({}));
    assert_eq!(after["result"]["version"], "MOCK-1.2.99");
    std::fs::remove_dir_all(&dir).ok();
}
