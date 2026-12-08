/*
 * MSX2 memory map (slot 3 expansion + memory mapper) and RP5C01 clock chip.
 * See msx2.h.
 *
 * SPDX-License-Identifier: MIT
 */
#include <string.h>
#include "pico/stdlib.h"

#include "msx2.h"

slot3_t g_slot3;
uint8_t g_mapper_ram[KZ80_MAPPER_KB * 1024];
rtc_t g_rtc;

// --------------------------------------------------------------------------
// Slot 3
// --------------------------------------------------------------------------
void __not_in_flash_func(slot3_update)(void) {
    uint32_t ssl = g_slot3.ssl;
    uint32_t sub_size = sub_rom_size();
    for (uint32_t p = 0; p < 4; ++p) {
        const uint8_t *rd = NULL;
        uint8_t *wr = NULL;
        switch ((ssl >> (2 * p)) & 3) {
        case 0:                                     // 3-0: mapper RAM
            wr = g_mapper_ram + (g_slot3.map[p] & MAPPER_MASK) * PAGE_SIZE;
            rd = wr;
            break;
        case 1:                                     // 3-1: SUB ROM
            if ((p + 1) * PAGE_SIZE <= sub_size)
                rd = sub_rom + p * PAGE_SIZE;
            break;
        default:                                    // 3-2, 3-3: empty
            break;
        }
        g_slot3.rd[p] = rd;
        g_slot3.wr[p] = wr;
    }
}

// The PiZero does not see the RES line. A CPU reset is recognised by its
// first two opcode fetches (slot 0, 0000h then 0001h); then the slot 3
// registers go back to their power-on state like real hardware. The MSX2
// BIOS sets them up again anyway; this mainly matters for the MSX1 BIOS,
// which never touches the mapper.
void __not_in_flash_func(slot3_reset)(void) {
    g_slot3.ssl = 0;
    for (uint32_t p = 0; p < 4; ++p)
        g_slot3.map[p] = (uint8_t)(3 - p);
    slot3_update();
    g_slot3.resets++;
}

void slot3_init(void) {
    memset(g_mapper_ram, 0, sizeof g_mapper_ram);
    slot3_reset();
    g_slot3.resets = 0;
}

// --------------------------------------------------------------------------
// RP5C01
// --------------------------------------------------------------------------
// Block 0: time            Block 1: alarm and settings
//  0 second (units)         2-8 alarm minute .. day (not emulated)
//  1 second (tens)          10  bit 0: 1 = 24-hour, 0 = 12-hour clock
//  2 minute (units)         11  leap year counter (0 = leap year)
//  3 minute (tens)        Blocks 2, 3: 13 x 4 bits of RAM (BIOS settings)
//  4 hour (units)
//  5 hour (tens; in 12-hour mode bit 1 = PM)
//  6 day of week (0-6)
//  7 day (units), 8 day (tens)
//  9 month (units), 10 month (tens)
// 11 year (units), 12 year (tens)  -- the MSX BIOS counts from 1980
const uint8_t rtc_mask[4][13] = {
    {0xf, 0x7, 0xf, 0x7, 0xf, 0x3, 0x7, 0xf, 0x3, 0xf, 0x1, 0xf, 0xf},
    {0x0, 0x0, 0xf, 0x7, 0xf, 0x3, 0x7, 0xf, 0x3, 0x0, 0x1, 0x3, 0x0},
    {0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf},
    {0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf, 0xf},
};

static uint32_t next_tick_us;

static inline uint32_t bcd(const volatile uint8_t *r, int i) {
    return r[i + 1] * 10u + r[i];
}

static inline void set_bcd(uint8_t *r, int i, uint32_t v) {
    r[i] = (uint8_t)(v % 10);
    r[i + 1] = (uint8_t)(v / 10);
}

