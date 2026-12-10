#!/usr/bin/env python3
"""
Generate the memory board schematic (kz80_memboard.kicad_sch, KiCad 6
format; opens in KiCad 6-9) from ../netlist.py.

    python3 doc/memboard/kicad/gen_sch.py [KICAD_SYMBOL_DIR]

Every pin gets a short wire and a net label with its net name (power pins:
+5V / GND symbols, unused pins: no-connect flags). Parts are laid out in
columns. The s-expression and library helpers are those of
doc/kicad/gen_kicad_sch.py; the bus connector and MSXCTRG J3 symbols come
from doc/kicad/kz80.kicad_sym. check.py compares the result with
netlist.py through kicad-cli.

SPDX-License-Identifier: MIT
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.dirname(HERE)
REPO_KICAD = os.path.join(TOP, "..", "kicad")
sys.path.insert(0, TOP)
import netlist as NL  # noqa: E402

# ---- the helpers of the PiZero board generator (everything before its design)
_src = open(os.path.join(REPO_KICAD, "gen_kicad_sch.py"), encoding="utf-8").read()
_src = _src[:_src.index("# ================================================================= design")]
G = {"__file__": os.path.join(REPO_KICAD, "gen_kicad_sch.py"), "__name__": "gen"}
_argv, sys.argv = sys.argv, sys.argv[:1] + sys.argv[1:2]
exec(compile(_src, "gen_kicad_sch.py", "exec"), G)
sys.argv = _argv

Q, U, fmt, r2, FONT = G["Q"], G["U"], G["fmt"], G["r2"], G["FONT"]
items, instances, used_libs = G["items"], G["instances"], G["used_libs"]
Part, wire, no_connect, text, power = G["Part"], G["wire"], G["no_connect"], G["text"], G["power"]
find = G["find"]

# project symbols (J1, J2) from the PiZero board's library
with open(os.path.join(REPO_KICAD, "kz80.kicad_sym"), encoding="utf-8") as f:
    G["_libcache"]["kz80"] = {s[1]: s for s in find(G["parse"](f.read()), "symbol")}

# footprints from the netlist
G["footprint_of"] = lambda ref: "" if ref.startswith("#") else NL.PARTS[ref][3]

OUT = os.path.join(HERE, "kz80_memboard.kicad_sch")
GRID = 2.54
STUB = 2.54


def snap(v):
    return round(v / GRID) * GRID


def label(name, pt, d):
    """Net label at pt for a wire going in direction d."""
    ang = {(1, 0): 0, (-1, 0): 180, (0, -1): 90, (0, 1): 270}[d]
    just = "left" if ang in (0, 90) else "right"
    items.append(["label", Q(name), ["at", fmt(pt[0]), fmt(pt[1]), str(ang)],
                  ["effects", ["font", ["size", "1.27", "1.27"]], ["justify", just, "bottom"]],
                  ["uuid", U()]])


def units_of(lib, name):
    """{pin number: unit} of a library symbol (unit 0 = common)."""
    _, sym = G["lib_symbol"](lib, name)
    out = {}
    for sub in find(sym, "symbol"):
        u = int(sub[1][len(name) + 1:].split("_")[0])
        for p in find(sub, "pin"):
            out[str(find(p, "number")[0][1])] = u
    return out


def extent(lib, name, unit):
    """Bounding box of a unit's pins plus room for stubs and labels."""
    _, sym = G["lib_symbol"](lib, name)
    pins = G["pins_of"](sym, unit)
    if not pins:
        return (-5, -5, 5, 5)
    xs, ys = [], []
    for num, (px, py, ang, ln) in pins.items():
        xs.append(px); ys.append(-py)
    pad = 20.0                       # stub + label text
    vpad = 10.16                     # stub + power symbol
    return (min(xs) - pad, min(ys) - vpad, max(xs) + pad, max(ys) + vpad)


def lib_text_pos(p):
    """Put Reference / Value where the library symbol has them."""
    _, sym = G["lib_symbol"](*p.lib_id.split(":", 1))
    pos = {}
    for prop in find(sym, "property"):
        if prop[1] in ("Reference", "Value"):
            at = find(prop, "at")[0]
            pos[prop[1]] = (float(at[1]), -float(at[2]))
    if "Reference" in pos and "Value" in pos:
        (rx, ry), (vx, vy) = pos["Reference"], pos["Value"]
        p.place_ref(rx, ry, vdx=vx, vdy=vy)
        for k in (0, 1):             # the library positions are centred
            p.props[k][5] = FONT


# ------------------------------------------------------------------ layout
ORDER = ["J1", "J2", "J3", "JP1", "JP2",
         "U1", "U2", "U3", "U4", "U5", "U6", "U7", "U8",
         "U9", "U10", "U11", "U12", "U13", "U14", "U15"]
