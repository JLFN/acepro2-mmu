---
project: acepro2-mmu
plan_start_commit: 6369a13
last_updated_commit: fc975c5
branch: main
remote: https://github.com/JLFN/acepro2-mmu.git
handoff_written_at_context_usage: 19 (signals.json: 209342/1048576; fallback ~35)
handoff_written_at: 2026-08-15T00:35:00Z
session_id: 01a001fb-5892-74d1-b416-ac736a554d2c
---
--- handoff probe (auto) ---
=== handoff probe (acepro2-mmu) ===
--- units completed since plan start (6369a13):
  (none)
--- progress diff stat:
acepro2-mmu-handoff.md | 187 +++++++++++++++++++++++++++++++++++++++++++++++++
 1 file changed, 187 insertions(+)
--- staleness (last_updated_commit 6369a13 .. HEAD):
2943a2c docs(handoff): add acepro2-mmu handoff with the Rust driver plan
--- end handoff probe ---


Handoff + executable plan — acepro2-mmu (2026-08-14)

Note on the frontmatter: it MUST be the first thing in the file, with
bare values — the handoff-hooks parser reads it verbatim. Hook-managed
location: <workspace>/<basename>-handoff.md. The GitHub remote exists
now (public JLFN/acepro2-mmu, created and pushed 2026-08-15).

0. Rules for writing THIS document (read before editing)

- Only write or replace this file at a clean, verified, committed
  boundary. Hard caps: "Current state" max 15 lines; "Guardrails and
  open items" max 15 lines; "Next unit plan" has no cap.
- Do NOT replay prior units' logs (git log is the record).

1. Session protocol (global rule 9)

Units end with a verified, committed commit set. On completing a unit,
read context usage from ~/.opengrok/sessions/%2Fdata%2Facepro2-mmu/
<session-id>/signals.json (fallback: chat_history.jsonl bytes / 4).
Below 40%: continue with the next unit. At ~40%: finish this handoff
and launch a fresh session via ~/.local/bin/open-grok-handoff.

Standing rules: canonical builder (rule 5: bash /data/build/linux/build.sh
-p /data/acepro2-mmu); OSV scan before every push/build-for-delivery
(rule 10); graphify rebuild at commit time (rule 12); visibility check
immediately before any GitHub push (rule 6); no emojis / plain text /
conventional commits (rules 1-3); Rust deliverable ships zero Python
except the mandated Klipper binding shim (rule 14).

2. Current state (2026-08-15 — Units 1-3 COMPLETE, pushed)

- Unit 1 (6369a13): docs + config/ace.cfg (verified against the
  ACE-2-only Python reference).
- Unit 2 (426a2fb, 7694095): Rust daemon — src/ace2.rs (full documented
  33-command protocol surface), src/serial.rs, src/main.rs
  (--serial/--mock, poll cache + reconnect, stdio JSON server).
  Surface: 16 v1 methods + set_dry_temp, get_feed_info,
  firmware_flash (verified IAP; poll stands aside mid-flash).
- Unit 3 (fc975c5): klippy/ace.py shim (1:1 port of the reference minus
  serial/protocol; subprocess daemon, reactor dispatch, respawn,
  re-enable assist on reconnect). ACEPROSV08/ removed from the
  deliverable per rule 14 (kept in git history + /data/acepro-mmu).
  README badges (verified) + tests/README.md.
- Tests: 12 Rust tests + IPC-contract test (37 checks) + shim stub
  test (all green on debug and release binaries).
- Pushed to PUBLIC https://github.com/JLFN/acepro2-mmu (visibility
  verified before each push: isPrivate=false).
- Firmware research (verified): dump impossible over the protocol; flash
  (IAP cmd 2/3/4/5) implemented; raw ACE2 .bin is cloud-OTA-delivered
  to bound Anycubic printers (acquisition paths in docs/PROTOCOL.md);
  reference OTA package at ~/ace2-ota-reference/ (never commit the
  image — Anycubic copyright).
- Repo layout: README.md, Cargo.toml + Cargo.lock, LICENSE GPL-3.0,
  build/ (embedded canonical builder), src/ (ace2.rs, serial.rs,
  main.rs), klippy/ace.py, tests/ (ipc.rs, test_ipc_contract.py,
  test_shim_stub.py, README.md), docs/ (5 files), config/ (ace.cfg +
  printer.example.cfg).

