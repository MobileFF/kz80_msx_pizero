#!/usr/bin/env python3
"""Generate kz80_msx_pizero.kicad_sch (KiCad 6 format; opens in KiCad 6/7/8).

    python3 doc/kicad/gen_kicad_sch.py [KICAD_SYMBOL_DIR]

Standard symbols are copied from the KiCad libraries (default
/usr/share/kicad/symbols) into the schematic.  The bus connector, the PiZero
header and the MSXCTRG J3 are project symbols (kz80.kicad_sym, written next to
the schematic together with sym-lib-table) whose pins are drawn in signal
order, so most connections are straight wires.  All connections are wires
(no net labels); check_kicad_sch.py verifies the result.
"""
import math
import os
import sys
import uuid as uuidlib

HERE = os.path.dirname(os.path.abspath(__file__))
SYMDIR = sys.argv[1] if len(sys.argv) > 1 else "/usr/share/kicad/symbols"
OUT = os.path.join(HERE, "kz80_msx_pizero.kicad_sch")

# ------------------------------------------------------------------ s-expr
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


def q(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def dump(x, ind=0):
    if isinstance(x, Q):
        return q(x)
    if not isinstance(x, list):
        return str(x)
    if all(not isinstance(e, list) for e in x):
        return "(" + " ".join(dump(e) for e in x) + ")"
    parts, pad = [], "  " * (ind + 1)
    head = []
    for e in x:
        if isinstance(e, list) and len(dump(e)) > 60:
            parts.append(e)
        elif parts:
            parts.append(e)
        else:
            head.append(e)
    s = "(" + " ".join(dump(e, ind + 1) for e in head)
    for e in parts:
        s += "\n" + pad + dump(e, ind + 1)
    return s + "\n" + "  " * ind + ")"


def find(lst, key):
    return [e for e in lst if isinstance(e, list) and e and e[0] == key]


# ------------------------------------------------------------------ library
_libcache = {}


def lib_symbol(lib, name):
    if lib not in _libcache:
        with open(os.path.join(SYMDIR, lib + ".kicad_sym"), encoding="utf-8") as f:
            _libcache[lib] = {s[1]: s for s in find(parse(f.read()), "symbol")}
    syms = _libcache[lib]
    s = syms[name]
    ext = find(s, "extends")
    if ext:      # flatten derived symbol onto its parent
        parent = lib_symbol(lib, ext[0][1])[1]
        pname = parent[1]
        props = find(s, "property")
        body = [e for e in parent[2:] if not (isinstance(e, list) and e[0] == "property")]
        flat = [parent[0], Q(name)]
        for e in body:
            if isinstance(e, list) and e[0] == "symbol":
                e = [e[0], Q(e[1].replace(pname, name, 1))] + e[2:]
            if not (isinstance(e, list) and e[0] in ("property",)):
                flat.append(e)
        # properties go right after the flags
        i = 2
        while i < len(flat) and not (isinstance(flat[i], list) and flat[i][0] == "symbol"):
            i += 1
        s = flat[:i] + props + flat[i:]
    return lib, s


def pins_of(sym, unit, convert=1):
    """{number: (x, y, angle, length)} for one unit (lib coordinates)."""
    name = sym[1]
    out = {}
    for sub in find(sym, "symbol"):
        tail = sub[1][len(name) + 1:].split("_")
        u, c = int(tail[0]), int(tail[1])
        if u not in (0, unit) or c not in (0, convert):
            continue
        for p in find(sub, "pin"):
            at = find(p, "at")[0]
            ln = float(find(p, "length")[0][1])
            num = find(p, "number")[0][1]
            out[str(num)] = (float(at[1]), float(at[2]), float(at[3]) if len(at) > 3 else 0.0, ln)
    return out


# ------------------------------------------------------------------ sheet
def U():
    return str(uuidlib.uuid4())


ROOT = U()
items, instances, used_libs = [], [], {}
FONT = ["effects", ["font", ["size", "1.27", "1.27"]]]


def r2(v):
    return round(v / 0.01) * 0.01


def fmt(v):
    v = r2(v)
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


STROKE = ["stroke", ["width", "0.254"], ["type", "default"], ["color", "0", "0", "0", "0"]]


def custom_symbol(name, ref, value, rect, pins):
    """Library-form symbol. pins: (number, name, x, y, angle, type); length 5.08."""
    x1, y1, x2, y2 = rect
    body = ["symbol", Q(name + "_0_1"),
            ["rectangle", ["start", fmt(x1), fmt(y1)], ["end", fmt(x2), fmt(y2)], STROKE,
             ["fill", ["type", "background"]]]]
    pl = ["symbol", Q(name + "_1_1")]
    for num, pname, x, y, ang, typ in pins:
        pl.append(["pin", typ, "line", ["at", fmt(x), fmt(y), str(ang)], ["length", "5.08"],
                   ["name", Q(pname), FONT], ["number", Q(str(num)), FONT]])
    return ["symbol", Q(name), ["pin_names", ["offset", "1.016"]], ["in_bom", "yes"], ["on_board", "yes"],
            ["property", Q("Reference"), Q(ref), ["id", "0"], ["at", fmt(x1), fmt(y1 + 1.27), "0"],
             FONT + [["justify", "left"]]],
            ["property", Q("Value"), Q(value), ["id", "1"], ["at", fmt(x1), fmt(y2 - 1.27), "0"],
             FONT + [["justify", "left"]]],
            ["property", Q("Footprint"), Q(""), ["id", "2"], ["at", "0", "0", "0"], FONT + ["hide"]],
            ["property", Q("Datasheet"), Q(""), ["id", "3"], ["at", "0", "0", "0"], FONT + ["hide"]],
            body, pl]


CUSTOM = {}

# Footprints (KiCad 6 standard libraries), by reference
FOOTPRINTS = {
    "J1": "Connector_PinHeader_2.54mm:PinHeader_2x20_P2.54mm_Horizontal",
    "J2": "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical",
    "J3": "Connector_IDC:IDC-Header_2x20_P2.54mm_Vertical",
    "JP1": "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
    "JP2": "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
    "U1": "Package_DIP:DIP-14_W7.62mm",
    "U2": "Package_DIP:DIP-16_W7.62mm",
    "U3": "Package_DIP:DIP-14_W7.62mm",
    "D1": "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
    "RN": "Package_DIP:DIP-16_W7.62mm",      # 8 isolated resistors (e.g. Bourns 4116R-1)
    "C": "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm",
    "H": "MountingHole:MountingHole_3.2mm_M3",
}


def footprint_of(ref):
    if ref.startswith("#"):
        return ""
    if ref in FOOTPRINTS:
        return FOOTPRINTS[ref]
    return FOOTPRINTS.get(ref.rstrip("0123456789"), "")


def rpack_symbol():
    """8 isolated resistors in a DIP-16, one resistor per unit (unit u: pins u and 17-u),
    drawn like Device:R so each one can sit in its own signal row."""
    _, r = lib_symbol("Device", "R")
    name = "R_Pack08_Split"
    sym = [r[0], Q(name)]
    for e in r[2:]:
        if isinstance(e, list) and e[0] == "pin_numbers":
            continue                                   # show the pin numbers
        if isinstance(e, list) and e[0] == "property" and e[1] == "Reference":
            e = [e[0], e[1], Q("RN")] + e[3:]
        if isinstance(e, list) and e[0] == "symbol":
            if e[1].endswith("_0_1"):
                sym.append(["symbol", Q(name + "_0_1")] + e[2:])
            else:
                for u in range(1, 9):
                    unit = ["symbol", Q(f"{name}_{u}_1")]
                    for p in e[2:]:
                        if isinstance(p, list) and p[0] == "pin":
                            num = find(p, "number")[0]
                            new = str(u) if num[1] == "1" else str(17 - u)
                            p = [x if x is not num else [num[0], Q(new)] + num[2:] for x in p]
                        unit.append(p)
                    sym.append(unit)
            continue
        sym.append(e)
    return sym


RPACK = None


def rpack_unit(k):
    """Signal k (0-23 = D0-D7, A0-A15; 24-26 = EV0-EV2) -> (ref, unit, bus-side pin, PiZero-side pin).
    Unit 8 is at the left end of the package on the PCB, so D0/A0/A8/EV0 use unit 8."""
    ref = f"RN{k // 8 + 1}"
    u = 8 - k % 8
    return ref, u, str(u), str(17 - u)


class Part:
    def __init__(self, lib, name, ref, value, x, y, rot=0, unit=1, fields=None, sym=None):
        if sym is None:
            self.lib, self.sym = lib_symbol(lib, name)
        else:
            self.lib, self.sym = lib, sym
            CUSTOM[name] = sym
        self.lib_id = f"{lib}:{name}"
        used_libs[self.lib_id] = self.sym
        self.ref, self.value, self.x, self.y, self.rot, self.unit = ref, value, x, y, rot, unit
        self.pins = pins_of(self.sym, unit)
        self.uuid = U()
        fp = footprint_of(ref)
        props = [
            ["property", Q("Reference"), Q(ref), ["id", "0"], ["at", fmt(x + 2.54), fmt(y - 2.54), "0"],
             FONT + [["justify", "left"]]],
            ["property", Q("Value"), Q(value), ["id", "1"], ["at", fmt(x + 2.54), fmt(y + 2.54), "0"],
             FONT + [["justify", "left"]]],
            ["property", Q("Footprint"), Q(fp), ["id", "2"], ["at", fmt(x), fmt(y), "0"], FONT + ["hide"]],
            ["property", Q("Datasheet"), Q("~"), ["id", "3"], ["at", fmt(x), fmt(y), "0"], FONT + ["hide"]],
        ]
        for i, (k, v) in enumerate((fields or {}).items()):
            props.append(["property", Q(k), Q(v), ["id", str(4 + i)], ["at", fmt(x), fmt(y), "0"],
                          FONT + ["hide"]])
        if ref.startswith("#"):
            props[0][-1] = FONT + ["hide"]
        self.props = props
        self.node = ["symbol", ["lib_id", Q(self.lib_id)], ["at", fmt(x), fmt(y), str(rot)],
                     ["unit", str(unit)],
                     ["in_bom", "no" if ref.startswith("#") or lib == "Mechanical" else "yes"],
                     ["on_board", "no" if ref.startswith("#") else "yes"], ["uuid", self.uuid]] + props + \
                    [["pin", Q(n), ["uuid", U()]] for n in self.pins]
        items.append(self.node)
        instances.append(["path", Q("/" + self.uuid), ["reference", Q(ref)], ["unit", str(unit)],
                          ["value", Q(value)], ["footprint", Q(fp)]])
        PARTS.append(self)

    def place_ref(self, dx, dy, vdx=None, vdy=None, hide_value=False, hide_ref=False):
        self.props[0][4] = ["at", fmt(self.x + dx), fmt(self.y + dy), "0"]
        self.props[1][4] = ["at", fmt(self.x + (dx if vdx is None else vdx)),
                            fmt(self.y + (dy + 2.54 if vdy is None else vdy)), "0"]
        if hide_value:
            self.props[1][5] = FONT + ["hide"]
        if hide_ref:
            self.props[0][5] = FONT + ["hide"]

    def pin(self, num):
        """Absolute pin end point and outward unit vector (schematic coords)."""
        px, py, ang, _ = self.pins[str(num)]
        t = math.radians(self.rot)
        X = px * math.cos(t) - py * math.sin(t)
        Y = px * math.sin(t) + py * math.cos(t)
        a = math.radians(ang + self.rot + 180)      # pointing away from the body
        return (r2(self.x + X), r2(self.y - Y)), (round(math.cos(a)), -round(math.sin(a)))

    def p(self, num):
        return self.pin(num)[0]


PARTS = []
WIRES = []


def wire(p1, p2):
    p1, p2 = (r2(p1[0]), r2(p1[1])), (r2(p2[0]), r2(p2[1]))
    assert p1[0] == p2[0] or p1[1] == p2[1], (p1, p2)
    WIRES.append((p1, p2))
    items.append(["wire", ["pts", ["xy", fmt(p1[0]), fmt(p1[1])], ["xy", fmt(p2[0]), fmt(p2[1])]],
                  ["stroke", ["width", "0"], ["type", "default"], ["color", "0", "0", "0", "0"]],
                  ["uuid", U()]])


def path(*pts):
    """Orthogonal polyline. Every corner and every point given is a wire end."""
    for a_, b_ in zip(pts, pts[1:]):
        wire(a_, b_)


def no_connect(pt):
    items.append(["no_connect", ["at", fmt(pt[0]), fmt(pt[1])], ["uuid", U()]])


def text(s, x, y, size=1.27, bold=False):
    font = ["font", ["size", str(size), str(size)]] + (["bold"] if bold else [])
    items.append(["text", Q(s), ["at", fmt(x), fmt(y), "0"],
                  ["effects", font, ["justify", "left", "bottom"]], ["uuid", U()]])


PWR = {"n": 0, "f": 0}


def power(net, pt, d):
    """Power symbol at pt, pointing in direction d (away from what it connects to)."""
    PWR["n"] += 1
    if net == "+5V":
        rot = {(0, -1): 0, (0, 1): 180, (1, 0): 270, (-1, 0): 90}[d]
    else:
        rot = {(0, 1): 0, (0, -1): 180, (1, 0): 90, (-1, 0): 270}[d]
    p = Part("power", net, f"#PWR{PWR['n']:02d}", net, pt[0], pt[1], rot=rot)
    # value text just beyond the symbol
    off = {(0, -1): (0, -3.81), (0, 1): (0, 5.08), (1, 0): (3.81, 0), (-1, 0): (-3.81, 0)}[d]
    if net == "GND" and d == (0, -1):
        off = (0, -5.08)
    if d == (-1, 0):
        p.props[1][5] = FONT + [["justify", "right"]]
    p.place_ref(0, 0, vdx=off[0] - (1.27 if d[0] == 0 else 0), vdy=off[1])


def pwr_pin(part, num, net, stub=0.0):
    (x, y), d = part.pin(num)
    if stub:
        end = (r2(x + d[0] * stub), r2(y + d[1] * stub))
        wire((x, y), end)
    else:
        end = (x, y)
    power(net, end, d)


def nc(part, num):
    no_connect(part.p(num))


# ================================================================= design
HDR = {0: 27, 1: 28, 2: 3, 3: 5, 4: 8, 5: 10, 6: 31, 7: 26, 8: 24, 9: 32, 10: 23,
       11: 19, 12: 21, 13: 33, 14: 7, 15: 29, 16: 36, 17: 11, 18: 12, 19: 35,
       20: 38, 21: 40, 22: 15, 23: 16, 24: 18, 25: 22, 26: 37, 27: 13}
Y0, P = 33.02, 5.08


def row(k):
    return r2(Y0 + P * k)


# rows 0-7 D0-D7, 8-23 A0-A15, 26 INT, 29-31 EV0-EV2
Y_INT = row(26)
Y_IOR, Y_IOW = 182.88, 190.5
Y_MEMR, Y_MEMW = 220.98, 251.46

# ---- J1: SBC8080 bus.  Pin numbers are the bus pin numbers; pins are drawn
#      in signal order (right side) instead of physical order.
X_J1 = 45.72
j1_pins = []
for i in range(8):
    j1_pins.append((9 + i, f"D{i}", row(i)))
for i in range(16):
    j1_pins.append((25 + i, f"A{i}", row(8 + i)))
j1_pins += [(23, "INT", Y_INT), (17, "IOR#", Y_IOR), (19, "IOW#", Y_IOW),
            (18, "MEMR#", Y_MEMR), (20, "MEMW#", Y_MEMW)]
J1_NC = (5, 6, 7, 8, 21, 22, 24)
j1_left = [(n, "VCC", row(i)) for i, n in enumerate((1, 3))]
j1_left += [(n, "NC", row(2 + i)) for i, n in enumerate(J1_NC)]
j1_left += [(2, "GND", 241.3), (4, "GND", 246.38)]
sym = custom_symbol(
    "SBC8080_BUS", "J", "SBC8080_BUS", (-15.24, 2.54, 0, -(254.0 - Y0)),
    [(n, nm, 5.08, -(y - Y0), 180, "passive") for n, nm, y in j1_pins] +
    [(n, nm, -20.32, -(y - Y0), 0, "passive") for n, nm, y in j1_left])
J1 = Part("kz80", "SBC8080_BUS", "J1", "SBC8080 バス", X_J1, Y0, sym=sym)
J1.place_ref(-15.24, -5.08, vdx=-15.24, vdy=-2.54)
for n in J1_NC:
    nc(J1, n)
pwr_pin(J1, 1, "+5V", 2.54)
pwr_pin(J1, 3, "+5V", 2.54)
pwr_pin(J1, 2, "GND", 2.54)
pwr_pin(J1, 4, "GND", 2.54)

# ---- J3: RP2350-PiZero 40-pin header (J5 on the board)
X_J3 = 157.48
j3_left = [(HDR[g], f"GP{g}", row(g)) for g in range(24)]
j3_left += [(HDR[27], "GP27", Y_INT)] + [(HDR[24 + k], f"GP{24 + k}", row(29 + k)) for k in range(3)]
j3_right = [(2, "5V", row(0)), (4, "5V", row(1)), (1, "3V3", row(3)), (17, "3V3", row(4))]
j3_right += [(n, "GND", row(6 + i)) for i, n in enumerate((6, 9, 14, 20, 25, 30, 34, 39))]
sym = custom_symbol(
    "RP2350-PiZero_J5", "J", "RP2350-PiZero", (0, 2.54, 20.32, -(row(31) - Y0 + 2.54)),
    [(n, nm, -5.08, -(y - Y0), 0, "passive") for n, nm, y in j3_left] +
    [(n, nm, 25.4, -(y - Y0), 180, "passive") for n, nm, y in j3_right])
J3 = Part("kz80", "RP2350-PiZero_J5", "J3", "RP2350-PiZero (J5)", X_J3, Y0, sym=sym)
J3.place_ref(0, -5.08, vdx=0, vdy=-2.54)

# ---- J2: KZ80-MSXCTRG J3 (slot selects)
Y_J2 = 261.62
sym = custom_symbol(
    "MSXCTRG_J3", "J", "MSXCTRG_J3", (-15.24, 2.54, 0, -12.7),
    [(n, nm, 5.08, -2.54 * (n - 1), 180, "passive")
     for n, nm in ((1, "SLT0#"), (2, "SLT2#"), (3, "SLT3#"), (4, "SLT3"), (5, "INT-J"))])
J2 = Part("kz80", "MSXCTRG_J3", "J2", "KZ80-MSXCTRG J3", X_J1, Y_J2, sym=sym)
J2.place_ref(-15.24, -5.08, vdx=-15.24, vdy=17.78)
for n in (2, 4, 5):
    nc(J2, n)

# ---- D0-D7 / A0-A15: straight through the series resistors
X_R = 101.6
X_A15_TAP = 55.88
RPACK = rpack_symbol()
RN_USED = {}
for k in range(24):
    ref, u, pb, pz = rpack_unit(k)
    r = Part("kz80", "R_Pack08_Split", ref, "180", X_R, row(k), rot=90, unit=u, sym=RPACK)
    r.place_ref(-2.54, -1.905, hide_value=k % 8 != 0)
    RN_USED.setdefault(ref, set()).add(u)
    bus_pin = 9 + k if k < 8 else 25 + k - 8
    if k == 23:      # A15 also goes down to U1A
        path(J1.p(bus_pin), (X_A15_TAP, row(k)), r.p(pb))
    else:
        path(J1.p(bus_pin), r.p(pb))
    path(r.p(pz), J3.p(HDR[k]))
text("RN1〜RN4 = 集合抵抗 180Ω（独立8素子、DIP16）\nRN1=D0〜D7、RN2=A0〜A7、RN3=A8〜A15、RN4=EV0〜EV2（5素子は未使用）\n"
     "（100〜220Ω なら可）", 82.55, 25.4, 1.27)

# ---- INT: GP27 -> 74HCT125 gate A -> JP1 -> bus INT (one straight line)
U3A = Part("74xx", "74LS125", "U3", "74HCT125", 120.65, Y_INT, rot=180, unit=1)
U3A.place_ref(3.81, 5.08, vdx=-3.81, vdy=7.62)
JP1 = Part("Jumper", "Jumper_2_Open", "JP1", "INT", 78.74, Y_INT)
JP1.place_ref(-2.54, -3.81, vdx=-1.27, vdy=3.81)
path(J1.p(23), JP1.p(1))
path(JP1.p(2), U3A.p("3"))
path(U3A.p("2"), J3.p(HDR[27]))
pwr_pin(U3A, "1", "GND")

# ---- U2: 74HC148
U2 = Part("74xx", "74LS148", "U2", "74HC148", 111.76, 190.5)
U2.place_ref(-7.62, 15.24, vdx=-7.62, vdy=17.78)
path(J1.p(17), U2.p("11"))                                   # IOR#  -> I1
path(J1.p(19), U2.p("1"))                                    # IOW#  -> I4
for n in ("10", "3", "4"):                                   # I0, I6, I7
    pwr_pin(U2, n, "+5V")
pwr_pin(U2, "5", "GND")                                      # EI
pwr_pin(U2, "16", "+5V")
pwr_pin(U2, "8", "GND")
nc(U2, "14")
nc(U2, "15")

# ---- EV0-EV2 -> RE0-RE2 -> GP24-GP26
X_RE = 137.16
re_ = []
for k in range(3):
    ref, u, pb, pz = rpack_unit(24 + k)
    r = Part("kz80", "R_Pack08_Split", ref, "180", X_RE, row(29 + k), rot=90, unit=u, sym=RPACK)
    r.place_ref(-2.54, -1.905, hide_value=k != 0)
    RN_USED.setdefault(ref, set()).add(u)
    path(r.p(pz), J3.p(HDR[24 + k]))
    re_.append((r, pb))
s0, s1, s2 = U2.p("9"), U2.p("7"), U2.p("6")
path(s0, re_[0][0].p(re_[0][1]))
path(s1, (129.54, s1[1]), (129.54, re_[1][0].p(re_[1][1])[1]), re_[1][0].p(re_[1][1]))
path(s2, (127.0, s2[1]), (127.0, re_[2][0].p(re_[2][1])[1]), re_[2][0].p(re_[2][1]))
# unused resistors of RN4: placed, both ends no-connect
for i, u in enumerate(sorted(set(range(1, 9)) - RN_USED["RN4"])):
    r = Part("kz80", "R_Pack08_Split", "RN4", "180", 160.02 + 10.16 * i, 254.0, rot=90, unit=u, sym=RPACK)
    r.place_ref(-2.54, -1.905, hide_value=True)
    nc(r, str(u))
    nc(r, str(17 - u))
text("RN4 の未使用素子", 157.48, 248.92, 1.27)

# ---- U1: 74HC32 (pin assignment as in doc/hardware.md)
X_U1 = 73.66
UA = Part("74xx", "74LS32", "U1", "74HC32", X_U1, 203.2, unit=1)
UB = Part("74xx", "74LS32", "U1", "74HC32", X_U1, 218.44, unit=2)
UC = Part("74xx", "74LS32", "U1", "74HC32", X_U1, 233.68, unit=3)
UD = Part("74xx", "74LS32", "U1", "74HC32", X_U1, 248.92, unit=4)
for g in (UA, UB, UC, UD):
    g.place_ref(-1.27, -5.08, hide_value=g is not UA, vdx=-3.81, vdy=-7.62)
# A15 -> U1A pin 2
path((X_A15_TAP, row(23)), (X_A15_TAP, UA.p("2")[1]), UA.p("2"))
# SLT0# -> U1A pin 1
X_SLT0 = 60.96
path(J2.p(1), (X_SLT0, J2.p(1)[1]), (X_SLT0, UA.p("1")[1]), UA.p("1"))
# U1A out -> U1B pin 4
o = UA.p("3")
path(o, (83.82, o[1]), (83.82, 210.82), (63.5, 210.82), (63.5, UB.p("4")[1]), UB.p("4"))
# MEMR# -> U1B pin 5 and U1C pin 10
X_MEMR = 58.42
path(J1.p(18), (X_MEMR, Y_MEMR), UB.p("5"))
path((X_MEMR, Y_MEMR), (X_MEMR, UC.p("10")[1]), UC.p("10"))
# SLT3# -> U1C pin 9 and U1D pin 12
X_SLT3 = 63.5
y12 = UD.p("12")[1]
path(J2.p(3), (X_SLT3, J2.p(3)[1]), (X_SLT3, y12), (X_SLT3, UC.p("9")[1]), UC.p("9"))
path((X_SLT3, y12), UD.p("12"))
# MEMW# -> U1D pin 13
path(J1.p(20), UD.p("13"))
# outputs -> 74HC148
for g, pin_o, pin_in, x in ((UB, "6", "12", 86.36), (UC, "8", "13", 88.9), (UD, "11", "2", 91.44)):
    o, t = g.p(pin_o), U2.p(pin_in)
    path(o, (x, o[1]), (x, t[1]), t)
text("ROMRD#", 82.55, 217.17, 1.0)
text("RAMRD#", 82.55, 232.41, 1.0)
text("RAMWR#", 82.55, 247.65, 1.0)

# ---- power units, unused 74HCT125 gates, decoupling
U1P = Part("74xx", "74LS32", "U1", "74HC32", 134.62, 233.68, unit=5)
U1P.place_ref(2.54, -1.27, hide_value=True)
pwr_pin(U1P, "14", "+5V")
pwr_pin(U1P, "7", "GND")
for unit, x in ((2, 160.02), (3, 185.42), (4, 210.82)):
    g = Part("74xx", "74LS125", "U3", "74HCT125", x, 233.68, unit=unit)
    g.place_ref(-2.54, -5.08, hide_value=True)
    oe, ai, yo = {2: ("4", "5", "6"), 3: ("10", "9", "8"), 4: ("13", "12", "11")}[unit]
    pwr_pin(g, ai, "GND")
    pwr_pin(g, oe, "GND")
    nc(g, yo)
U3P = Part("74xx", "74LS125", "U3", "74HCT125", 236.22, 233.68, unit=5)
U3P.place_ref(2.54, -1.27, hide_value=True)
pwr_pin(U3P, "14", "+5V")
pwr_pin(U3P, "7", "GND")
for i, (ref, note) in enumerate((("C1", "U1"), ("C2", "U2"), ("C3", "U3"))):
    c = Part("Device", "C", ref, "0.1u", 256.54 + 12.7 * i, 233.68)
    c.place_ref(2.54, -1.27, vdx=2.54, vdy=1.27)
    pwr_pin(c, 1, "+5V")
    pwr_pin(c, 2, "GND")
for i, net in enumerate(("+5V", "GND")):
    PWR["f"] += 1
    f = Part("power", "PWR_FLAG", f"#FLG{PWR['f']:02d}", "PWR_FLAG", 299.72 + 12.7 * i, 233.68)
    f.place_ref(0, 0, vdx=-1.27, vdy=-3.81)
    path(f.p(1), (f.p(1)[0], 236.22))
    power(net, (f.p(1)[0], 236.22), (0, 1) if net == "GND" else (0, 1))

# ---- PiZero header: 5V (D1), 3V3 (unused), GND
X_R3 = J3.p(2)[0]
D1 = Part("Device", "D_Schottky", "D1", "1N5819", 195.58, row(0))
D1.place_ref(-2.54, -3.81, vdx=-2.54, vdy=3.81)
path(J3.p(4), J3.p(2), D1.p(1))
# JP2: bus 5V -> PiZero.  Short = PiZero powered from the bus (unplug USB), open = USB power
JP2 = Part("Jumper", "Jumper_2_Open", "JP2", "PWR", 207.01, row(0))
JP2.place_ref(-2.54, -3.81, vdx=-1.27, vdy=3.81)
path(D1.p(2), JP2.p(1))
pwr_pin(JP2, 2, "+5V", 2.54)
nc(J3, 1)
nc(J3, 17)
gnd_pins = (6, 9, 14, 20, 25, 30, 34, 39)
for a_, b_ in zip(gnd_pins, gnd_pins[1:]):
    path(J3.p(a_), J3.p(b_))
last = J3.p(39)
path(last, (last[0], last[1] + 2.54))
power("GND", (last[0], last[1] + 2.54), (0, 1))

# ---- mounting holes (same positions as KZ80-TMS9918A)
for i in range(4):
    h = Part("Mechanical", "MountingHole", f"H{i + 1}", "M3", 256.54 + 12.7 * i, 254.0)
    h.place_ref(-2.54, -5.08, vdx=-1.27, vdy=5.08)

# ---- junction dots where three or more things meet
cnt = {}
for a_, b_ in WIRES:
    for q_ in (a_, b_):
        cnt[q_] = cnt.get(q_, 0) + 1
for prt in PARTS:
    for n in prt.pins:
        q_ = prt.p(n)
        if q_ in cnt:
            cnt[q_] += 1
for q_, c in cnt.items():
    if c >= 3:
        items.append(["junction", ["at", fmt(q_[0]), fmt(q_[1])], ["diameter", "0"],
                      ["color", "0", "0", "0", "0"], ["uuid", U()]])

# ---- notes
text("KZ80 MSX VDP + メモリ for RP2350-PiZero", 220.98, 22.86, 3, True)
text("doc/hardware.md の配線表に準拠。線が交差しているだけの所（● がない所）はつながっていません。",
     220.98, 29.21, 1.8)
text("J1: ピン番号 = SBC8080 バスのピン番号（信号順に並べ替えて描画）。\n"
     "1, 3 = VCC（+5V）、2, 4 = GND（KZ80-CPUB の回路図より）。", 220.98, 50.8, 1.6)
text("J2: KZ80-MSXCTRG の J3 へ配線（1=SLT0#, 3=SLT3#。REV2.1 の回路図で確認済み）。", 220.98, 63.5, 1.6)
text("J3: 40ピン IDC ボックスヘッダ。RP2350-PiZero の40ピンヘッダとフラットケーブルで接続。\n"
     "ピン番号 = PiZero のヘッダのピン番号（GPIO 順に並べ替えて描画）。\n"
     "1, 17 = 3V3（未使用） / 2, 4 = 5V（USB-C の VBUS と直結）。", 220.98, 73.66, 1.6)
text("JP1: INT の切り離し用。段階2（KZ80-TMS9918A を付けたまま）では開放、\n"
     "段階3以降は短絡。", 220.98, 140.97, 1.6)
text("JP2（D1 と直列）: PiZero の電源の切り替え。D1 は常に実装。\n"
     "短絡 = バスから給電（単体運用。このとき USB は抜く）。\n"
     "開放 = USB から給電（開発中。バスとは GND のみ共通）。", 220.98, 86.36, 1.6)
text("74HC148 出力コード (EV2 EV1 EV0 = GP26 GP25 GP24)\n"
     "RAMWR#=010  IOW#=011  RAMRD#=100  ROMRD#=101  IOR#=110  なし=111\n"
     "I0 は有効時も 111 になるため未使用（+5V）。", 220.98, 104.14, 1.6)
text("INT: 74HCT125 で 3.3V → 5V（HCT は TTL レベル入力）。バス上はアクティブHigh、\n"
     "ファームは標準設定でビルド。74HC125 は代用不可。未使用ゲートは入力を GND、出力は未接続。",
     220.98, 119.38, 1.6)
text("直列抵抗は、PiZero の電源が上がる前にバスの 5V が入る場合の保護用。", 220.98, 132.08, 1.6)
text("パスコン: C1=U1, C2=U2, C3=U3（各 VCC–GND 間、IC の近くに）", 256.54, 220.98, 1.6)

# ================================================================= write
lib_nodes = []
for lib_id, sym in used_libs.items():
    lib_nodes.append([sym[0], Q(lib_id)] + sym[2:])

title = ["title_block", ["title", Q("KZ80 MSX VDP + Memory for RP2350-PiZero")],
         ["date", Q("2026-12-06")], ["rev", Q("4")],
         ["comment", "1", Q("Replaces KZ80-TMS9918A (KZ80-MSXMEM optional: debug stages 4/5)")],
         ["comment", "2", Q("INT level shift: 74HCT125")],
         ["comment", "3", Q("PCB: kz80_msx_pizero.kicad_pcb (100 x 75 mm, KZ80 board size)")]]
doc = ["kicad_sch", ["version", "20211123"], ["generator", "eeschema"], ["uuid", ROOT],
       ["paper", Q("A3")], title, ["lib_symbols"] + lib_nodes] + items + \
      [["sheet_instances", ["path", Q("/"), ["page", Q("1")]]],
       ["symbol_instances"] + sorted(instances, key=lambda e: (e[2][1], e[3][1]))]

with open(OUT, "w", encoding="utf-8") as f:
    f.write(dump(doc) + "\n")
print("wrote", OUT)

# project symbol library for the custom symbols, so KiCad can find them
lib = ["kicad_symbol_lib", ["version", "20211014"], ["generator", "kicad_symbol_editor"]] + list(CUSTOM.values())
with open(os.path.join(HERE, "kz80.kicad_sym"), "w", encoding="utf-8") as f:
    f.write(dump(lib) + "\n")
with open(os.path.join(HERE, "sym-lib-table"), "w", encoding="utf-8") as f:
    f.write('(sym_lib_table\n  (lib (name "kz80")(type "KiCad")(uri "${KIPRJMOD}/kz80.kicad_sym")'
            '(options "")(descr "KZ80 MSX PiZero project symbols"))\n)\n')
