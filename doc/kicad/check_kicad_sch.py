#!/usr/bin/env python3
"""Check kz80_msx_pizero.kicad_sch against the wiring in doc/hardware.md.

Connectivity is rebuilt from the file alone (wire end points, labels, power
symbols, pin end points of the embedded library symbols), then compared with
the expected netlist below.  Also reports pins that are neither connected nor
marked no-connect, and labels/wires that touch nothing.
"""
import math
import os
import sys


class Q(str):
    """Quoted string atom."""


def parse(text):
    pos, n = 0, len(text)
    stack, cur = [], []
    while pos < n:
        c = text[pos]
        if c in " \t\r\n":
            pos += 1
        elif c == "(":
            stack.append(cur)
            cur = []
            pos += 1
        elif c == ")":
            done = cur
            cur = stack.pop()
            cur.append(done)
            pos += 1
        elif c == '"':
            pos += 1
            buf = []
            while text[pos] != '"':
                if text[pos] == "\\":
                    pos += 1
                    buf.append({"n": "\n", "t": "\t"}.get(text[pos], text[pos]))
                else:
                    buf.append(text[pos])
                pos += 1
            pos += 1
            cur.append(Q("".join(buf)))
        else:
            start = pos
            while pos < n and text[pos] not in ' \t\r\n()"':
                pos += 1
            cur.append(text[start:pos])
    return cur[0]


def find(lst, key):
    return [e for e in lst if isinstance(e, list) and e and e[0] == key]



SCH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kz80_msx_pizero.kicad_sch")

# ---------------------------------------------------------------- expected
HDR = {0: 27, 1: 28, 2: 3, 3: 5, 4: 8, 5: 10, 6: 31, 7: 26, 8: 24, 9: 32, 10: 23,
       11: 19, 12: 21, 13: 33, 14: 7, 15: 29, 16: 36, 17: 11, 18: 12, 19: 35,
       20: 38, 21: 40, 22: 15, 23: 16, 24: 18, 25: 22, 26: 37, 27: 13}
def rn(k):
    """Signal k (0-23 = D0-D7, A0-A15; 24-26 = EV0-EV2) -> (bus-side pin, PiZero-side pin) of
    the resistor network: RN1..RN4, unit u = 8 - k % 8, pins u and 17 - u (DIP-16, isolated)."""
    ref, u = f"RN{k // 8 + 1}", 8 - k % 8
    return f"{ref}.{u}", f"{ref}.{17 - u}"


EXP = []
for i in range(8):
    EXP.append({f"J1.{9 + i}", rn(i)[0]})
    EXP.append({rn(i)[1], f"J3.{HDR[i]}"})
for i in range(16):
    s = {f"J1.{25 + i}", rn(8 + i)[0]}
    if i == 15:
        s.add("U1.2")
    EXP.append(s)
    EXP.append({rn(8 + i)[1], f"J3.{HDR[8 + i]}"})
for i, up in enumerate(("9", "7", "6")):
    EXP.append({f"U2.{up}", rn(24 + i)[0]})
    EXP.append({rn(24 + i)[1], f"J3.{HDR[24 + i]}"})
EXP += [
    {"J3.13", "U3.2"}, {"J1.23", "JP1.1"}, {"JP1.2", "U3.3"},
    {"J1.17", "U2.11"}, {"J1.18", "U1.5", "U1.10"}, {"J1.19", "U2.1"}, {"J1.20", "U1.13"},
    {"J2.1", "U1.1"}, {"J2.3", "U1.9", "U1.12"},
    {"U1.3", "U1.4"}, {"U1.6", "U2.12"}, {"U1.8", "U2.13"}, {"U1.11", "U2.2"},
    {"J1.1", "J1.3", "U1.14", "U2.16", "U2.10", "U2.3", "U2.4", "U3.14", "C1.1", "C2.1", "C3.1", "JP2.2",
     "#FLG01.1"},
    {"D1.2", "JP2.1"},
    {"J1.2", "J1.4", "U1.7", "U2.8", "U2.5", "C1.2", "C2.2", "C3.2", "#FLG02.1",
     "U3.7", "U3.1", "U3.4", "U3.5", "U3.10", "U3.9", "U3.13", "U3.12"}
    | {f"J3.{p}" for p in (6, 9, 14, 20, 25, 30, 34, 39)},
    {"J3.2", "J3.4", "D1.1"},
]
EXP_NC = {f"J1.{p}" for p in (5, 6, 7, 8, 21, 22, 24)} | \
         {"J3.1", "J3.17", "J2.2", "J2.4", "J2.5", "U2.14", "U2.15",
          "U3.6", "U3.8", "U3.11"} | \
         {f"RN4.{p}" for u in range(1, 6) for p in (u, 17 - u)}