caps = sorted([r for r in NL.PARTS if r.startswith("C")], key=lambda r: int(r[1:]))
holes = sorted([r for r in NL.PARTS if r.startswith("H")])

PAGE_TOP, PAGE_BOTTOM = 25.4, 360.0
x, y, colw = 25.4, PAGE_TOP, 0.0
placed = []
for ref in ORDER:
    lib, name, value, fp = NL.PARTS[ref]
    um = units_of(lib, name)
    units = sorted({u for u in um.values() if u > 0}) or [1]
    for unit in units:
        x1, y1, x2, y2 = extent(lib, name, unit)
        h, w = y2 - y1, x2 - x1
        if y + h > PAGE_BOTTOM and y > PAGE_TOP:
            x, y, colw = x + colw + 5.08, PAGE_TOP, 0.0
        px, py = snap(x - x1), snap(y - y1)
        p = Part(lib, name, ref, value, px, py, unit=unit)
        lib_text_pos(p)
        placed.append(p)
        y += h + 5.08
        colw = max(colw, w)

# capacitors and holes in a row at the bottom
cx, cy = 25.4, snap(385.0)
for ref in caps:
    lib, name, value, fp = NL.PARTS[ref]
    placed.append(Part(lib, name, ref, value, cx, cy))
    cx += 15.24
for ref in holes:
    lib, name, value, fp = NL.PARTS[ref]
    Part(lib, name, ref, value, cx, cy)
    cx += 15.24

# ------------------------------------------------------------------ wiring
connected = set()
for p in placed:
    for num in p.pins:
        key = (p.ref, num)
        netname = NL.PIN.get(key)
        (px, py), d = p.pin(num)
        if netname is None:
            no_connect((px, py))
            continue
        connected.add(key)
        if netname in ("+5V", "GND"):
            G["pwr_pin"](p, num, netname, stub=STUB)
            continue
        end = (r2(px + d[0] * STUB), r2(py + d[1] * STUB))
        wire((px, py), end)
        label(netname, end, d)

# PWR_FLAG on +5V and GND (they come from the bus connector)
for i, net in enumerate(("+5V", "GND")):
    fx, fy = cx + 15.24 * i, cy
    Part("power", net, "#PWR9%d" % i, net, fx, fy, rot=0 if net == "+5V" else 180)
    Part("power", "PWR_FLAG", "#FLG0%d" % (i + 1), "PWR_FLAG", fx, fy, rot=0 if net == "GND" else 180)

missing = set(NL.PIN) - connected
assert not missing, ("netlist pins not on the schematic", sorted(missing))

# ------------------------------------------------------------------ notes
text("KZ80 MSX2 メモリ基板（MAIN/SUB ROM、マッパー RAM 512KB、拡張スロット3）", 25.4, 12.7, 3, True)
text("配線はネット名のラベルで表す。設計と式は doc/memboard/memboard.md、元のネットリストは doc/memboard/netlist.py。\n"
     "JP1: 1-2 = SUB ROM 16KB、2-3 = 32KB。JP2: 1-2 = ROM 組0、2-3 = 組1。パスコン C1〜C15 は U1〜U15 の順。",
     25.4, 18.5, 1.8)

# ------------------------------------------------------------------ write
lib_nodes = [[sym[0], Q(lib_id)] + sym[2:] for lib_id, sym in used_libs.items()]
title = ["title_block", ["title", Q("KZ80 MSX2 memory board")],
         ["date", Q("2026-12-10")], ["rev", Q("1")],
         ["comment", "1", Q("MAIN ROM (slot 0), SUB ROM (3-1), mapper RAM 512KB (3-0), FFFFh")],
         ["comment", "2", Q("Generated from doc/memboard/netlist.py")]]
doc = ["kicad_sch", ["version", "20211123"], ["generator", "eeschema"], ["uuid", G["ROOT"]],
       ["paper", Q("A2")], title, ["lib_symbols"] + lib_nodes] + items + \
      [["sheet_instances", ["path", Q("/"), ["page", Q("1")]]],
       ["symbol_instances"] + sorted(instances, key=lambda e: (e[2][1], e[3][1]))]
with open(OUT, "w", encoding="utf-8") as f:
    f.write(G["dump"](doc) + "\n")

# project files: symbol library table (for J1/J2) and a minimal project
with open(os.path.join(REPO_KICAD, "kz80.kicad_sym"), encoding="utf-8") as f:
    open(os.path.join(HERE, "kz80.kicad_sym"), "w", encoding="utf-8").write(f.read())
with open(os.path.join(HERE, "sym-lib-table"), "w", encoding="utf-8") as f:
    f.write('(sym_lib_table\n  (lib (name "kz80")(type "KiCad")(uri "${KIPRJMOD}/kz80.kicad_sym")'
            '(options "")(descr "KZ80 project symbols"))\n)\n')
print("wrote", OUT, "-", len(placed), "units,", len(NL.PIN), "pin connections")
