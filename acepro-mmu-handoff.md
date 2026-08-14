---
project: acepro-mmu
plan_start_commit: d3421f2
last_updated_commit: f623465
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

- Newest unit outcome (Unit 1): ACE 2 Pro protobuf transport added to the
  ACEPROSV08 Klipper driver. New file ACEPROSV08/extras/ace2_protocol.py
  (ported from hakimio/U1-Ace ace2, attributed); extras/ace.py refactored
  with device_version auto|ace1|ace2 USB auto-detection, v2 writer/reader/
  DISCOVER-ASSIGN handshake, set_feed_check on connect, ACE_GET_TEMP
  command. ace.cfg and README updated. Committed f623465 on branch main.
- Verification: 100 tests pass (tests/test_ace2_protocol.py: 75;
  tests/test_ace_driver_v2_transport.py: 25, including an ACE 1 JSON
  regression). Run with python3 from ACEPROSV08/; no pyserial/Klipper
  needed. Graphify graph rebuilt (200 nodes, 359 edges).
- Environment facts: workspace root /data/acepro-mmu became a git repo
  this session (git init main; ACEPROSV08/.git removed; upstream baseline
  was szkrisz/ACEPROSV08 at 0311eb3). No remote configured. pyserial is
  NOT installed on this machine (lives in the printer's klippy-env).
- Decision recorded: /data/vivid_mms (BIGTREETECH MMS) is NOT the path for
  the ACE 2 Pro — MMS drives only ViViD pin-level hardware and has no
  serial-device abstraction. Verified by reading its klippy source.
- Branch/commit state: see frontmatter and section 6.

3. Next unit plan — Unit 2: wiring doc + KlipperScreen v2 status (2026-08-14)

Status: not yet started.

- Goal: close the two gaps that do not need printer hardware, so the
  driver is shippable and the user has a wiring reference for the
  physical install.
- Phase A — wiring documentation:
  - Fetch Tareku99's cable wiring from the SnapmakerU1-Extended-Firmware
    PR #531 docs (docs/anycubic_ace.md at commit a60e0fc) and the YouTube
    pinout reference from the PR thread, plus hakimio/U1-Ace ace2 README
    pinout images. Cross-check the ACE 2 Pro RS485 A/B wiring against the
    CH340/CH343 adapter. Acceptance: ACEPROSV08/WIRING.md added with the
    verified pinout, citing the sources, marking any uncertain pin as
    unverified.
  - Note: the ACE Pro connects over plain USB; the ACE 2 Pro requires the
    USB-to-RS485 adapter (confirmed in PR #531 discussion).
- Phase B — KlipperScreen panel for ACE 2 Pro status:
  - ACEPROSV08/KS/acepro.py currently renders ACE 1 fields. Extend it to
    show v2-only data (box/PTC/env temps + humidity via the new
    ACE_GET_TEMP command) when the connected device is an ACE 2 Pro.
    Read KS/acepro.py first; mirror its existing panel structure.
  - Acceptance: panel renders without errors against a stubbed
    ACE_GET_TEMP response; no regression to the ACE 1 panel path.
- Phase C — on-printer validation checklist (executable by the user, not
  by an agent):
  1. Wire CH340/CH343 adapter to ACE 2 Pro RS485 port (WIRING.md).
  2. Verify /dev/serial/by-id/usb-1a86_USB_Single_Serial_* appears; the
     klippy.log should show "ACE: detected ACE 2 Pro on <path>" and the
     DISCOVER/ASSIGN handshake (uid log line).
  3. ACE_GET_STATUS shows connected/ready; ACE_GET_TEMP returns temps.
  4. Feed-check tuning if assist errors appear: lower feed_check_len
     (default 100) per the hakimio analysis; documented in ace.cfg.
  5. Toolchange test: ACE_CHANGE_TOOL TOOL=0..3 and T0-T3 macros.
- Verify, package, handoff: run both test suites (expect 100 pass),
  python3 -m py_compile on changed files, rebuild graphify
  (graphify-rs build --path . --output graphify-out --no-llm), commit
  with a conventional message whose last body line is "Unit: 2 complete".
- Notes/decisions: keep the port 1:1 to the reference implementation
  (rule 15); do not invent protobuf field numbers — the gist and
  hakimio's code are the authority. The upstream ACEPROSV08 repo is
  public; do NOT add handoff/memory pointers to any AGENTS.md inside
  ACEPROSV08 (fork rule) — pointers live in the project memory entry only.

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
- Project-specific: keep ace2_protocol.py pure data (no serial/threading);
  keep the ACE 1 JSON path byte-compatible (regression test exists).
- OPEN items (next actions, not questions):
  - Execute Unit 2 (wiring doc + KlipperScreen) per section 3.
  - On-printer validation of the ACE 2 Pro handshake and toolchange is
    pending the user's hardware (checklist in Unit 2 Phase C).
  - Decide whether to add per-slot feed/load/retract lengths (the hakimio
    driver has feed_length_slot1-4 etc.; current driver uses single
    toolchange_load_length) — only after the user's tube geometry is known.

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
