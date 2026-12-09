/*
 * State shared between core0 (bus) and core1 (video + USB console).
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef KZ80_SHARED_H
#define KZ80_SHARED_H

#include <stdint.h>
#include <stdbool.h>
#include "vrEmuTms9918.h"

enum { LOG_OFF = 0, LOG_IO = 1, LOG_ALL = 2 };

typedef struct {
    // Feature switches (written by core1 console, read by core0 per access)
    volatile bool vdp_en;
    volatile bool rom_en;
    volatile bool ram_en;
    volatile uint8_t log_mode;

    // Statistics (written by core0)
    volatile uint32_t count[8];         // per access code
    volatile uint32_t glitch;           // codes 0/1 (should never happen)
    volatile uint32_t log_drop;

    // Statistics (written by core1)
    volatile uint32_t frames;
} kz80_state_t;

extern kz80_state_t g_state;
extern VrEmuTms9918 *g_vdp;
extern uint8_t g_ram[65536];
extern const uint8_t msx_rom[];
extern const uint8_t msx_rom_end[];

static inline uint32_t rom_size(void) { return (uint32_t)(msx_rom_end - msx_rom); }

// --- Bus event log: single producer (core0), single consumer (core1) ---
// entry = code << 24 | addr << 8 | data
#define LOG_SIZE 1024u
extern volatile uint32_t g_log[LOG_SIZE];
extern volatile uint32_t g_log_head;    // written by core0
extern volatile uint32_t g_log_tail;    // written by core1

// --- INT pin ---
// Recomputes the INT pin from VDP status F flag and R1 IE bit under a
// hardware spinlock, so both cores can call it.
void int_init(void);
void int_update(void);
// For flag changes that must be atomic with the INT pin (V9938):
uint32_t int_lock_acquire(void);
void int_lock_release(uint32_t save);
void int_pin_update(void);              // INT spinlock held

// core0 entry (never returns)
void bus_init_pins(void);
void bus_run(void);

// core1 entry
void core1_main(void);

// USB console (runs on core1, called while waiting for a free scanline)
void console_init(void);
void console_poll(void);

#endif
