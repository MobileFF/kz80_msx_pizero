/*
 * V9938 VDP: state, reset, line rendering and flags. See v9938.h.
 *
 * Clean-room implementation from the published chip behaviour only.
 *
 * SPDX-License-Identifier: MIT
 */
#include <string.h>
#include "pico/stdlib.h"

#include "v9938.h"
#include "shared.h"

v9938_t g_v9938;
uint8_t g_vram[V9938_VRAM_SIZE];

// Palette that the MSX2 BIOS sets at start-up (R, G, B 0-7). An MSX1 BIOS
// never writes the palette, so we start with it too: the colours then
// look like the TMS9918A ones.
static const uint8_t default_palette[16][3] = {
    {0, 0, 0}, {0, 0, 0}, {1, 6, 1}, {3, 7, 3},
    {1, 1, 7}, {2, 3, 7}, {5, 1, 1}, {2, 6, 7},
    {7, 1, 1}, {7, 3, 3}, {6, 6, 1}, {6, 6, 4},
    {1, 4, 1}, {6, 2, 5}, {5, 5, 5}, {7, 7, 7},
};

void v9938_reset(void) {
    v9938_t *v = &g_v9938;
    for (uint32_t r = 0; r < sizeof v->reg; ++r)
        v->reg[r] = 0;
    v->addr = 0;
    v->addr_hi = 0;
    v->inc_mask = v9938_inc_mask(0);
    v->rbuf = 0;
    v->latched = false;
    v->pal_latched = false;
    for (uint32_t i = 0; i < 16; ++i) {
        const uint8_t *c = default_palette[i];
        v->palette[i] = (uint16_t)((c[1] << 8) | (c[0] << 4) | c[2]);
    }
    v->pal_dirty = 0xffffu;
    v9938_cmd_reset();

    uint32_t save = int_lock_acquire();
    v->s0 = 0;
    v->fh = 0;
    v->col_valid = false;
    v->col_x = v->col_y = 0;
    int_pin_update();
    int_lock_release(save);
}

void v9938_init(void) {
    memset(g_vram, 0, sizeof g_vram);
    v9938_reset();
}

// --------------------------------------------------------------------------
// Flags
// --------------------------------------------------------------------------
// Sprite results of the line being drawn, applied by v9938_line_events()
static uint32_t line_s0_set;            // 5S | C
static uint32_t line_5th;               // sprite number for 5S
static uint32_t line_cx;                // X of the first collision on the line

static inline void collide(int32_t x) {
    if (!(line_s0_set & V9938_S0_C))
        line_cx = (uint32_t)x;
    line_s0_set |= V9938_S0_C;
}

void __not_in_flash_func(v9938_line_events)(uint32_t y) {
    v9938_t *v = &g_v9938;
    uint32_t lines = v9938_lines();
    // FH is only raised while line interrupts are enabled (IE1)
    bool line_int = (v->reg[0] & 0x10) && ((y + v->reg[23]) & 0xffu) == v->reg[19];
    bool last = (y == lines - 1);

    if (!line_s0_set && !line_int && !last)
        return;

    uint32_t save = int_lock_acquire();
    uint32_t s0 = v->s0;
    if ((line_s0_set & V9938_S0_5S) && !(s0 & V9938_S0_5S))
        s0 = (s0 & ~V9938_S0_NUM) | V9938_S0_5S | line_5th;
    s0 |= line_s0_set & V9938_S0_C;
    if ((line_s0_set & V9938_S0_C) && !v->col_valid) {
        // S#3-S#6: X + 12, Y + 8 (handbook); kept until S#5 is read
        v->col_x = (uint16_t)(line_cx + 12u);
        v->col_y = (uint16_t)(y + 8u);
        v->col_valid = true;
    }
    if (last)
        s0 |= V9938_S0_F;
    v->s0 = (uint8_t)s0;
    if (line_int)
        v->fh = 1;
    int_pin_update();
    int_lock_release(save);

    line_s0_set = 0;
}

