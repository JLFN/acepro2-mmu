---
project: acepro2-mmu
plan_start_commit: 6369a13
last_updated_commit: 7694095
branch: main
remote: https://github.com/JLFN/acepro2-mmu.git
handoff_written_at_context_usage: 19 (signals.json: 209342/1048576)
handoff_written_at: 2026-08-15T00:10:00Z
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

2. Current state (2026-08-15 — Unit 2 COMPLETE, pushed)

- Unit 1 (6369a13): docs + config/ace.cfg, verified against the
  ACE-2-only Python driver (ACEPROSV08/).
- Unit 2 (426a2fb, 7694095): Rust daemon complete — src/ace2.rs
  (full documented 33-command protocol surface), src/serial.rs,
  src/main.rs (--serial/--mock, 0.5 s poll cache + reconnect, stdio
  JSON-lines server). Surface now: the 16 original v1 methods plus
  set_dry_temp, get_feed_info, firmware_flash (verified IAP sequence;
  poll thread stands aside mid-flash). 12 Rust tests + 37-check
  IPC-contract test green; release binary in bin/.
- Pushed 2026-08-15 to PUBLIC https://github.com/JLFN/acepro2-mmu
  (visibility verified isPrivate=false before push). Remote configured.
- Firmware research (this session): dump is impossible over the
  protocol (no flash read-back); flash (IAP cmd 2/3/4/5) is verified
  and implemented. The raw ACE2 .bin is delivered by Anycubic's cloud
  OTA to bound printers (filament hub model 40001); the official KS1
  .swu pipeline (encrypted ZIP -> setup.tar.gz -> update_ota.tar ->
  ac_lib.img) carries only an obfuscated ACE blob. Reference package
  saved at ~/ace2-ota-reference/ (KS1_2.7.2.1.swu + ac_lib.img,
  password documented in docs/PROTOCOL.md).
- Repo layout: docs/ (5 files), config/ (ace.cfg + printer.example.cfg),
  README.md, Cargo.toml + Cargo.lock, build/ (embedded canonical
  builder), LICENSE GPL-3.0, ACEPROSV08/ (reference, to be removed in
  Unit 3), tests/, src/, klippy/ (empty, for the shim).

3. Next unit plan — Unit 3: Python shim + packaging (2026-08-15)

Status: not started. Architecture is settled (verified against Klipper
source): klippy loads extras as Python, so a thin shim MUST stay in
klippy/extras; everything else is the Rust daemon (Unit 2), IPC over
stdio JSON lines.

- Phase A — klippy/ace.py: port of ACEPROSV08/extras/ace.py minus the
  serial/protocol layer (now the daemon). Public surface identical:
  register ACE_* commands, create filament_switch_sensor +
  query_endstops for extruder_sensor/toolhead_sensor pins, endless spool
  monitor, inventory via save_variables, ACE_CHANGE_TOOL flow. Transport:
  subprocess.Popen the daemon (config binary:), writer sends JSON lines
  with ids, a reader thread pushes responses into an incoming queue, a
  reactor timer drains it and invokes callbacks (thread-safe dispatch;
  do NOT call gcode APIs from the reader thread). Config adds binary:
  (default acepro2-mmu). Acceptance: shim loads with a stubbed daemon;
  the IPC-contract test passes against the real binary.
- Phase B — packaging (repo-docs skill): README badges/tools table
  (github + license badges, verify each renders), docs/ setup guide
  already present. Remove the Python driver reference (ACEPROSV08/)
  from the deliverable per rule 14 — but only AFTER the shim is
  verified; the 92 Python tests are the spec, the IPC-contract test +
  Rust tests replace them in this repo.
- Phase C — build/verify: canonical builder, OSV scan (osv__osv_map_
  dependencies path=/data/acepro2-mmu), graphify at commit time,
  conventional commits; final commit of the unit carries
  "Unit: 3 complete". Push after the visibility check (rule 6).

4. Next unit plan — Unit 4: on-hardware validation (user action)

