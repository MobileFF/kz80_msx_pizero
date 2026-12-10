/*
 * V9938 VDP (stage 7 and later).
 *
 * Clean-room implementation: written only from the published behaviour of
 * the chip (V9938 technical data book, MSX2 technical handbook). No code
 * from other emulators was looked at or used.
 *
 * Done so far (stage 7, display modes of stage 8):
 *   - ports 98h (VRAM data), 99h (control / status), 9Ah (palette),
 *     9Bh (indirect register write); 9Ch-9Fh mirror 98h-9Bh
 *   - R#0-R#46 storage, 128KB VRAM with R#14, S#0-S#9
 *   - 16-entry palette (9 bits per colour)
 *   - screens TEXT1, GRAPHIC1, GRAPHIC2, MULTICOLOR (SCREEN 0-3) with
 *     sprite mode 1, 192/212 lines, vertical scroll (R#23), transparency
 *     (R#8 TP), vertical (IE0) and line (IE1, R#19) interrupts
 *   - stage 8: TEXT2 with blinking, GRAPHIC3-7 (SCREEN 4-8), sprite mode 2
 *   - stage 9: VDP commands (v9938_cmd.c), run by core1 while it waits
 *     for a free line buffer
 *   - display adjust (R#18), page alternation (R#9 EO, R#13 in
 *     GRAPHIC4-7), S#2 EO, collision coordinates (S#3-S#6)
 * Not done: interlace with 424 lines (IL: the picture is shown as without
 *   it; with EO the two pages alternate frame by frame), the even/odd bank
 *   layout of VRAM in GRAPHIC6/7 (VRAM is kept as the CPU sees it in the
 *   current mode, so a picture only looks the same in the mode it was
 *   written in). R#25-R#27 are V9958 registers (MSX2+).
 *
 * Split between the cores:
 *   core0 answers the CPU through the inline functions below. They only
 *         touch a few fields and VRAM, so they fit between bus cycles.
 *   core1 draws the picture line by line (v9938_render_line) and moves the
 *         frame/line flags (v9938_line_events).
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef KZ80_V9938_H
#define KZ80_V9938_H

#include <stdint.h>
#include <stdbool.h>
#include "config.h"

#define V9938_VRAM_SIZE     0x20000u    // 128KB
#define V9938_VRAM_MASK     (V9938_VRAM_SIZE - 1)
#define V9938_NUM_REGS      47          // R#0-R#46

// Format of a line from v9938_render_line (256 bytes in all formats)
enum {
    V9938_FMT_256,      // 256 dots, palette colour 0-15 each
    V9938_FMT_512,      // 512 dots as 256 pairs: left dot << 4 | right dot
    V9938_FMT_G7,       // 256 dots, G2-G0 R2-R0 B1-B0 each (GRAPHIC7)
};

// Status register S#0
#define V9938_S0_F          0x80        // vertical interrupt (end of display)
#define V9938_S0_5S         0x40        // 5th sprite on a line
#define V9938_S0_C          0x20        // sprite collision
#define V9938_S0_NUM        0x1f        // 5th sprite number

typedef struct {
    volatile uint8_t reg[64];           // R#0-R#46 (rest unused)

    // Flags behind the INT pin. Changed under the INT spinlock (bus.c)
    volatile uint8_t s0;                // S#0
    volatile uint8_t fh;                // S#1 bit 0: line interrupt

    // core0 only
    uint32_t addr;                      // VRAM address counter (17 bits)
    uint32_t addr_hi;                   // A16-A14 for the next address set (R#14)
    uint32_t inc_mask;                  // 0x3fff: no carry into R#14; 0x1ffff: carry
    uint8_t rbuf;                       // read-ahead buffer
    uint8_t latch;                      // first byte written to 99h
    bool latched;
    uint8_t pal_latch;                  // first byte written to 9Ah
    bool pal_latched;

    // Palette: 0x0GRB-style, G = bits 10-8, R = bits 6-4, B = bits 2-0
    volatile uint16_t palette[16];
    volatile uint32_t pal_dirty;        // bit n: palette[n] changed (core1 clears)

    // Written by core1
    volatile bool vblank;               // outside the display area (S#2 VR)
    volatile bool field;                // odd field (S#2 EO); toggles every frame
    // Collision coordinates S#3-S#6 (X + 12, Y + 8). core1 sets them under
    // the INT spinlock, core0 clears them when S#5 is read (also locked).
    volatile uint16_t col_x, col_y;
    volatile bool col_valid;

    volatile bool reset_req;            // core1 resets the VDP at the next line

    // VDP commands (v9938_cmd.c). Each counter has one writer, so the
    // cores need no lock. core0's counters are in one word, so core1 sees
    // an R#46 write (which moves several) in one read:
    //   bits  7-0  CMD   R#46 writes
    //   bits 15-8  HEAD  R#44 writes: fifo[HEAD & 63] is the next free entry
    //   bits 23-16 AT    HEAD at the last R#46 write (HMMC / LMMC data
    //                    starts at fifo[AT - 1], the byte written before R#46)
    //   bits 31-24 S7    S#7 reads and R#46 writes
    // CE = CMD != cmd_end
    // TR = S7 == s7_ack (LMCM: a colour is waiting in S#7)
    //      and HEAD - fifo_tail < V9938_FIFO_TR (room for more data)
    // Every R#44 write goes into the FIFO, so a CPU that writes HMMC /
    // LMMC data without waiting for TR loses nothing while core1 is busy
    // drawing a line.
    volatile uint32_t req;
    uint8_t fifo[64];                   // core0 writes, core1 reads
    volatile uint8_t fifo_tail;         // core1: next FIFO entry to take
    volatile uint8_t cmd_end;           // core1: CMD of the last command done
    volatile uint8_t s7_ack;            // core1: S7 value when S#7 was last loaded
    volatile uint8_t s7;                // core1: colour for POINT / LMCM
    volatile uint8_t bd;                // core1: SRCH found the colour (S#2 BD)
    volatile uint16_t bx;               // core1: SRCH X (S#8, S#9)
    volatile uint32_t cmd_count;        // core1: commands started (console)
} v9938_t;

#define V9938_REQ_CMD(r)    ((uint8_t)(r))
#define V9938_REQ_HEAD(r)   ((uint8_t)((r) >> 8))
#define V9938_REQ_AT(r)     ((uint8_t)((r) >> 16))
#define V9938_REQ_S7(r)     ((uint8_t)((r) >> 24))
#define V9938_FIFO_MASK     63u
#define V9938_FIFO_TR       32u         // TR = 0 from this many bytes waiting

extern v9938_t g_v9938;
extern uint8_t g_vram[V9938_VRAM_SIZE];

void v9938_init(void);                  // power-on state
void v9938_reset(void);                 // registers, palette (core1 / console)

// --------------------------------------------------------------------------
// core0: CPU side
// --------------------------------------------------------------------------
#define V9938_INLINE static inline __attribute__((always_inline))

// Modes with the full 17-bit address counter (GRAPHIC4-7: M5..M3 = x11,
// 1x0, 1x1): there the counter carries into R#14. In the other modes only
// A0-A13 count, as on the TMS9918A.
V9938_INLINE uint32_t v9938_inc_mask(uint32_t r0) {
    uint32_t m = (r0 >> 1) & 7;         // M5 M4 M3
    return (m == 3 || m >= 4) ? 0x1ffffu : 0x3fffu;
}

V9938_INLINE void v9938_addr_inc(void) {
    v9938_t *v = &g_v9938;
    uint32_t m = v->inc_mask;
    uint32_t a = (v->addr & ~m) | ((v->addr + 1) & m);
    v->addr = a;
    if (m == 0x1ffffu)
        v->addr_hi = a & 0x1c000u;      // R#14 follows the carry
}

// A register write from the CPU (99h, or 9Bh indirect).
V9938_INLINE void v9938_reg_write(uint32_t r, uint32_t d) {
    v9938_t *v = &g_v9938;
    if (r >= V9938_NUM_REGS)
        return;
    v->reg[r] = (uint8_t)d;
    switch (r) {
    case 0:
        v->inc_mask = v9938_inc_mask(d);
        break;
    case 14:
        v->addr_hi = (d & 7u) << 14;
        break;
    case 16:
        v->pal_latched = false;         // palette write starts over
        break;
    case 44: {                          // CLR: also a byte for HMMC / LMMC
        uint32_t q = v->req;
        v->fifo[(q >> 8) & V9938_FIFO_MASK] = (uint8_t)d;
        __sync_synchronize();           // the byte before the new HEAD (DMB)
        v->req = (q & 0xffff00ffu) | ((q + 0x100u) & 0xff00u);
        break;
    }
    case 46: {                          // CMR: start a command (CE = 1, TR = 0)
        uint32_t q = v->req;
        uint32_t head = (q >> 8) & 0xffu;
        v->req = ((q + 1u) & 0xffu) | (head << 8) | (head << 16) |
                 ((q + 0x01000000u) & 0xff000000u);
        break;
    }
    default:
        break;
    }
}

// 98h read: return the read-ahead byte and fetch the next one.
V9938_INLINE uint32_t v9938_read_data(void) {
    v9938_t *v = &g_v9938;
    v->latched = false;
    uint32_t d = v->rbuf;
    v->rbuf = g_vram[v->addr];
    v9938_addr_inc();
    return d;
}

// 98h write
V9938_INLINE void v9938_write_data(uint32_t d) {
    v9938_t *v = &g_v9938;
    v->latched = false;
    g_vram[v->addr] = (uint8_t)d;
    v->rbuf = (uint8_t)d;
    v9938_addr_inc();
}

// 99h write: first byte is latched; the second one is either
//   1 0 R5-R0  register write (data = first byte), or
//   0 W A13-A8 VRAM address (A7-A0 = first byte, A16-A14 = R#14);
//              W = 0 also reads ahead for a following 98h read.
V9938_INLINE void v9938_write_ctrl(uint32_t d) {
    v9938_t *v = &g_v9938;
    if (!v->latched) {
        v->latch = (uint8_t)d;
        v->latched = true;
        return;
    }
    v->latched = false;
    if (d & 0x80) {
        v9938_reg_write(d & 0x3f, v->latch);
    } else {
        v->addr = v->addr_hi | ((d & 0x3f) << 8) | v->latch;
        if (!(d & 0x40)) {
            v->rbuf = g_vram[v->addr];
            v9938_addr_inc();
        }
    }
}

// 9Ah write: 0 R2-R0 0 B2-B0, then 0 0 0 0 0 G2-G0; R#16 counts up.
V9938_INLINE void v9938_write_palette(uint32_t d) {
    v9938_t *v = &g_v9938;
    if (!v->pal_latched) {
        v->pal_latch = (uint8_t)d;
        v->pal_latched = true;
        return;
    }
    v->pal_latched = false;
    uint32_t n = v->reg[16] & 15u;
    v->palette[n] = (uint16_t)(((d & 7u) << 8) | (v->pal_latch & 0x77u));
    v->pal_dirty |= 1u << n;
    v->reg[16] = (uint8_t)((n + 1) & 15u);
}

// 9Bh write: R#(R#17) = d; R#17 counts up unless its bit 7 (AII) is set.
// R#17 itself cannot be written this way.
V9938_INLINE void v9938_write_indirect(uint32_t d) {
    v9938_t *v = &g_v9938;
    uint32_t p = v->reg[17];
    uint32_t r = p & 0x3fu;
    if (r != 17)
        v9938_reg_write(r, d);
    if (!(p & 0x80))
        v->reg[17] = (uint8_t)((r + 1) & 0x3fu);
}

// 99h read: S#(R#15). Must be called with the INT spinlock held (it
// clears the flags behind the INT pin); see bus.c. `hr` is the current
// horizontal-retrace state.
V9938_INLINE uint32_t v9938_read_status(bool hr) {
    v9938_t *v = &g_v9938;
    v->latched = false;
    uint32_t d;
    switch (v->reg[15] & 15u) {
    case 0:
        d = v->s0;
        v->s0 = (uint8_t)(d & V9938_S0_NUM);   // F, 5S, C clear on read
        break;
    case 1:
        d = v->fh;                      // FL = LPS = 0, ID = 0 (V9938)
        v->fh = 0;
        break;
    case 2:                             // TR VR HR BD 1 1 EO CE
    {
        uint32_t q = v->req;
        bool tr = V9938_REQ_S7(q) == v->s7_ack &&
                  (uint8_t)(V9938_REQ_HEAD(q) - v->fifo_tail) < V9938_FIFO_TR;
        d = (tr ? 0x80u : 0) | (v->vblank ? 0x40u : 0) |
            (hr ? 0x20u : 0) | (v->bd ? 0x10u : 0) | 0x0cu |
            (v->field ? 0x02u : 0) |
            (V9938_REQ_CMD(q) != v->cmd_end ? 0x01u : 0);
    }
        break;
    case 3:                             // collision X + 12
        d = v->col_x & 0xffu;
        break;
    case 4:                             // unused bits 1
        d = 0xfeu | ((v->col_x >> 8) & 1u);
        break;
    case 5:                             // collision Y + 8; reading it clears S#3-S#6
        d = v->col_y & 0xffu;
        v->col_x = 0;
        v->col_y = 0;
        v->col_valid = false;
        break;
    case 6:
        d = 0xfcu | ((v->col_y >> 8) & 3u);
        break;
    case 7:                             // colour (POINT, LMCM): LMCM goes on
        d = v->s7;
        v->req += 0x01000000u;
        break;
    case 8:                             // SRCH X
        d = v->bx & 0xffu;
        break;
    case 9:
        d = 0xfeu | ((v->bx >> 8) & 1u);
        break;
    default:                            // S#10-S#15
        d = 0xffu;
        break;
    }
    return d;
}

// INT pin state from the flags (call with the INT spinlock held)
V9938_INLINE bool v9938_int_active(void) {
    const v9938_t *v = &g_v9938;
    return ((v->s0 & V9938_S0_F) && (v->reg[1] & 0x20)) ||
           (v->fh && (v->reg[0] & 0x10));
}

// --------------------------------------------------------------------------
// core1: picture
// --------------------------------------------------------------------------
// Number of display lines (192 or 212, R#9 LN)
static inline uint32_t v9938_lines(void) {
    return (g_v9938.reg[9] & 0x80) ? 212u : 192u;
}

// Line format of the current screen mode, and the border colour in it
uint32_t v9938_format(void);
uint32_t v9938_border(uint32_t fmt);

// Draw display line y (0 .. v9938_lines()-1) into pix (256 bytes); colour
// 0 is already replaced by the backdrop colour unless R#8 TP is set.
// Returns the format used. Also sets the sprite flags in S#0.
uint32_t v9938_render_line(uint32_t y, uint8_t *pix);

// Once per frame: blink timer (R#13)
void v9938_frame(void);

// VDP commands (core1): run the current command for a short while (a few
// us at most). Returns quickly when there is nothing to do.
void v9938_cmd_step(void);
// Drop any command (VDP reset; core1)
void v9938_cmd_reset(void);

// Longest time spent on one display line, in us (video.c; the console
// shows it and clears it). One line must take less than about 60us.
extern volatile uint32_t g_line_us_max;
// GRAPHIC4-7 lines drawn with the even page forced / as R#2 says (console)
extern volatile uint32_t g_page_lines[2];

// Flag updates for display line y, after it was drawn: line interrupt
// (R#19) and, after the last line, the vertical interrupt. Updates INT.
void v9938_line_events(uint32_t y);

#endif