// --------------------------------------------------------------------------
// Blinking (TEXT2, R#12 / R#13) and page alternation (GRAPHIC4-7)
// --------------------------------------------------------------------------
// R#13 bits 7-4: time with the R#12 colours (TEXT2) or of the even page
// (GRAPHIC4-7), bits 3-0: time with the normal colours or of the odd
// page, in units of 10 frames (1/6 s). 0 in the first one: never; 0 in
// the second one: always. So R#13 = 0 shows only the odd page, the one
// R#2 selects; the even page is R#2 with bit 5 = 0.
// R#9 EO = 1: the even page in even fields, the odd page in odd fields
// (each frame here is one field).
static uint32_t blink_count;
static bool blink_on;
static bool even_page;                  // GRAPHIC4-7: show R#2 with bit 5 = 0

static void blink_step(void) {
    uint32_t r13 = g_v9938.reg[13];
    uint32_t on = r13 >> 4, off = r13 & 15u;
    if (!on) {
        blink_on = false;
        blink_count = 0;
        return;
    }
    if (!off) {
        blink_on = true;
        blink_count = 0;
        return;
    }
    if (++blink_count >= (blink_on ? on : off) * 10u) {
        blink_count = 0;
        blink_on = !blink_on;
    }
}

void __not_in_flash_func(v9938_frame)(void) {
    v9938_t *v = &g_v9938;
    blink_step();
    v->field = !v->field;
    if (v->reg[9] & 0x04)               // EO
        even_page = !v->field;
    else
        even_page = blink_on;
}

// --------------------------------------------------------------------------
// Screens
// --------------------------------------------------------------------------
// Screen mode number: M5 M4 M3 M2 M1
enum {
    MODE_G1 = 0x00, MODE_T1 = 0x01, MODE_MC = 0x02, MODE_G2 = 0x04,
    MODE_G3 = 0x08, MODE_T2 = 0x09, MODE_G4 = 0x0c, MODE_G5 = 0x10,
    MODE_G6 = 0x14, MODE_G7 = 0x1c,
};

static inline uint32_t screen_mode(const v9938_t *v) {
    uint32_t r0 = v->reg[0], r1 = v->reg[1];
    return ((r0 & 0x0e) << 1) | ((r1 & 0x08) >> 2) | ((r1 & 0x10) >> 4);
}

static uint32_t __not_in_flash_func(mode_format)(uint32_t mode) {
    switch (mode) {
    case MODE_T2: case MODE_G5: case MODE_G6: return V9938_FMT_512;
    case MODE_G7: return V9938_FMT_G7;
    default: return V9938_FMT_256;
    }
}

uint32_t __not_in_flash_func(v9938_format)(void) {
    return mode_format(screen_mode(&g_v9938));
}

uint32_t __not_in_flash_func(v9938_border)(uint32_t fmt) {
    uint32_t r7 = g_v9938.reg[7];
    if (fmt == V9938_FMT_G7)
        return r7;
    if (fmt == V9938_FMT_512) {
        if (screen_mode(&g_v9938) == MODE_G5)    // even dots R#7 b3-2, odd b1-0
            return (((r7 >> 2) & 3u) << 4) | (r7 & 3u);
        return (r7 & 15u) * 0x11u;
    }
    return r7 & 15u;
}

static inline uint8_t vram(uint32_t a) {
    return g_vram[a & V9938_VRAM_MASK];
}

// Eight pixels of one pattern byte: 1 bits = fg, 0 bits = bg
static inline void put8(uint8_t *p, uint32_t bits, uint32_t fg, uint32_t bg) {
    for (int i = 0; i < 8; ++i, bits <<= 1)
        p[i] = (uint8_t)((bits & 0x80) ? fg : bg);
}

// GRAPHIC1: 32x24 characters, one colour byte per 8 characters
static void __not_in_flash_func(render_g1)(const v9938_t *v, uint32_t line, uint8_t *pix) {
    uint32_t nt = (uint32_t)(v->reg[2] & 0x7f) << 10;
    uint32_t ct = ((uint32_t)(v->reg[10] & 7) << 14) | ((uint32_t)v->reg[3] << 6);
    uint32_t pg = (uint32_t)(v->reg[4] & 0x3f) << 11;
    uint32_t row = (line >> 3) * 32u;
    uint32_t r = line & 7;
    for (uint32_t col = 0; col < 32; ++col) {
        uint32_t c = vram(nt | ((row + col) & 0x3ff));
        uint32_t colour = vram(ct | (c >> 3));
        put8(pix + col * 8, vram(pg | (c << 3) | r), colour >> 4, colour & 15);
    }
}

