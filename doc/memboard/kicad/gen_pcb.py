#!/usr/bin/env python3
"""
Generate the memory board PCB (kz80_memboard.kicad_pcb, KiCad 9) from the
schematic made by gen_sch.py.

    python3 doc/memboard/kicad/gen_pcb.py place                       # parts, outline only
    python3 doc/memboard/kicad/gen_pcb.py route freerouting-1.9.0.jar # + autoroute, GND pour, DRC

The board machinery (bus connector, outline, Freerouting, SES import, GND
pour, net classes, DRC with schematic parity) is doc/kicad/gen_kicad_pcb.py;
this file sets the placement. Board: 100 x 75 mm with the SBC8080 bus
connector and mounting holes where KZ80-TMS9918A has them.

Placement: ICs in rows (pin 1 at the lower left, notch to the left), each
with its 0.1uF capacitor just left of it. The rows are packed from the
footprints' courtyards, so nothing overlaps; DRC checks it again.

SPDX-License-Identifier: MIT
"""
import math
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "kicad"))
import gen_kicad_pcb as B  # noqa: E402
import pcbnew as P  # noqa: E402

NAME = "kz80_memboard"
B.HERE = HERE
B.NAME = NAME
B.SCH = os.path.join(HERE, NAME + ".kicad_sch")
B.PRO = os.path.join(HERE, NAME + ".kicad_pro")
B.FINAL = os.path.join(HERE, NAME + ".kicad_pcb")
B.DRC = os.path.join(HERE, NAME + "-drc.rpt")
B.OUT = os.path.join(B.WORK, NAME + ".kicad_pcb")
B.DSN = os.path.join(B.WORK, NAME + ".dsn")
B.SES = os.path.join(B.WORK, NAME + ".ses")


def load_netlist():
    subprocess.run([sys.executable, os.path.join(HERE, "check.py")], check=True,
                   stdout=subprocess.DEVNULL)
    d = os.path.join(B.WORK, "sch")
    os.makedirs(d)
    for f in (NAME + ".kicad_sch", NAME + ".kicad_pro", "kz80.kicad_sym", "sym-lib-table"):
        shutil.copy(os.path.join(HERE, f), d)
    net = os.path.join(d, NAME + ".net")
    subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "-o", net,
                    os.path.join(d, NAME + ".kicad_sch")], check=True, stdout=subprocess.DEVNULL)
    doc = B.parse(open(net, encoding="utf-8").read())
    parts = {}
    for c in B.find(B.find(doc, "components")[0], "comp"):
        sheet = B.val(B.find(c, "sheetpath")[0], "tstamps")
        parts[B.val(c, "ref")] = {"value": B.val(c, "value"), "footprint": B.val(c, "footprint"),
                                  "path": sheet + B.val(c, "tstamps")}
    nets = [{"name": B.val(n, "name"),
             "pins": [f"{B.val(nd, 'ref')}.{B.val(nd, 'pin')}" for nd in B.find(n, "node")]}
            for n in B.find(B.find(doc, "nets")[0], "net")]
    return {"parts": parts, "nets": nets}


B.load_netlist = load_netlist
B.power_nets = lambda nl: ["+5V", "GND"]

# ------------------------------------------------------------------ placement
BX0, BY0, BX1, BY1 = B.BX0, B.BY0, B.BX1, B.BY1      # 100..200 x 50..125
PLACE = {
    "J1": (126.725, 62.625, 90),            # bus: same place as on the other KZ80 boards
    "H1": (105.5, 54.5, 0), "H2": (194.5, 54.5, 0),
    "H3": (105.5, 120.5, 0), "H4": (194.5, 120.5, 0),
    # beside the bus connector: jumpers and connectors (pins in a row along x)
    "JP1": (111.76, 52.07, 90),
    "JP2": (111.76, 57.15, 90),
    "J3": (102.87, 62.23, 90),
    "C16": (120.65, 55.88, 0),
    "J2": (197.0, 60.0, 0),                 # to MSXCTRG J3: right edge, standing, as on the PiZero board
    "C6": (114.3, 62.2, 0),                 # U6's capacitor, above it (row 1 makes room for J2)
}
OWN_PLACE = {"C6"}                          # capacitors not packed beside their IC

