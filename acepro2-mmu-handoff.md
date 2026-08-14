---
project: acepro2-mmu
plan_start_commit: 6369a13
last_updated_commit: 6369a13
branch: main
remote: none
handoff_written_at_context_usage: ~40 (estimate from chat_history bytes; signals.json not yet written)
handoff_written_at: 2026-08-14T23:55:00Z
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
location: <workspace>/<basename>-handoff.md. The GitHub remote does not
exist yet; Unit 3 creates it (frontmatter remote must then be updated).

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

2. Current state (2026-08-14 — COMPLETE, verified)

- Unit 1 (6369a13): documentation set + in-branch firmware config
  committed: README.md, docs/COMMANDS.md (every command/macro/method),
  docs/KLIPPER.md (install + config reference), docs/WIRING.md,
  docs/PROTOCOL.md, config/ace.cfg (all [ace] options + T0-T3/TR/CUT_TIP/
  pre/post-toolchange macros). Verified against the ACE-2-only Python
  driver in ACEPROSV08/.
- Repo: /data/acepro2-mmu, branch main, NO remote yet. It is a copy of
  the acepro-mmu project at 4e5c6ba (ACEPROSV08/ Python driver tracked
  as the reference implementation). The stale copied handoff was
  replaced with a redirect to /data/acepro-mmu/acepro-mmu-handoff.md.
- Decision (user): Voron/VzBot-class generic Klipper printer (NOT an
  Anycubic printer); ACE 2 Pro is the MMU. Driver must be as much Rust
  as Klipper allows, all firmware in this branch, public GitHub repo
  acepro2-mmu (account JLFN), GPL-3.0.
- Reference materials in-repo: ACEPROSV08/extras/ace.py +
  ace2_protocol.py (behavioral authority, 92 tests in
  ACEPROSV08/tests/); /data/ace2-mcp-rs has the protocol ported to Rust
  (src/ace2.rs, src/serial.rs, 6 tests) — reuse it (GPL-3.0, license
  fixed 68517be).

3. Next unit plan — Unit 2: Rust driver daemon (2026-08-14)

Status: not started. Architecture is settled (verified this session
against Klipper source): klippy loads extras as Python, so a thin shim
MUST stay in klippy/extras; everything else moves to a Rust daemon the
shim spawns, IPC over stdio JSON lines.

- Phase A — crate layout: Cargo.toml (name acepro2-mmu, license
  GPL-3.0, edition 2021, workspace [workspace] to stay standalone),
  src/ace2.rs (copy from /data/ace2-mcp-rs/src/ace2.rs, add GPL header),
  src/main.rs (the daemon). Delete nothing from ACEPROSV08/ yet.
  Acceptance: cargo build ok; cargo test runs the 6 protocol tests.
- Phase B — daemon (src/main.rs): args --serial <path> (default
  auto-detect by-id usb-1a86_*/usb-wch.cn_* via read_dir) and --mock
  (in-process scripted ACE, no serialport). Behavior:
  - Open at 230400 (serialport default-features=false), DISCOVER/ASSIGN
    handshake (port AceConnection/handshake from ace2-mcp-rs serial.rs).
  - Background poll thread: get_status every 0.5 s into a cached
    DeviceStatus (also serves as keepalive); reconnect loop (retry 1 s)
    on failure.
  - Stdio JSON-lines command server: request {"id":N,"method":M,
    "params":P} -> response {"id":N,"response":<v1-dict>} where v1-dict
    is {"result":{...}} for queries or {"code":N,"msg":""} for acks —
    EXACTLY the shapes the Python driver's callbacks already expect.
    Methods (match docs/COMMANDS.md section 3): get_status (from cache),
    get_info, feed_filament, unwind_filament, stop_feed_filament,
    stop_unwind_filament, start_feed_assist, stop_feed_assist,
    update_speed, update_feeding_speed, update_unwinding_speed, drying,
    drying_stop, set_feed_check, get_temp, get_filament_info.
  - Logs to stderr only; stdout carries ONLY JSON lines.
  Acceptance: with --mock, a get_status request returns a v1-shaped
  result; feed_filament returns code 0.
