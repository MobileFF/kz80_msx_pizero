/*
 * USB CDC console on core1. Never blocks: it only runs while core1 waits
 * for a free scanline buffer, and output that does not fit is dropped.
 *
 * Commands (single key):
 *   h / ?  help
 *   s      status (switches, access counters, VDP registers, frames)
 *   g      GPIO snapshot (raw, D, A, access code)
 *   l      cycle bus log: off -> I/O only -> all accesses -> off
 *   v      toggle VDP (I/O $98-$9F, INT, picture)
 *   R / r  ROM on / off   (remove the 28C256 first!)
 *   A / a  RAM on / off   (remove KZ80-MSXMEM first!)
 *          stage 6: the whole slot 3 (mapper RAM, SUB ROM, FFFFh, FCh-FFh)
 *   x      reset VDP
 *   c      clear counters
 *   T / t  stage 6/7: load the mapper test at C000h / show its result
 *   V      stage 6/7: load the VDP display test at C000h (tools/gen_vdp_test.py)
 *   P      stage 7: load the V9938 feature test at C000h (tools/gen_v9938_test.py)
 *   M      stage 7 + MSX2 ROMs: load the MSX2 screen test (tools/gen_msx2_test.py)
 *   D      stage 7: print the MSX text screen (SCREEN 0 / 1)
 *   B      stage 6/7: type text into the MSX: what follows goes into the
 *          BIOS keyboard buffer as if typed (LF or CR = RETURN), until
 *          Ctrl-Z. tools/send_basic.py sends a BASIC program this way.
 *
 * SPDX-License-Identifier: MIT
 */
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include "pico/stdlib.h"
#include "hardware/structs/sio.h"
#include "tusb.h"

#include "config.h"
#include "shared.h"
#include "msx2.h"
#if KZ80_V9938
#include "v9938.h"
#endif

static bool was_connected;
static uint32_t connect_us;

// A terminal that is still in local-echo mode when it opens the port sends
// the help text straight back; ignore input for a moment after connecting
// so that it does not run as commands (r, a, ...).
#define CONNECT_QUIET_US 500000u

void console_init(void) {
    tud_init(0);
}

// Write only if the whole string fits in the CDC FIFO.
static bool con_puts(const char *s) {
    uint32_t n = strlen(s);
    if (!tud_cdc_connected() || tud_cdc_write_available() < n)
        return false;
    tud_cdc_write(s, n);
    return true;
}

static bool con_printf(const char *fmt, ...) {
    char buf[160];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    return con_puts(buf);
}

static const char *ev_name(uint32_t ev) {
    switch (ev) {
    case EV_RAMWR: return "RAMWR";
    case EV_IOW:   return "IOW  ";
    case EV_RAMRD: return "RAMRD";
    case EV_ROMRD: return "ROMRD";
    case EV_IOR:   return "IOR  ";
    case EV_IDLE:  return "idle ";
    default:       return "???  ";
    }
}

// Long reports are printed one line per poll so we never hold core1.
enum { REP_NONE, REP_HELP, REP_STATUS, REP_GPIO, REP_SCREEN };
#define STATUS_LINES (KZ80_V9938 ? 7 : KZ80_MSX2_MEM ? 5 : 3)
static int report, report_line;

static const char *const help_text[] = {
    "\r\nKZ80 MSX VDP+memory (RP2350-PiZero), stage " ,
    "  h/?: help   s: status   g: GPIO snapshot   c: clear counters\r\n",
    "  l: bus log off -> I/O -> all     x: reset VDP\r\n",
    "  v: toggle VDP   R/r: ROM on/off   A/a: RAM on/off\r\n",
    "  (remove the original chip/board before enabling ROM/RAM/VDP!)\r\n",
#if KZ80_MSX2_MEM
    "  T: load mapper test at C000h (MSX: DEFUSR=&HC000:A=USR(0))  t: result\r\n",
    "  V: load VDP display test at C000h (MSX: DEFUSR=&HC000:A=USR(0))\r\n",
    "  B: type text into the MSX (BASIC program etc.), end with Ctrl-Z\r\n",
#endif
#if KZ80_V9938
    "  P: load V9938 feature test at C000h (palette, scroll, 212 lines)\r\n",
    "  M: load MSX2 screen test at C000h (SCREEN 4-8, WIDTH 80; MSX2 BIOS)\r\n",
    "  D: show the MSX text screen (SCREEN 0/1) here\r\n",
#endif
};

