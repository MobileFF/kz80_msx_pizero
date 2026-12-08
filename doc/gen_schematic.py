#!/usr/bin/env python3
"""Generate doc/schematic.svg for kz80_msx_pizero."""
import sys

W, H = 1600, 1310
out = []
def a(s): out.append(s)

def line(x1, y1, x2, y2, cls="w"):
    a(f'<line class="{cls}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>')
def poly(pts, cls="w"):
    a(f'<polyline class="{cls}" points="{" ".join(f"{x},{y}" for x, y in pts)}"/>')
def text(x, y, s, cls="t", anchor="start"):
    a(f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}">{s}</text>')
def dot(x, y):
    a(f'<circle class="dot" cx="{x}" cy="{y}" r="3.5"/>')
def box(x, y, w, h, cls="part"):
    a(f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}"/>')

def res_h(x, y, ref=None, val=None, w=40):
    """Horizontal resistor, from x to x+w at y (leads included)."""
    line(x, y, x + 8, y)
    box(x + 8, y - 5, w - 16, 10)
    line(x + w - 8, y, x + w, y)
    if ref:
        text(x + w / 2, y - 8, ref, "s", "middle")
    if val:
        text(x + w / 2, y + 17, val, "s", "middle")

def res_v(x, y, ref, val, h=80):
    line(x, y, x, y + 15)
    box(x - 7, y + 15, 14, h - 30)
    line(x, y + h - 15, x, y + h)
    text(x + 14, y + h / 2 - 3, ref, "t")
    text(x + 14, y + h / 2 + 14, val, "s")

def jumper(x, y, ref, note=None):
    """2-pin jumper (open), from x to x+40 at y."""
    line(x, y, x + 10, y)
    a(f'<circle class="part" cx="{x + 14}" cy="{y}" r="4"/>')
    a(f'<circle class="part" cx="{x + 26}" cy="{y}" r="4"/>')
    a(f'<path class="w" d="M{x + 10},{y - 8} Q{x + 20},{y - 18} {x + 30},{y - 8}"/>')
    line(x + 30, y, x + 40, y)
    text(x + 20, y - 20, ref, "p", "middle")
    if note:
        text(x + 20, y + 20, note, "s", "middle")

def gnd(x, y):
    line(x, y, x, y + 8)
    line(x - 10, y + 8, x + 10, y + 8)
    line(x - 6, y + 12, x + 6, y + 12)
    line(x - 2, y + 16, x + 2, y + 16)

def vcc(x, y, label="+5V"):
    line(x, y, x, y - 10)
    line(x - 9, y - 10, x + 9, y - 10)
    text(x, y - 15, label, "p", "middle")

def label(x, y, name, side="left"):
    """Net label flag; wire attaches at (x, y)."""
    w = 9 * len(name.replace("#", "")) + 16
    if side == "left":   # flag sits to the left of x
        pts = [(x, y), (x - 6, y - 9), (x - w, y - 9), (x - w, y + 9), (x - 6, y + 9)]
        tx = x - w / 2 - 3
    else:
        pts = [(x, y), (x + 6, y - 9), (x + w, y - 9), (x + w, y + 9), (x + 6, y + 9)]
        tx = x + w / 2 + 3
    a(f'<polygon class="flag" points="{" ".join(f"{p},{q}" for p, q in pts)}"/>')
    text(tx, y + 4, name, "n", "middle")

def or_gate(x, y, ref, pins):
    """OR gate with back at x, centre y. Inputs at y-10/y+10, output at x+60."""
    a(f'<path class="part" d="M{x},{y-20} Q{x+15},{y} {x},{y+20} '
      f'Q{x+40},{y+20} {x+60},{y} Q{x+40},{y-20} {x},{y-20} Z"/>')
    text(x + 22, y + 4, ref, "s", "middle")
    p1, p2, po = pins
    text(x - 2, y - 13, p1, "pn", "end")
    text(x - 2, y + 22, p2, "pn", "end")
    text(x + 64, y - 5, po, "pn")

