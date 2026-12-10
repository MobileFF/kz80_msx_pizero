#!/usr/bin/env python3
"""
Generate src/msx2_test.h: the MSX2 screen test that the USB console
command `M` loads at C000h (stage 7 built with an MSX2 MAIN + SUB ROM).
On the MSX:  DEFUSR=&HC000:A=USR(0)

The screen modes are set with the BIOS (CHGMOD), the pictures are written
straight to the VDP ports (no VDP commands: they come in stage 9). Each
screen waits for a key:

  SCREEN 4  BIOS ROM bytes as patterns/colours (like the VDP test)
  SCREEN 5  16 colour bars; lower half: single dots white/black
  SCREEN 6  4 colour bars (512 dots); lower half: single dots 3/1
  SCREEN 7  16 colour bars (512 dots); lower half: single dots white/black
  SCREEN 8  upper half: dot x has colour x; lower half: line y colour y
  every graphic screen also shows three 16x16 sprites (sprite mode 2):
    - left:   a colour per line (rainbow)
    - middle: CC = 1 sprite joined to the left one: colours ORed where
              they overlap; shown only on lines where the left one is
    - right:  white
  then SCREEN 0 with WIDTH 80 (TEXT2), a ruler of 80 characters, and back
  to BASIC.

SPDX-License-Identifier: MIT
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gen_vdp_test import Asm, ORG, CHGMOD, LDIRVM, WRTVDP, CHGET, CHPUT, KILBUF, RG1SAV  # noqa: E402

LINL40 = 0xF3AE
LINES = 212

# sprite tables (BASIC defaults): attributes, colours, patterns
TABLES = {
    4: (0x1E00, 0x1C00, 0x3800),
    5: (0x7600, 0x7400, 0x7800),
    6: (0x7600, 0x7400, 0x7800),
    7: (0xFA00, 0xF800, 0xF000),
    8: (0xFA00, 0xF800, 0xF000),
}


def build():
    a = Asm(ORG)
    op = a.b

    def jr(cc, name):           # cc: None, 'nz', 'z', 'nc', 'c'
        op({None: 0x18, 'nz': 0x20, 'z': 0x28, 'nc': 0x30, 'c': 0x38}[cc])
        a.fix.append((len(a.code), name, 'rel'))
        op(0)

    def djnz(name):
        op(0x10)
        a.fix.append((len(a.code), name, 'rel'))
        op(0)

    def ld_hl_addr(name):       # LD HL,label
        a.ld_hl(name)

    a.call(KILBUF)
    a.ld_hl('m0'); a.call('print'); a.call(CHGET)

    # SCREEN 4: patterns 0000h-17FFh and colours 2000h-37FFh from the ROM
    a.ld_a(4); a.call(CHGMOD)
    a.ld_hl(0x0000); a.ld_de(0x0000); a.ld_bc(0x1800); a.call(LDIRVM)
    a.ld_hl(0x2000); a.ld_de(0x2000); a.ld_bc(0x1800); a.call(LDIRVM)
    a.ld_hl('tab4'); a.call('sprites')
    a.call(CHGET)

    for s in (5, 6, 7, 8):
        a.ld_a(s); a.call(CHGMOD)
        a.ld_hl('gen%d' % s)
        op(0x06, 128 if s in (5, 6) else 0)          # LD B,bytes per line (0 = 256)
        a.call('fill')
        a.ld_hl('tab%d' % s); a.call('sprites')
        a.call(CHGET)

    # SCREEN 0, WIDTH 80
    a.ld_a(80); a.st_a(LINL40)
    a.ld_a(0); a.call(CHGMOD)
    a.ld_hl('m1'); a.call('print')
    a.ret()

    # ---- print a 0-terminated string at HL
    a.label('print')
    a.ld_a_hl(); a.or_a(); a.ret_z()
    a.call(CHPUT); a.inc_hl(); a.jr('print')

    # ---- set the VDP write address to HL (A16 = 0): R#14 = H >> 6
    a.label('setwr')
    op(0xF3)                                    # DI
    op(0x7C, 0x07, 0x07, 0xE6, 0x03)            # LD A,H; RLCA; RLCA; AND 3
    op(0xD3, 0x99, 0x3E, 0x8E, 0xD3, 0x99)      # OUT (99h),A; LD A,8Eh; OUT (99h),A
    op(0x7D, 0xD3, 0x99)                        # LD A,L; OUT (99h),A
    op(0x7C, 0xE6, 0x3F, 0xF6, 0x40, 0xD3, 0x99)  # LD A,H; AND 3Fh; OR 40h; OUT (99h),A
    op(0xFB)                                    # EI
    a.ret()

    # ---- fill 212 lines from VRAM 0: HL = generator (A from D = y, E = x),
    #      B = bytes per line
    a.label('fill')
    op(0x22); a.w('gencall_op_at')              # LD (gencall+1),HL
    op(0x78, 0x32); a.w('bpl')                  # LD A,B; LD (bpl),A
    a.ld_hl(0); a.call('setwr')
    op(0x16, 0)                                 # LD D,0
    a.label('fline')
    op(0x3A); a.w('bpl'); op(0x47)              # LD A,(bpl); LD B,A
    op(0x1E, 0)                                 # LD E,0
    a.label('fbyte')
    a.label('gencall')
    op(0xCD); a.label('gencall_op_at'); a.w(0)  # CALL gen (patched)
    op(0xD3, 0x98, 0x1C)                        # OUT (98h),A; INC E
    djnz('fbyte')
    op(0x14, 0x7A, 0xFE, LINES)                 # INC D; LD A,D; CP 212
    jr('nz', 'fline')
    a.ret()

    a.label('bpl'); op(0)

    # generators: keep B, D, E, HL
    def lower_half(name):                       # JR NC,name if D >= 106
        op(0x7A, 0xFE, LINES // 2)              # LD A,D; CP 106
        jr('nc', name)

    def times11():                              # A = A * 11h (A < 16)
        op(0x4F, 0x07, 0x07, 0x07, 0x07, 0xB1)  # LD C,A; RLCA x4; OR C

    a.label('gen5')                             # 8 bytes (16 dots) per bar
    lower_half('dots15')
    op(0x7B, 0x0F, 0x0F, 0x0F, 0xE6, 0x0F)      # LD A,E; RRCA x3; AND 0Fh
    times11(); a.ret()
    a.label('dots15'); a.ld_a(0xF1); a.ret()

    a.label('gen6')                             # 32 bytes (128 dots) per bar
    lower_half('dots6')
    op(0x7B, 0x07, 0x07, 0x07, 0xE6, 0x03)      # LD A,E; RLCA x3; AND 3
    op(0x4F, 0x07, 0x07, 0xB1)                  # LD C,A; RLCA x2; OR C   (c * 5)
    times11(); a.ret()                          # (c * 5) * 11h = c * 55h
    a.label('dots6'); a.ld_a(0xDD); a.ret()     # 3 1 3 1

    a.label('gen7')                             # 16 bytes (32 dots) per bar
    lower_half('dots15')
    op(0x7B, 0x0F, 0x0F, 0x0F, 0x0F, 0xE6, 0x0F)  # LD A,E; RRCA x4; AND 0Fh
    times11(); a.ret()

    a.label('gen8')
    lower_half('lines8')
    op(0x7B); a.ret()                           # LD A,E
    a.label('lines8'); op(0x7A); a.ret()        # LD A,D

    # ---- sprites: HL = table of (attributes, colours, patterns) addresses
    a.label('sprites')
    op(0xE5)                                    # PUSH HL
    # 16x16 sprites: R#1 |= 2
    a.ld_a_m(RG1SAV); a.or_(0x02); a.ld_b_a(); a.ld_c(1); a.call(WRTVDP)
    op(0xE1, 0xE5)                              # POP HL; PUSH HL
    op(0x5E, 0x23, 0x56, 0x23)                  # LD E,(HL); INC HL; LD D,(HL); INC HL  (attributes)
    op(0xD5)                                    # PUSH DE
    op(0x5E, 0x23, 0x56, 0x23)                  # colours
    op(0xD5)
    op(0x5E, 0x23, 0x56)                        # patterns
    a.ld_hl('spat'); a.ld_bc(32); a.call(LDIRVM)
    op(0xD1)                                    # POP DE (colours)
    a.ld_hl('scol'); a.ld_bc(48); a.call(LDIRVM)
    op(0xD1)                                    # POP DE (attributes)
    a.ld_hl('satt'); a.ld_bc(13); a.call(LDIRVM)
    op(0xE1)                                    # POP HL
    a.ret()

    for s, (sat, sct, spg) in TABLES.items():
        a.label('tab%d' % s); a.w(sat); a.w(sct); a.w(spg)

    a.label('spat'); op(*([0xFF] * 32))         # pattern 0: solid 16x16
    a.label('scol')
    op(*[(r % 15) + 1 for r in range(16)])      # sprite 0: rainbow
    op(*([0x40 | 0x08] * 16))                   # sprite 1: CC, colour 8
    op(*([0x0F] * 16))                          # sprite 2: white
    a.label('satt')
    op(60, 100, 0, 0)
    op(68, 108, 0, 0)
    op(60, 160, 0, 0)
    op(216)

    a.label('m0')
    a.text("MSX2 SCREEN TEST\r\nSCREEN 4,5,6,7,8 THEN WIDTH 80\r\nA KEY MOVES ON\r\n")
    a.label('m1')
    a.text("TEXT2 (WIDTH 80): THE RULER BELOW IS ONE LINE OF 80 CHARACTERS\r\n" +
           "1234567890" * 8 + "MSX2 SCREEN TEST END\r\n")

    code = bytearray(a.link())
    return bytes(code), a


def main():
    code, a = build()
    if len(sys.argv) > 1 and sys.argv[1] == '--bin':
        sys.stdout.buffer.write(code)
        return
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src', 'msx2_test.h')
    lines = ["// Generated by tools/gen_msx2_test.py - do not edit.",
             "// MSX2 screen test, loaded at C000h by the console command M.",
             "static const uint8_t msx2_test[%d] = {" % len(code)]
    for i in range(0, len(code), 16):
        lines.append("    " + ",".join("0x%02X" % b for b in code[i:i + 16]) + ",")
    lines.append("};")
    with open(out, 'w') as f:
        f.write("\n".join(lines) + "\n")
    print("%d bytes -> %s" % (len(code), os.path.normpath(out)))


if __name__ == '__main__':
    main()
