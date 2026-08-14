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
// This module is a port of serial.rs from the ace2-mcp-rs project
// (https://github.com/JLFN/ace2-mcp-rs), with the MCP server parts
// removed: only the connection, handshake and seq-tracked round-trip
// survive, plus the by-id auto-detection the daemon needs.

//! ACE 2 Pro serial connection: open the CH340/CH343 adapter at 230400
//! baud, run the DISCOVER/ASSIGN handshake, and do seq-tracked
//! request/response round-trips with a timeout.
//!
//! Port discovery uses /dev/serial/by-id globbing instead of the
//! serialport libudev feature, so the crate builds without a system
//! udev dev package.

use std::io::Write;
use std::time::{Duration, Instant};

use anyhow::{anyhow, Result};

use crate::ace2;

/// Open the adapter, run the handshake, and carry one seq-tracked
/// request/response session. Not thread-safe by itself; the daemon
/// serializes all access through a mutex.
// path/baud kept for parity with the reference port's diagnostics.
#[allow(dead_code)]
pub struct AceConnection {
    port: Box<dyn serialport::SerialPort>,
    pub path: String,
    pub baud: u32,
    seq: u16,
}

impl AceConnection {
    pub fn open(path: &str, baud: u32) -> Result<Self> {
        let port = serialport::new(path, baud)
            .timeout(Duration::from_millis(100))
            .open()
            .map_err(|e| anyhow!("cannot open {} at {} baud: {}", path, baud, e))?;
        Ok(AceConnection {
            port,
            path: path.to_string(),
            baud,
            seq: 0,
        })
    }

    fn next_seq(&mut self) -> u16 {
        self.seq = (self.seq % 0xFFFE) + 1;
        self.seq
    }

    /// DISCOVER (seq 1) + ASSIGN (seq 2). Returns None when no discover
    /// response arrives within the deadline — the reference driver treats
    /// that as non-fatal and proceeds anyway.
    pub fn handshake(&mut self) -> Result<Option<(u32, u32, u32)>> {
        let _ = self.port.clear(serialport::ClearBuffer::Input);
        self.port.write_all(&ace2::build_discover_packet(1))?;
        self.port.flush()?;

        let deadline = Instant::now() + Duration::from_secs(1);
        let mut buf: Vec<u8> = Vec::new();
        let mut uids: Option<(u32, u32, u32)> = None;
        while Instant::now() < deadline && uids.is_none() {
            let mut chunk = [0u8; 256];
            match self.port.read(&mut chunk) {
                Ok(0) | Err(_) => std::thread::sleep(Duration::from_millis(20)),
                Ok(n) => {
                    buf.extend_from_slice(&chunk[..n]);
                    for p in ace2::parse_stream(&mut buf) {
                        if p.is_resp
                            && p.cmd == ace2::CMD_DISCOVER_DEVICE
                            && !p.payload.is_empty()
                        {
                            uids = Some(ace2::parse_discover_response(&p.payload));
                            break;
                        }
                    }
                }
            }
        }

        if let Some((u1, u2, u3)) = uids {
            self.port
                .write_all(&ace2::build_assign_id_packet(u1, u2, u3, 1, 2))?;
            self.port.flush()?;
            std::thread::sleep(Duration::from_millis(200));
            let _ = self.port.clear(serialport::ClearBuffer::Input);
            Ok(Some((u1, u2, u3)))
        } else {
            let _ = self.port.clear(serialport::ClearBuffer::Input);
            Ok(None)
        }
    }

    /// Send one request frame and wait for the matching response (by seq).
    /// Returns the raw response payload; the caller decodes it.
    pub fn command(&mut self, cmd: u8, payload: &[u8], timeout: Duration) -> Result<Vec<u8>> {
        let seq = self.next_seq();
        let pkt = ace2::build_packet(cmd, payload, seq, ace2::FLAG_REQUEST);
        self.port.write_all(&pkt)?;
        self.port.flush()?;
        let response = self.read_response(seq, timeout)?;
        Ok(response)
    }

    fn read_response(&mut self, seq: u16, timeout: Duration) -> Result<Vec<u8>> {
        let mut buf: Vec<u8> = Vec::new();
        let deadline = Instant::now() + timeout;
        loop {
            if !buf.is_empty() {
                let packets = ace2::parse_stream(&mut buf);
                for p in packets {
                    if p.is_resp && p.seq == seq {
                        return Ok(p.payload);
                    }
                }
            }
            if Instant::now() >= deadline {
                return Err(anyhow!(
                    "timeout ({} ms) waiting for response to cmd {} seq {}",
                    timeout.as_millis(),
                    seq,
                    seq
                ));
            }
            let mut chunk = [0u8; 4096];
            match self.port.read(&mut chunk) {
                Ok(n) if n > 0 => buf.extend_from_slice(&chunk[..n]),
                _ => std::thread::sleep(Duration::from_millis(20)),
            }
        }
    }
}

/// Auto-detect the ACE 2 Pro adapter: the first /dev/serial/by-id entry
/// carrying the CH340/CH343 vendor prefix (usb-1a86_* or usb-wch.cn_*).
/// Returns None when no candidate exists.
pub fn auto_detect_port() -> Option<String> {
    let entries = std::fs::read_dir("/dev/serial/by-id").ok()?;
    let mut names: Vec<String> = entries
        .filter_map(|e| e.ok())
        .filter_map(|e| e.file_name().into_string().ok())
        .filter(|n| n.starts_with("usb-1a86_") || n.starts_with("usb-wch.cn_"))
        .collect();
    names.sort();
    names.first().map(|n| format!("/dev/serial/by-id/{}", n))
}
