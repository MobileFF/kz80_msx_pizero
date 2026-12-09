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

    uint32_t save = int_lock_acquire();
    v->s0 = 0;
    v->fh = 0;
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

static inline uint8_t vram(uint32_t a) {
    return g_vram[a & V9938_VRAM_MASK];
}

// Eight pixels of one pattern byte: 1 bits = fg, 0 bits = bg
static inline void put8(uint8_t *p, uint32_t bits, uint32_t fg, uint32_t bg) {
    for (int i = 0; i < 8; ++i, bits <<= 1)
        p[i] = (uint8_t)((bits & 0x80) ? fg : bg);
}

// GRAPHIC1: 32x24 characters, one colour byte per 8 characters
static void render_g1(const v9938_t *v, uint32_t line, uint8_t *pix) {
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

// GRAPHIC2: 32x24 characters, the screen split in three with their own
// patterns and colours. R#3 and R#4 low bits mask the table addresses.
static void render_g2(const v9938_t *v, uint32_t line, uint8_t *pix) {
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
static void render_mc(const v9938_t *v, uint32_t line, uint8_t *pix) {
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
static void render_t1(const v9938_t *v, uint32_t line, uint8_t *pix) {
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

// --------------------------------------------------------------------------
// Sprite mode 1 (GRAPHIC1, GRAPHIC2, MULTICOLOR)
// --------------------------------------------------------------------------
#define SPRITE_END_Y1   208             // Y that ends the attribute table
#define SPRITES_PER_LINE 4

static void render_sprites1(const v9938_t *v, uint32_t line, uint8_t *pix) {
    uint32_t sat = ((uint32_t)(v->reg[11] & 3) << 15) | ((uint32_t)v->reg[5] << 7);
    uint32_t spg = (uint32_t)(v->reg[6] & 0x3f) << 11;
    bool big = v->reg[1] & 0x02;        // SI: 16x16
    bool mag = v->reg[1] & 0x01;        // MAG: doubled
    uint32_t size = (big ? 16u : 8u) << (mag ? 1 : 0);

    // Per pixel of this line: bit 0 = some sprite has a dot here (for
    // collision), bit 1 = a visible (non-0 colour) sprite dot is drawn
    // (lower-numbered sprites are in front).
    static uint8_t used[V9938_WIDTH];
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
        if (n == SPRITES_PER_LINE) {
            line_s0_set |= V9938_S0_5S;
            line_5th = i;
            break;
        }
        if (!any) {
            memset(used, 0, sizeof used);
            any = true;
        }
        ++n;

        int32_t x = vram(a + 1);
        uint32_t pat = vram(a + 2);
        uint32_t attr = vram(a + 3);
        if (attr & 0x80)                // EC: 32 pixels to the left
            x -= 32;
        uint32_t colour = attr & 15;

        uint32_t row = mag ? dy >> 1 : dy;
        uint32_t bits;
        if (big) {
            uint32_t base = spg | ((pat & 0xfc) << 3) | row;
            bits = ((uint32_t)vram(base) << 8) | vram(base + 16);
        } else {
            bits = (uint32_t)vram(spg | (pat << 3) | row) << 8;
        }
        if (!bits)
            continue;

        for (uint32_t px = 0; px < size; ++px) {
            uint32_t bit = mag ? px >> 1 : px;
            if (!(bits & (0x8000u >> bit)))
                continue;
            int32_t sx = x + (int32_t)px;
            if (sx < 0 || sx >= V9938_WIDTH)
                continue;
            uint32_t u = used[sx];
            if (u & 1)
                line_s0_set |= V9938_S0_C;
            if (colour && !(u & 2)) {   // colour 0 dots are see-through
                pix[sx] = (uint8_t)colour;
                u |= 2;
            }
            used[sx] = (uint8_t)(u | 1);
        }
    }
}

// --------------------------------------------------------------------------
// One display line
// --------------------------------------------------------------------------
void __not_in_flash_func(v9938_render_line)(uint32_t y, uint8_t *pix) {
    const v9938_t *v = &g_v9938;
    uint32_t bd = v9938_backdrop();

    if (!(v->reg[1] & 0x40)) {          // BL = 0: screen off
        memset(pix, (int)bd, V9938_WIDTH);
        return;
    }

    uint32_t line = (y + v->reg[23]) & 0xffu;   // vertical scroll
    bool sprites = !(v->reg[8] & 0x02);         // SPD

    switch (screen_mode(v)) {
    case MODE_G1:
        render_g1(v, line, pix);
        break;
    case MODE_G2:
    case MODE_G3:                       // sprite mode 2 comes later
        render_g2(v, line, pix);
        if (screen_mode(v) == MODE_G3)
            sprites = false;
        break;
    case MODE_MC:
        render_mc(v, line, pix);
        break;
    case MODE_T1:
        render_t1(v, line, pix);
        sprites = false;
        break;
    default:                            // not done yet: backdrop only
        memset(pix, (int)bd, V9938_WIDTH);
        return;
    }

    if (sprites)
        render_sprites1(v, line, pix);

    // Colour 0 is transparent (shows the backdrop) unless TP is set
    if (!(v->reg[8] & 0x20)) {
        for (uint32_t x = 0; x < V9938_WIDTH; ++x)
            if (pix[x] == 0)
                pix[x] = (uint8_t)bd;
    }
}