static uint32_t days_in_month(uint32_t month, bool leap) {
    static const uint8_t days[12] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    if (month < 1 || month > 12)
        return 31;
    return (month == 2 && leap) ? 29 : days[month - 1];
}

// Count one second, carrying through to the year like the chip does.
static void rtc_tick(void) {
    uint32_t seq = g_rtc.writes;
    uint8_t t[13];
    for (int i = 0; i < 13; ++i)
        t[i] = g_rtc.reg[0][i];
    bool h24 = g_rtc.reg[1][10] & 1;
    uint32_t leap = g_rtc.reg[1][11] & 3;

    uint32_t sec = bcd(t, 0) + 1;
    if (sec < 60) {
        set_bcd(t, 0, sec);
        goto store;
    }
    set_bcd(t, 0, 0);

    uint32_t min = bcd(t, 2) + 1;
    if (min < 60) {
        set_bcd(t, 2, min);
        goto store;
    }
    set_bcd(t, 2, 0);

    bool new_day;
    if (h24) {
        uint32_t hour = (t[5] & 3) * 10u + t[4] + 1;
        new_day = hour >= 24;
        if (new_day)
            hour = 0;
        set_bcd(t, 4, hour);
    } else {
        // 12-hour clock: 12, 1, ..., 11 (AM), then 12, 1, ..., 11 (PM)
        bool pm = t[5] & 2;
        uint32_t hour = (t[5] & 1) * 10u + t[4] + 1;
        new_day = false;
        if (hour == 12) {
            new_day = pm;
            pm = !pm;
        } else if (hour == 13) {
            hour = 1;
        }
        t[4] = (uint8_t)(hour % 10);
        t[5] = (uint8_t)((hour / 10) | (pm ? 2 : 0));
    }
    if (!new_day)
        goto store;

    t[6] = (uint8_t)((t[6] + 1) % 7);
    uint32_t month = bcd(t, 9);
    uint32_t day = bcd(t, 7) + 1;
    if (day <= days_in_month(month, leap == 0)) {
        set_bcd(t, 7, day);
        goto store;
    }
    set_bcd(t, 7, 1);
    if (++month <= 12) {
        set_bcd(t, 9, month);
        goto store;
    }
    set_bcd(t, 9, 1);
    set_bcd(t, 11, (bcd(t, 11) + 1) % 100);
    leap = (leap + 1) & 3;

store:
    // Drop this tick if the CPU wrote to the chip meanwhile (it is most
    // likely setting the clock, and its values win).
    if (g_rtc.writes != seq)
        return;
    for (int i = 0; i < 13; ++i)
        g_rtc.reg[0][i] = t[i];
    g_rtc.reg[1][11] = (uint8_t)leap;
}

void rtc_init(void) {
    memset((void *)&g_rtc, 0, sizeof g_rtc);
    // No battery: start at 2026-01-01 (Thu) 00:00:00, 24-hour clock.
    volatile uint8_t *t = g_rtc.reg[0];
    t[6] = 4;                       // Thursday
    t[7] = 1;                       // day 01
    t[9] = 1;                       // month 01
    t[11] = 6; t[12] = 4;           // 2026 - 1980 = 46
    g_rtc.reg[1][10] = 1;           // 24-hour
    g_rtc.reg[1][11] = 2;           // 2024 was a leap year
    g_rtc.mode = RTC_MODE_TE;
    next_tick_us = time_us_32() + 1000000u;
}

void rtc_poll(void) {
    uint32_t now = time_us_32();
    if (g_rtc.divider_reset) {
        g_rtc.divider_reset = false;
        next_tick_us = now + 1000000u;
        return;
    }
    if ((int32_t)(now - next_tick_us) < 0)
        return;
    next_tick_us += 1000000u;
    if ((int32_t)(now - next_tick_us) >= 0)     // fell far behind
        next_tick_us = now + 1000000u;
    if (g_rtc.mode & RTC_MODE_TE)
        rtc_tick();
}