# ---------------------------------------------------------------- read
doc = parse(open(SCH, encoding="utf-8").read())
libs = {s[1]: s for s in find(find(doc, "lib_symbols")[0], "symbol")}


def lib_pins(sym, unit):
    base = sym[1].split(":", 1)[1]
    out = {}
    for sub in find(sym, "symbol"):
        u, c = map(int, sub[1][len(base) + 1:].split("_"))
        if u in (0, unit) and c in (0, 1):
            for p in find(sub, "pin"):
                at = find(p, "at")[0]
                ln = float(find(p, "length")[0][1])
                a = math.radians(float(at[3]) if len(at) > 3 else 0)
                # (end x, end y, root x, root y): root = where the pin meets the body
                out[str(find(p, "number")[0][1])] = (float(at[1]), float(at[2]),
                                                     float(at[1]) + ln * math.cos(a),
                                                     float(at[2]) + ln * math.sin(a))
    return out


K = lambda x, y: (round(x, 2), round(y, 2))  # noqa: E731
parent = {}


def f(a):
    parent.setdefault(a, a)
    while parent[a] != a:
        parent[a] = parent[parent[a]]
        a = parent[a]
    return a


def union(a, b):
    parent[f(a)] = f(b)


points_pins = {}     # point -> [pin ids]
bodies = []
pinpos = {}
for s in find(doc, "symbol"):
    lib_id = find(s, "lib_id")[0][1]
    at = find(s, "at")[0]
    x, y, rot = float(at[1]), float(at[2]), float(at[3])
    unit = int(find(s, "unit")[0][1])
    ref = [p for p in find(s, "property") if p[1] == "Reference"][0][2]
    val = [p for p in find(s, "property") if p[1] == "Value"][0][2]
    t = math.radians(rot)
    roots = []
    for num, (px, py, rx, ry) in lib_pins(libs[lib_id], unit).items():
        X = px * math.cos(t) - py * math.sin(t)
        Y = px * math.sin(t) + py * math.cos(t)
        pt = K(x + X, y - Y)
        roots.append((x + rx * math.cos(t) - ry * math.sin(t), y - (rx * math.sin(t) + ry * math.cos(t))))
        pid = f"{ref}.{num}"
        pinpos[pid] = pt
        points_pins.setdefault(pt, []).append(pid)
        union(("pin", pid), ("pt", pt))
        if lib_id.startswith("power:") and not ref.startswith("#FLG"):
            union(("pt", pt), ("net", val))
    if len(roots) >= 2:
        xs, ys = [q[0] for q in roots], [q[1] for q in roots]
        bodies.append((ref, min(xs), min(ys), max(xs), max(ys)))

wire_pts = []
segs = []
for w in find(doc, "wire"):
    a, b = [K(float(e[1]), float(e[2])) for e in find(w, "pts")[0][1:]]
    wire_pts += [a, b]
    segs.append((a, b))
    union(("pt", a), ("pt", b))
labels = []
for lb in find(doc, "label"):
    at = find(lb, "at")[0]
    pt = K(float(at[1]), float(at[2]))
    labels.append((lb[1], pt))
    union(("pt", pt), ("net", lb[1]))
nc = set()
for n in find(doc, "no_connect"):
    at = find(n, "at")[0]
    nc.add(K(float(at[1]), float(at[2])))

# ---------------------------------------------------------------- geometry
geo_err = []


def on_interior(pt, a, b):
    if pt in (a, b):
        return False
    if a[0] == b[0] == pt[0]:
        return min(a[1], b[1]) < pt[1] < max(a[1], b[1])
    if a[1] == b[1] == pt[1]:
        return min(a[0], b[0]) < pt[0] < max(a[0], b[0])
    return False


# every connection must be end-to-end: nothing may land in the middle of a wire
ends = set(wire_pts) | set(points_pins)
for a, b in segs:
    for pt in ends:
        if on_interior(pt, a, b):
            geo_err.append(f"point {pt} {points_pins.get(pt, 'wire end')} lies inside wire {a}-{b}")