#if KZ80_MSX2_MEM
// Mapper test of doc/msx2.md, loaded straight into the RAM that the CPU sees
// at C000h (page 3), so it need not be typed in. On the MSX:
//   DEFUSR=&HC000:A=USR(0):PRINT PEEK(&HC0F0)
// It switches page 2 through segments 0-7, checks that each one keeps its
// own byte at BFF0h (saved in C100h-C107h and put back), restores segment 1
// and stores the number of good segments at C0F0h.
static const uint8_t mapper_test[] = {
    0xF3,0x06,0x00,0x21,0x00,0xC1,0x78,0xD3,0xFE,0x3A,0xF0,0xBF,0x77,0x23,0x78,0x32,
    0xF0,0xBF,0x04,0x78,0xFE,0x08,0x20,0xEE,0x06,0x00,0x0E,0x00,0x21,0x00,0xC1,0x78,
    0xD3,0xFE,0x3A,0xF0,0xBF,0xB8,0x20,0x01,0x0C,0x7E,0x32,0xF0,0xBF,0x23,0x04,0x78,
    0xFE,0x08,0x20,0xEB,0x3E,0x01,0xD3,0xFE,0x79,0x32,0xF0,0xC0,0xFB,0xC9,
};
#include "vdp_test.h"
#if KZ80_V9938
#include "v9938_test.h"
#include "msx2_test.h"
#endif

#define TEST_RESULT     0x00f0u         // C0F0h, offset in page 3
#define TEST_NOT_RUN    0xeeu

// Copy a test program to C000h of the RAM the CPU sees in page 3.
static uint8_t *load_c000(const uint8_t *code, uint32_t len) {
    uint8_t *p = g_slot3.wr[3];
    if (!g_state.ram_en || !p) {
        con_puts("\r\npage 3 is not slot 3-0 RAM\r\n");
        return NULL;
    }
    memcpy(p, code, len);
    return p;
}

static void mapper_test_load(void) {
    uint8_t *p = load_c000(mapper_test, sizeof mapper_test);
    if (!p)
        return;
    p[TEST_RESULT] = TEST_NOT_RUN;
    con_puts("\r\nmapper test loaded at C000h\r\n"
             "MSX: DEFUSR=&HC000:A=USR(0):PRINT PEEK(&HC0F0)\r\n");
}

static void vdp_test_load(void) {
    if (!load_c000(vdp_test, sizeof vdp_test))
        return;
    con_printf("\r\nVDP test loaded at C000h (%u bytes)\r\n"
               "MSX: DEFUSR=&HC000:A=USR(0)  (a key moves to the next screen)\r\n",
               (unsigned)sizeof vdp_test);
}

#if KZ80_V9938
static void v9938_test_load(void) {
    if (!load_c000(v9938_test, sizeof v9938_test))
        return;
    con_printf("\r\nV9938 test loaded at C000h (%u bytes)\r\n"
               "MSX: DEFUSR=&HC000:A=USR(0)  (each step waits for a key)\r\n",
               (unsigned)sizeof v9938_test);
}

static void msx2_test_load(void) {
    if (!load_c000(msx2_test, sizeof msx2_test))
        return;
    con_printf("\r\nMSX2 screen test loaded at C000h (%u bytes), needs the MSX2 BIOS\r\n"
               "MSX: DEFUSR=&HC000:A=USR(0)  (a key moves to the next screen)\r\n",
               (unsigned)sizeof msx2_test);
}
#endif