// GRAPHIC2/3: 32x24 characters, the screen split in three with their own
// patterns and colours. R#3 and R#4 low bits mask the table addresses.
static void __not_in_flash_func(render_g2)(const v9938_t *v, uint32_t line, uint8_t *pix) {
    uint32_t nt = (uint32_t)(v->reg[2] & 0x7f) << 10;
    uint32_t ct_hi = ((uint32_t)(v->reg[10] & 7) << 14) | ((uint32_t)(v->reg[3] & 0x80) << 6);
    uint32_t ct_mask = ((uint32_t)(v->reg[3] & 0x7f) << 6) | 0x3f;
    uint32_t pg_hi = (uint32_t)(v->reg[4] & 0x3c) << 11;
    uint32_t pg_mask = ((uint32_t)(v->reg[4] & 3) << 11) | 0x7ff;
    uint32_t row = (line >> 3) * 32u;
    uint32_t third = (line >> 6) << 11;
    uint32_t r = line & 7;
    for (uint32_t col = 0; col < 32; ++col) {
        uint32_t c = vram(nt | ((row + col) & 0x3ff));
        uint32_t off = third | (c << 3) | r;
        uint32_t colour = vram(ct_hi | (off & ct_mask));
        put8(pix + col * 8, vram(pg_hi | (off & pg_mask)), colour >> 4, colour & 15);
    }
}

// MULTICOLOR: 64x48 blocks of 4x4 pixels
static void __not_in_flash_func(render_mc)(const v9938_t *v, uint32_t line, uint8_t *pix) {
    uint32_t nt = (uint32_t)(v->reg[2] & 0x7f) << 10;
    uint32_t pg = (uint32_t)(v->reg[4] & 0x3f) << 11;
    uint32_t row = (line >> 3) * 32u;
    uint32_t sub = (((line >> 3) & 3) << 1) | ((line >> 2) & 1);
    for (uint32_t col = 0; col < 32; ++col) {
        uint32_t c = vram(nt | ((row + col) & 0x3ff));
        uint32_t b = vram(pg | (c << 3) | sub);
        uint8_t *p = pix + col * 8;
        p[0] = p[1] = p[2] = p[3] = (uint8_t)(b >> 4);
        p[4] = p[5] = p[6] = p[7] = (uint8_t)(b & 15);
    }
}

// TEXT1: 40x24 characters of 6x8 pixels, 8 pixel border left and right
static void __not_in_flash_func(render_t1)(const v9938_t *v, uint32_t line, uint8_t *pix) {
    uint32_t nt = (uint32_t)(v->reg[2] & 0x7f) << 10;
    uint32_t pg = (uint32_t)(v->reg[4] & 0x3f) << 11;
    uint32_t fg = v->reg[7] >> 4, bg = v->reg[7] & 15;
    uint32_t row = (line >> 3) * 40u;
    uint32_t r = line & 7;
    memset(pix, (int)bg, 8);
    memset(pix + 248, (int)bg, 8);
    uint8_t *p = pix + 8;
    for (uint32_t col = 0; col < 40; ++col, p += 6) {
        uint32_t c = vram(nt | ((row + col) & 0x3ff));
        uint32_t bits = vram(pg | (c << 3) | r);
        for (int i = 0; i < 6; ++i, bits <<= 1)
            p[i] = (uint8_t)((bits & 0x80) ? fg : bg);
    }
}

