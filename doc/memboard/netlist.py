#!/usr/bin/env python3
"""
KZ80 MSX2 memory board: the netlist (single source of truth).

The schematic generator, the PCB generator, the logic simulator (sim.py)
and the tables in memboard.md all read this file.

    python3 doc/memboard/netlist.py          # print the netlist by net

What the board does (MSX2, FS-A1 style slot layout):
  slot 0       MAIN ROM 32KB (0000h-7FFFh)
  slot 3       expanded; FFFFh = secondary slot register (read back inverted)
    3-0        memory mapper RAM 512KB (I/O FCh-FFh = segment of page 0-3)
    3-1        SUB ROM 16KB (page 0) or 32KB (pages 0-1), JP1
    3-2, 3-3   not used here; their select signals go to J3
  MAIN + SUB ROM in one 128KB flash; JP2 = A16 picks one of two ROM sets.

Original design for this project (not derived from KZ80-MSXMEM). The bus
connector and the MSXCTRG J3 pins are those of the KZ80 boards.

SPDX-License-Identifier: MIT
"""

# --------------------------------------------------------------------------
# Parts: ref -> (library, symbol, value, footprint)
# --------------------------------------------------------------------------
DIP = "Package_DIP:DIP-{}_W{}mm"

PARTS = {
    "J1": ("kz80", "SBC8080_BUS", "SBC8080 BUS",
           "Connector_PinHeader_2.54mm:PinHeader_2x20_P2.54mm_Horizontal"),
    "J2": ("kz80", "MSXCTRG_J3", "MSXCTRG J3",
           "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical"),
    "J3": ("Connector_Generic", "Conn_01x04", "SLT3-2/3-3",
           "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"),
    "JP1": ("Jumper", "Jumper_3_Open", "SUB ROM 16K/32K",
            "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical"),
    "JP2": ("Jumper", "Jumper_3_Open", "ROM SET",
            "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical"),
    "U1": ("Memory_RAM", "AS6C4008-55PCN", "AS6C4008-55PCN", DIP.format(32, "15.24")),
    "U2": ("Memory_Flash", "SST39SF010", "SST39SF010A", DIP.format(32, "15.24")),
    "U3": ("74xx", "74LS670", "74HC670", DIP.format(16, "7.62")),
    "U4": ("74xx", "74LS670", "74HC670", DIP.format(16, "7.62")),
    "U5": ("74xx", "74LS574", "74HC574", DIP.format(20, "7.62")),
    "U6": ("74xx", "74LS540", "74HC540", DIP.format(20, "7.62")),
    "U7": ("74xx", "74LS153", "74HC153", DIP.format(16, "7.62")),
    "U8": ("74xx", "74LS139", "74HC139", DIP.format(16, "7.62")),
    "U9": ("74xx", "74LS30", "74HC30", DIP.format(14, "7.62")),
    "U10": ("74xx", "74LS30", "74HC30", DIP.format(14, "7.62")),
    "U11": ("74xx", "74LS30", "74HC30", DIP.format(14, "7.62")),
    "U12": ("74xx", "74HC02", "74HC02", DIP.format(14, "7.62")),
    "U13": ("74xx", "74LS32", "74HC32", DIP.format(14, "7.62")),
    "U14": ("74xx", "74LS32", "74HC32", DIP.format(14, "7.62")),
    "U15": ("74xx", "74LS08", "74HC08", DIP.format(14, "7.62")),
}
ICS = [r for r in PARTS if r.startswith("U")]
for i, r in enumerate(ICS, 1):                      # one 0.1uF per IC
    PARTS["C%d" % i] = ("Device", "C", "0.1u",
                        "Capacitor_THT:C_Disc_D3.0mm_W2.0mm_P2.50mm")
PARTS["C%d" % (len(ICS) + 1)] = ("Device", "C_Polarized", "10u",
                                 "Capacitor_THT:CP_Radial_D5.0mm_P2.00mm")
for i in range(1, 5):
    PARTS["H%d" % i] = ("Mechanical", "MountingHole", "M3",
                        "MountingHole:MountingHole_3.2mm_M3")

# --------------------------------------------------------------------------
# Connections: (ref, pin number) -> net
# --------------------------------------------------------------------------
PIN = {}


def c(ref, pin, net):
    key = (ref, str(pin))
    assert key not in PIN, key
    PIN[key] = net


def bus(ref, pins, fmt, start=0):
    for i, p in enumerate(pins):
        c(ref, p, fmt % (start + i))


# J1: SBC8080 bus (pin numbers of the KZ80 boards)
c("J1", 1, "+5V"); c("J1", 3, "+5V"); c("J1", 2, "GND"); c("J1", 4, "GND")
bus("J1", range(9, 17), "D%d")
bus("J1", range(25, 41), "A%d")
c("J1", 18, "MEMR#"); c("J1", 19, "IOW#"); c("J1", 20, "MEMW#")
# J1 17 (IOR#), 23 (INT) and the NC pins are not used

