# Screen-board v2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a stronger, shorter, easy-to-assemble screen-board bracket, checked in
`neck-v1` and delivered as a print plate.

**Architecture:**
- Two Fusion API scripts, kept in the repo and run through the Fusion MCP
  `script` tool:
  - a **check** script, which is the test;
  - a **build** script, which makes component `screen-board v2 (print)` in `neck-v1`.
- The existing repo tools then turn the exported STL into a Bambu A1 plate.

**Tech Stack:** Fusion API (Python, adsk.fusion) via MCP; `sim/web/tools/make_plate_3mf.py`,
`export_print_stls.py` and `check_floating.py`; BambuStudio headless slice.

**Spec:** `docs/superpowers/specs/2026-12-09-screen-board-v2-design.md`

## Global Constraints

- **Frame:** `neck-v1`, mm, Y up, front +z.
- **Pivots:** tilt axis along x at (y 236, z 94.5); pan axis vertical at (x 0, z 95).
- **Interface:** 4 × Ø3.4 on a 10 × 10 square at x ±5, y 257 / 267. The tab is
  3.0 thick at z 93.2–96.2 in the clamped zone.
- **Tab width:** |x| ≤ 18.3 below y 278. The yoke arms sit at |x| 18.5–22,
  z 82.5–106.5, y 224–278.
- **Board:** 43.5 × 43.5, holes on 39 × 39, envelope 10 mm from the board's
  back face. Bosses Ø8 × 4 with Ø4.4 inserts.
- **Plate end:** the board's rear (plug) edge overhangs the plate end by ≥ 3.5 mm.
- **Fasteners:** M3 and M2 only, with Ø4.4 heat-set inserts. No glue, snaps or zip ties.
- **Print:** on its side, the 44 mm width vertical. No supports, with 45°
  undersides instead. PLA. 0.16 mm, 5 walls, 40 %.
- **Fusion:** nothing is saved without the user's OK. The user's `screen-board`
  document is never modified.
- **Git:** no commit or push unless the user asks. Work on branch `feat/screen-board-v2`.

## Review Focus

1. **Plug and cable envelope at the rear edge vs the lidar post at pan ±90**, the
   most likely real hit. The check uses a 12 mm plug stub past the board edge,
   along the plate.
2. **Board-screw access** on the top two holes. The yoke arms may block a
   straight line; the check reports the free length per hole.
3. **Tab-screw access at pan 0:** the lidar post limits tool length. The check
   reports the free length behind each head.
4. **Thin spots from the side-print chamfers:** the floating check must show no
   region printed in air.
5. **Insert bosses too close to the plate end** (wall < 1.6 mm around the Ø4.4):
   the build script asserts the boss-to-end distance.

---

### Task 1: Check script, the test (run on the OLD part first, so it fails)

**Files:**
- Create: `sim/web/tools/fusion/screen_board_checks.py`

**Interfaces:**
- Produces: a Fusion script, `run(_context)`, which prints one line per check,
  `PASS|FAIL <name> <value>`, then `SUMMARY <n_fail>`.
- `BRACKET` (body name prefix) at the top selects the part. Default
  `'screen-board v2'`; the baseline run uses `'screen-board (your model'`.

- [ ] **Step 1: Write the checks.** Each one is a `PASS|FAIL` line:
  - `interface_holes`: 4 Ø3.4 cylinders with axis ∥ z at (±5, 257 / 267) ±0.1.
  - `tab_clamped_thickness`: 3.0 ±0.05.
  - `board_holes_39`: 4 hole axes forming a 39 × 39 ±0.1 square, coplanar.
  - `plug_edge_overhang`: ≥ 3.5 mm from the plate end to the board's rear edge,
    measured along the plate.
  - `no_overlap_rest`: with the head parts (screen, yoke, Brio).
  - `tilt_sweep`: tilt ∈ {−15, −7.5, 0, 15, 30}. The bracket and board envelope
    vs the tilt servo, horns and arm; volume overlap < 0.001 cm³.
  - `pan_sweep`: pan −90…90 step 10 × tilt {−15, 0, 15, 30}. The bracket, board
    envelope and plug stub vs the pan base, clamp, pan servo, lidar post, C1 and
    3rd floor.
  - `lidar_margin`: the min distance from the bracket, board envelope and plug
    stub to the lidar post over the pan sweep, ≥ the baseline value printed by
    the old part's run.
  - `tab_screw_access`: each axis from (±5, 257 / 267, z 89.1) back 60 mm, r 3.
    No intersection with the bracket.
  - `board_screw_access`: from each board hole along the board normal, 40 mm,
    r 3. No intersection with the bracket, yoke or screen.