// TEXT2: 80 characters of 6x8 dots on a 512-dot line, 16 dot border.
// A bit per character in the colour table selects the blink colours
// (R#12) while the blink is on. Writes 256 pairs (left dot << 4 | right
// dot) straight to pp; colour 0 is already the backdrop unless TP is set.
static inline void pair_table(uint8_t *t, uint32_t f, uint32_t b) {
    t[0] = (uint8_t)(b << 4 | b);
    t[1] = (uint8_t)(b << 4 | f);
    t[2] = (uint8_t)(f << 4 | b);
    t[3] = (uint8_t)(f << 4 | f);
}

static void __not_in_flash_func(render_t2)(const v9938_t *v, uint32_t line, uint8_t *pp, bool tp) {
    uint32_t nt = (uint32_t)(v->reg[2] & 0x7c) << 10;
    uint32_t pg = (uint32_t)(v->reg[4] & 0x3f) << 11;
    uint32_t ct = ((uint32_t)(v->reg[10] & 7) << 14) | ((uint32_t)(v->reg[3] & 0xf8) << 6);
    uint32_t bd = v->reg[7] & 15u;
    uint32_t fg = v->reg[7] >> 4, bg = bd;
    uint32_t bfg = v->reg[12] >> 4, bbg = v->reg[12] & 15u;
    if (!tp) {                          // colour 0 shows the backdrop
        if (!fg) fg = bd;
        if (!bfg) bfg = bd;
        if (!bbg) bbg = bd;
    }
    uint8_t norm[4], blink[4];
    pair_table(norm, fg, bg);
    pair_table(blink, bfg, bbg);

    uint32_t idx = (line >> 3) * 80u;
    uint32_t r = line & 7;
    memset(pp, (int)norm[0], 8);
    memset(pp + 248, (int)norm[0], 8);
    uint8_t *p = pp + 8;
    for (uint32_t col = 0; col < 80; ++col, ++idx, p += 3) {
        uint32_t bits = vram(pg | ((uint32_t)vram(nt + idx) << 3) | r);
        const uint8_t *t = norm;
        if (blink_on && (vram(ct + (idx >> 3)) & (0x80u >> (idx & 7))))
            t = blink;
        p[0] = t[bits >> 6];
        p[1] = t[(bits >> 4) & 3u];
        p[2] = t[(bits >> 2) & 3u];
    }
}

// Bitmap modes: address of a byte in display line `line`. R#2 selects the
// page; its low bits mask the line number like the table masks of
// GRAPHIC2 (the BIOS sets them all to 1).
// Lines drawn from an even / odd page (console s: shows that EO and
// R#13 really switch the picture)
volatile uint32_t g_page_lines[2];

static inline uint32_t page_r2(const v9938_t *v) {
    g_page_lines[even_page ? 0 : 1]++;
    return v->reg[2] & (even_page ? ~0x20u : ~0u);
}

static inline uint32_t g45_line(const v9938_t *v, uint32_t line) {   // 128 B/line
    uint32_t r2 = page_r2(v);
    uint32_t mask = ((r2 & 0x1fu) << 10) | 0x3ffu;
    return ((r2 & 0x60u) << 10) | ((line << 7) & mask);
}

static inline uint32_t g67_line(const v9938_t *v, uint32_t line) {   // 256 B/line
    uint32_t r2 = page_r2(v);
    uint32_t mask = ((r2 & 0x1fu) << 11) | 0x7ffu;
    return ((r2 & 0x20u) << 11) | ((line << 8) & mask);
}

// GRAPHIC4: 256 dots, 4 bits each
static void __not_in_flash_func(render_g4)(const v9938_t *v, uint32_t line, uint8_t *pix) {
    const uint8_t *s = &g_vram[g45_line(v, line)];
    for (uint32_t i = 0; i < 128; ++i) {
        uint32_t b = s[i];
        pix[2 * i] = (uint8_t)(b >> 4);
        pix[2 * i + 1] = (uint8_t)(b & 15);
    }
}

