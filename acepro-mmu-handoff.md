---
project: acepro-mmu
plan_start_commit: d3421f2
last_updated_commit: ea7cccc
branch: main
remote: none
handoff_written_at_context_usage: ~19 (estimate from chat_history bytes; signals.json not yet written)
handoff_written_at: 2026-08-14T23:05:00Z
session_id: 01a001fb-5892-74d1-b416-ac736a554d2c
---

Handoff + executable plan — acepro-mmu (2026-08-14)

Note on the frontmatter: it MUST be the first thing in the file, with
bare values (no inline comments after the value) — the handoff-hooks
parser reads it verbatim. This file is at the hook-managed location
<workspace>/<basename>-handoff.md; the hooks refresh the frontmatter at
SessionEnd/PreCompact and preserve the body byte-for-byte.

0. Rules for writing THIS document (read before editing)

- Only write or replace this file at a clean, verified, committed boundary.
- Hard caps: "Current state" max 15 lines; "Guardrails and open items"
  max 15 lines; "Next unit plan" has no cap.
- Do NOT replay prior units' logs (git log is the record). Fold completed
  unit outcomes into "Current state" and rotate the plan: section 3 holds
  ONLY the next unit.

1. Session protocol (global rule 9)

This project is a sequence of units; each unit ends with a verified,
committed commit set. On completing a unit: read context usage from
~/.opengrok/sessions/%2Fdata%2Facepro-mmu/<session-id>/signals.json
(contextTokensUsed / contextWindowTokens; fallback: chat_history.jsonl
bytes / 4). If below 40%, continue with the next unit; at ~40%, finish
this handoff and launch a fresh session via ~/.local/bin/open-grok-handoff
without asking. The handoff is never a question.

Standing rules in effect:
- Backup (rule 7): at commit time only when a commit changes open-grok config.
- Graphify rebuild (rule 12): at commit time (graphify-rs build --path .
  --output graphify-out --no-llm).
- repo-rag reindex (rule 11): on demand only.
- No remote is configured for this repo, so no push step and no visibility
  check is needed until a remote is added (rule 6 applies then).

2. Current state (2026-08-14 — COMPLETE, verified)

- Unit 1 (f623465): ACE 2 Pro protobuf transport added (extras/ace2_protocol.py,
  ported from hakimio/U1-Ace ace2; v2 writer/reader/handshake in ace.py).
- Unit 2 Phase A (ae577f0, 461b930): wiring reference + pinout/port/cable
  images committed (ACEPROSV08/WIRING.md, img/).
- Unit 3 (ea7cccc): driver is now ACE 2 Pro ONLY. ACE 1 JSON transport,
  device_version, baud option, v1 CRC/reader/writer, find_com_port and the
  ACE Pro connector images removed; PROTOCOL.md replaced with the ACE 2 Pro
  protocol reference; README/WIRING/ace.cfg rewritten for ACE 2 only.
- Verification: 92 tests pass (75 protocol + 17 transport); python3 -m
  py_compile clean; graphify graph rebuilt (200 nodes, 359 edges).
- Decision (user): project targets the ACE 2 Pro exclusively. /data/vivid_mms
  (BIGTREETECH MMS) is NOT usable with the ACE 2 Pro (ViViD pin-level only).
- Environment facts: workspace root /data/acepro-mmu is a git repo (branch
  main, no remote). pyserial NOT installed on this machine (printer env).
- Branch/commit state: see frontmatter and section 6.

3. Next unit plan — Unit 4: ace2-mcp troubleshooting server (2026-08-14)

Status: in progress (crate scaffolded at /data/ace2-mcp-rs, Cargo.toml written;
protocol Rust port, serial manager, tools, build, registration, skill pending).

The user wants an MCP server that talks to the ACE 2 Pro directly over the
serial adapter so it can be bench-tested and troubleshot from a chat session.
Companion project (separate repo): /data/ace2-mcp-rs.

- Phase A — Rust protocol port: src/ace2.rs, 1:1 port of
  ACEPROSV08/extras/ace2_protocol.py (CRC-16/KERMIT, protobuf varint/uint32/
  bool/string, build_packet, parse_stream, command constants, slot-state
  mapping, GET_STATUS/GET_INFO/GET_TEMP/GET_FILAMENT_INFO decoders,
  DISCOVER/ASSIGN builders). Unit tests mirror the Python suite (CRC 0x6F91,
  framing round-trip, fragmentation, bad CRC, protobuf round-trip, status
  shape). Acceptance: cargo test green.
