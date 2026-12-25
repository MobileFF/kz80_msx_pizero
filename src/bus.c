/*
 * core0: SBC8080 bus responder (ROM 32KB in slot 0, RAM 64KB in slot 3,
 * TMS9918A at I/O $98/$99). Stage 6 replaces the plain slot 3 RAM with the
 * MSX2 memory map (expanded slot 3, memory mapper) and adds the clock chip;
 * see msx2.h. Stage 7 replaces the TMS9918A with the V9938 (v9938.h).
 *
 * Runs from RAM with interrupts disabled and polls SIO GPIO_IN. The slot
 * decoding and the read/write/IO distinction are done outside by a 74HC32
 * and a 74HC148, which present a 3-bit access code on GPIO24-26, so a single
 * GPIO read gives data, address and access type together.
 *
 * SPDX-License-Identifier: MIT
 */
#include "pico/stdlib.h"
#include "hardware/gpio.h"
#include "hardware/structs/sio.h"
#include "hardware/sync.h"
#include "hardware/structs/timer.h"

#include "config.h"
#include "shared.h"
#include "msx2.h"
#if KZ80_V9938
#include "v9938.h"
#endif

#if !KZ80_MSX2_MEM
uint8_t g_ram[65536];
#endif

volatile uint32_t g_log[LOG_SIZE];
volatile uint32_t g_log_head;
volatile uint32_t g_log_tail;

// ---------------------------------------------------------------------------
// INT pin (shared by both cores)
// ---------------------------------------------------------------------------
static spin_lock_t *int_lock;

void int_init(void) {
    int_lock = spin_lock_init(spin_lock_claim_unused(true));
}

uint32_t __not_in_flash_func(int_lock_acquire)(void) {
    return spin_lock_blocking(int_lock);
}

void __not_in_flash_func(int_lock_release)(uint32_t save) {
    spin_unlock(int_lock, save);
}

// Drive the INT pin from the VDP flags. The INT spinlock must be held.
static inline __attribute__((always_inline)) void pin_update(void) {
#if KZ80_V9938
    // IE1 = 0 also drops a pending line interrupt. Hydlide 3 ends its line
    // interrupt by clearing IE1 and never reads S#1; if FH stayed set, the
    // next IE1 = 1 would interrupt at once instead of at line R#19.
    // Done here, under the lock, so that core1 cannot set FH in between.
    if (!(g_v9938.reg[0] & 0x10))
        g_v9938.fh = 0;
    bool on = g_state.vdp_en && v9938_int_active();
#else
    bool on = g_state.vdp_en &&
              (vrEmuTms9918StatusPeek(g_vdp) & 0x80) &&
              (vrEmuTms9918RegValue(g_vdp, TMS_REG_1) & 0x20);
#endif
    if (on ^ KZ80_INT_ACTIVE_LOW)
        sio_hw->gpio_set = 1u << PIN_INT;
    else
        sio_hw->gpio_clr = 1u << PIN_INT;
}

void __not_in_flash_func(int_pin_update)(void) {
    pin_update();
}

void __not_in_flash_func(int_update)(void) {
    uint32_t save = spin_lock_blocking(int_lock);
    pin_update();
    spin_unlock(int_lock, save);
}

// ---------------------------------------------------------------------------
// GPIO setup
// ---------------------------------------------------------------------------
void bus_init_pins(void) {
    for (uint pin = 0; pin < NUM_BUS_PINS; ++pin) {
        gpio_init(pin);                 // SIO, input, pad isolation cleared
        // RP2350-E9: no internal pull-downs on inputs. The bus always
        // drives these lines, so no pulls are needed at all.
        gpio_disable_pulls(pin);
        gpio_set_input_hysteresis_enabled(pin, true);
    }
    for (uint pin = PIN_D0; pin < PIN_D0 + 8; ++pin) {
        gpio_set_drive_strength(pin, GPIO_DRIVE_STRENGTH_8MA);
        gpio_set_slew_rate(pin, GPIO_SLEW_RATE_FAST);
    }
    // INT: output, inactive
    gpio_init(PIN_INT);
    gpio_disable_pulls(PIN_INT);
    gpio_put(PIN_INT, KZ80_INT_ACTIVE_LOW ? 1 : 0);
    gpio_set_dir(PIN_INT, GPIO_OUT);
}