// GRAPHIC5: 512 dots, 2 bits each -> pairs (even dot << 4 | odd dot)
static void __not_in_flash_func(render_g5)(const v9938_t *v, uint32_t line, uint8_t *pp, bool tp) {
    const uint8_t *s = &g_vram[g45_line(v, line)];
    uint32_t r7 = v->reg[7];
    uint32_t be = tp ? 0 : (r7 >> 2) & 3u, bo = tp ? 0 : r7 & 3u;
    for (uint32_t i = 0; i < 128; ++i) {
        uint32_t b = s[i];
        uint32_t p0 = b >> 6, p1 = (b >> 4) & 3u, p2 = (b >> 2) & 3u, p3 = b & 3u;
        pp[2 * i] = (uint8_t)(((p0 ? p0 : be) << 4) | (p1 ? p1 : bo));
        pp[2 * i + 1] = (uint8_t)(((p2 ? p2 : be) << 4) | (p3 ? p3 : bo));
    }
}

// GRAPHIC6: 512 dots, 4 bits each: a VRAM byte is already a pair
static void __not_in_flash_func(render_g6)(const v9938_t *v, uint32_t line, uint8_t *pp, bool tp) {
    const uint8_t *s = &g_vram[g67_line(v, line)];
    if (tp) {
        memcpy(pp, s, 256);
        return;
    }
    uint32_t bd = v->reg[7] & 15u;
    for (uint32_t i = 0; i < 256; ++i) {
        uint32_t b = s[i];
        if (!(b & 0xf0))
            b |= bd << 4;
        if (!(b & 0x0f))
            b |= bd;
        pp[i] = (uint8_t)b;
    }
}

// GRAPHIC7: 256 dots of 8 bits (G2-G0 R2-R0 B1-B0)
static void __not_in_flash_func(render_g7)(const v9938_t *v, uint32_t line, uint8_t *pix, bool tp) {
    const uint8_t *s = &g_vram[g67_line(v, line)];
    memcpy(pix, s, 256);
    if (!tp) {
        uint8_t bd = v->reg[7];
        for (uint32_t i = 0; i < 256; ++i)
            if (!pix[i])
                pix[i] = bd;
    }
}

// --------------------------------------------------------------------------
// Sprites
// --------------------------------------------------------------------------
// spr[x] for the 256 dots of a line: SPR_DOT = a visible dot is drawn
// (colour in bits 3-0), SPR_HIT = some sprite has a dot here (collision).
#define SPR_DOT         0x80
#define SPR_HIT         0x40
static uint8_t spr[256];

// Pattern row (16 bits, left dot = bit 15) of sprite pattern `pat`
static inline uint32_t sprite_bits(uint32_t spg, uint32_t pat, uint32_t row, bool big) {
    if (big) {
        uint32_t base = spg | ((pat & 0xfc) << 3) | row;
        return ((uint32_t)vram(base) << 8) | vram(base + 16);
    }
    return (uint32_t)vram(spg | (pat << 3) | row) << 8;
}

// Sprite mode 1 (GRAPHIC1, GRAPHIC2, MULTICOLOR): 4 per line, colour in
// the attribute table, Y = 208 ends the table. Returns true if any dot
// was put in spr[].
#define SPRITE_END_Y1   208
#define SPRITE_END_Y2   216

static bool __not_in_flash_func(render_sprites1)(const v9938_t *v, uint32_t line) {
    uint32_t sat = ((uint32_t)(v->reg[11] & 3) << 15) | ((uint32_t)v->reg[5] << 7);
    uint32_t spg = (uint32_t)(v->reg[6] & 0x3f) << 11;
    bool big = v->reg[1] & 0x02;        // SI: 16x16
    bool mag = v->reg[1] & 0x01;        // MAG: doubled
    uint32_t size = (big ? 16u : 8u) << (mag ? 1 : 0);
    bool any = false;
    uint32_t n = 0;

    for (uint32_t i = 0; i < 32; ++i) {
        const uint32_t a = sat + i * 4;
        uint32_t y = vram(a);
        if (y == SPRITE_END_Y1)
            break;
        // A sprite at Y appears from line Y+1; Y wraps (negative positions)
        uint32_t dy = (line - y - 1) & 0xffu;
        if (dy >= size)
            continue;
        if (n == 4) {
            line_s0_set |= V9938_S0_5S;
            line_5th = i;
            break;
        }
        ++n;

        int32_t x = vram(a + 1);
        uint32_t attr = vram(a + 3);
        if (attr & 0x80)                // EC: 32 pixels to the left
            x -= 32;
        uint32_t colour = attr & 15;
        uint32_t bits = sprite_bits(spg, vram(a + 2), mag ? dy >> 1 : dy, big);
        if (!bits)
            continue;
        if (!any) {
            memset(spr, 0, sizeof spr);
            any = true;
        }
        for (uint32_t px = 0; px < size; ++px) {
            if (!(bits & (0x8000u >> (mag ? px >> 1 : px))))
                continue;
            int32_t sx = x + (int32_t)px;
            if (sx < 0 || sx > 255)
                continue;
            uint32_t s = spr[sx];
            if (s & SPR_HIT)
                collide(sx);
            s |= SPR_HIT;
            if (colour && !(s & SPR_DOT))   // colour 0 dots are see-through
                s |= SPR_DOT | colour;
            spr[sx] = (uint8_t)s;
        }
    }
    return any;
}

