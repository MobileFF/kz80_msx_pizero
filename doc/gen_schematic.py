#!/usr/bin/env python3
"""Generate doc/schematic.svg for kz80_msx_pizero."""
import sys

W, H = 1600, 1290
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
text(30, 40, "KZ80 MSX VDP + メモリ for RP2350-PiZero　回路図", "h1")
text(30, 62, "doc/hardware.md の配線表に準拠。INT は 74HCT125 で 5V にレベル変換。"
     "同じ名前のネットラベル（青い旗）どうしはつながっています。", "note")

# ---------------------------------------------------------------- section 1
a('<rect class="box" x="20" y="80" width="960" height="720"/>')
text(32, 100, "① データ・アドレス（SBC8080 バス → RP2350-PiZero）", "h2")

ROW0, DY = 140, 22
rows = [(9 + i, f"D{i}", f"GP{i}") for i in range(8)] + \
       [(25 + i, f"A{i}", f"GP{8 + i}") for i in range(16)]
hdr = {0: 27, 1: 28, 2: 3, 3: 5, 4: 8, 5: 10, 6: 31, 7: 26, 8: 24, 9: 32, 10: 23,
       11: 19, 12: 21, 13: 33, 14: 7, 15: 29, 16: 36, 17: 11, 18: 12, 19: 35,
       20: 38, 21: 40, 22: 15, 23: 16, 24: 18, 25: 22, 26: 37, 27: 13}

J1X, J1W = 60, 170
J3X, J3W = 700, 160
box(J1X, 115, J1W, ROW0 + DY * 23 + 20 - 115)
text(J1X + J1W / 2, 112 - 4, "J1  SBC8080 バス", "p", "middle")
last_y = ROW0 + DY * 27 + 44
box(J3X, 115, J3W, last_y - 115 + 18)
text(J3X + J3W / 2, 108, "J3  RP2350-PiZero 40ピンヘッダ", "p", "middle")

for i, (bpin, sig, gp) in enumerate(rows):
    y = ROW0 + i * DY
    text(J1X + 8, y + 4, str(bpin), "pn")
    text(J1X + J1W - 8, y + 4, sig, "t", "end")
    line(J1X + J1W, y, 420, y)
    ref = f"RD{i}" if i < 8 else f"RA{i - 8}"
    res_h(420, y, ref)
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
    res_h(420, y, f"RE{k}")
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
yg = 150
line(J3X + J3W, yg, J3X + J3W + 20, yg)
gnd(J3X + J3W + 20, yg)
text(J3X + J3W + 4, yg - 18, "6,9,14,20,", "pn")
text(J3X + J3W + 4, yg - 6, "25,30,34,39", "pn")
text(J3X + J3W + 34, yg + 18, "GND", "s")
yv = 230
text(J3X + J3W + 4, yv - 6, "2, 4（5V）", "pn")
line(J3X + J3W, yv, J3X + J3W + 14, yv, "wd")
text(J3X + J3W + 4, yv + 18, "開発中は", "s")
text(J3X + J3W + 4, yv + 32, "未接続", "s")
text(J3X + J3W + 4, yv + 46, "（→⑤ D1）", "s")

# J1 GND
yj = ROW0 + 23 * DY + 40
text(J1X + 8, yj + 4, "2, 4", "pn")
text(J1X + J1W - 8, yj + 4, "GND", "t", "end")
box(J1X, yj - 14, J1W, 28)
line(J1X + J1W, yj, J1X + J1W + 20, yj)
gnd(J1X + J1W + 20, yj)
text(J1X, yj + 40, "バスの GND と PiZero の GND は必ず共通に", "warn")
text(40, 785, "RD0〜RD7：100Ω（直結も可）　RA0〜RA15・RE0〜RE2：100〜220Ω", "note")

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
line(bx + 70, qy, 1460, qy)
text(bx + 76, qy - 6, "3", "pn")
text(bx + 90, qy - 6, "1Y", "s")
label(1460, qy, "INT", "right")
text(1440, qy + 30, "→ J1-23", "s")
text(bx + 10, qy - 48, "U3A  74HCT125", "p")
text(bx + 50, 300, "U3B〜D（未使用）：入力 A・OE# は GND、出力は未接続", "s")
text(bx + 50, 316, "VCC 14 / GND 7（+5V）", "s")
# notes
nx = SX + 14
text(nx, 395, "・HCT は入力が TTL レベル（High ≥ 2.0V）なので GP27 の 3.3V をそのまま受けられる", "note")
text(nx, 413, "・バスの INT はアクティブHigh。ファームは標準設定（KZ80_INT_ACTIVE_LOW=OFF）でビルド", "note")
text(nx, 431, "・74HC125 は 5V 動作時に High 入力 3.5V 以上が必要なので代用不可", "warn")

