/*
 * V9938 VDP commands (stage 9). See v9938.h.
 *
 * Clean-room implementation, written from the command descriptions of the
 * MSX2 Technical Handbook (chapter 4) only.
 *
 * core0 only moves counters and queues R#44 writes (v9938.h); core1 runs
 * the command here, a few dozen dots at a time, while it waits for a free
 * line buffer. Commands therefore run in the background as on the chip,
 * at a different speed.
 *
 * Coordinates are dots (L* commands) or bytes (H* commands, YMMM) of the
 * current bitmap mode; VRAM is laid out as the CPU sees it in that mode
 * (no GRAPHIC6/7 interleave, as in v9938.c). In the other screen modes
 * the commands work as in GRAPHIC7 (the chip only guarantees GRAPHIC4-7).
 *
 * Not like the chip: the timing, the exact dots of LINE, the X clipping
 * details (a row stops at the screen edge), the expansion RAM (MXD: the
 * write is dropped, MXS: reads FFh).
 *
 * SPDX-License-Identifier: MIT
 */
#include "pico/stdlib.h"

#include "v9938.h"

enum {
    CMD_STOP = 0, CMD_POINT = 4, CMD_PSET, CMD_SRCH, CMD_LINE,
    CMD_LMMV, CMD_LMMM, CMD_LMCM, CMD_LMMC,
    CMD_HMMV, CMD_HMMM, CMD_YMMM, CMD_HMMC,
};

#define ARG_MAJ 0x01
#define ARG_EQ  0x02
#define ARG_DIX 0x04
#define ARG_DIY 0x08
#define ARG_MXS 0x10
#define ARG_MXD 0x20

// Units per v9938_cmd_step() call: keeps one call to a few us
#define STEP_UNITS 48

typedef struct {
    bool busy;
    uint8_t seq;                // V9938_REQ_CMD of this command
    uint8_t cmd, op, arg, clr;

    // mode
    uint32_t sh;                // log2(dots per byte): 1, 2 or 0
    uint32_t bits;              // bits per dot: 4, 2 or 8
    uint32_t mask;              // dot colour mask
    uint32_t bpl;               // bytes per line: 128 or 256
    uint32_t ymask;             // 1023 or 511
    int32_t width;              // units per line (dots, or bytes for H*)
    bool first;                 // HMMC/LMMC: first byte is the one before R#46
                                //   LMCM: first colour needs no S#7 read
    uint8_t tail;               // HMMC/LMMC: next FIFO entry (v9938.h)

    // block walk (units)
    int32_t sx0, dx0, x, xs;    // row start (dest, src), current
    int32_t sy, dy;
    int32_t nx, nxleft;
    uint32_t ny, nyleft;
    int32_t dirx, diry;
    uint32_t rows;              // rows done (N of the handbook)
    bool src_x;                 // the source X also has to stay on screen

    // LINE
    int32_t e, maj_n, min_n, i;
} cmd_t;

static cmd_t c;

static inline uint32_t reg16(uint32_t r, uint32_t m) {
    const volatile uint8_t *reg = g_v9938.reg;
    return (reg[r] | ((uint32_t)reg[r + 1] << 8)) & m;
}

static inline void set_reg16(uint32_t r, uint32_t d) {
    g_v9938.reg[r] = (uint8_t)d;
    g_v9938.reg[r + 1] = (uint8_t)((d >> 8) & 3u);
}

static void set_mode(void) {
    uint32_t m = ((g_v9938.reg[0] >> 1) & 7u);         // M5 M4 M3
    switch (m) {
    case 3:  c.sh = 1; c.bits = 4; c.bpl = 128; c.ymask = 1023; break; // G4
    case 4:  c.sh = 2; c.bits = 2; c.bpl = 128; c.ymask = 1023; break; // G5
    case 5:  c.sh = 1; c.bits = 4; c.bpl = 256; c.ymask = 511;  break; // G6
    default: c.sh = 0; c.bits = 8; c.bpl = 256; c.ymask = 511;  break; // G7
    }
    c.mask = (1u << c.bits) - 1u;
}

// --------------------------------------------------------------------------
// Dots and bytes
// --------------------------------------------------------------------------
static inline uint32_t dot_addr(int32_t x, int32_t y) {
    return ((uint32_t)y & c.ymask) * c.bpl + ((uint32_t)x >> c.sh);
}