# ---------------------------------------------------------------- header
a(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">')
a("""<style>
 text { font-family: 'Noto Sans CJK JP','Noto Sans JP','Hiragino Sans','Yu Gothic',sans-serif; fill:#111; }
 .w { stroke:#1a1a1a; stroke-width:1.6; fill:none; }
 .wd { stroke:#1a1a1a; stroke-width:1.6; fill:none; stroke-dasharray:6 4; }
 .part { stroke:#1a1a1a; stroke-width:2; fill:#fffdf2; }
 .box { stroke:#9aa4b2; stroke-width:1.2; fill:none; stroke-dasharray:4 4; }
 .flag { stroke:#2b5797; stroke-width:1.3; fill:#eaf1fb; }
 .dot { fill:#1a1a1a; }
 .t { font-size:13px; }
 .s { font-size:11px; fill:#333; }
 .p { font-size:12px; font-weight:bold; }
 .pn { font-size:10px; fill:#a33; }
 .n { font-size:11px; fill:#2b5797; font-weight:bold; }
 .h1 { font-size:22px; font-weight:bold; }
 .h2 { font-size:15px; font-weight:bold; fill:#2b5797; }
 .note { font-size:12px; fill:#444; }
 .warn { font-size:12px; fill:#b00; font-weight:bold; }
</style>""")
a(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>')
text(30, 40, "KZ80 MSX VDP for RP2350-PiZero　回路図", "h1")
text(30, 62, "doc/hardware.md の配線表に準拠。INT は 74HCT125 で 5V にレベル変換。"
     "同じ名前のネットラベル（青い旗）どうしはつながっています。"
     "部品番号は KiCad 回路図（doc/kicad/）と同じ。", "note")

# ---------------------------------------------------------------- section 1
a('<rect class="box" x="20" y="80" width="960" height="740"/>')
text(32, 100, "① データ・アドレス（SBC8080 バス → RP2350-PiZero）", "h2")

ROW0, DY = 150, 22
rows = [(9 + i, f"D{i}", f"GP{i}") for i in range(8)] + \
       [(25 + i, f"A{i}", f"GP{8 + i}") for i in range(16)]
hdr = {0: 27, 1: 28, 2: 3, 3: 5, 4: 8, 5: 10, 6: 31, 7: 26, 8: 24, 9: 32, 10: 23,
       11: 19, 12: 21, 13: 33, 14: 7, 15: 29, 16: 36, 17: 11, 18: 12, 19: 35,
       20: 38, 21: 40, 22: 15, 23: 16, 24: 18, 25: 22, 26: 37, 27: 13}

def rn(k):
    """Signal k (0-23 = D0-D7, A0-A15, 24-26 = EV0-EV2) -> 'RNn u-v' (same as the KiCad schematic)."""
    u = 8 - k % 8
    return f"RN{k // 8 + 1} {u}-{17 - u}"

J1X, J1W = 60, 170
J3X, J3W = 700, 160
box(J1X, 125, J1W, ROW0 + DY * 23 + 20 - 125)
text(J1X + J1W / 2, 120, "J1  SBC8080 バス", "p", "middle")
last_y = ROW0 + DY * 27 + 44
box(J3X, 125, J3W, last_y - 125 + 18)
text(J3X + J3W / 2, 120, "J3  40ピン IDC → PiZero", "p", "middle")

for i, (bpin, sig, gp) in enumerate(rows):
    y = ROW0 + i * DY
    text(J1X + 8, y + 4, str(bpin), "pn")
    text(J1X + J1W - 8, y + 4, sig, "t", "end")
    line(J1X + J1W, y, 420, y)
    res_h(420, y, rn(i))
    line(460, y, J3X, y)
    g = int(gp[2:])
    text(J3X - 6, y - 3, str(hdr[g]), "pn", "end")
    text(J3X + 8, y + 4, f"{gp}", "t")
    text(J3X + J3W - 8, y + 4, sig, "s", "end")

# A15 tap for 74HC32
ya15 = ROW0 + 23 * DY
dot(330, ya15)
line(330, ya15, 330, ya15 + 18)
label(330, ya15 + 18, "A15", "right")
text(384, ya15 + 22, "→ U1A（バス側から分岐）", "s")

# EV rows
for k in range(3):
    y = ROW0 + (24 + k) * DY + 22
    gp = 24 + k
    label(380, y, f"EV{k}")
    line(380, y, 420, y)
    res_h(420, y, rn(24 + k))
    line(460, y, J3X, y)
    text(J3X - 6, y - 3, str(hdr[gp]), "pn", "end")
    text(J3X + 8, y + 4, f"GP{gp}", "t")
    text(J3X + J3W - 8, y + 4, f"EV{k}", "s", "end")
# INT row
yint = ROW0 + 27 * DY + 22
text(J3X - 6, yint - 3, "13", "pn", "end")
text(J3X + 8, yint + 4, "GP27", "t")
text(J3X + J3W - 8, yint + 4, "INT出力", "s", "end")
line(600, yint, J3X, yint)
label(600, yint, "GP27_INT")

# GND / 5V rows on J3 right side
yg = 160
line(J3X + J3W, yg, J3X + J3W + 20, yg)
gnd(J3X + J3W + 20, yg)
text(J3X + J3W + 4, yg - 18, "6,9,14,20,", "pn")
text(J3X + J3W + 4, yg - 6, "25,30,34,39", "pn")
text(J3X + J3W + 34, yg + 18, "GND", "s")
yv = 240
text(J3X + J3W + 4, yv - 14, "2, 4（5V）", "pn")
line(J3X + J3W, yv, J3X + J3W + 14, yv)
label(J3X + J3W + 14, yv, "PIZERO_5V", "right")
text(J3X + J3W + 4, yv + 26, "→ ⑤ D1・JP2", "s")
text(J3X + J3W + 4, yv + 50, "1, 17（3V3）", "pn")
text(J3X + J3W + 4, yv + 64, "未接続", "s")
for i, s_ in enumerate(("J3 は 40ピン IDC", "ボックスヘッダ。", "PiZero のヘッダと", "フラットケーブルで",
                        "つなぐ（ピン番号", "は同じ）。")):
    text(J3X + J3W + 4, yv + 100 + i * 16, s_, "s")

# J1 GND
yj = ROW0 + 23 * DY + 40
box(J1X, yj - 14, J1W, 28)
text(J1X + 8, yj + 4, "2, 4", "pn")
text(J1X + J1W - 8, yj + 4, "GND", "t", "end")
line(J1X + J1W, yj, J1X + J1W + 20, yj)
gnd(J1X + J1W + 20, yj)
text(J1X, yj + 40, "バスの GND と PiZero の GND は必ず共通に", "warn")
text(40, 768, "RN1〜RN4：集合抵抗 180Ω（独立型 8素子、DIP16）", "note")
text(40, 782, "「RN1 8-9」= RN1 の 8番と 9番の間の素子。100〜220Ω なら可", "note")
text(40, 796, "RN1=D0〜D7、RN2=A0〜A7、RN3=A8〜A15、RN4=EV0〜EV2", "note")
text(40, 810, "（RN4 の残り5素子は未使用）", "note")

# ---------------------------------------------------------------- section 3 INT
SX = 1000
a(f'<rect class="box" x="{SX}" y="80" width="580" height="380"/>')
text(SX + 12, 100, "③ INT レベル変換（74HCT125）", "h2")
qy = 220                  # buffer centre line
bx = 1220                 # buffer back edge
label(1110, qy, "GP27_INT")
line(1110, qy, bx, qy)
a(f'<polygon class="part" points="{bx},{qy-35} {bx},{qy+35} {bx+70},{qy}"/>')
text(bx + 6, qy + 4, "1A", "s")
text(bx - 4, qy - 6, "2", "pn", "end")
# OE# from below (bubble on the sloped edge)
ox = bx + 30
oy = qy + 35 - 30 * 35 / 70
a(f'<circle class="part" cx="{ox}" cy="{oy + 5}" r="5"/>')
line(ox, oy + 10, ox, 320)
gnd(ox, 320)
text(ox + 8, oy + 26, "1OE#", "s")
text(ox + 8, oy + 40, "1", "pn")
# output
line(bx + 70, qy, 1360, qy)
jumper(1360, qy, "JP1", "INT 切り離し")
line(1400, qy, 1460, qy)
text(bx + 76, qy - 6, "3", "pn")
text(bx + 90, qy - 6, "1Y", "s")
label(1460, qy, "INT", "right")
text(1440, qy + 30, "→ J1-23", "s")
text(bx + 10, qy - 48, "U3A  74HCT125", "p")
text(bx + 50, 300, "U3B〜D（未使用）：入力 A・OE# は GND、出力は未接続", "s")
text(bx + 50, 316, "VCC 14 / GND 7（+5V）", "s")
text(nx := SX + 14, 360, "・JP1：段階2（KZ80-TMS9918A を付けたまま）は開放、段階3以降は短絡", "warn")
# notes
text(nx, 395, "・HCT は入力が TTL レベル（High ≥ 2.0V）なので GP27 の 3.3V をそのまま受けられる", "note")
text(nx, 413, "・バスの INT はアクティブHigh。ファームは標準設定（KZ80_INT_ACTIVE_LOW=OFF）でビルド", "note")
text(nx, 431, "・74HC125 は 5V 動作時に High 入力 3.5V 以上が必要なので代用不可", "warn")

# ---------------------------------------------------------------- section 5 power
a(f'<rect class="box" x="{SX}" y="480" width="580" height="340"/>')
text(SX + 12, 500, "⑤ 電源・パスコン", "h2")
# decoupling caps
def cap_v(x, y, ref, note):
    vcc(x, y)
    line(x, y, x, y + 30)
    line(x - 14, y + 30, x + 14, y + 30)
    line(x - 14, y + 38, x + 14, y + 38)
    line(x, y + 38, x, y + 64)
    gnd(x, y + 64)
    text(x + 20, y + 30, ref, "t")
    text(x + 20, y + 46, "0.1µF", "s")
    text(x, y + 104, note, "s", "middle")
cap_v(1040, 550, "C1", "U1 14–7 間")
cap_v(1130, 550, "C2", "U2 16–8 間")
cap_v(1220, 550, "C3", "U3 14–7 間")
text(SX + 14, 680, "U1(74HC32) 14/7、U2(74HC148) 16/8、U3(74HCT125) 14/7、+5V はバスから", "note")
# PiZero power: bus +5V -> JP2 -> D1 -> J3-2,4
dy = 600
text(1320, 545, "PiZero の電源（D1 は常に実装）", "s")
label(1330, dy, "+5V")
jumper(1330, dy, "JP2", "電源切替")
line(1370, dy, 1400, dy)
a(f'<polygon class="part" points="1400,{dy-10} 1400,{dy+10} 1420,{dy}"/>')
line(1420, dy - 10, 1420, dy + 10)
poly([(1416, dy - 10), (1420, dy - 10)])
poly([(1420, dy + 10), (1424, dy + 10)])
line(1420, dy, 1450, dy)
text(1410, dy - 16, "D1", "p", "middle")
text(1410, dy + 26, "1N5819", "s", "middle")
label(1450, dy, "PIZERO_5V", "right")
text(1455, dy + 30, "→ J3-2, 4", "s")
text(SX + 14, 700, "JP2 開放：開発中。PiZero は USB-C から給電、バスとは GND だけ共通。", "note")
text(SX + 14, 716, "JP2 短絡：単体運用。バスから給電（約 4.6V）。このとき USB は抜く。", "note")
text(SX + 14, 734, "ヘッダの 5V ピンは USB-C の VBUS と直結。JP2 短絡のまま USB をつながないこと。", "warn")
text(SX + 14, 760, "RP2350 の入力は 5V トレラント（3.3V 給電中のみ）。直列抵抗は、PiZero の電源が", "note")
text(SX + 14, 778, "上がる前にバスの 5V が入る場合の保護用。", "note")

# ---------------------------------------------------------------- section 2 logic
LY = 840
a(f'<rect class="box" x="20" y="{LY}" width="1560" height="450"/>')
text(32, LY + 20, "② アクセス種別の検出（74HC32 + 74HC148、5V で動作）", "h2")

# J1 control pins
ctl = [(17, "IOR#"), (18, "MEMR#"), (19, "IOW#"), (20, "MEMW#"), (23, "INT"), ("1, 3", "+5V")]
cy0 = LY + 70
box(J1X, cy0 - 20, J1W, len(ctl) * 30 + 10)
text(J1X + J1W / 2, cy0 - 26, "J1  SBC8080 バス（制御）", "p", "middle")
for i, (p, s) in enumerate(ctl):
    y = cy0 + i * 30
    text(J1X + 8, y + 4, str(p), "pn")
    text(J1X + J1W - 8, y + 4, s, "t", "end")
    line(J1X + J1W, y, J1X + J1W + 30, y)
    label(J1X + J1W + 30, y, s, "right")
text(J1X, cy0 + 6 * 30 + 6, "J1 は 2×20 L型ピンヘッダ（KZ80-TMS9918A と同じ位置）", "s")

# J2 MSXCTRG
jy = LY + 330
box(J1X, jy - 20, J1W, 70)
text(J1X + J1W / 2, jy - 26, "J2  → KZ80-MSXCTRG の J3", "p", "middle")
for i, (p, s) in enumerate([(1, "SLT0#"), (3, "SLT3#")]):
    y = jy + i * 30
    text(J1X + 8, y + 4, str(p), "pn")
    text(J1X + J1W - 8, y + 4, s, "t", "end")
    line(J1X + J1W, y, J1X + J1W + 30, y)
    label(J1X + J1W + 30, y, s, "right")
text(J1X, jy + 66, "1×5 ピンヘッダ。2, 4, 5 番は未接続（REV2.1 で確認済み）", "s")
text(J1X, jy + 82, "MSXCTRG J3 の 1・4 番は KZ80-MSXMEM の J2 へも分岐", "s")

# gates
GX = 560
def gate_inputs(x, y, n1, n2):
    for yy, n in ((y - 10, n1), (y + 10, n2)):
        if n:
            label(x - 40, yy, n)
            line(x - 40, yy, x + 6, yy)

ga = (GX - 140, LY + 90)
gb = (GX, LY + 120)
gc = (GX, LY + 210)
gd = (GX, LY + 300)
or_gate(*ga, "U1A", ("1", "2", "3"))
gate_inputs(*ga, "SLT0#", "A15")
or_gate(*gb, "U1B", ("4", "5", "6"))
poly([(ga[0] + 60, ga[1]), (ga[0] + 90, ga[1]), (ga[0] + 90, gb[1] - 10), (gb[0] + 6, gb[1] - 10)])
label(gb[0] - 40, gb[1] + 10, "MEMR#")
line(gb[0] - 40, gb[1] + 10, gb[0] + 6, gb[1] + 10)
or_gate(*gc, "U1C", ("9", "10", "8"))
gate_inputs(*gc, "SLT3#", "MEMR#")
or_gate(*gd, "U1D", ("12", "13", "11"))
gate_inputs(*gd, "SLT3#", "MEMW#")
text(GX - 140, LY + 380, "U1 = 74HC32　VCC 14 / GND 7", "t")

# 74HC148
UX, UW = 900, 170
uy0, udy = LY + 60, 36
ins = [("I0", "10", "+5V"), ("I1", "11", "IOR#"), ("I2", "12", None), ("I3", "13", None),
       ("I4", "1", "IOW#"), ("I5", "2", None), ("I6", "3", "+5V"), ("I7", "4", "+5V"), ("EI#", "5", "GND")]
box(UX, uy0 - 25, UW, len(ins) * udy + 14)
text(UX + UW / 2, uy0 - 32, "U2  74HC148", "p", "middle")
iy = {}
for i, (nm, pn, net) in enumerate(ins):
    y = uy0 + i * udy
    iy[nm] = y
    text(UX + 8, y + 4, nm, "t")
    text(UX - 4, y - 4, pn, "pn", "end")
    line(UX - 40, y, UX, y)
    if net == "GND":
        line(UX - 40, y, UX - 50, y)
        gnd(UX - 50, y)
    elif net == "+5V":
        line(UX - 40, y, UX - 60, y)
        text(UX - 64, y + 4, "+5V", "p", "end")
    elif net:
        label(UX - 40, y, net)

# gate outputs to encoder
def route(gx, gy, xv, ty, name):
    ox = gx + 60
    poly([(ox, gy), (xv, gy), (xv, ty), (UX - 40, ty)])
    text(ox + 16, gy - 6, name, "n")
route(*gb, 790, iy["I2"], "ROMRD#")
route(*gc, 810, iy["I3"], "RAMRD#")
route(*gd, 770, iy["I5"], "RAMWR#")

outs = [("A0", "9", "EV0"), ("A1", "7", "EV1"), ("A2", "6", "EV2"), ("GS#", "14", None), ("EO", "15", None)]
for i, (nm, pn, net) in enumerate(outs):
    y = uy0 + 20 + i * 44
    text(UX + UW - 8, y + 4, nm, "t", "end")
    text(UX + UW + 4, y - 4, pn, "pn")
    line(UX + UW, y, UX + UW + 40, y)
    if net:
        label(UX + UW + 40, y, net, "right")
    else:
        text(UX + UW + 46, y + 5, "×", "p")
        text(UX + UW + 62, y + 4, "未接続", "s")
text(UX + 10, uy0 + len(ins) * udy + 6, "VCC 16 / GND 8", "s")

# code table
tx, ty = 1220, LY + 60
text(tx, ty - 10, "出力コード（EV2 EV1 EV0）", "p")
codes = [("RAMWR#", "010"), ("IOW#", "011"), ("RAMRD#", "100"), ("ROMRD#", "101"),
         ("IOR#", "110"), ("アクセスなし", "111")]
for i, (s, c) in enumerate(codes):
    text(tx, ty + 14 + i * 20, s, "t")
    text(tx + 150, ty + 14 + i * 20, c, "t")
text(tx, ty + 150, "I0 を使わないのは、有効時も", "s")
text(tx, ty + 166, "111 になり区別できないため。", "s")
text(tx, ty + 186, "EV0〜EV2 は ① の RN4 を", "s")
text(tx, ty + 202, "通って GP24〜26 へ。", "s")

a("</svg>")
open(sys.argv[1], "w", encoding="utf-8").write("\n".join(out) + "\n")