- User wires the ACE 2 Pro per docs/WIRING.md, then: list /dev/serial/
  by-id (usb-1a86_*), start Klipper, check klippy.log handshake line,
  ACE_GET_TEMP, short ACE_FEED/ACE_RETRACT, a T0 toolchange, dryer test.
- Bench option: the ace2-mcp server (already built) validates the unit
  over the adapter before the printer install.
- Firmware: once the raw ACE2 .bin is obtained (see docs/PROTOCOL.md
  acquisition paths — cloud OTA capture from a bound Kobra printer, or
  Anycubic support), the firmware_flash method (daemon + MCP) flashes
  it; the image is Anycubic copyrighted material and must NEVER be
  committed to this repo.

6. Project facts a fresh session cannot re-derive

- What exists: /data/acepro2-mmu (branch main, remote
  https://github.com/JLFN/acepro2-mmu.git, PUBLIC). Cargo crate
  (acepro2-mmu) with src/ace2.rs + serial.rs + main.rs; docs/ (5
  files); config/ (ace.cfg + printer.example.cfg); README.md;
  build/ (embedded canonical builder); LICENSE GPL-3.0; tests/
  (ipc.rs + test_ipc_contract.py); ACEPROSV08/ (Python reference, to be
  removed in Unit 3); klippy/ (empty, for the shim).
- Reference projects: /data/acepro-mmu (Python driver + 92-test suite +
  handoff acepro-mmu-handoff.md); /data/ace2-mcp-rs (Rust protocol port
  + MCP server with the same surface incl. firmware_flash; bin/ace2-mcp).
- GitHub: account JLFN (gh authenticated, repo scope). Repo acepro2-mmu
  PUBLIC, GPL-3.0. Visibility must be re-verified before every push.
- Binary name: acepro2-mmu. Shim config option binary: defaults to
  acepro2-mmu on PATH.
- Firmware: raw ACE2 .bin NOT in the repo and never to be committed
  (Anycubic copyright). Reference OTA package at
  ~/ace2-ota-reference/ (KS1_2.7.2.1.swu, ac_lib.img; ZIP password and
  pipeline in docs/PROTOCOL.md). Flash protocol fully verified
  (hakimio OTA updater gist); dump impossible over the protocol.
- Verification: 12 Rust tests + 37 IPC-contract checks green; OSV
  clean (37 packages); canonical builder produced bin/acepro2-mmu.

7. Guardrails and open items

- Global rules: canonical builder (5); OSV scan before every push (10);
  graphify at commit time (12); visibility check immediately before
  every GitHub push (6); no emojis/plain text/conventional commits
  (1-3); Rust deliverable, Python shim is the mandated Klipper binding
  only (14); the raw ACE2 firmware image is copyrighted and never
  committed.
- Project-specific: keep the v1-dict IPC contract byte-stable (the shim
  callbacks and docs depend on it); keep ace2.rs pure data; ACE 2 Pro
  only — no ACE 1 code; firmware_flash is experimental (known-good
  images only).
- OPEN items (next actions, not questions):
  - Execute Unit 3 (klippy/ace.py shim, packaging, remove ACEPROSV08/
    after shim verification, push).
  - Unit 4 on-hardware validation pending the user's wiring; firmware
    flash needs the raw ACE2 .bin (acquisition paths in PROTOCOL.md).
  - Keep docs/COMMANDS.md + docs/KLIPPER.md accurate as the port lands
    (user-requested).

8. Progress and staleness check (run this first, every session)

Progress meter:
    cd /data/acepro2-mmu
    git log --oneline 7694095..HEAD
    git diff --stat 7694095..HEAD
    git log --grep "Unit: .* complete" 7694095..HEAD

Staleness check:
    cd /data/acepro2-mmu && git log --oneline 7694095..HEAD
- Any output means this handoff predates newer commits; read them and
  advance last_updated_commit before trusting sections 3-7.

This document is COMPLETE and self-contained: a new session can execute
Units 3-4 end to end from this file alone.