// Sprite mode 2 (GRAPHIC3-7): 8 per line, a colour byte per sprite line in
// the table 512 bytes below the attributes (EC, CC, IC, colour), Y = 216
// ends the table.
//   CC = 1: the sprite joins the nearest higher-priority sprite with
//           CC = 0; where they overlap the colours are ORed. It is not
//           shown if there is no such sprite on the line. No collision.
//   IC = 1: no collision for this line of the sprite.
//   TP = 1: colour 0 dots are drawn (black) instead of see-through.
static bool __not_in_flash_func(render_sprites2)(const v9938_t *v, uint32_t line, bool tp) {
    uint32_t sat = ((uint32_t)(v->reg[11] & 3) << 15) | ((uint32_t)(v->reg[5] & 0xfc) << 7);
    uint32_t sct = sat - 0x200u;
    uint32_t spg = (uint32_t)(v->reg[6] & 0x3f) << 11;
    bool big = v->reg[1] & 0x02;
    bool mag = v->reg[1] & 0x01;
    uint32_t size = (big ? 16u : 8u) << (mag ? 1 : 0);
    bool any = false, cc0_seen = false;
    uint32_t n = 0;

    for (uint32_t i = 0; i < 32; ++i) {
        const uint32_t a = sat + i * 4;
        uint32_t y = vram(a);
        if (y == SPRITE_END_Y2)
            break;
        uint32_t dy = (line - y - 1) & 0xffu;
        if (dy >= size)
            continue;
        if (n == 8) {
            line_s0_set |= V9938_S0_5S;
            line_5th = i;
            break;
        }
        ++n;

        uint32_t row = mag ? dy >> 1 : dy;
        uint32_t attr = vram(sct + i * 16 + row);
        bool cc = attr & 0x40;
        if (cc && !cc0_seen)
            continue;
        if (!cc)
            cc0_seen = true;
        bool hit = !cc && !(attr & 0x20);
        int32_t x = vram(a + 1);
        if (attr & 0x80)
            x -= 32;
        uint32_t colour = attr & 15;
        bool show = colour || tp;
        uint32_t bits = sprite_bits(spg, vram(a + 2), row, big);
        if (!bits)
            continue;
        if (!any) {
            memset(spr, 0, sizeof spr);
            any = true;
        }
        for (uint32_t px = 0; px < size; ++px) {
            if (!(bits & (0x8000u >> (mag ? px >> 1 : px))))
                continue;
            int32_t sx = x + (int32_t)px;
            if (sx < 0 || sx > 255)
                continue;
            uint32_t s = spr[sx];
            if (hit) {
                if (s & SPR_HIT)
                    collide(sx);
                s |= SPR_HIT;
            }
            if (cc) {
                if (s & SPR_DOT)
                    s |= colour;                // OR with the joined sprite
                else if (show)
                    s |= SPR_DOT | colour;
            } else if (show && !(s & SPR_DOT)) {
                s |= SPR_DOT | colour;
            }
            spr[sx] = (uint8_t)s;
        }
    }
    return any;
}