static inline uint32_t dot_shift(int32_t x) {
    uint32_t n = (1u << c.sh) - 1u;                     // dots per byte - 1
    return (n - ((uint32_t)x & n)) * c.bits;            // left dot in the high bits
}

static inline uint32_t get_dot(int32_t x, int32_t y, bool mx) {
    if (mx)
        return c.mask;
    return (g_vram[dot_addr(x, y)] >> dot_shift(x)) & c.mask;
}

static inline uint32_t logic(uint32_t s, uint32_t d) {
    if ((c.op & 8u) && s == 0)
        return d;                                       // T: colour 0 leaves DC
    switch (c.op & 7u) {
    case 0:  return s;
    case 1:  return s & d;
    case 2:  return s | d;
    case 3:  return s ^ d;
    case 4:  return ~s & c.mask;
    default: return d;                                  // undefined codes
    }
}

static inline void put_dot(int32_t x, int32_t y, uint32_t s) {
    if (c.arg & ARG_MXD)
        return;
    uint32_t a = dot_addr(x, y);
    uint32_t sh = dot_shift(x);
    uint32_t b = g_vram[a];
    uint32_t d = logic(s & c.mask, (b >> sh) & c.mask);
    g_vram[a] = (uint8_t)((b & ~(c.mask << sh)) | (d << sh));
}

static inline uint32_t byte_addr(int32_t bx, int32_t y) {
    return ((uint32_t)y & c.ymask) * c.bpl + (uint32_t)bx;
}

// --------------------------------------------------------------------------
// Command start and end
// --------------------------------------------------------------------------
static void finish(void) {
    v9938_t *v = &g_v9938;
    c.busy = false;
    v->reg[46] &= 0x0fu;                                // CMR H = 0
    v->cmd_end = c.seq;
}

// Registers after a block command (handbook table 4.7)
static void finish_block(bool upd_sy, bool upd_dy) {
    if (upd_sy)
        set_reg16(34, (uint32_t)(c.sy) & 1023u);
    if (upd_dy)
        set_reg16(38, (uint32_t)(c.dy) & 1023u);
    set_reg16(42, (c.ny - c.rows) & 1023u);
    finish();
}

// Set up the block walk. Units are dots (shift 0) or bytes (H* commands).
static void block_init(int32_t sx, int32_t sy, int32_t dx, int32_t dy,
                       int32_t nx, uint32_t ny, bool src_x, uint32_t ush) {
    c.width = (int32_t)(ush ? c.bpl : c.bpl << c.sh);
    c.dirx = (c.arg & ARG_DIX) ? -1 : 1;
    c.diry = (c.arg & ARG_DIY) ? -1 : 1;
    c.sx0 = sx; c.dx0 = dx; c.x = dx; c.xs = sx;
    c.sy = sy; c.dy = dy;
    c.nx = nx ? nx : 1024;                              // 0: to the screen edge
    c.nxleft = c.nx;
    c.ny = ny ? ny : 1024;
    c.nyleft = c.ny;
    c.rows = 0;
    c.src_x = src_x;
}

// Next unit; false when the block is done.
static inline bool block_next(void) {
    c.x += c.dirx;
    c.xs += c.dirx;
    if (--c.nxleft > 0 && c.x >= 0 && c.x < c.width &&
        (!c.src_x || (c.xs >= 0 && c.xs < c.width)))
        return true;
    c.rows++;
    c.sy += c.diry;
    c.dy += c.diry;
    if (--c.nyleft == 0)
        return false;
    c.x = c.dx0;
    c.xs = c.sx0;
    c.nxleft = c.nx;
    return true;
}

// HMMC / LMMC: the next byte from the CPU, false if none yet
static inline bool next_data(uint32_t *d) {
    v9938_t *v = &g_v9938;
    if (c.first) {
        c.first = false;
        *d = v->fifo[(uint8_t)(c.tail - 1u) & V9938_FIFO_MASK];
        return true;
    }
    if (V9938_REQ_HEAD(v->req) == c.tail)
        return false;
    __sync_synchronize();                               // HEAD before the byte
    *d = v->fifo[c.tail & V9938_FIFO_MASK];
    c.tail++;
    v->fifo_tail = c.tail;
    return true;
}

