#!/usr/bin/env python3
"""
Gate-level check of the memory board netlist (netlist.py).

Every chip is modelled pin by pin from the netlist, so a wrong pin number
or a missing connection shows up as a failed check. The test plays MSX bus
cycles on J1/J2 (the primary slot select is modelled like MSXCTRG: SLT0# /
SLT3# low while the strobe is low and the page is in that slot) and checks:
  - MAIN ROM in slot 0, SUB ROM in 3-1 (16KB / 32KB, JP1), ROM set (JP2)
  - the secondary slot register at FFFFh in slot 3 (read back inverted)
  - the mapper (I/O FCh-FFh) and 512KB of RAM in 3-0
  - 3-2 / 3-3 selects on J3, nothing answering where nothing should
  - never two drivers on D0-D7, never a driver while the CPU writes

    python3 doc/memboard/sim.py

SPDX-License-Identifier: MIT
"""
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import netlist as NL  # noqa: E402

NETS = NL.nets()
PINNET = NL.PIN

# Chip pins by datasheet function (A0 first / DQ0 first)
RAM_APINS = [12, 11, 10, 9, 8, 7, 6, 5, 27, 26, 23, 25, 4, 28, 3, 31, 2, 30, 1]   # AS6C4008 A0-A18
ROM_APINS = [12, 11, 10, 9, 8, 7, 6, 5, 27, 26, 23, 25, 4, 28, 29, 3, 2]          # SST39SF010A A0-A16
MEM_DPINS = [13, 14, 15, 17, 18, 19, 20, 21]                                      # DQ0-DQ7


def net(ref, pin):
    return PINNET.get((ref, str(pin)))