# J2: MSXCTRG J3 (1 = SLT0#, 3 = SLT3#; 2, 4, 5 not used)
c("J2", 1, "SLT0#"); c("J2", 3, "SLT3#")

# J3: select signals of the free secondary slots, for a later board
c("J3", 1, "S32#"); c("J3", 2, "S33#"); c("J3", 3, "+5V"); c("J3", 4, "GND")

# JP1: SUB ROM size. 1-2: 16KB (page 0 only), 2-3: 32KB (pages 0-1)
c("JP1", 1, "A14"); c("JP1", 2, "SUBA14"); c("JP1", 3, "GND")
# JP2: flash A16 = ROM set. 1-2: set 0 (00000h-0FFFFh), 2-3: set 1
c("JP2", 1, "GND"); c("JP2", 2, "ROMSET"); c("JP2", 3, "+5V")

# U1: AS6C4008 512KB RAM. A0-A13 from the bus, A14-A18 = mapper segment
RAM_A = {12: 0, 11: 1, 10: 2, 9: 3, 8: 4, 7: 5, 6: 6, 5: 7, 27: 8, 26: 9,
         23: 10, 25: 11, 4: 12, 28: 13}
for p, a in RAM_A.items():
    c("U1", p, "A%d" % a)
c("U1", 3, "SEG0"); c("U1", 31, "SEG1"); c("U1", 2, "SEG2")
c("U1", 30, "SEG3"); c("U1", 1, "SEG4")
bus("U1", [13, 14, 15, 17, 18, 19, 20, 21], "D%d")
c("U1", 22, "RAMCE#"); c("U1", 24, "MEMR#"); c("U1", 29, "MEMW#")
c("U1", 32, "+5V"); c("U1", 16, "GND")

# U2: SST39SF010A 128KB flash. A15 = 0: MAIN, 1: SUB; A16 = ROM set
ROM_A = {12: 0, 11: 1, 10: 2, 9: 3, 8: 4, 7: 5, 6: 6, 5: 7, 27: 8, 26: 9,
         23: 10, 25: 11, 4: 12, 28: 13, 29: 14}
for p, a in ROM_A.items():
    c("U2", p, "A%d" % a)
c("U2", 3, "MAINSEL#"); c("U2", 2, "ROMSET")
bus("U2", [13, 14, 15, 17, 18, 19, 20, 21], "D%d")
c("U2", 22, "ROMCE#"); c("U2", 24, "MEMR#"); c("U2", 31, "+5V")   # WE# off
c("U2", 32, "+5V"); c("U2", 16, "GND")
# U2 1, 30: NC

# U3, U4: 74HC670 mapper registers (4 x 8 bits; 5 bits used)
#   write: word = A1 A0 of the port (FCh-FFh), while MAPWE# is low
#   read:  word = A15 A14 (the page being accessed), always enabled
for ref in ("U3", "U4"):
    c(ref, 14, "A0"); c(ref, 13, "A1")             # Wa, Wb
    c(ref, 5, "A14"); c(ref, 4, "A15")             # Ra, Rb
    c(ref, 12, "MAPWE#"); c(ref, 11, "GND")        # ~Ew, ~Er
    c(ref, 16, "+5V"); c(ref, 8, "GND")
c("U3", 15, "D0"); c("U3", 1, "D1"); c("U3", 2, "D2"); c("U3", 3, "D3")
c("U3", 10, "SEG0"); c("U3", 9, "SEG1"); c("U3", 7, "SEG2"); c("U3", 6, "SEG3")
c("U4", 15, "D4"); c("U4", 1, "D5"); c("U4", 2, "D6"); c("U4", 3, "D7")
c("U4", 10, "SEG4")                                # U4 Q2-Q4 (9, 7, 6) unused

# U5: 74HC574 secondary slot register, clocked at the end of a write
#     to FFFFh in slot 3
bus("U5", range(2, 10), "D%d")
bus("U5", [19, 18, 17, 16, 15, 14, 13, 12], "SS%d")
c("U5", 11, "SSWCK"); c("U5", 1, "GND"); c("U5", 20, "+5V"); c("U5", 10, "GND")

# U6: 74HC540 reads it back inverted (as on the real thing)
bus("U6", range(2, 10), "SS%d")
bus("U6", [18, 17, 16, 15, 14, 13, 12, 11], "D%d")
c("U6", 1, "SSROE#"); c("U6", 19, "GND"); c("U6", 20, "+5V"); c("U6", 10, "GND")