# rows of ICs, top to bottom; each IC gets its capacitor C<n> on its left
ROWS = [
    ["U6", "U9", "U10", "U11"],             # FFFF read buffer, address decode
    ["U5", "U13", "U12", "U14"],            # FFFF register, gates
    ["U1", "U2", "U15"],                    # RAM, flash (U15 standing)
    ["U3", "U4", "U7", "U8"],               # mapper, secondary slot select
]
STANDING = {"U15"}                          # rotated 0: pins along y
MAIN_TOP, MAIN_BOTTOM = 64.6, 116.8         # below the bus connector, above the lower holes
MAIN_LEFT, MAIN_RIGHT = 100.6, 199.4
ROW_RIGHT = [195.0, MAIN_RIGHT, MAIN_RIGHT, MAIN_RIGHT]    # row 1 ends left of J2
GAP = 0.3                                   # between courtyards in a row
SNAP = 0.127


def snap(v):
    return round(v / SNAP) * SNAP


def snap_up(v):
    return math.ceil(v / SNAP - 1e-6) * SNAP


def courtyard(lib_id, angle):
    """Courtyard box of a footprint at (0, 0), in mm: (left, top, right, bottom)."""
    fp = B.load_fp(lib_id)
    fp.SetPosition(P.VECTOR2I_MM(0, 0))
    fp.SetOrientationDegrees(angle)
    b = fp.GetCourtyard(P.F_CrtYd).BBox()
    return [P.ToMM(v) for v in (b.GetLeft(), b.GetTop(), b.GetRight(), b.GetBottom())]