class Board:
    def __init__(self, jp1_32k=False, jp2_set=0):
        self.v = {n: 0 for n in NETS}
        self.v["+5V"] = 1
        self.v["GND"] = 0
        self.jp1_32k = jp1_32k
        self.jp2_set = jp2_set
        self.ram = bytearray(random.getrandbits(8) for _ in range(512 * 1024))
        self.rom = bytes((i * 7 + (i >> 8) * 13 + 0x5a) & 0xff for i in range(128 * 1024))
        self.r670 = {"U3": [0] * 4, "U4": [0] * 4}
        self.r574 = 0
        self.prev_ck = 1
        self.drivers = []
        self.cpu_data = None            # byte the CPU drives (write cycle)

    def g(self, ref, pin):
        n = net(ref, pin)
        assert n is not None, (ref, pin, "not connected")
        return self.v[n]

    def s(self, ref, pin, val, changes):
        n = net(ref, pin)
        if n is None:
            return
        if self.v[n] != val:
            self.v[n] = val
            changes.append(n)

    def bits(self, nets_):
        return sum(self.v[n] << i for i, n in enumerate(nets_))

    # ---------------------------------------------------------------- logic
    def step(self):
        ch = []
        g, s = self.g, self.s
        # jumpers
        s("JP1", 2, 0 if self.jp1_32k else self.v["A14"], ch)
        s("JP2", 2, self.jp2_set, ch)
        for ref in ("U9", "U10", "U11"):                    # 74HC30
            s(ref, 8, 0 if all(g(ref, p) for p in NL.NAND8_IN) else 1, ch)
        for o, a, b in NL.NOR:                              # 74HC02
            if net("U12", o):
                s("U12", o, 0 if (g("U12", a) or g("U12", b)) else 1, ch)
        for ref in ("U13", "U14"):                          # 74HC32
            for o, a, b in NL.GATE:
                if net(ref, o):
                    s(ref, o, g(ref, a) | g(ref, b), ch)
        for o, a, b in NL.GATE:                             # 74HC08
            if net("U15", o):
                s("U15", o, g("U15", a) & g("U15", b), ch)
        # 74HC153
        sel = g("U7", 2) * 2 + g("U7", 14)
        s("U7", 7, 0 if g("U7", 1) else g("U7", [6, 5, 4, 3][sel]), ch)
        s("U7", 9, 0 if g("U7", 15) else g("U7", [10, 11, 12, 13][sel]), ch)
        # 74HC139 (first half)
        sel = g("U8", 3) * 2 + g("U8", 2)
        for i, p in enumerate((4, 5, 6, 7)):
            s("U8", p, 0 if (not g("U8", 1) and i == sel) else 1, ch)
        # 74HC574: edge on CP
        ck = g("U5", 11)
        if ck and not self.prev_ck:
            self.r574 = sum(g("U5", p) << i for i, p in enumerate(range(2, 10)))
        self.prev_ck = ck
        for i, p in enumerate([19, 18, 17, 16, 15, 14, 13, 12]):
            if not g("U5", 1):
                s("U5", p, (self.r574 >> i) & 1, ch)
        # 74HC670 x2: transparent write while ~Ew low, read word Rb Ra
        for ref in ("U3", "U4"):
            regs = self.r670[ref]
            if not g(ref, 12):
                w = g(ref, 13) * 2 + g(ref, 14)
                regs[w] = sum(g(ref, p) << i for i, p in enumerate((15, 1, 2, 3)))
            r = g(ref, 4) * 2 + g(ref, 5)
            if not g(ref, 11):
                for i, p in enumerate((10, 9, 7, 6)):
                    s(ref, p, (regs[r] >> i) & 1, ch)
        return ch

    def settle(self):
        if self.cpu_data is not None:               # the CPU drives D0-D7
            for i in range(8):
                self.v["D%d" % i] = (self.cpu_data >> i) & 1
        for _ in range(40):
            if not self.step():
                break
        else:
            raise RuntimeError("logic does not settle")
        # tri-state drivers: each one puts its byte on the nets of its data
        # pins (datasheet pin numbers), so a wrong pin shows up
        g = self.g
        drv = []                                   # (ref, {net: bit})
        if not g("U6", 1) and not g("U6", 19):                  # 74HC540
            ins = [g("U6", p) for p in range(2, 10)]           # A0-A7
            outs = [18, 17, 16, 15, 14, 13, 12, 11]            # Y0-Y7
            drv.append(("U6", {net("U6", p): 1 - ins[i] for i, p in enumerate(outs)}))
        ra = sum(g("U1", p) << i for i, p in enumerate(RAM_APINS))
        if not g("U1", 22) and not g("U1", 29):                  # RAM write
            assert self.cpu_data is not None
            self.ram[ra] = sum(g("U1", p) << i for i, p in enumerate(MEM_DPINS))
        if not g("U1", 22) and not g("U1", 24) and g("U1", 29):  # RAM read
            d = self.ram[ra]
            drv.append(("U1", {net("U1", p): (d >> i) & 1 for i, p in enumerate(MEM_DPINS)}))
        fa = sum(g("U2", p) << i for i, p in enumerate(ROM_APINS))
        if not g("U2", 22) and not g("U2", 24):                  # flash read
            d = self.rom[fa]
            drv.append(("U2", {net("U2", p): (d >> i) & 1 for i, p in enumerate(MEM_DPINS)}))
        self.drivers = drv
        D = ["D%d" % i for i in range(8)]
        if self.cpu_data is not None:
            assert not drv, ("bus fight with the CPU", [r for r, _ in drv])
            return self.cpu_data
        assert len(drv) <= 1, ("bus fight", [r for r, _ in drv])
        if not drv:
            for n in D:
                self.v[n] = 0
            return None
        for n, bit in drv[0][1].items():
            self.v[n] = bit
        return sum(self.v[n] << i for i, n in enumerate(D))