# U7: 74HC153 secondary slot of the page being accessed (A15 A14)
c("U7", 14, "A14"); c("U7", 2, "A15")              # S0, S1
c("U7", 6, "SS0"); c("U7", 5, "SS2"); c("U7", 4, "SS4"); c("U7", 3, "SS6")
c("U7", 10, "SS1"); c("U7", 11, "SS3"); c("U7", 12, "SS5"); c("U7", 13, "SS7")
c("U7", 7, "SUB0"); c("U7", 9, "SUB1")
c("U7", 1, "GND"); c("U7", 15, "GND"); c("U7", 16, "+5V"); c("U7", 8, "GND")

# U8: 74HC139 (first half) SLT3# -> 3-0 .. 3-3 selects
c("U8", 1, "SLT3#"); c("U8", 2, "SUB0"); c("U8", 3, "SUB1")
c("U8", 4, "S30#"); c("U8", 5, "S31#"); c("U8", 6, "S32#"); c("U8", 7, "S33#")
c("U8", 15, "+5V"); c("U8", 14, "GND"); c("U8", 13, "GND")       # 2nd half off
c("U8", 16, "+5V"); c("U8", 8, "GND")                            # 9-12 unused

# U9, U10: 74HC30 address FFFFh (all 16 lines high)
NAND8_IN = [1, 2, 3, 4, 5, 6, 11, 12]
bus("U9", NAND8_IN, "A%d", 0); c("U9", 8, "FFLO#")
bus("U10", NAND8_IN, "A%d", 8); c("U10", 8, "FFHI#")
# U11: 74HC30 I/O port FCh-FFh (A7-A2 high)
bus("U11", NAND8_IN[:6], "A%d", 2)
c("U11", 11, "+5V"); c("U11", 12, "+5V"); c("U11", 8, "PORT#")
for ref in ("U9", "U10", "U11"):
    c(ref, 14, "+5V"); c(ref, 7, "GND")

# Two-input gates: (out, in1, in2) pins of the four gates
GATE = [(3, 1, 2), (6, 4, 5), (8, 9, 10), (11, 12, 13)]   # 74HC32 / 74HC08
NOR = [(1, 2, 3), (4, 5, 6), (10, 8, 9), (13, 11, 12)]   # 74HC02


def gate(ref, n, out, a, b, pins=GATE):
    o, i1, i2 = pins[n]
    c(ref, o, out); c(ref, i1, a); c(ref, i2, b)


def unused(ref, n, pins=GATE):
    o, i1, i2 = pins[n]
    c(ref, i1, "GND"); c(ref, i2, "GND")           # output left open


# U12: 74HC02
gate("U12", 0, "FFFF", "FFLO#", "FFHI#", NOR)      # 1 at address FFFFh
gate("U12", 1, "FFFF#", "FFFF", "FFFF", NOR)
unused("U12", 2, NOR); unused("U12", 3, NOR)
# U13: 74HC32
gate("U13", 0, "S3FF#", "SLT3#", "FFFF#")          # FFFFh in slot 3
gate("U13", 1, "SSWCK", "S3FF#", "MEMW#")          # rises at the end of the write
gate("U13", 2, "SSROE#", "S3FF#", "MEMR#")
gate("U13", 3, "MAPWE#", "PORT#", "IOW#")
# U14: 74HC32
gate("U14", 0, "RAMCE#", "S30#", "FFFF")           # RAM, but not at FFFFh
gate("U14", 1, "MAINSEL#", "SLT0#", "A15")         # slot 0, 0000h-7FFFh
gate("U14", 2, "SUBA#", "S31#", "A15")             # 3-1, 0000h-7FFFh
gate("U14", 3, "SUBSEL#", "SUBA#", "SUBA14")       # 16KB: only 0000h-3FFFh
# U15: 74HC08
gate("U15", 0, "ROMCE#", "MAINSEL#", "SUBSEL#")    # low if either is low
for n in (1, 2, 3):
    unused("U15", n)
for ref in ("U12", "U13", "U14", "U15"):
    c(ref, 14, "+5V"); c(ref, 7, "GND")

# Bypass capacitors
for i, ref in enumerate(ICS, 1):
    c("C%d" % i, 1, "+5V"); c("C%d" % i, 2, "GND")
c("C%d" % (len(ICS) + 1), 1, "+5V"); c("C%d" % (len(ICS) + 1), 2, "GND")


def nets():
    out = {}
    for (ref, pin), net in PIN.items():
        out.setdefault(net, []).append((ref, pin))
    return out


if __name__ == "__main__":
    for net, pins in sorted(nets().items()):
        print("%-9s %s" % (net, " ".join("%s.%s" % p for p in sorted(pins))))
    single = [n for n, p in nets().items() if len(p) < 2]
    print("\n%d parts, %d nets; nets with one pin: %s" %
          (len(PARTS), len(nets()), single or "none"))