// ---------------------------------------------------------------------------
// Bus loop
// ---------------------------------------------------------------------------
static inline uint32_t gpio_in(void) {
    return sio_hw->gpio_in;
}

// Wait until the access code has been "idle" for two consecutive samples
// (filters 74HC148 output glitches while the strobe rises).
static inline void wait_idle(void) {
    for (;;) {
        if (EV_FIELD(gpio_in()) == EV_IDLE && EV_FIELD(gpio_in()) == EV_IDLE)
            return;
    }
}

// Like wait_idle(), but returns the last sample taken while the access was
// still active, so a passive read logs the data that was really on the bus.
static inline uint32_t wait_idle_last(uint32_t g) {
    for (;;) {
        uint32_t s = gpio_in();
        if (EV_FIELD(s) == EV_IDLE && EV_FIELD(gpio_in()) == EV_IDLE)
            return g;
        if (EV_FIELD(s) != EV_IDLE)
            g = s;
    }
}

static inline void log_event(uint32_t ev, uint32_t addr, uint32_t data) {
    uint32_t mode = g_state.log_mode;
    if (mode == LOG_OFF)
        return;
    if (mode == LOG_IO && ev != EV_IOR && ev != EV_IOW)
        return;
    uint32_t head = g_log_head;
    uint32_t next = (head + 1) & (LOG_SIZE - 1);
    if (next == g_log_tail) {
        g_state.log_drop++;
        return;
    }
    g_log[head] = (ev << 24) | (addr << 8) | (data & 0xff);
    __dmb();
    g_log_head = next;
}