static void mapper_test_result(void) {
    const uint8_t *p = g_slot3.rd[3];
    if (!p) {
        con_puts("\r\npage 3 is not slot 3-0 RAM\r\n");
        return;
    }
    uint32_t v = p[TEST_RESULT];
    if (v == TEST_NOT_RUN || memcmp(p, mapper_test, sizeof mapper_test) != 0)
        con_puts("\r\nmapper test: not run (press T, then run it on the MSX)\r\n");
    else
        con_printf("\r\nmapper test: %lu of 8 segments OK%s  FE=%02X\r\n",
                   (unsigned long)v, v == 8 ? "" : " ** NG **",
                   (unsigned)mapper_read(0xfe));
}
#endif

static bool report_step(void) {
    char buf[160];
    switch (report) {
    case REP_HELP:
        if (report_line == 0)
            snprintf(buf, sizeof buf, "%s%d\r\n", help_text[0], KZ80_STAGE);
        else
            snprintf(buf, sizeof buf, "%s", help_text[report_line]);
        if (!con_puts(buf))
            return false;
        if (++report_line == (int)(sizeof help_text / sizeof help_text[0]))
            report = REP_NONE;
        return true;

    case REP_STATUS:
        switch (report_line) {
        case 0:
            snprintf(buf, sizeof buf,
                     "\r\nVDP:%s ROM:%s(%luB) RAM:%s log:%d frames:%lu\r\n",
                     g_state.vdp_en ? "on" : "off",
                     g_state.rom_en ? "on" : "off", (unsigned long)rom_size(),
                     g_state.ram_en ? "on" : "off", g_state.log_mode,
                     (unsigned long)g_state.frames);
            break;
        case 1:
            snprintf(buf, sizeof buf,
                     "ROMRD:%lu RAMRD:%lu RAMWR:%lu IOR:%lu IOW:%lu glitch:%lu drop:%lu\r\n",
                     (unsigned long)g_state.count[EV_ROMRD],
                     (unsigned long)g_state.count[EV_RAMRD],
                     (unsigned long)g_state.count[EV_RAMWR],
                     (unsigned long)g_state.count[EV_IOR],
                     (unsigned long)g_state.count[EV_IOW],
                     (unsigned long)g_state.glitch,
                     (unsigned long)g_state.log_drop);
            break;
#if KZ80_MSX2_MEM
        case 3:
            snprintf(buf, sizeof buf,
                     "slot3: FFFF=%02X (3-%d %d %d %d) map:%02X %02X %02X %02X (%dKB) SUB:%luB resets:%lu\r\n",
                     g_slot3.ssl, g_slot3.ssl & 3, (g_slot3.ssl >> 2) & 3,
                     (g_slot3.ssl >> 4) & 3, (g_slot3.ssl >> 6) & 3,
                     g_slot3.map[0], g_slot3.map[1], g_slot3.map[2], g_slot3.map[3],
                     KZ80_MAPPER_KB, (unsigned long)sub_rom_size(),
                     (unsigned long)g_slot3.resets);
            break;
        case 4: {
            const volatile uint8_t *t = g_rtc.reg[0];
            snprintf(buf, sizeof buf,
                     "RTC: %d%d/%d%d/%d%d (+1980) %d%d:%d%d:%d%d dow:%d mode:%X %s\r\n",
                     t[12], t[11], t[10], t[9], t[8], t[7],
                     t[5], t[4], t[3], t[2], t[1], t[0], t[6], g_rtc.mode,
                     (g_rtc.reg[1][10] & 1) ? "24h" : "12h");
            break;
        }
#endif
#if KZ80_V9938
        case 5: {
            const v9938_t *v = &g_v9938;
            char *p = buf;
            p += sprintf(p, "V9938 R16-R23:");
            for (int i = 16; i < 24; ++i)
                p += sprintf(p, " %02X", v->reg[i]);
            sprintf(p, "  S0:%02X FH:%d  addr:%05lX  lines:%lu  line max:%luus"
                    "  cmd:%lu CMR:%02X CE:%d\r\n",
                    v->s0, v->fh, (unsigned long)v->addr,
                    (unsigned long)v9938_lines(), (unsigned long)g_line_us_max,
                    (unsigned long)v->cmd_count, v->reg[46],
                    V9938_REQ_CMD(v->req) != v->cmd_end);
            g_line_us_max = 0;
            break;
        }
        case 6: {
            const v9938_t *v = &g_v9938;
            char *p = buf;
            uint32_t q = v->req;
            p += sprintf(p, "V9938 R32-R46:");
            for (int i = 32; i < 47; ++i)
                p += sprintf(p, " %02X", v->reg[i]);
            sprintf(p, "  FIFO:%u S7:%02X/%02X  page lines even/R#2:%lu/%lu\r\n",
                    (unsigned)(uint8_t)(V9938_REQ_HEAD(q) - v->fifo_tail),
                    V9938_REQ_S7(q), v->s7_ack,
                    (unsigned long)g_page_lines[0], (unsigned long)g_page_lines[1]);
            g_page_lines[0] = g_page_lines[1] = 0;
            break;
        }
        default: {
            const v9938_t *v = &g_v9938;
            char *p = buf;
            p += sprintf(p, "V9938 R0-R15:");
            for (int i = 0; i < 16; ++i)
                p += sprintf(p, " %02X", v->reg[i]);
            sprintf(p, "  INT pin:%d\r\n", (int)((sio_hw->gpio_out >> PIN_INT) & 1));
            break;
        }
#else
        default: {
            char *p = buf;
            p += sprintf(p, "VDP R0-R7:");
            for (int i = 0; i < 8; ++i)
                p += sprintf(p, " %02X", vrEmuTms9918RegValue(g_vdp, (vrEmuTms9918Register)i));
            sprintf(p, "  status:%02X  INT pin:%d\r\n",
                    vrEmuTms9918StatusPeek(g_vdp),
                    (int)((sio_hw->gpio_out >> PIN_INT) & 1));
            break;
        }
#endif
        }
        if (!con_puts(buf))
            return false;
        if (++report_line == STATUS_LINES)
            report = REP_NONE;
        return true;

    case REP_GPIO: {
        uint32_t g = sio_hw->gpio_in;
        snprintf(buf, sizeof buf,
                 "GPIO_IN=%08lX  D=%02lX  A=%04lX  code=%lu(%s)\r\n",
                 (unsigned long)g, (unsigned long)(g & DATA_MASK),
                 (unsigned long)ADDR_FIELD(g), (unsigned long)EV_FIELD(g),
                 ev_name(EV_FIELD(g)));
        if (!con_puts(buf))
            return false;
        report = REP_NONE;
        return true;
    }
#if KZ80_V9938
    case REP_SCREEN: {
        // Text screen (SCREEN 0 / 1): the pattern name table as ASCII
        const v9938_t *v = &g_v9938;
        uint32_t m = ((v->reg[0] & 0x0e) << 1) | ((v->reg[1] & 0x08) >> 2) |
                     ((v->reg[1] & 0x10) >> 4);     // M5..M1 as in v9938.c
        uint32_t base, w, rows = 24;
        if (m == 0x09) {                        // TEXT2
            base = ((uint32_t)v->reg[2] & 0x7cu) << 10;
            w = 80;
            if (v->reg[9] & 0x80)
                rows = 27;
        } else if (m == 0x01) {                 // TEXT1
            base = (uint32_t)v->reg[2] << 10;
            w = 40;
        } else if (m == 0x00) {                 // GRAPHIC1
            base = (uint32_t)v->reg[2] << 10;
            w = 32;
        } else {
            con_puts("\r\nnot a text screen (SCREEN 0 or 1)\r\n");
            report = REP_NONE;
            return true;
        }
        char *p = buf;
        if (report_line == 0)
            *p++ = '\r', *p++ = '\n';
        *p++ = '|';
        for (uint32_t x = 0; x < w; ++x) {
            uint8_t c = g_vram[(base + report_line * w + x) & V9938_VRAM_MASK];
            *p++ = (c >= 0x20 && c < 0x7f) ? (char)c : '.';
        }
        *p++ = '|'; *p++ = '\r'; *p++ = '\n'; *p = 0;
        if (!con_puts(buf))
            return false;
        if (++report_line == (int)rows)
            report = REP_NONE;
        return true;
    }
#endif
    default:
        return true;
    }
}