static void start(uint32_t q) {
    v9938_t *v = &g_v9938;
    uint32_t cmr = v->reg[46];
    c.seq = V9938_REQ_CMD(q);
    c.tail = V9938_REQ_AT(q);                           // bytes after R#46
    v->fifo_tail = c.tail;
    if ((cmr >> 4) != CMD_LMCM)
        v->s7_ack = V9938_REQ_S7(q);                    // TR = 1
    c.cmd = (uint8_t)(cmr >> 4);
    c.op = (uint8_t)(cmr & 15u);
    c.arg = v->reg[45];
    c.clr = v->reg[44];
    c.busy = true;
    c.first = true;
    v->cmd_count++;
    set_mode();

    int32_t sx = (int32_t)reg16(32, 511), sy = (int32_t)reg16(34, 1023);
    int32_t dx = (int32_t)reg16(36, 511), dy = (int32_t)reg16(38, 1023);
    int32_t nx = (int32_t)reg16(40, 1023);
    uint32_t ny = reg16(42, 1023);
    uint32_t sh = c.sh;                                 // dots -> bytes

    switch (c.cmd) {
    case CMD_POINT:
        v->s7 = (uint8_t)get_dot(sx, sy, c.arg & ARG_MXS);
        v->reg[44] = v->s7;
        finish();
        return;
    case CMD_PSET:
        put_dot(dx, dy, c.clr);
        finish();
        return;
    case CMD_SRCH:
        c.width = (int32_t)(c.bpl << c.sh);             // dots per line
        c.x = sx; c.sy = sy;
        c.dirx = (c.arg & ARG_DIX) ? -1 : 1;
        v->bd = 0;
        return;
    case CMD_LINE: {
        c.width = (int32_t)(c.bpl << c.sh);
        c.x = dx; c.dy = dy;
        c.dirx = (c.arg & ARG_DIX) ? -1 : 1;
        c.diry = (c.arg & ARG_DIY) ? -1 : 1;
        c.maj_n = nx;                                   // long side
        c.min_n = (int32_t)ny;                          // short side
        c.e = c.maj_n / 2;
        c.i = 0;
        return;
    }
    case CMD_LMMV: case CMD_LMMC:
        block_init(0, 0, dx, dy, nx, ny, false, 0);
        return;
    case CMD_LMMM:
        block_init(sx, sy, dx, dy, nx, ny, true, 0);
        return;
    case CMD_LMCM:
        block_init(sx, sy, sx, sy, nx, ny, false, 0);   // walk the source
        return;
    case CMD_HMMV: case CMD_HMMC:
        block_init(0, 0, dx >> sh, dy, nx >> sh, ny, false, sh);
        return;
    case CMD_HMMM:
        block_init(sx >> sh, sy, dx >> sh, dy, nx >> sh, ny, true, sh);
        return;
    case CMD_YMMM: {
        int32_t bx = dx >> sh;
        int32_t w = (int32_t)c.bpl;
        block_init(bx, sy, bx, dy, (c.arg & ARG_DIX) ? bx + 1 : w - bx, ny, false, sh);
        return;
    }
    default:                                            // STOP, codes 1-3
        finish();
        return;
    }
}

// --------------------------------------------------------------------------
// Running
// --------------------------------------------------------------------------
void __not_in_flash_func(v9938_cmd_reset)(void) {
    v9938_t *v = &g_v9938;
    c.busy = false;
    uint32_t q = v->req;
    v->cmd_end = V9938_REQ_CMD(q);
    v->fifo_tail = V9938_REQ_HEAD(q);
    v->s7_ack = V9938_REQ_S7(q);
    v->bd = 0;
}