- [ ] **Step 2: Run on the OLD body.** Set `BRACKET='screen-board (your model'`.
  Run it through MCP `script` with `readOnly: true`.
  Expected:
  - FAIL `board_holes_39` (38 × 37.5)
  - FAIL `plug_edge_overhang` (≈ −9.4)
  - FAIL `tab_screw_access`

  Record the baseline `lidar_margin`.

### Task 2: Build the v2 part in `neck-v1`

**Files:**
- Create: `sim/web/tools/fusion/build_screen_board_v2.py`

**Interfaces:**
- Consumes: the check script (Task 1).
- Produces:
  - component `screen-board v2 (print)` with body `screen-board v2`;
  - board envelope body `board envelope 43.5 (v2)`, hidden.

- [ ] **Step 1: Build.** The side profile is in the y-z plane, extruded ±22 in x,
  then the cuts. Per the spec's Design section:
  - the tab with the front lip on the boss top (y 272) and the solid knuckle above y 278;
  - the shelf and 45° plate at 4–5 mm;
  - side ribs: rectangular at −x, 45° inner chamfer at +x, tapering over the last 15 mm;
  - inside fillets;
  - Ø9 access holes on the 4 tab-screw axes;
  - 4 bosses on 39 × 39 with Ø4.4 insert holes;
  - the plate end ≥ 3.5 mm short of the board's rear edge.

  Also: assert the boss-to-plate-end wall is ≥ 1.6 mm, and hide the old bracket body.
- [ ] **Step 2: Run the checks.** Default `BRACKET`. Expected: `SUMMARY 0`.
  Iterate geometry until it passes. Never relax a check.
- [ ] **Step 3: Screenshots.** Iso and side views, for the user.

### Task 3: Print plate

**Files:**
- Create:
  - `sim/web/tools/plate_screen_board_v2.json`
  - `print/3mf/gerdoo_screen_board_v2_A1.3mf`
  - `print/stl/17-screen-board-v2/screen-board-v2.stl`
- Modify: `print/README.md` (plate 17 row and the assembly order)

- [ ] **Step 1: Export.** Body STL in the `neck-v1` frame → scratchpad.
- [ ] **Step 2: Floating check.** Run `python3 sim/web/tools/check_floating.py <stl
  mapped so print-up = y>`. Expected: no floating regions; otherwise add 45°
  chamfers in Task 2.
- [ ] **Step 3: Build the plate.**
  - Plate JSON: map lying on its side (x up). Settings: 0.16, 5 walls, 40 %, no
    supports, 4 mm brim.
  - Run `make_plate_3mf.py`.
  - Then `BambuStudio --slice 0 --outputdir <dir> <3mf>`. Expected:
    `result.json` has no errors; record the time and grams.
- [ ] **Step 4: Export the STL** with `export_print_stls.py`. Then add the README
  row, plus the assembly order:
  1. tab screws through the access holes;
  2. the board last, with M3 socket-head screws.

### Task 4: Log 074

**Files:**
- Create: `docs/logs/074-2026-12-09-screen-board-v2.md`
- Modify: `docs/logs/README.md` (index row)

- [ ] **Step 1: Write the log.** Cover:
  - why it broke;
  - the screen outage and its ribbon cause;
  - the design, with its check results (baseline vs v2);
  - hardware, assembly order and print settings.
- [ ] **Step 2: Privacy scan.** `git diff` and the new files: no IPs, serials or
  personal data.
- [ ] **Step 3: Ask the user** before saving `neck-v1` and before committing.