static void start_report(int r) {
    report = r;
    report_line = 0;
}

#if KZ80_MSX2_MEM
// --------------------------------------------------------------------------
// B: typing text into the MSX through the BIOS keyboard buffer
// --------------------------------------------------------------------------
// The buffer is FBF0h-FC17h (40 bytes) in page 3 RAM. The keyboard
// interrupt adds at PUTPNT, CHGET takes at GETPNT. We add like the
// keyboard interrupt does: the byte first, then PUTPNT in one halfword
// store. The BIOS test for "a key is waiting" compares only the low bytes
// of the two pointers, so it never sees a half-written PUTPNT. Text is
// only taken from USB while the buffer has room, so USB flow control
// paces the sender. Do not type on the MSX keyboard meanwhile.
#define KEY_PUTPNT  (0xf3f8u - 0xc000u)         // offsets in page 3
#define KEY_GETPNT  (0xf3fau - 0xc000u)
#define KEY_BUF     0xfbf0u
#define KEY_BUF_END 0xfc18u
#define KEY_MAX     16                          // characters waiting at most
// After a RETURN, the next line starts only when BASIC has read the whole
// line and some time has passed: BASIC can drop keys typed ahead while it
// stores a line.
#define LINE_GAP_US 100000u

static bool typing;
static bool typing_cr;                          // last byte was CR (CR LF = one RETURN)
static bool typing_line_end;                    // waiting after a RETURN
static uint32_t typing_empty_us;                // when the buffer became empty
static bool typing_empty;
static uint32_t typed, typed_drop;