# --------------------------------------------------------------------------
# MSX side: primary slots (A8h, like MSXCTRG) and bus cycles
# --------------------------------------------------------------------------
class MSX:
    def __init__(self, board):
        self.b = board
        self.psl = [0, 0, 0, 0]
        self.idle()

    def idle(self):
        v = self.b.v
        for n in ("MEMR#", "MEMW#", "IOW#", "SLT0#", "SLT3#"):
            v[n] = 1
        self.b.cpu_data = None
        self.b.settle()

    def addr(self, a):
        for i in range(16):
            self.b.v["A%d" % i] = (a >> i) & 1

    def _slot(self, a, on):
        slot = self.psl[a >> 14]
        self.b.v["SLT0#"] = 0 if (on and slot == 0) else 1
        self.b.v["SLT3#"] = 0 if (on and slot == 3) else 1

    def rd(self, a):
        self.addr(a); self.b.settle()                    # address first
        self.b.v["MEMR#"] = 0; self._slot(a, True)
        d = self.b.settle()
        self.b.v["MEMR#"] = 1; self._slot(a, False); self.b.settle()
        return d

    def wr(self, a, d):
        self.addr(a); self.b.settle()
        self.b.cpu_data = d
        self.b.v["MEMW#"] = 0; self._slot(a, True); self.b.settle()
        self.b.v["MEMW#"] = 1; self._slot(a, False); self.b.settle()
        self.b.cpu_data = None; self.b.settle()

    def out(self, port, d, hi=0x00):
        self.addr((hi << 8) | port); self.b.settle()
        self.b.cpu_data = d
        self.b.v["IOW#"] = 0; self.b.settle()
        self.b.v["IOW#"] = 1; self.b.settle()
        self.b.cpu_data = None; self.b.settle()