void __not_in_flash_func(bus_run)(void) {
    const uint8_t *rom = msx_rom;
    const uint32_t rom_mask = 0x7fff;
#if KZ80_MSX2_MEM
    // Previous access (code << 16 | address), to spot a CPU reset.
    uint32_t prev = 0;
#else
    uint8_t *ram = g_ram;
#endif
#if !KZ80_V9938
    VrEmuTms9918 *vdp = g_vdp;
#endif

    // core0 does nothing but this loop from now on.
    (void)save_and_disable_interrupts();

    for (;;) {
        uint32_t g = gpio_in();
        uint32_t ev = EV_FIELD(g);
        if (ev == EV_IDLE)
            continue;
        // Confirm the code with a second sample (encoder glitch filter).
        // The address and data used below come from this second sample.
        g = gpio_in();
        if (EV_FIELD(g) != ev)
            continue;

        uint32_t addr = ADDR_FIELD(g);
        uint32_t d;

        switch (ev) {
        case EV_ROMRD:
            if (!g_state.rom_en)
                goto passive;
            d = rom[addr & rom_mask];
            goto drive;

        case EV_RAMRD:
            if (!g_state.ram_en)
                goto passive;
#if KZ80_MSX2_MEM
            d = slot3_read(addr);
#else
            d = ram[addr];
#endif
            goto drive;

        case EV_IOR:
#if KZ80_MSX2_MEM
            if (MAPPER_PORT_MATCH(addr & 0xff) && g_state.ram_en) {
                d = mapper_read(addr);
                goto drive;
            }
            if ((addr & 0xff) == RTC_PORT_DATA) {
                d = rtc_read();
                goto drive;
            }
#endif
            if (!g_state.vdp_en || !VDP_PORT_MATCH(addr & 0xff))
                goto passive;
#if KZ80_V9938
            if ((addr & 3) == 0) {
                d = v9938_read_data();
            } else if ((addr & 3) == 1) {
                // HR: about the last quarter of each 64us line
                bool hr = (timer_hw->timerawl & 63u) >= 48u;
                uint32_t save = spin_lock_blocking(int_lock);
                d = v9938_read_status(hr);  // may release INT
                pin_update();
                spin_unlock(int_lock, save);
            } else {
                goto passive;           // 9Ah, 9Bh are write only
            }
#else
            if (addr & 1) {
                d = vrEmuTms9918ReadStatus(vdp);
                int_update();           // reading status releases INT
            } else {
                d = vrEmuTms9918ReadData(vdp);
            }
#endif
            goto drive;

        case EV_RAMWR:
            d = g & DATA_MASK;
            if (g_state.ram_en)
#if KZ80_MSX2_MEM
                slot3_write(addr, d);
#else
                ram[addr] = (uint8_t)d;
#endif
            goto passive_logged;

        case EV_IOW:
            d = g & DATA_MASK;
            if (g_state.vdp_en && VDP_PORT_MATCH(addr & 0xff)) {
#if KZ80_V9938
                switch (addr & 3) {
                case 0:
                    v9938_write_data(d);
                    break;
                case 1:
                    v9938_write_ctrl(d);
                    int_update();       // IE0/IE1 may have changed
                    break;
                case 2:
                    v9938_write_palette(d);
                    break;
                default:
                    v9938_write_indirect(d);
                    int_update();
                    break;
                }
#else
                if (addr & 1) {
                    vrEmuTms9918WriteAddr(vdp, (uint8_t)d);
                    int_update();       // R1 IE may have changed
                } else {
                    vrEmuTms9918WriteData(vdp, (uint8_t)d);
                }
#endif
            }
#if KZ80_MSX2_MEM
            else if (MAPPER_PORT_MATCH(addr & 0xff)) {
                if (g_state.ram_en)
                    mapper_write(addr, d);
            } else if ((addr & 0xff) == RTC_PORT_REG) {
                g_rtc.sel = (uint8_t)(d & 0x0f);
            } else if ((addr & 0xff) == RTC_PORT_DATA) {
                rtc_write(d);
            }
#endif
            goto passive_logged;

        default:
            g_state.glitch++;
            wait_idle();
            continue;
        }

    drive:
        // Put the byte on D0-D7 and enable the outputs. The bus is only
        // driven while MEMR#/IOR# is low for an access that is ours.
        sio_hw->gpio_clr = (~d) & DATA_MASK;
        sio_hw->gpio_set = d & DATA_MASK;
        sio_hw->gpio_oe_set = DATA_MASK;
        wait_idle();
        sio_hw->gpio_oe_clr = DATA_MASK;
        g_state.count[ev]++;
        log_event(ev, addr, d);
#if KZ80_MSX2_MEM
        // CPU reset: opcode fetches from 0000h then 0001h in slot 0
        // (DI; JP ...). Handled after the cycle; the next access (the JP
        // operand at 0002h) starts about 1us later, so slot3_reset() must
        // stay a few dozen instructions.
        if (ev == EV_ROMRD && addr == 1 && prev == (EV_ROMRD << 16)) {
            slot3_reset();
#if KZ80_V9938
            g_v9938.reset_req = true;   // the VDP is reset with the CPU
#endif
        }
        prev = (ev << 16) | addr;
#endif
        continue;

    passive:
        // Someone else's access (cartridge, PPI, PSG, original boards...):
        // just watch it go by. For the log, take the data seen last before
        // the strobe ended (valid for reads as well).
        d = wait_idle_last(g) & DATA_MASK;
        g_state.count[ev]++;
        log_event(ev, addr, d);
#if KZ80_MSX2_MEM
        prev = (ev << 16) | addr;
#endif
        continue;

    passive_logged:
        wait_idle();
        g_state.count[ev]++;
        log_event(ev, addr, d);
#if KZ80_MSX2_MEM
        prev = (ev << 16) | addr;
#endif
    }
}