static void typing_start(void) {
    typing = true;
    typing_cr = false;
    typing_line_end = false;
    typed = typed_drop = 0;
    con_puts("\r\ntyping into the MSX: send the text, end with Ctrl-Z\r\n");
}

static void typing_end(const char *why) {
    typing = false;
    con_printf("\r\n%s: %lu characters typed, %lu dropped (not ASCII)\r\n",
               why, (unsigned long)typed, (unsigned long)typed_drop);
}

static void typing_poll(void) {
    uint8_t *p = g_slot3.wr[3];                 // RAM at C000h-FFFFh
    if (!g_state.ram_en || !p) {
        typing_end("page 3 is not slot 3-0 RAM");
        return;
    }
    for (;;) {
        uint8_t c;
        if (!tud_cdc_peek(&c))
            return;
        if (c == 0x1a) {                        // Ctrl-Z: done
            (void)tud_cdc_read_char();
            typing_end("end of text");
            return;
        }
        uint32_t put = *(volatile uint16_t *)(p + KEY_PUTPNT);
        uint32_t get = *(volatile uint16_t *)(p + KEY_GETPNT);
        if (put < KEY_BUF || put >= KEY_BUF_END || get < KEY_BUF || get >= KEY_BUF_END) {
            typing_end("keyboard buffer pointers not set (BIOS not running?)");
            return;
        }
        uint32_t used = (put + 40u - get) % 40u;
        if (typing_line_end) {
            if (used) {
                typing_empty = false;
                return;                         // the line is not read yet
            }
            if (!typing_empty) {
                typing_empty = true;
                typing_empty_us = time_us_32();
            }
            if (time_us_32() - typing_empty_us < LINE_GAP_US)
                return;
            typing_line_end = false;
        }
        if (used >= KEY_MAX)
            return;                             // the MSX has not read them yet
        (void)tud_cdc_read_char();

        bool cr = typing_cr;
        typing_cr = c == '\r';
        if (c == '\n') {
            if (cr)
                continue;                       // CR LF
            c = '\r';
        } else if (c == '\t') {
            c = ' ';
        } else if (c != '\r' && (c < 0x20 || c >= 0x7f)) {
            typed_drop++;
            continue;
        }
        p[put - 0xc000u] = c;
        if (++put == KEY_BUF_END)
            put = KEY_BUF;
        __dmb();
        *(volatile uint16_t *)(p + KEY_PUTPNT) = (uint16_t)put;
        typed++;
        if (c == '\r') {
            typing_line_end = true;
            typing_empty = false;
        }
    }
}
#endif