def run(jp1_32k, jp2_set):
    b = Board(jp1_32k, jp2_set)
    m = MSX(b)
    rom = b.rom
    base = jp2_set * 0x10000
    n = 0

    def check(cond, what):
        nonlocal n
        n += 1
        if not cond:
            raise AssertionError(what)

    # slot 0: MAIN ROM in pages 0-1, nothing in pages 2-3
    m.psl = [0, 0, 0, 0]
    for a in (0x0000, 0x0001, 0x1234, 0x3fff, 0x4000, 0x7fff):
        check(m.rd(a) == rom[base + a], "MAIN %04X" % a)
    for a in (0x8000, 0xbfff, 0xc000, 0xffff):
        check(m.rd(a) is None, "slot 0 %04X must be empty" % a)

    # the BIOS start: mapper 3,2,1,0 (OUT FFh..FCh)
    for port, seg in ((0xff, 0), (0xfe, 1), (0xfd, 2), (0xfc, 3)):
        m.out(port, seg)
    check(b.r670["U3"] == [3, 2, 1, 0], "mapper init %s" % b.r670["U3"])
    m.out(0xfb, 0x55); m.out(0x7c, 0x55)                 # other ports: no effect
    check(b.r670["U3"] == [3, 2, 1, 0], "other ports changed the mapper")
    m.out(0xfc, 3, hi=0x12)                               # A8-A15 do not matter
    check(b.r670["U3"] == [3, 2, 1, 0], "port with high address byte")

    # slot 3, all pages; secondary slot register at FFFFh
    m.psl = [3, 3, 3, 3]
    for ss in (0x00, 0xe4, 0x55, 0xaa, 0x01):
        m.wr(0xffff, ss)
        check(b.r574 == ss, "FFFF write %02X" % ss)
        check(m.rd(0xffff) == ss ^ 0xff, "FFFF read back inverted %02X" % ss)
    # FFFFh in another primary slot is not the register
    m.psl = [3, 3, 3, 0]
    m.wr(0xffff, 0x99)
    check(b.r574 == 0x01, "FFFF write in slot 0 reached the register")
    check(m.rd(0xffff) is None, "FFFF in slot 0 answered")
    m.psl = [3, 3, 3, 3]

    # 3-0 RAM: all pages, mapper segments
    m.wr(0xffff, 0x00)                                   # all pages 3-0
    m.out(0xfe, 5)
    m.wr(0x8000, 0xa5); m.wr(0xbffe, 0x5a)
    check(b.ram[5 * 0x4000] == 0xa5 and b.ram[5 * 0x4000 + 0x3ffe] == 0x5a, "seg 5")
    check(m.rd(0x8000) == 0xa5, "read seg 5")
    for seg in range(32):                                # 512KB: 32 segments
        m.out(0xfe, seg)
        m.wr(0x8123, seg ^ 0x3c)
    for seg in range(32):
        m.out(0xfe, seg)
        check(m.rd(0x8123) == seg ^ 0x3c, "segment %d" % seg)
    m.out(0xfe, 1)
    m.out(0xfc, 7); m.wr(0x0010, 0x77)                   # page 0 -> segment 7
    m.out(0xfd, 7)
    check(m.rd(0x4010) == 0x77, "page 0 and 1 on the same segment")
    m.out(0xfc, 3); m.out(0xfd, 2)
    check(b.ram[0xfffe & 0x3fff] is not None, "")
    # writing FFFFh must not write the RAM under it
    m.out(0xff, 0)
    before = b.ram[0x3fff]
    m.wr(0xffff, 0x00)
    check(b.ram[0x3fff] == before, "RAM written at FFFFh")

    # 3-1 SUB ROM in page 0 (16KB) or pages 0-1 (32KB)
    m.wr(0xffff, 0b00000101)                             # pages 0, 1 -> 3-1
    sub = base + 0x8000
    check(m.rd(0x0000) == rom[sub] and m.rd(0x0001) == rom[sub + 1], "SUB 'CD'")
    check(m.rd(0x3fff) == rom[sub + 0x3fff], "SUB end of page 0")
    if jp1_32k:
        check(m.rd(0x4000) == rom[sub + 0x4000], "SUB 32K page 1")
    else:
        check(m.rd(0x4000) is None, "SUB 16K: page 1 empty")
    # pages 2-3 in 3-1: empty
    m.wr(0xffff, 0b00010101)                             # page 2 -> 3-1, page 3 -> 3-0
    check(m.rd(0x8000) is None, "3-1 page 2 empty")
    check(m.rd(0xc000) is not None, "page 3 RAM")
    # 3-2, 3-3: nothing here, select on J3
    m.wr(0xffff, 0b00001110)                             # page 0 -> 3-2, page 1 -> 3-3
    m.addr(0x0000); b.v["MEMR#"] = 0; m._slot(0x0000, True)
    check(b.settle() is None and b.v["S32#"] == 0 and b.v["S33#"] == 1, "3-2 select")
    m.idle()
    m.addr(0x4000); b.v["MEMR#"] = 0; m._slot(0x4000, True)
    check(b.settle() is None and b.v["S33#"] == 0, "3-3 select")
    m.idle()
    check(b.v["S32#"] == 1 and b.v["S33#"] == 1, "selects idle")

    # random mix of everything
    rnd = random.Random(1)
    shadow = {}
    m.wr(0xffff, 0x00)
    for _ in range(3000):
        k = rnd.randrange(4)
        if k == 0:
            m.out(0xfc + rnd.randrange(4), rnd.randrange(32))
        a = rnd.randrange(0x10000)
        if a == 0xffff:
            continue
        seg = b.r670["U3"][a >> 14] | ((b.r670["U4"][a >> 14] & 1) << 4)
        phys = seg * 0x4000 + (a & 0x3fff)
        if k == 1:
            d = rnd.randrange(256)
            m.wr(a, d)
            shadow[phys] = d
        elif phys in shadow:
            check(m.rd(a) == shadow[phys], "random %04X seg %d" % (a, seg))
    return n


if __name__ == "__main__":
    total = 0
    for jp1 in (False, True):
        for jp2 in (0, 1):
            total += run(jp1, jp2)
            print("JP1 %s, JP2 set %d: OK" % ("32K" if jp1 else "16K", jp2))
    print("%d checks passed" % total)