def plan(nl):
    """Pack each row from the courtyards. A standing IC has its capacitor
    under it (same column); the others have it on their left."""
    fp_of = {r: i["footprint"] for r, i in nl["parts"].items()}
    cap_of = {"U%d" % i: "C%d" % i for i in range(1, 16)}
    rows = []
    for row in ROWS:
        cols = []                           # list of columns; column = [(ref, angle, box)]
        for u in row:
            if u in STANDING:
                cols.append([(u, 0, courtyard(fp_of[u], 0)),
                             (cap_of[u], 0, courtyard(fp_of[cap_of[u]], 0))])
            else:
                if cap_of[u] not in OWN_PLACE:
                    cols.append([(cap_of[u], 90, courtyard(fp_of[cap_of[u]], 90))])
                cols.append([(u, 90, courtyard(fp_of[u], 90))])
        cw = [max(b[2] - b[0] for _, _, b in c) for c in cols]
        ch = [sum(b[3] - b[1] for _, _, b in c) + GAP * (len(c) - 1) for c in cols]
        rows.append((cols, cw, sum(cw) + GAP * (len(cols) - 1), max(ch)))
    spare = (MAIN_BOTTOM - MAIN_TOP) - sum(r[3] for r in rows)
    assert spare >= 0, "rows do not fit: %.2f mm short" % -spare
    rgap = spare / (len(rows) - 1)
    y = MAIN_TOP
    for (cols, cw, width, height), right in zip(rows, ROW_RIGHT):
        assert width <= right - MAIN_LEFT, ("row too wide", width)
        x = MAIN_LEFT + (right - MAIN_LEFT - width) / 2
        for col, w in zip(cols, cw):
            x0 = snap_up(x - min(b[0] for _, _, b in col)) + min(b[0] for _, _, b in col)
            if len(col) == 1 and col[0][0].startswith("C"):     # capacitor beside an IC
                ref, ang, (l, t, r, b) = col[0]
                PLACE[ref] = (snap_up(x - l), snap(y + height / 2 - (t + b) / 2), ang)
            elif len(col) == 1:                                 # IC: on the row's lower edge
                ref, ang, (l, t, r, b) = col[0]
                PLACE[ref] = (snap_up(x - l), snap_up(y + height - b), ang)
            else:                                               # stack from the top
                cy = y
                for ref, ang, (l, t, r, b) in col:
                    PLACE[ref] = (snap_up(x - l), snap_up(cy - t), ang)
                    cy += (b - t) + GAP
            x = x0 + w + GAP
        y += height + rgap
    # IC references in the middle of the body
    for ref, (x, y, ang) in PLACE.items():
        if ref.startswith("U"):
            n = int(fp_of[ref].split("DIP-")[1].split("_")[0])
            w = float(fp_of[ref].split("_W")[1].split("mm")[0])
            half = (n // 2 - 1) * 2.54 / 2
            B.REFPOS[ref] = (x + half, y - w / 2) if ang == 90 else (x + w / 2, y + half)


B.PLACE = PLACE
B.REFPOS = {}
B.SILK = [
    ("KZ80 MSX2 MEMORY  Rev1", 150.0, 119.2, 1.2, 0),
    ("MAIN ROM(0) SUB ROM(3-1) RAM 512K(3-0)", 150.0, 121.4, 1.0, 0),
    ("JP1 1-2:SUB 16K 2-3:32K  JP2 1-2:SET0 2-3:SET1", 150.0, 123.3, 0.9, 0),
    ("J2: to MSXCTRG J3", 177.6, 60.6, 0.9, -1),
    ("1:SLT0# 3:SLT3#", 177.6, 62.4, 0.8, -1),
    ("J3:3-2# 3-3# 5V G", 100.9, 59.9, 0.8, -1),
]


def check_overlaps():
    """Courtyards must not overlap and must stay on the board (DRC checks again)."""
    board = P.LoadBoard(B.OUT)
    boxes = []
    for fp in board.GetFootprints():
        b = fp.GetCourtyard(P.F_CrtYd).BBox()
        box = [P.ToMM(v) for v in (b.GetLeft(), b.GetTop(), b.GetRight(), b.GetBottom())]
        if fp.GetReference() != "J1":
            assert BX0 < box[0] and box[2] < BX1 and BY0 < box[1] and box[3] < BY1, \
                (fp.GetReference(), box)
        boxes.append((fp.GetReference(), box))
    for i, (ra, a) in enumerate(boxes):
        for rb, b in boxes[i + 1:]:
            if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                raise SystemExit(f"courtyards overlap: {ra} {rb}")


_build = B.build


HIDE_REF = {"J1", "J3"} | {"C%d" % i for i in range(1, 16)}


def build(nl):
    """The common board, then: edge clearance as in the project's rules (so
    Freerouting keeps it too), and no reference text where there is no room
    (C1-C15 sit just left of U1-U15; J3 has its own label)."""
    plan(nl)
    board = _build(nl)
    board.GetDesignSettings().m_CopperEdgeClearance = P.FromMM(0.5)
    # keep-out strips along the edges (Freerouting ignores the edge clearance)
    k = 0.75
    for x0, y0, x1, y1 in ((BX0, BY0, BX1, BY0 + k), (BX0, BY1 - k, BX1, BY1),
                           (BX0, BY0, BX0 + k, BY1), (BX1 - k, BY0, BX1, BY1)):
        z = P.ZONE(board)
        z.SetIsRuleArea(True)
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
        z.SetDoNotAllowCopperPour(False)
        z.SetLayerSet(P.LSET.AllCuMask())
        o = z.Outline()
        o.NewOutline()
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            o.Append(P.FromMM(x), P.FromMM(y))
        board.Add(z)
    for fp in board.GetFootprints():
        if fp.GetReference() in HIDE_REF:
            fp.Reference().SetVisible(False)
    return board


B.build = build

if __name__ == "__main__":
    _save = P.SaveBoard
    done = {"n": 0}

    def save(path, board):
        r = _save(path, board)
        if done["n"] == 0:              # first save: the placed board
            check_overlaps()
        done["n"] += 1
        return r
    P.SaveBoard = save
    B.main()