static void command(int c) {
    switch (c) {
    case 'h': case '?': start_report(REP_HELP); break;
    case 's': start_report(REP_STATUS); break;
    case 'g': start_report(REP_GPIO); break;
#if KZ80_V9938
    case 'D': start_report(REP_SCREEN); break;
#endif
    case 'l':
        g_state.log_mode = (g_state.log_mode + 1) % 3;
        con_printf("\r\nlog: %s\r\n", g_state.log_mode == LOG_OFF ? "off" :
                   g_state.log_mode == LOG_IO ? "I/O" : "all");
        break;
    case 'v':
        g_state.vdp_en = !g_state.vdp_en;
        int_update();
        con_printf("\r\nVDP %s\r\n", g_state.vdp_en ? "on" : "off");
        break;
    case 'R':
        if (rom_size() == 0) {
            con_puts("\r\nno ROM image in this build (KZ80_ROM_FILE)\r\n");
            break;
        }
        g_state.rom_en = true;
        con_puts("\r\nROM on\r\n");
        break;
    case 'r': g_state.rom_en = false; con_puts("\r\nROM off\r\n"); break;
    case 'A': g_state.ram_en = true;  con_puts("\r\nRAM on\r\n");  break;
    case 'a': g_state.ram_en = false; con_puts("\r\nRAM off\r\n"); break;
    case 'x':
#if KZ80_V9938
        g_v9938.reset_req = true;       // done by the video loop
#else
        vrEmuTms9918Reset(g_vdp);
        int_update();
#endif
        con_puts("\r\nVDP reset\r\n");
        break;
#if KZ80_MSX2_MEM
    case 'T': mapper_test_load(); break;
    case 't': mapper_test_result(); break;
    case 'V': vdp_test_load(); break;
    case 'B': typing_start(); break;
#endif
#if KZ80_V9938
    case 'P': v9938_test_load(); break;
    case 'M': msx2_test_load(); break;
#endif
    case 'c':
        for (int i = 0; i < 8; ++i)
            g_state.count[i] = 0;
        g_state.glitch = 0;
        g_state.log_drop = 0;
        con_puts("\r\ncounters cleared\r\n");
        break;
    default:
        break;
    }
}

void console_poll(void) {
    tud_task();

    bool conn = tud_cdc_connected();
    if (conn && !was_connected) {
        start_report(REP_HELP);
        connect_us = time_us_32();
    }
    was_connected = conn;

    if (!conn) {
        g_log_tail = g_log_head;        // nobody listening: discard log
        return;
    }

#if KZ80_MSX2_MEM
    if (typing) {
        typing_poll();
    } else
#endif
    if (tud_cdc_available()) {
        int c = tud_cdc_read_char();
        if (c >= 0 && time_us_32() - connect_us >= CONNECT_QUIET_US)
            command(c);
    }

    if (report != REP_NONE) {
        report_step();
    } else {
        // Bus log: a few entries per poll
        for (int n = 0; n < 4 && g_log_tail != g_log_head; ++n) {
            uint32_t e = g_log[g_log_tail];
            uint32_t ev = e >> 24, addr = (e >> 8) & 0xffff, d = e & 0xff;
            bool ok;
            if (ev == EV_IOR || ev == EV_IOW)
                ok = con_printf("%s %02lX %s %02lX\r\n", ev_name(ev),
                                (unsigned long)(addr & 0xff),
                                ev == EV_IOW ? "<-" : "->", (unsigned long)d);
            else
                ok = con_printf("%s %04lX %s %02lX\r\n", ev_name(ev),
                                (unsigned long)addr,
                                ev == EV_RAMWR ? "<-" : "->", (unsigned long)d);
            if (!ok)
                break;
            g_log_tail = (g_log_tail + 1) & (LOG_SIZE - 1);
        }
    }

    tud_cdc_write_flush();
}
