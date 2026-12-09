/*
 * KZ80 MSX: TMS9918A VDP + 32KB ROM + 64KB RAM on one Waveshare
 * RP2350-PiZero, connected to the SBC8080 bus of a KZ80-CPUB.
 *
 *   core0 : bus responder (src/bus.c), interrupts off, polling GPIO
 *   core1 : VDP rendering + HDMI (src/video.c), USB console (src/console.c)
 *
 * SPDX-License-Identifier: MIT
 */
#include "pico/stdlib.h"
#include "pico/multicore.h"
#include "hardware/clocks.h"
#include "hardware/vreg.h"

#include "config.h"
#include "shared.h"
#include "msx2.h"
#if KZ80_V9938
#include "v9938.h"
#endif

kz80_state_t g_state;
VrEmuTms9918 *g_vdp;

int main(void) {
    // 252 MHz for 640x480p60 DVI (bit clock == system clock).
    vreg_set_voltage(VREG_VOLTAGE_1_20);
    sleep_ms(10);
    set_sys_clock_khz(KZ80_SYS_CLK_KHZ, true);

    // Bus pins first, so we are a quiet input on the bus as early as possible.
    bus_init_pins();

    g_state.vdp_en = KZ80_STAGE >= 3;
    g_state.rom_en = KZ80_STAGE >= 4 && rom_size() > 0;
    g_state.ram_en = KZ80_STAGE >= 5;
    g_state.log_mode = LOG_OFF;

    int_init();
#if KZ80_V9938
    v9938_init();
#else
    g_vdp = vrEmuTms9918New();
#endif
#if KZ80_MSX2_MEM
    slot3_init();
    rtc_init();
#endif

    multicore_launch_core1(core1_main);
    (void)multicore_fifo_pop_blocking();   // wait until HDMI is running

    bus_run();                             // never returns
}