3. Next unit plan — Unit 4: on-hardware validation (user action)

- User wires the ACE 2 Pro per docs/WIRING.md, then: list /dev/serial/
  by-id (usb-1a86_*), start Klipper, check klippy.log handshake line,
  ACE_GET_TEMP, short ACE_FEED/ACE_RETRACT, a T0 toolchange, dryer test.
- Bench option: the ace2-mcp server (already built, bin/ace2-mcp)
  validates the unit over the adapter before the printer install; it
  exposes the full surface incl. firmware_flash.
- Firmware: once the raw ACE2 .bin is obtained (docs/PROTOCOL.md
  acquisition paths — cloud OTA capture from a bound Kobra printer, or
  Anycubic support), firmware_flash (daemon method + MCP tool) flashes
  it. The image is Anycubic copyrighted material and must NEVER be
  committed to this repo.
- If the shim misbehaves on real hardware: first check the daemon
  alone (./bin/acepro2-mmu --serial <path>, drive with
  tests/test_ipc_contract.py), then the shim logs; the transport
  contract is pinned, so failures localize to wiring or config.

6. Project facts a fresh session cannot re-derive

- What exists: /data/acepro2-mmu (branch main, remote
  https://github.com/JLFN/acepro2-mmu.git, PUBLIC, pushed through
  fc975c5). Cargo crate (acepro2-mmu) with src/ace2.rs + serial.rs +
  main.rs; klippy/ace.py (the shim); tests/ (ipc.rs,
  test_ipc_contract.py, test_shim_stub.py, README.md); docs/ (5 files);
  config/ (ace.cfg + printer.example.cfg); README.md; build/ (embedded
  canonical builder); LICENSE GPL-3.0. No Python reference in the tree
  (removed per rule 14; spec lives in git history + /data/acepro-mmu).
- Reference projects: /data/acepro-mmu (Python driver + 92-test suite
  + handoff acepro-mmu-handoff.md); /data/ace2-mcp-rs (Rust protocol
  port + MCP server with the same surface incl. firmware_flash;
  bin/ace2-mcp).
- GitHub: account JLFN (gh authenticated, repo scope). Repo acepro2-mmu
  PUBLIC, GPL-3.0. Visibility must be re-verified before every push.
- Binary name: acepro2-mmu. Shim config option binary: defaults to
  acepro2-mmu on PATH.
- Firmware: raw ACE2 .bin NOT in the repo and never to be committed
  (Anycubic copyright). Reference OTA package at
  ~/ace2-ota-reference/ (KS1_2.7.2.1.swu, ac_lib.img; ZIP password and
  pipeline in docs/PROTOCOL.md). Flash protocol fully verified
  (hakimio OTA updater gist); dump impossible over the protocol.
- Verification: 12 Rust tests + 37 IPC-contract checks + shim stub
  checks all green; OSV clean (37 packages); canonical builder
  produced bin/acepro2-mmu.

7. Guardrails and open items

- Global rules: canonical builder (5); OSV scan before every push (10);
  graphify at commit time (12); visibility check immediately before
  every GitHub push (6); no emojis/plain text/conventional commits
  (1-3); Rust deliverable with the shim as the only Python (14); the
  raw ACE2 firmware image is copyrighted and never committed.
- Project-specific: keep the v1-dict IPC contract byte-stable (the shim
  callbacks and docs depend on it); keep ace2.rs pure data; ACE 2 Pro
  only — no ACE 1 code; firmware_flash is experimental (known-good
  images only).
- OPEN items (next actions, not questions):
  - Unit 4 on-hardware validation pending the user's wiring; firmware
    flash needs the raw ACE2 .bin (acquisition paths in PROTOCOL.md).
  - Keep docs/COMMANDS.md + docs/KLIPPER.md accurate as the port lands
    (user-requested).

8. Progress and staleness check (run this first, every session)

Progress meter:
    cd /data/acepro2-mmu
    git log --oneline fc975c5..HEAD
    git diff --stat fc975c5..HEAD
    git log --grep "Unit: .* complete" fc975c5..HEAD

Staleness check:
    cd /data/acepro2-mmu && git log --oneline fc975c5..HEAD
- Any output means this handoff predates newer commits; read them and
  advance last_updated_commit before trusting sections 3-7.

This document is COMPLETE and self-contained: a new session can execute
Unit 4 end to end from this file alone.
