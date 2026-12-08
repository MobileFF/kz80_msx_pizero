/*
 * MSX2 memory map and clock chip (stage 6).
 *
 * Prototype, in firmware, of the planned MSX2 memory board:
 *   slot 0      MAIN ROM 32KB (0000h-7FFFh, the existing ROMRD# path)
 *   slot 3      expanded; FFFFh = secondary slot select register
 *     3-0       RAM with memory mapper (I/O FCh-FFh = segment of page 0-3)
 *     3-1       SUB ROM 16KB at 0000h (32KB: 0000h-7FFFh)
 *     3-2, 3-3  empty (read FFh)
 * and an RP5C01-compatible clock chip at I/O B4h (register) / B5h (data).
 *
 * Written from the MSX2 technical documentation and the RP5C01 data sheet
 * (behaviour only); no code from other emulators.
 *
 * core0 uses the inline functions below while answering a bus access, so
 * they only do table look-ups. Everything slow (clock counting) runs on
 * core1 in rtc_poll().
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef KZ80_MSX2_H
#define KZ80_MSX2_H

#include <stdint.h>
#include <stdbool.h>
#include "config.h"

#ifndef KZ80_MAPPER_KB
#define KZ80_MAPPER_KB 128
#endif
#define MAPPER_SEGS     (KZ80_MAPPER_KB / 16)
#define MAPPER_MASK     (MAPPER_SEGS - 1)
#if (MAPPER_SEGS & MAPPER_MASK) || MAPPER_SEGS < 4 || MAPPER_SEGS > 256
#error "KZ80_MAPPER_KB must be a power of two, 64..4096"
#endif

#define PAGE_SIZE       0x4000u
#define PAGE_MASK       0x3fffu

// --------------------------------------------------------------------------
// Slot 3
// --------------------------------------------------------------------------
typedef struct {
    volatile uint8_t ssl;           // secondary slot register (FFFFh)
    volatile uint8_t map[4];        // mapper segment registers (FCh-FFh)
    const uint8_t *volatile rd[4];  // page -> 16KB to read, NULL = FFh
    uint8_t *volatile wr[4];        // page -> 16KB to write, NULL = ignore
    volatile uint32_t resets;       // CPU resets seen (see slot3_reset)
} slot3_t;

extern slot3_t g_slot3;
extern uint8_t g_mapper_ram[KZ80_MAPPER_KB * 1024];
extern const uint8_t sub_rom[];
extern const uint8_t sub_rom_end[];

static inline uint32_t sub_rom_size(void) { return (uint32_t)(sub_rom_end - sub_rom); }

void slot3_init(void);
void slot3_update(void);            // rebuild rd[]/wr[] after ssl/map change
void slot3_reset(void);             // CPU reset: ssl = 0, map = 3,2,1,0

static inline uint32_t slot3_read(uint32_t addr) {
    if (addr == 0xffffu)
        return (~g_slot3.ssl) & 0xffu;  // reads back inverted
    const uint8_t *p = g_slot3.rd[addr >> 14];
    return p ? p[addr & PAGE_MASK] : 0xffu;
}

static inline void slot3_write(uint32_t addr, uint32_t d) {
    if (addr == 0xffffu) {
        g_slot3.ssl = (uint8_t)d;
        slot3_update();
        return;
    }
    uint8_t *p = g_slot3.wr[addr >> 14];
    if (p)
        p[addr & PAGE_MASK] = (uint8_t)d;
}

#define MAPPER_PORT_MATCH(port) (((port) & 0xfcu) == 0xfcu)

static inline uint32_t mapper_read(uint32_t port) {
    // Unused upper bits read as 1 (as on most MSX2 machines)
    return (g_slot3.map[port & 3] | (uint8_t)~MAPPER_MASK) & 0xffu;
}

static inline void mapper_write(uint32_t port, uint32_t d) {
    g_slot3.map[port & 3] = (uint8_t)d;
    slot3_update();
}

// --------------------------------------------------------------------------
// RP5C01 clock chip
// --------------------------------------------------------------------------
#define RTC_PORT_REG    0xb4u
#define RTC_PORT_DATA   0xb5u

enum { RTC_MODE = 13, RTC_TEST = 14, RTC_RESET = 15 };
#define RTC_MODE_TE     0x08        // timer enable (clock counts)
#define RTC_MODE_AE     0x04        // alarm enable (not emulated)

typedef struct {
    volatile uint8_t sel;           // register selected through B4h
    volatile uint8_t mode;          // register 13: TE, AE, block (bits 1-0)
    volatile uint8_t reg[4][13];    // blocks 0-3, registers 0-12
    volatile uint32_t writes;       // bumped by every data write (core0)
    volatile bool divider_reset;    // register 15 bit 1 written
} rtc_t;

extern rtc_t g_rtc;
extern const uint8_t rtc_mask[4][13];

void rtc_init(void);
void rtc_poll(void);                // core1: advance the clock once a second

static inline uint32_t rtc_read(void) {
    uint32_t s = g_rtc.sel;
    uint32_t v;
    if (s < 13)
        v = g_rtc.reg[g_rtc.mode & 3][s];
    else if (s == RTC_MODE)
        v = g_rtc.mode;
    else
        v = 0;                      // 14, 15 are write-only
    return 0xf0u | v;               // only D0-D3 are connected
}

static inline void rtc_write(uint32_t d) {
    uint32_t s = g_rtc.sel;
    d &= 0x0f;
    if (s < 13) {
        uint32_t b = g_rtc.mode & 3;
        g_rtc.reg[b][s] = (uint8_t)(d & rtc_mask[b][s]);
    } else if (s == RTC_MODE) {
        g_rtc.mode = (uint8_t)d;
    } else if (s == RTC_RESET) {
        if (d & 0x02)
            g_rtc.divider_reset = true;
    }
    g_rtc.writes++;
}

#endif
