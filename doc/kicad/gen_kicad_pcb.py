#!/usr/bin/env python3
"""Generate kz80_msx_pizero.kicad_pcb (KiCad 9) from the schematic.

    python3 doc/kicad/gen_kicad_pcb.py place                     # parts, outline, rules only
    python3 doc/kicad/gen_kicad_pcb.py route freerouting-1.9.0.jar  # + autoroute, GND pour, DRC

Needs KiCad 9 (pcbnew Python module and kicad-cli). Routing needs Java 17
and Freerouting 1.9 (and Xvfb when there is no display).

The netlist is exported from kz80_msx_pizero.kicad_sch with kicad-cli, so net
names and connections are exactly the schematic's (DRC "schematic parity" is
clean). check_kicad_sch.py is run first to verify the schematic against
doc/hardware.md.

Board: 100 x 75 mm, same outline, mounting holes and SBC8080 bus connector
position as KZ80-TMS9918A, so it fits in the same place.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import pcbnew as P

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "kz80_msx_pizero"
SCH = os.path.join(HERE, NAME + ".kicad_sch")
PRO = os.path.join(HERE, NAME + ".kicad_pro")
FINAL = os.path.join(HERE, NAME + ".kicad_pcb")
DRC = os.path.join(HERE, NAME + "-drc.rpt")
# pcbnew writes project files next to a board it saves, so all the work happens
# in a scratch folder and only the .kicad_pcb (and the DRC report) is copied back.
WORK = tempfile.mkdtemp(prefix="kz80pcb-")
OUT = os.path.join(WORK, NAME + ".kicad_pcb")
DSN = os.path.join(WORK, NAME + ".dsn")
SES = os.path.join(WORK, NAME + ".ses")
FPDIR = os.environ.get("KICAD9_FOOTPRINT_DIR", "/usr/share/kicad/footprints")

POWER_WIDTH = 0.6         # +5V, GND and the PiZero 5V (D1 cathode)
SIGNAL_WIDTH = 0.25
CLEARANCE = 0.2

MM = P.FromMM


def pt(x, y):
    return P.VECTOR2I_MM(x, y)


# ------------------------------------------------------------------ netlist
def parse(text):
    """Minimal s-expression reader (strings -> str, atoms -> str)."""
    pos, n, stack, cur = 0, len(text), [], []
    while pos < n:
        c = text[pos]
        if c in " \t\r\n":
            pos += 1
        elif c == "(":
            stack.append(cur)
            cur = []
            pos += 1
        elif c == ")":
            done, cur = cur, stack.pop()
            cur.append(done)
            pos += 1
        elif c == '"':
            pos += 1
            buf = []
            while text[pos] != '"':
                if text[pos] == "\\":
                    pos += 1
                buf.append(text[pos])
                pos += 1
            pos += 1
            cur.append("".join(buf))
        else:
            start = pos
            while pos < n and text[pos] not in ' \t\r\n()"':
                pos += 1
            cur.append(text[start:pos])
    return cur[0]


def find(lst, key):
    return [e for e in lst if isinstance(e, list) and e and e[0] == key]


def val(lst, key):
    f = find(lst, key)
    return f[0][1] if f else None


def load_netlist():
    """Parts and nets as KiCad sees the schematic (kicad-cli netlist export)."""
    subprocess.run([sys.executable, os.path.join(HERE, "check_kicad_sch.py")], check=True,
                   stdout=subprocess.DEVNULL)
    d = os.path.join(WORK, "sch")
    os.makedirs(d)
    for f in (NAME + ".kicad_sch", NAME + ".kicad_pro", "kz80.kicad_sym", "sym-lib-table"):
        shutil.copy(os.path.join(HERE, f), d)
    net = os.path.join(d, NAME + ".net")
    subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr", "-o", net,
                    os.path.join(d, NAME + ".kicad_sch")], check=True, stdout=subprocess.DEVNULL)
    doc = parse(open(net, encoding="utf-8").read())
    parts = {}
    for c in find(find(doc, "components")[0], "comp"):
        sheet = val(find(c, "sheetpath")[0], "tstamps")
        parts[val(c, "ref")] = {"value": val(c, "value"), "footprint": val(c, "footprint"),
                                "path": sheet + val(c, "tstamps")}
    nets = []
    for n in find(find(doc, "nets")[0], "net"):
        nets.append({"name": val(n, "name"),
                     "pins": [f"{val(nd, 'ref')}.{val(nd, 'pin')}" for nd in find(n, "node")]})
    return {"parts": parts, "nets": nets}


def power_nets(nl):
    out = []
    for n in nl["nets"]:
        if n["name"] in ("+5V", "GND") or "D1.1" in n["pins"] or "D1.2" in n["pins"]:
            out.append(n["name"])
    return out


# ------------------------------------------------------------------ placement
# board area: x 100..200, y 50..125 (mm), as KZ80-TMS9918A
BX0, BY0, BX1, BY1 = 100.0, 50.0, 200.0, 125.0
# J3 (PiZero) sits 25 mm above the lower edge (its box ends at y = 100), so a
# PiZero plugged into it stays on the board. Nothing but tracks and text goes
# in the area the PiZero covers (x ~119-182, y ~93-122): the ICs are in one
# row between the resistor networks and J3, the jumpers and D1 at the lower
# left, RN4 at the right.
PLACE = {
    # ref: (x, y, angle)  -- footprint origin = pad 1
    "J1": (126.725, 62.625, 90),            # bus: same as KZ80-TMS9918A J2
    "J3": (126.0, 96.25, 90),               # 40p box header to the PiZero (box: y 90.5-99.5)
    "J2": (197.0, 66.0, 0),                 # to MSXCTRG J3 (on the right, like MSXCTRG J3)
    "JP1": (109.5, 82.0, 0),                # INT jumper
    "D1": (103.0, 104.5, 0),                # bus 5V -> PiZero (always fitted)
    "JP2": (104.5, 110.5, 90),              # PiZero power: short = from bus, open = USB
    "C3": (114.4, 87.0, 90), "U3": (118.5, 87.0, 90),
    "C1": (137.9, 87.0, 90), "U1": (142.0, 87.0, 90),
    "C2": (161.4, 87.0, 90), "U2": (165.5, 87.0, 90),
    "H1": (105.5, 54.5, 0), "H2": (194.5, 54.5, 0),
    "H3": (105.5, 120.5, 0), "H4": (194.5, 120.5, 0),
}
# resistor networks (DIP-16, 8 isolated): pins 1-8 face the bus, unit 8 (pin 8) at the left end
PLACE.update({
    "RN1": (145.0, 68.0, 270),              # D0-D7  (under bus pins 9-16)
    "RN2": (168.0, 68.0, 270),              # A0-A7  (under bus pins 25-32)
    "RN3": (191.0, 68.0, 270),              # A8-A15 (under bus pins 33-40)
    "RN4": (186.0, 92.5, 0),                # EV0-EV2 (right of J3), 5 elements unused
})

# reference text positions that differ from the footprint default
REFPOS = {"JP2": (111.0, 110.5),
          # IC references in the body, capacitor references above the capacitors
          "U3": (126.12, 83.19), "U1": (149.62, 83.19), "U2": (174.39, 83.19),
          "C3": (114.4, 79.5), "C1": (137.9, 79.5), "C2": (161.4, 79.5)}

# (text, x, y, size, justify)  -- justify: -1 left, 0 centre
SILK = [
    ("KZ80 MSX VDP+MEM for RP2350-PiZero  Rev4", 151.0, 104.0, 1.2, 0),
    ("J3: RP2350-PiZero (it covers this area)", 151.0, 106.5, 1.0, 0),
    ("JP1 open:", 100.8, 89.0, 0.8, -1),
    ("stage 2 only", 100.8, 90.3, 0.8, -1),
    ("JP2 short: PiZero", 100.8, 114.0, 0.8, -1),
    ("from bus (no USB)", 100.8, 115.3, 0.8, -1),
    ("to MSXCTRG J3", 186.5, 79.0, 0.9, -1),
    ("1:SLT0# 3:SLT3#", 186.5, 80.7, 0.8, -1),
]


def load_fp(lib_id):
    lib, name = lib_id.split(":")
    fp = P.FootprintLoad(os.path.join(FPDIR, lib + ".pretty"), name)
    if fp is None:
        raise SystemExit(f"footprint not found: {lib_id}")
    fp.SetFPID(P.LIB_ID(lib, name))
    return fp


def add_line(board, layer, a, b, w=0.15):
    s = P.PCB_SHAPE(board)
    s.SetShape(P.SHAPE_T_SEGMENT)
    s.SetLayer(layer)
    s.SetStart(pt(*a))
    s.SetEnd(pt(*b))
    s.SetWidth(MM(w))
    board.Add(s)


def add_text(board, txt, x, y, size, justify=0, layer=P.F_SilkS):
    t = P.PCB_TEXT(board)
    t.SetText(txt)
    t.SetPosition(pt(x, y))
    t.SetLayer(layer)
    t.SetTextSize(pt(size, size))
    t.SetTextThickness(MM(size * 0.15))
    if justify < 0:
        t.SetHorizJustify(P.GR_TEXT_H_ALIGN_LEFT)
    board.Add(t)


def build(nl):
    board = P.NewBoard(OUT)
    board.SetCopperLayerCount(2)
    ds = board.GetDesignSettings()
    ds.m_TrackMinWidth = MM(0.2)
    ds.m_ViasMinSize = MM(0.6)
    ds.m_MinThroughDrill = MM(0.3)
    ds.m_CopperEdgeClearance = MM(0.3)

    nets, pin_net = {}, {}
    for n in nl["nets"]:
        ni = P.NETINFO_ITEM(board, n["name"])
        board.Add(ni)
        nets[n["name"]] = ni
        for p in n["pins"]:
            pin_net[p] = ni

    for ref, info in sorted(nl["parts"].items()):
        if ref not in PLACE:
            raise SystemExit(f"no placement for {ref}")
        fp = load_fp(info["footprint"])
        fp.SetReference(ref)
        fp.SetValue(info["value"])
        fp.SetPath(P.KIID_PATH(info["path"]))    # link to the schematic symbol
        x, y, a = PLACE[ref]
        fp.SetPosition(pt(x, y))
        fp.SetOrientationDegrees(a)
        for pad in fp.Pads():
            ni = pin_net.get(f"{ref}.{pad.GetNumber()}")
            if ni is not None:
                pad.SetNet(ni)
        board.Add(fp)
        if ref == "J1":       # bus pins stick out past the board edge: drop their silk outline
            for g in list(fp.GraphicalItems()):
                if g.GetLayer() == P.F_SilkS and g.GetBoundingBox().GetTop() < MM(BY0 + 0.5):
                    fp.Remove(g)
        ref_t = fp.Reference()
        if ref in REFPOS:
            ref_t.SetPosition(pt(*REFPOS[ref]))
            ref_t.SetTextAngleDegrees(0)
        if ref.startswith("H"):                 # mounting holes: no reference on silk
            ref_t.SetVisible(False)

    c = [(BX0, BY0), (BX1, BY0), (BX1, BY1), (BX0, BY1)]
    for a_, b_ in zip(c, c[1:] + c[:1]):
        add_line(board, P.Edge_Cuts, a_, b_, 0.1)
    for s in SILK:
        add_text(board, *s)
    return board


# ------------------------------------------------------------------ routing
def import_ses(board, path):
    """Add the wires and vias of a Specctra session file (Freerouting output)."""
    txt = open(path, encoding="utf-8").read()
    m = re.search(r"\(resolution\s+(\w+)\s+(\d+)\)", txt)
    scale = {"um": 1e-3, "mm": 1.0, "mil": 0.0254, "inch": 25.4}[m.group(1)] / int(m.group(2))
    layer = {"F.Cu": P.F_Cu, "B.Cu": P.B_Cu}
    out = txt[txt.index("(network_out"):]
    ntracks = nvias = 0
    for nm in re.finditer(r'\(net\s+("([^"]*)"|(\S+))', out):
        name = nm.group(2) if nm.group(2) is not None else nm.group(3)
        start = i = nm.end()
        depth = 1
        while depth:                       # body of this (net ...)
            i += 1
            depth += {"(": 1, ")": -1}.get(out[i], 0)
        body = out[start:i]
        ni = board.FindNet(name)
        if ni is None:
            raise SystemExit(f"SES net not on board: {name}")
        for w in re.finditer(r"\(path\s+(\S+)\s+(\d+)\s+([-\d\s]+)\)", body):
            width = int(w.group(2)) * scale
            v = [int(t) * scale for t in w.group(3).split()]
            xy = [(v[k], -v[k + 1]) for k in range(0, len(v), 2)]
            for a_, b_ in zip(xy, xy[1:]):
                t = P.PCB_TRACK(board)
                t.SetStart(pt(*a_))
                t.SetEnd(pt(*b_))
                t.SetWidth(MM(width))
                t.SetLayer(layer[w.group(1)])
                t.SetNet(ni)
                board.Add(t)
                ntracks += 1
        for v in re.finditer(r'\(via\s+"?([^"\s]+)"?\s+(-?\d+)\s+(-?\d+)', body):
            d = re.search(r"(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)_um", v.group(1))
            dia, drill = (float(d.group(1)) / 1000, float(d.group(2)) / 1000) if d else (0.6, 0.3)
            via = P.PCB_VIA(board)
            via.SetPosition(pt(int(v.group(2)) * scale, -int(v.group(3)) * scale))
            via.SetLayerPair(P.F_Cu, P.B_Cu)
            via.SetWidth(MM(dia))
            via.SetDrill(MM(drill))
            via.SetNet(ni)
            board.Add(via)
            nvias += 1
    print(f"imported {ntracks} track segments, {nvias} vias")


def add_gnd_pour(board):
    gnd = board.FindNet("GND")
    for lay in (P.F_Cu, P.B_Cu):
        z = P.ZONE(board)
        z.SetLayer(lay)
        z.SetNetCode(gnd.GetNetCode())
        z.SetLocalClearance(MM(0.3))
        z.SetMinThickness(MM(0.25))
        z.SetThermalReliefGap(MM(0.4))
        z.SetThermalReliefSpokeWidth(MM(0.5))
        z.SetPadConnection(P.ZONE_CONNECTION_THERMAL)
        z.SetIslandRemovalMode(P.ISLAND_REMOVAL_MODE_ALWAYS)
        o = z.Outline()
        o.NewOutline()
        for x, y in ((BX0 + 0.5, BY0 + 0.5), (BX1 - 0.5, BY0 + 0.5),
                     (BX1 - 0.5, BY1 - 0.5), (BX0 + 0.5, BY1 - 0.5)):
            o.Append(MM(x), MM(y))
        board.Add(z)
    board.BuildConnectivity()
    P.ZONE_FILLER(board).Fill(board.Zones())


def update_project(pwr_nets):
    """Net classes live in the .kicad_pro: Default + Power (by exact net name)."""
    with open(PRO, encoding="utf-8") as f:
        pro = json.load(f)
    ns = pro.setdefault("net_settings", {})
    classes = ns.setdefault("classes", [])
    dflt = next(c for c in classes if c["name"] == "Default")
    dflt.update(track_width=SIGNAL_WIDTH, clearance=CLEARANCE, via_diameter=0.6, via_drill=0.3)
    pwr = dict(dflt, name="Power", track_width=POWER_WIDTH, via_diameter=0.8, via_drill=0.4,
               priority=0)
    ns["classes"] = [c for c in classes if c["name"] != "Power"] + [pwr]
    pats = [p for p in (ns.get("netclass_patterns") or []) if p.get("netclass") != "Power"]
    ns["netclass_patterns"] = pats + [{"netclass": "Power", "pattern": n} for n in pwr_nets]
    with open(PRO, "w", encoding="utf-8") as f:
        json.dump(pro, f, indent=2, ensure_ascii=False)
        f.write("\n")


def drc():
    """kicad-cli DRC with schematic parity, on copies in the work folder. Returns the report."""
    d = os.path.join(WORK, "sch")
    shutil.copy(OUT, d)
    shutil.copy(PRO, d)
    rpt = os.path.join(d, "drc.rpt")
    subprocess.run(["kicad-cli", "pcb", "drc", "--schematic-parity", "-o", rpt,
                    os.path.join(d, NAME + ".kicad_pcb")], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return rpt


def fix_starved_thermals(rpt):
    """Pads whose thermal spokes only reach a small island get a solid connection."""
    txt = open(rpt, encoding="utf-8").read()
    pads = set(re.findall(r"\[starved_thermal\].*?\n(?:.*\n){2}.*?PTH pad (\S+) \[[^\]]*\] of (\S+)", txt))
    if not pads:
        return False
    board = P.LoadBoard(OUT)
    for num, ref in pads:
        for pad in board.FindFootprintByReference(ref).Pads():
            if pad.GetNumber() == num:
                pad.SetLocalZoneConnection(P.ZONE_CONNECTION_FULL)
    P.ZONE_FILLER(board).Fill(board.Zones())
    P.SaveBoard(OUT, board)
    print("solid zone connection for:", ", ".join(f"{r}.{n}" for n, r in sorted(pads)))
    return True


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "place"
    nl = load_netlist()
    pwr = power_nets(nl)
    update_project(pwr)
    board = build(nl)
    P.SaveBoard(OUT, board)
    shutil.copy(PRO, os.path.join(WORK, NAME + ".kicad_pro"))   # net classes for DSN export
    placed = os.path.join(WORK, "placed.kicad_pcb")
    shutil.copy(OUT, placed)
    if mode == "route":
        # Freerouting's result varies between runs; retry until everything is routed
        for attempt in range(1, 6):
            board = P.LoadBoard(placed)
            if not P.ExportSpecctraDSN(board, DSN):
                raise SystemExit("DSN export failed")
            # Freerouting 1.9 needs a display even in batch mode: run it on Xvfb if installed
            cmd = ["java", "-jar", sys.argv[2], "-de", DSN, "-do", SES, "-mp", "100", "-dct", "0"]
            if shutil.which("xvfb-run"):
                cmd = ["xvfb-run", "-a"] + cmd
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            import_ses(board, SES)
            add_gnd_pour(board)
            P.SaveBoard(OUT, board)
            board = P.LoadBoard(OUT)
            board.BuildConnectivity()
            left = board.GetConnectivity().GetUnconnectedCount(False)
            print(f"attempt {attempt}: unconnected {left}")
            if left == 0:
                break
        else:
            print("WARNING: still unrouted connections; finish them by hand in KiCad")
        if fix_starved_thermals(drc()):
            fix_starved_thermals(drc())
        shutil.copy(drc(), DRC)
        print("DRC report:", DRC)
    shutil.copyfile(OUT, FINAL)
    print("wrote", FINAL)
    shutil.rmtree(WORK, ignore_errors=True)


if __name__ == "__main__":
    main()