void __not_in_flash_func(v9938_cmd_step)(void) {
    v9938_t *v = &g_v9938;

    uint32_t q = v->req;                                // one snapshot of all counters
    if (V9938_REQ_CMD(q) != (c.busy ? c.seq : v->cmd_end)) {
        // A new R#46 write (also stops the running command)
        c.busy = false;
        start(q);
        if (!c.busy)
            return;
    } else if (!c.busy) {
        v->fifo_tail = V9938_REQ_HEAD(q);               // idle: TR = 1
        v->s7_ack = V9938_REQ_S7(q);
        return;
    }
    if (c.cmd != CMD_HMMC && c.cmd != CMD_LMMC)
        v->fifo_tail = V9938_REQ_HEAD(q);               // R#44 writes are no data
    if (c.cmd != CMD_LMCM)
        v->s7_ack = V9938_REQ_S7(q);

    for (uint32_t n = 0; n < STEP_UNITS; ++n) {
        switch (c.cmd) {
        case CMD_SRCH: {
            uint32_t d = get_dot(c.x, c.sy, false);
            bool eq = d == (c.clr & c.mask);
            if (eq != ((c.arg & ARG_EQ) != 0)) {
                v->bx = (uint16_t)c.x;
                v->bd = 1;
                finish();
                return;
            }
            c.x += c.dirx;
            if (c.x < 0 || c.x >= c.width) {
                v->bx = (uint16_t)(c.x < 0 ? 0 : c.width - 1);
                finish();
                return;
            }
            break;
        }

        case CMD_LINE: {
            int32_t mx = (c.arg & ARG_MAJ) ? 0 : c.dirx;   // major step
            int32_t my = (c.arg & ARG_MAJ) ? c.diry : 0;
            put_dot(c.x, c.dy, c.clr);
            if (c.i++ >= c.maj_n) {
                set_reg16(38, (uint32_t)c.dy & 1023u);
                finish();
                return;
            }
            c.x += mx;
            c.dy += my;
            c.e -= c.min_n;
            if (c.e < 0) {
                c.e += c.maj_n;
                if (c.arg & ARG_MAJ)
                    c.x += c.dirx;
                else
                    c.dy += c.diry;
            }
            if (c.x < 0 || c.x >= c.width) {
                set_reg16(38, (uint32_t)c.dy & 1023u);
                finish();
                return;
            }
            break;
        }

        case CMD_LMMV:
            put_dot(c.x, c.dy, c.clr);
            if (!block_next()) { finish_block(false, true); return; }
            break;

        case CMD_LMMM:
            put_dot(c.x, c.dy, get_dot(c.xs, c.sy, c.arg & ARG_MXS));
            if (!block_next()) { finish_block(true, true); return; }
            break;

        case CMD_LMMC: {
            uint32_t d;
            if (!next_data(&d))
                return;                                 // wait for the CPU
            put_dot(c.x, c.dy, d);
            if (!block_next()) { finish_block(false, true); return; }
            break;
        }

        case CMD_LMCM: {
            uint8_t r = V9938_REQ_S7(v->req);
            if (!c.first && r == v->s7_ack)
                return;                                 // S#7 not read yet
            c.first = false;
            uint32_t d = get_dot(c.x, c.dy, c.arg & ARG_MXS);
            v->s7 = (uint8_t)d;
            v->reg[44] = (uint8_t)d;
            v->s7_ack = r;
            if (!block_next()) {
                set_reg16(34, (uint32_t)c.dy & 1023u);  // SY (walked as dy)
                set_reg16(42, (c.ny - c.rows) & 1023u);
                finish();
                return;
            }
            break;
        }

        case CMD_HMMV:
            if (!(c.arg & ARG_MXD))
                g_vram[byte_addr(c.x, c.dy)] = c.clr;
            if (!block_next()) { finish_block(false, true); return; }
            break;

        case CMD_HMMM: case CMD_YMMM: {
            uint8_t d = (c.arg & ARG_MXS) && c.cmd == CMD_HMMM
                      ? 0xffu : g_vram[byte_addr(c.xs, c.sy)];
            if (!(c.arg & ARG_MXD))
                g_vram[byte_addr(c.x, c.dy)] = d;
            if (!block_next()) { finish_block(true, true); return; }
            break;
        }

        case CMD_HMMC: {
            uint32_t d;
            if (!next_data(&d))
                return;                                 // wait for the CPU
            if (!(c.arg & ARG_MXD))
                g_vram[byte_addr(c.x, c.dy)] = (uint8_t)d;
            if (!block_next()) { finish_block(false, true); return; }
            break;
        }

        default:
            finish();
            return;
        }
    }
}