- Phase B — serial manager: src/serial.rs (open by path at 230400 via
  serialport default-features=false, DISCOVER/ASSIGN handshake, seq-tracked
  request/response round-trip with timeout, persistent connection behind a
  Mutex).
- Phase C — tools: src/tools.rs + src/server.rs (rmcp 3.1, #[tool_router],
  stdio). Tools: connect, disconnect, list_ports, get_info, get_status,
  get_temp, get_filament_info, feed, retract, stop, feed_assist, drying,
  drying_stop, set_feed_check, raw (hex frame). Names group under
  ace2-mcp__* in the client.
- Phase D — build/register: bash /data/build/linux/build.sh -p
  /data/ace2-mcp-rs; binary to bin/ace2-mcp and ~/.local/bin/ace2-mcp;
  register [mcp_servers.ace2-mcp] in ~/.opengrok/config.toml; open-grok mcp
  doctor ace2-mcp healthy. OSV scan (rule 10) before delivery.
- Phase E — ship skill (skills/ace2-mcp/SKILL.md copied to
  ~/.opengrok/skills/), repo-docs master template applied to the repo
  (README, LICENSE, .gitignore), graphify at commit time, conventional
  commits.
- Remaining acepro-mmu items (after Unit 4): KlipperScreen v2 status panel
  (KS/acepro.py, Unit 2 Phase B), on-printer validation checklist (Unit 2
  Phase C), per-slot feed/load/retract lengths once the user's tube geometry
  is known.
- Notes: the Python ace2_protocol.py (this repo) is the behavioral authority
  for the Rust port (rule 14: port 1:1); the 92-test Python suite defines the
  expected behavior. Do not invent protobuf field numbers — gist + hakimio
  code are the authority.

4. Project facts a fresh session cannot re-derive

- What exists: /data/acepro-mmu is a git repo (branch main, no remote)
  containing ACEPROSV08/ (the driver: extras/ace.py + extras/ace2_protocol.py,
  ace.cfg, KS/ KlipperScreen panel, PROTOCOL.md for ACE 1, tests/), and a
  gitignored graphify-out/ graph. The driver is installed on a printer by
  symlinking extras/ace.py into the printer's klippy extras and including
  ace.cfg, per the README (per-printer; nothing is installed on this
  machine).
- Companion project (read-only reference, do not confuse): /data/vivid_mms
  holds BIGTREETECH_MMS, the ViViD software — NOT usable with the ACE 2 Pro.
- /data/acepro-mmu/ACEPROSV08/extras/ace2_protocol.py is a pure-data port
  of hakimio/U1-Ace (ace2) src/ace2_protocol.py; the driver integration
  mirrors hakimio's ace_device.py v2 paths.
- Verification: run ACEPROSV08/tests (100 expected). No counts recorded here.

5. Guardrails and open items

- Global rules in effect: yolo mode (rules 6/7/8/9/10); graphify at commit
  time (rule 12); repo-rag on demand (rule 11); visibility check before any
  remote action (rule 6 — no remote yet, so not triggered); no emojis /
  plain text / conventional commits (rules 1-3); no markdown in chat
  output; Python is fine in this repo (Klipper is Python; rule 14 applies
  to Rust projects only).
- Project-specific: ace2_protocol.py stays pure data (no serial/threading);
  the driver is ACE 2 Pro only — no ACE 1 code is reintroduced; the Python
  protocol module is the behavioral authority for the Rust MCP port.
- OPEN items (next actions, not questions):
  - Finish Unit 4: the ace2-mcp Rust server at /data/ace2-mcp-rs (protocol
    port, serial manager, tools, build, register, skill) per section 3.
  - KlipperScreen v2 status panel in KS/acepro.py (Unit 2 Phase B).
  - On-printer validation of the ACE 2 Pro handshake and toolchange pending
    the user's hardware (Unit 2 Phase C checklist).
  - Per-slot feed/load/retract lengths only after the user's tube geometry
    is known.

6. Progress and staleness check (run this first, every session)

Progress meter:
    cd /data/acepro-mmu
    git log --oneline d3421f2..HEAD
    git diff --stat d3421f2..HEAD
    git log --grep "Unit: .* complete" d3421f2..HEAD

Staleness check:
    cd /data/acepro-mmu && git log --oneline f623465..HEAD
- Any output means this handoff predates newer commits; read them and
  advance last_updated_commit before trusting sections 2-5.
- Branch/remote in the frontmatter must match the repo (main, no remote).

This document is COMPLETE and self-contained: a new session can execute
Unit 2 end to end from this file alone.