# ---------------------------------------------------------------- section 5 power
a(f'<rect class="box" x="{SX}" y="480" width="580" height="320"/>')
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
text(SX + 14, 690, "U1(74HC32) 14/7、U2(74HC148) 16/8、U3(74HCT125) 14/7、+5V はバスから", "note")
# standalone diode
dy = 600
text(1300, 545, "単体運用時のみ（USB は抜く）", "s")
label(1310, dy, "+5V")
line(1310, dy, 1350, dy, "wd")
a(f'<polygon class="part" points="1350,{dy-10} 1350,{dy+10} 1370,{dy}"/>')
line(1370, dy - 10, 1370, dy + 10)
poly([(1366, dy - 10), (1370, dy - 10)])
line(1370, dy, 1420, dy, "wd")
text(1360, dy - 16, "D1", "p", "middle")
text(1360, dy + 26, "ショットキー", "s", "middle")
text(1425, dy + 4, "J3-2", "t")
text(SX + 14, 720, "開発中：PiZero は USB-C から給電し、ヘッダの 5V（2・4番）は何もつながない。", "warn")
text(SX + 14, 738, "ヘッダの 5V ピンは USB-C の VBUS と直結しているため。", "note")
text(SX + 14, 762, "RP2350 の入力は 5V トレラント（3.3V 給電中のみ）。直列抵抗は、PiZero の電源が", "note")
text(SX + 14, 780, "上がる前にバスの 5V が入る場合の保護用。", "note")

# ---------------------------------------------------------------- section 2 logic
LY = 820
a(f'<rect class="box" x="20" y="{LY}" width="1560" height="450"/>')
text(32, LY + 20, "② アクセス種別の検出（74HC32 + 74HC148、5V で動作）", "h2")

# J1 control pins
ctl = [(17, "IOR#"), (18, "MEMR#"), (19, "IOW#"), (20, "MEMW#"), (23, "INT"), ("—", "+5V")]
cy0 = LY + 70
box(J1X, cy0 - 20, J1W, len(ctl) * 30 + 10)
text(J1X + J1W / 2, cy0 - 26, "J1  SBC8080 バス（制御）", "p", "middle")
for i, (p, s) in enumerate(ctl):
    y = cy0 + i * 30
    text(J1X + 8, y + 4, str(p), "pn")
    text(J1X + J1W - 8, y + 4, s, "t", "end")
    line(J1X + J1W, y, J1X + J1W + 30, y)
    label(J1X + J1W + 30, y, s, "right")
text(J1X, cy0 + 6 * 30 + 6, "+5V はバスの電源ピンから", "s")

# J2 MSXCTRG
jy = LY + 330
box(J1X, jy - 20, J1W, 70)
text(J1X + J1W / 2, jy - 26, "J2  KZ80-MSXCTRG の J3", "p", "middle")
for i, (p, s) in enumerate([(1, "SLT0#"), (3, "SLT3#")]):
    y = jy + i * 30
    text(J1X + 8, y + 4, str(p), "pn")
    text(J1X + J1W - 8, y + 4, s, "t", "end")
    line(J1X + J1W, y, J1X + J1W + 30, y)
    label(J1X + J1W + 30, y, s, "right")
text(J1X, jy + 76, "※ J3 のピン配置は実機で要確認", "s")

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
text(tx, ty + 186, "EV0〜EV2 は ① の RE0〜RE2 を", "s")
text(tx, ty + 202, "通って GP24〜26 へ。", "s")

a("</svg>")
open(sys.argv[1], "w", encoding="utf-8").write("\n".join(out) + "\n")
