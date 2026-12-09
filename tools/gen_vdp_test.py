#!/usr/bin/env python3
"""
Generate src/vdp_test.h: the VDP display test that the USB console command
`V` loads at C000h (stage 6/7). On the MSX:  DEFUSR=&HC000:A=USR(0)

It only uses MSX1 BIOS routines, so it runs the same with the TMS9918A
(stage 6) and the V9938 (stage 7), and the screens can be compared:

  1. SCREEN 1, 8x8 sprites: overlap, 5 on one line (4 shown), early clock,
     a colour 0 sprite over a yellow one
  2. SCREEN 2: patterns and colours copied from the BIOS ROM, 16x16 sprites
     magnified
  3. SCREEN 3: blocks copied from the BIOS ROM, 8x8 sprites magnified
  4. back to SCREEN 0 (TEXT1) with a message, then return to BASIC
Each screen waits for a key.

A tiny assembler is used instead of a Z80 toolchain; every instruction is
written with its opcode below.

SPDX-License-Identifier: MIT
"""
import os
import sys

ORG = 0xC000

# MSX1 BIOS entries and system variables
CHGMOD, CHGCLR, LDIRVM, WRTVDP = 0x005F, 0x0062, 0x005C, 0x0047
CHGET, CHPUT, KILBUF = 0x009F, 0x00A2, 0x0156
FORCLR, BAKCLR, BDRCLR, RG1SAV = 0xF3E9, 0xF3EA, 0xF3EB, 0xF3E0
SAT, SPG = 0x1B00, 0x3800          # sprite tables of SCREEN 1-3 (BIOS default)


class Asm:
    def __init__(self, org):
        self.org, self.code, self.labels, self.fix = org, bytearray(), {}, []

    def pc(self):
        return self.org + len(self.code)

    def label(self, name):
        self.labels[name] = self.pc()

    def b(self, *bs):
        self.code += bytes(bs)

    def w(self, v):                 # 16-bit little endian, label or number
        if isinstance(v, str):
            self.fix.append((len(self.code), v, 'abs'))
            v = 0
        self.b(v & 0xFF, v >> 8)

    # instructions (opcode in the comment)
    def call(self, a):    self.b(0xCD); self.w(a)          # CALL nn
    def ld_a(self, n):    self.b(0x3E, n)                  # LD A,n
    def st_a(self, a):    self.b(0x32); self.w(a)          # LD (nn),A
    def ld_a_m(self, a):  self.b(0x3A); self.w(a)          # LD A,(nn)
    def and_(self, n):    self.b(0xE6, n)                  # AND n
    def or_(self, n):     self.b(0xF6, n)                  # OR n
    def ld_b_a(self):     self.b(0x47)                     # LD B,A
    def ld_c(self, n):    self.b(0x0E, n)                  # LD C,n
    def ld_hl(self, v):   self.b(0x21); self.w(v)          # LD HL,nn
    def ld_de(self, v):   self.b(0x11); self.w(v)          # LD DE,nn
    def ld_bc(self, v):   self.b(0x01); self.w(v)          # LD BC,nn
    def ld_a_hl(self):    self.b(0x7E)                     # LD A,(HL)
    def or_a(self):       self.b(0xB7)                     # OR A
    def inc_hl(self):     self.b(0x23)                     # INC HL
    def ret(self):        self.b(0xC9)                     # RET
    def ret_z(self):      self.b(0xC8)                     # RET Z

    def jr(self, name):                                    # JR e
        self.b(0x18)
        self.fix.append((len(self.code), name, 'rel'))
        self.b(0)

    def text(self, s):
        self.code += s.encode('ascii') + b'\0'

    def link(self):
        for off, name, kind in self.fix:
            t = self.labels[name]
            if kind == 'abs':
                self.code[off:off + 2] = bytes((t & 0xFF, t >> 8))
            else:
                d = t - (self.org + off + 1)
                assert -128 <= d <= 127, name
                self.code[off] = d & 0xFF
        return bytes(self.code)