// Sprite colours in GRAPHIC7 are fixed (not the palette): G, R, B 0-7
static uint8_t g7_sprite_grb[16][3] = {          // in RAM: read per dot
    {0, 0, 0}, {0, 0, 2}, {0, 3, 0}, {0, 3, 2},
    {3, 0, 0}, {3, 0, 2}, {3, 3, 0}, {3, 3, 2},
    {4, 7, 2}, {0, 0, 7}, {0, 7, 0}, {0, 7, 7},
    {7, 0, 0}, {7, 0, 7}, {7, 7, 0}, {7, 7, 7},
};

static inline uint8_t g7_sprite(uint32_t c) {
    const uint8_t *g = g7_sprite_grb[c & 15];
    return (uint8_t)((g[0] << 5) | (g[1] << 2) | (g[2] >> 1));
}

// --------------------------------------------------------------------------
// One display line
// --------------------------------------------------------------------------
uint32_t __not_in_flash_func(v9938_render_line)(uint32_t y, uint8_t *pix) {
    const v9938_t *v = &g_v9938;
    uint32_t mode = screen_mode(v);
    uint32_t fmt = mode_format(mode);

    if (!(v->reg[1] & 0x40)) {          // BL = 0: screen off
        uint32_t bd = v9938_border(fmt);
        memset(pix, (int)bd, 256);
        return fmt;
    }

    uint32_t line = (y + v->reg[23]) & 0xffu;   // vertical scroll
    bool tp = v->reg[8] & 0x20;
    bool spd = v->reg[8] & 0x02;                // sprites off
    bool sp = false;                            // spr[] has dots

    switch (mode) {
    case MODE_G1:
        render_g1(v, line, pix);
        sp = !spd && render_sprites1(v, line);
        break;
    case MODE_G2:
        render_g2(v, line, pix);
        sp = !spd && render_sprites1(v, line);
        break;
    case MODE_MC:
        render_mc(v, line, pix);
        sp = !spd && render_sprites1(v, line);
        break;
    case MODE_T1:
        render_t1(v, line, pix);
        break;
    case MODE_G3:
        render_g2(v, line, pix);
        sp = !spd && render_sprites2(v, line, tp);
        break;
    case MODE_G4:
        render_g4(v, line, pix);
        sp = !spd && render_sprites2(v, line, tp);
        break;
    case MODE_T2:
        render_t2(v, line, pix, tp);
        return fmt;
    case MODE_G5:
        render_g5(v, line, pix, tp);
        sp = !spd && render_sprites2(v, line, tp);
        if (sp)
            for (uint32_t x = 0; x < 256; ++x)
                if (spr[x] & SPR_DOT) {     // colour b3-2 left dot, b1-0 right
                    uint32_t c = spr[x] & 15u;
                    pix[x] = (uint8_t)((((c >> 2) & 3u) << 4) | (c & 3u));
                }
        return fmt;
    case MODE_G6:
        render_g6(v, line, pix, tp);
        sp = !spd && render_sprites2(v, line, tp);
        if (sp)
            for (uint32_t x = 0; x < 256; ++x)
                if (spr[x] & SPR_DOT)
                    pix[x] = (uint8_t)((spr[x] & 15u) * 0x11u);
        return fmt;
    case MODE_G7:
        render_g7(v, line, pix, tp);
        sp = !spd && render_sprites2(v, line, tp);
        if (sp)
            for (uint32_t x = 0; x < 256; ++x)
                if (spr[x] & SPR_DOT)
                    pix[x] = g7_sprite(spr[x]);
        return fmt;
    default:                            // undefined mode: backdrop
        memset(pix, (int)v9938_border(fmt), 256);
        return fmt;
    }

    // 256-dot modes with palette colours
    if (sp)
        for (uint32_t x = 0; x < 256; ++x)
            if (spr[x] & SPR_DOT)
                pix[x] = spr[x] & 15u;

    // Colour 0 is transparent (shows the backdrop) unless TP is set
    if (!tp) {
        uint8_t bd = v->reg[7] & 15u;
        for (uint32_t x = 0; x < 256; ++x)
            if (pix[x] == 0)
                pix[x] = bd;
    }
    return fmt;
}