# collinear overlaps
crossings = 0
for i, (a, b) in enumerate(segs):
    for c, d in segs[i + 1:]:
        h1, h2 = a[1] == b[1], c[1] == d[1]
        if h1 == h2:
            k = 1 if h1 else 0
            o = 0 if h1 else 1
            if a[k] == c[k]:
                lo = max(min(a[o], b[o]), min(c[o], d[o]))
                hi = min(max(a[o], b[o]), max(c[o], d[o]))
                if hi > lo:
                    geo_err.append(f"overlapping wires {a}-{b} and {c}-{d}")
        else:
            hs, vs = ((a, b), (c, d)) if h1 else ((c, d), (a, b))
            y, x = hs[0][1], vs[0][0]
            if min(hs[0][0], hs[1][0]) < x < max(hs[0][0], hs[1][0]) and \
                    min(vs[0][1], vs[1][1]) < y < max(vs[0][1], vs[1][1]):
                crossings += 1
# wires through component bodies
for ref, x1, y1, x2, y2 in bodies:
    for a, b in segs:
        if a[1] == b[1]:
            if y1 + 0.1 < a[1] < y2 - 0.1 and min(a[0], b[0]) < x2 - 0.1 and max(a[0], b[0]) > x1 + 0.1:
                geo_err.append(f"wire {a}-{b} runs through {ref}")
        else:
            if x1 + 0.1 < a[0] < x2 - 0.1 and min(a[1], b[1]) < y2 - 0.1 and max(a[1], b[1]) > y1 + 0.1:
                geo_err.append(f"wire {a}-{b} runs through {ref}")
# junction dots where 3+ items meet
junctions = {K(float(find(j, "at")[0][1]), float(find(j, "at")[0][2])) for j in find(doc, "junction")}
deg = {}
for pt in wire_pts:
    deg[pt] = deg.get(pt, 0) + 1
for pt in points_pins:
    if pt in deg:
        deg[pt] += len(points_pins[pt])
for pt, c in deg.items():
    if c >= 3 and pt not in junctions:
        geo_err.append(f"missing junction at {pt}")

# ---------------------------------------------------------------- compare
groups = {}
for pid in pinpos:
    if pid.startswith("#PWR"):
        continue
    groups.setdefault(f(("pin", pid)), set()).add(pid)
got = [g for g in groups.values() if len(g) > 1]
singles = {next(iter(g)) for g in groups.values() if len(g) == 1}

ok = True
exp_sets = [frozenset(e) for e in EXP]
got_sets = [frozenset(g) for g in got]
for e in exp_sets:
    if e not in got_sets:
        ok = False
        print("MISSING/WRONG net:", sorted(e))
for g in got_sets:
    if g not in exp_sets:
        ok = False
        print("UNEXPECTED net:", sorted(g))
nc_pins = {p for p in singles if pinpos[p] in nc}
unconn = {p for p in singles if pinpos[p] not in nc and not p.startswith("#")}
if nc_pins != EXP_NC:
    ok = False
    print("NC mismatch: extra", sorted(nc_pins - EXP_NC), "missing", sorted(EXP_NC - nc_pins))
if unconn:
    ok = False
    print("UNCONNECTED pins:", sorted(unconn))
for name, pt in labels:
    if pt not in wire_pts and pt not in points_pins:
        ok = False
        print("DANGLING label", name, pt)
counts = {}
for name, _ in labels:
    counts[name] = counts.get(name, 0) + 1
for name, c in counts.items():
    if c < 2:
        ok = False
        print("label used once:", name)
for e in geo_err:
    ok = False
    print("GEOMETRY:", e)
print("wires:", len(segs), "crossings (not connected):", crossings, "labels:", len(labels))
print("nets:", len(got_sets), "expected:", len(exp_sets), "no-connect:", len(nc_pins))
print("OK" if ok else "FAILED")

# ---------------------------------------------------------------- netlist out
# python3 check_kicad_sch.py --netlist out.json  -> used by gen_kicad_pcb.py
if "--netlist" in sys.argv and ok:
    import json
    names = {}
    for g in got_sets:
        root = f(("pin", next(iter(g))))
        names[g] = next((net for net in ("+5V", "GND")
                         if ("net", net) in parent and f(("net", net)) == root), None)
    parts = {}
    for s in find(doc, "symbol"):
        ref = [p for p in find(s, "property") if p[1] == "Reference"][0][2]
        if ref.startswith("#"):
            continue
        val = [p for p in find(s, "property") if p[1] == "Value"][0][2]
        fp = [p for p in find(s, "property") if p[1] == "Footprint"][0][2]
        parts[ref] = {"value": str(val), "footprint": str(fp)}
    out = {"parts": parts,
           "nets": [{"name": names[g], "pins": sorted(p for p in g if not p.startswith("#"))}
                    for g in got_sets]}
    with open(sys.argv[sys.argv.index("--netlist") + 1], "w", encoding="utf-8") as fo:
        json.dump(out, fo, ensure_ascii=False, indent=1)
    print("netlist written")
sys.exit(0 if ok else 1)