def build():
    a = Asm(ORG)
    a.call(KILBUF)

    # 1. SCREEN 1: white on blue, border cyan
    a.ld_a(15); a.st_a(FORCLR)
    a.ld_a(4); a.st_a(BAKCLR)
    a.ld_a(7); a.st_a(BDRCLR)
    a.call(CHGCLR)
    a.ld_a(1); a.call(CHGMOD)
    a.ld_hl('msg1'); a.call('print')
    a.call('sprites')
    a.call(CHGET)

    # 2. SCREEN 2: ROM bytes as patterns (0000h-17FFh) and colours
    #    (from ROM 2000h), 16x16 magnified sprites
    a.ld_a(2); a.call(CHGMOD)
    a.ld_hl(0x0000); a.ld_de(0x0000); a.ld_bc(0x1800); a.call(LDIRVM)
    a.ld_hl(0x2000); a.ld_de(0x2000); a.ld_bc(0x1800); a.call(LDIRVM)
    a.call('sprites')
    a.ld_a_m(RG1SAV); a.or_(0x03); a.ld_b_a(); a.ld_c(1); a.call(WRTVDP)
    a.call(CHGET)

    # 3. SCREEN 3: ROM bytes as colour blocks, 8x8 magnified sprites
    a.ld_a(3); a.call(CHGMOD)
    a.ld_hl(0x4000); a.ld_de(0x0000); a.ld_bc(0x0800); a.call(LDIRVM)
    a.call('sprites')
    a.ld_a_m(RG1SAV); a.and_(0xFC); a.or_(0x01); a.ld_b_a(); a.ld_c(1); a.call(WRTVDP)
    a.call(CHGET)

    # 4. SCREEN 0, 8x8 not magnified again
    a.ld_a_m(RG1SAV); a.and_(0xFC); a.ld_b_a(); a.ld_c(1); a.call(WRTVDP)
    a.ld_a(0); a.call(CHGMOD)
    a.ld_hl('msg0'); a.call('print')
    a.ret()

    # print a 0-terminated string at HL
    a.label('print')
    a.ld_a_hl(); a.or_a(); a.ret_z()
    a.call(CHPUT); a.inc_hl(); a.jr('print')

    # sprite patterns and attributes
    a.label('sprites')
    a.ld_hl('spat'); a.ld_de(SPG); a.ld_bc(64); a.call(LDIRVM)
    a.ld_hl('satt'); a.ld_de(SAT); a.ld_bc(4 * 11 + 1); a.call(LDIRVM)
    a.ret()

    a.label('msg1')
    a.text("SCREEN 1 + SPRITES\r\n"
           "RED/WHITE OVERLAP, 4 OF 5 ON\r\n"
           "ONE LINE, EC AT LEFT EDGE,\r\n"
           "YELLOW UNDER COLOUR-0 SPRITE\r\n"
           "PRESS A KEY")
    a.label('msg0')
    a.text("VDP TEST END\r\n")

    # Patterns: 0-31 = 16x16 frame (8x8: patterns 0-3), 32-63 = 16x16
    # diagonal cross (8x8: patterns 4-7). Only 0 and 4 are used, so the
    # same numbers work for 8x8 and 16x16 sprites.
    a.label('spat')
    frame_l = [0xFF] + [0x80] * 14 + [0xFF]
    frame_r = [0xFF] + [0x01] * 14 + [0xFF]
    a.b(*frame_l, *frame_r)
    cross = [(1 << (15 - i)) | (1 << i) for i in range(16)]
    a.b(*[c >> 8 for c in cross], *[c & 0xFF for c in cross])

    # Attributes: Y, X, pattern, EC|colour; Y=208 ends the table
    a.label('satt')
    sprites = [
        (60, 40, 0, 8),            # red frame
        (64, 44, 4, 15),           # white cross over it (collision)
        (99, 80, 0, 2),            # five on the lines 100-107: the 5th
        (99, 104, 4, 6),           #   (light green) is not shown
        (99, 128, 0, 10),
        (99, 152, 4, 12),
        (99, 176, 0, 3),
        (130, 20, 0, 0x80 | 13),   # EC: drawn 32 dots left (partly off)
        (150, 60, 0, 0),           # colour 0 frame ...
        (150, 60, 0, 11),          # ... over a yellow one: yellow shows
        (150, 100, 4, 9),          # light red cross
    ]
    for y, x, p, c in sprites:
        a.b(y, x, p, c)
    a.b(208)
    return a.link()


def main():
    code = build()
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src', 'vdp_test.h')
    lines = ["// Generated by tools/gen_vdp_test.py - do not edit.",
             "// VDP display test, loaded at C000h by the console command V.",
             "static const uint8_t vdp_test[%d] = {" % len(code)]
    for i in range(0, len(code), 16):
        lines.append("    " + ",".join("0x%02X" % b for b in code[i:i + 16]) + ",")
    lines.append("};")
    if len(sys.argv) > 1 and sys.argv[1] == '--bin':
        sys.stdout.buffer.write(code)
        return
    with open(out, 'w') as f:
        f.write("\n".join(lines) + "\n")
    print("%d bytes -> %s" % (len(code), os.path.normpath(out)))


if __name__ == '__main__':
    main()
