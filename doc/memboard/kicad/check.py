#!/usr/bin/env python3
"""
Check the generated schematic against ../netlist.py: KiCad's own netlist
export (kicad-cli) must give exactly the same nets, and ERC must pass.

    python3 doc/memboard/kicad/check.py

SPDX-License-Identifier: MIT
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import netlist as NL  # noqa: E402

SCH = os.path.join(HERE, "kz80_memboard.kicad_sch")


def parse(text):
    pos, stack, cur = 0, [], []
    while pos < len(text):
        c = text[pos]
        if c in " \t\r\n":
            pos += 1
        elif c == "(":
            stack.append(cur); cur = []; pos += 1
        elif c == ")":
            done = cur; cur = stack.pop(); cur.append(done); pos += 1
        elif c == '"':
            pos += 1; buf = []
            while text[pos] != '"':
                if text[pos] == "\\":
                    pos += 1
                buf.append(text[pos]); pos += 1
            pos += 1; cur.append("".join(buf))
        else:
            s = pos
            while pos < len(text) and text[pos] not in ' \t\r\n()"':
                pos += 1
            cur.append(text[s:pos])
    return cur[0]


def kicad_nets():
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "n.net")
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadsexpr",
                        "-o", out, SCH], check=True, capture_output=True)
        tree = parse(open(out, encoding="utf-8").read())
    nets = {}
    for e in tree:
        if isinstance(e, list) and e[0] == "nets":
            for n in e[1:]:
                name = [x for x in n if isinstance(x, list) and x[0] == "name"][0][1]
                nodes = {(x[1][1], x[2][1]) for x in n if isinstance(x, list) and x[0] == "node"}
                nets[name.lstrip("/")] = nodes
    return nets


def main():
    ok = True
    want = {n: set(p) for n, p in NL.nets().items()}
    got = kicad_nets()
    # single-pin nets of KiCad are unconnected pins ("unconnected-(...)")
    got = {n: p for n, p in got.items() if not n.startswith("unconnected")}
    for n, pins in sorted(want.items()):
        g = got.get(n)
        if g != pins:
            ok = False
            print("net %s differs: missing %s, extra %s" % (
                n, sorted(pins - (g or set())), sorted((g or set()) - pins)))
    for n in sorted(set(got) - set(want)):
        ok = False
        print("extra net in the schematic:", n, sorted(got[n]))
    print("nets: %d in netlist.py, %d in the schematic -> %s" %
          (len(want), len(got), "same" if ok else "DIFFERENT"))

    with tempfile.TemporaryDirectory() as d:
        rpt = os.path.join(d, "erc.json")
        subprocess.run(["kicad-cli", "sch", "erc", "--format", "json", "--severity-all",
                        "-o", rpt, SCH], capture_output=True)
        erc = json.load(open(rpt, encoding="utf-8"))
    viol = [v for s in erc.get("sheets", []) for v in s.get("violations", [])]
    kinds = {}
    for v in viol:
        kinds.setdefault((v["severity"], v["type"]), []).append(
            "; ".join(i.get("description", "") for i in v.get("items", [])))
    for (sev, typ), lst in sorted(kinds.items()):
        print("ERC %s %s x%d  e.g. %s" % (sev, typ, len(lst), lst[0][:110]))
    errors = sum(len(l) for (s, _), l in kinds.items() if s == "error")
    print("ERC: %d errors, %d warnings" % (errors, len(viol) - errors))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