- Phase C — tests: Rust unit tests (protocol, copied) + integration test
  spawning the binary with --mock and driving the JSON protocol
  (assert get_status result, feed ack, unknown method error). Also a
  Python IPC-contract test (tests/test_ipc_contract.py) that spawns the
  built binary --mock and exercises the same protocol, so the shim's
  contract is pinned. Acceptance: cargo test and the python test green.
- Phase D — keep docs accurate: after the daemon exists, re-check
  docs/COMMANDS.md section 3 and docs/KLIPPER.md against the actual
  binary surface; fix any drift in the same commit.

4. Next unit plan — Unit 3: Python shim + GitHub (2026-08-14)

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
- Phase B — packaging (repo-docs skill): LICENSE GPL-3.0 at root,
  build/ embedded copy of the canonical builder, README badges/tools
  table, docs/ setup guide already present. Remove the Python driver
  reference (ACEPROSV08/) from the deliverable per rule 14 — but only
  AFTER the shim is verified; the 92 Python tests are the spec, the
  IPC-contract test + Rust tests replace them in this repo.
- Phase C — GitHub (rule 6 FIRST): gh repo create JLFN/acepro2-mmu
  --public --source /data/acepro2-mmu --push. Immediately before the
  push, verify visibility: gh repo view JLFN/acepro2-mmu --json
  isPrivate,visibility (must be false/public). Then push; update the
  handoff frontmatter remote and rule 9 memory.
- Phase D — build/verify: canonical builder, OSV scan (osv__osv_map_
  dependencies path=/data/acepro2-mmu), graphify at commit time,
  conventional commits; final commit of the unit carries
  "Unit: 3 complete".

5. Next unit plan — Unit 4: on-hardware validation (user action)

- User wires the ACE 2 Pro per docs/WIRING.md, then: list /dev/serial/
  by-id (usb-1a86_*), start Klipper, check klippy.log handshake line,
  ACE_GET_TEMP, short ACE_FEED/ACE_RETRACT, a T0 toolchange, dryer test.
- Bench option: the ace2-mcp server (already built) validates the unit
  over the adapter before the printer install.

6. Project facts a fresh session cannot re-derive

- What exists: /data/acepro2-mmu (branch main, no remote). docs/ (4
  files), config/ace.cfg (in-branch firmware), README.md, ACEPROSV08/
  (Python reference implementation, to be superseded), .gitignore.
- Reference projects: /data/acepro-mmu (Python driver + 92-test suite +
  handoff acepro-mmu-handoff.md); /data/ace2-mcp-rs (Rust protocol port
  src/ace2.rs + serial.rs, MCP server, its own handoff).
- GitHub: account JLFN (gh authenticated, repo scope). Repo acepro2-mmu
  to be created PUBLIC (user decision), GPL-3.0.
- Binary name: acepro2-mmu. Shim config option binary: defaults to
  acepro2-mmu on PATH.
- Verification: no counts recorded here; see the verify phases above.

7. Guardrails and open items

- Global rules: yolo mode (6/7/8/9/10); canonical builder (5); OSV scan
  before push (10); graphify at commit time (12); visibility check
  before every remote action (6 — first use is the Unit 3 push);
  no emojis/plain text/conventional commits (1-3); Rust deliverable,
  Python shim is the mandated Klipper binding only (14).
- Project-specific: keep the v1-dict IPC contract byte-stable (the shim
  callbacks and docs depend on it); keep ace2.rs pure data; ACE 2 Pro
  only — no ACE 1 code.
- OPEN items (next actions, not questions):
  - Execute Unit 2 (Rust daemon + tests).
  - Execute Unit 3 (shim, packaging, GitHub push with visibility check).
  - Unit 4 on-hardware validation pending the user's wiring.
  - Keep docs/COMMANDS.md + docs/KLIPPER.md accurate as the port lands
    (user-requested).

8. Progress and staleness check (run this first, every session)

Progress meter:
    cd /data/acepro2-mmu
    git log --oneline 6369a13..HEAD
    git diff --stat 6369a13..HEAD
    git log --grep "Unit: .* complete" 6369a13..HEAD

Staleness check:
    cd /data/acepro2-mmu && git log --oneline 6369a13..HEAD
- Any output means this handoff predates newer commits; read them and
  advance last_updated_commit before trusting sections 3-7.

This document is COMPLETE and self-contained: a new session can execute
Units 2-4 end to end from this file alone.
