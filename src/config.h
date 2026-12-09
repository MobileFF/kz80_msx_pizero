/*
 * KZ80 MSX VDP + memory replacement for Waveshare RP2350-PiZero
 * Pin assignment and bus constants.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef KZ80_CONFIG_H
#define KZ80_CONFIG_H

#include <stdint.h>

// ---------------------------------------------------------------------------
// 40-pin header (GPIO0-27) <-> SBC8080 bus.  See doc/hardware.md.
//
//   GPIO0-7   : D0-D7   (bidirectional, driven only while a read we answer
//                        is in progress)
//   GPIO8-23  : A0-A15  (input)
//   GPIO24-26 : access code from the 74HC148 (input, see EV_* below)
//   GPIO27    : INT     (output, through a 74HCT125 to bus pin 23)
//
// One read of SIO GPIO_IN gives data, address and access code at once.
// ---------------------------------------------------------------------------
#define PIN_D0          0
#define PIN_A0          8
#define PIN_EV0         24
#define PIN_INT         27

#define NUM_BUS_PINS    27              // GPIO0-26 are bus inputs
#define DATA_MASK       0x000000ffu
#define EV_SHIFT        PIN_EV0
#define EV_FIELD(g)     (((g) >> EV_SHIFT) & 7u)
#define ADDR_FIELD(g)   (((g) >> PIN_A0) & 0xffffu)

// 74HC148 output code (A2 A1 A0). Inputs are active low, outputs are the
// complement of the active input number. I0, I6, I7 are tied high so that
// "111" unambiguously means "no access".
enum {
    EV_RAMWR = 2,   // I5: SLT3# | MEMW#
    EV_IOW   = 3,   // I4: IOW#
    EV_RAMRD = 4,   // I3: SLT3# | MEMR#
    EV_ROMRD = 5,   // I2: SLT0# | A15 | MEMR#
    EV_IOR   = 6,   // I1: IOR#
    EV_IDLE  = 7,
};

// VDP I/O ports: like the original KZ80-TMS9918A board, A1 and A2 are not
// decoded, so $98-$9F all hit the VDP. A0 selects data (0) / control (1).
// The V9938 uses A0-A1: 98h data, 99h control, 9Ah palette, 9Bh indirect
// register (9Ch-9Fh mirror them).
#define VDP_PORT_MATCH(port)  (((port) & 0xf8u) == 0x98u)

// HDMI (onboard mini-HDMI, PIO DVI). From the RP2350-PiZero schematic:
//   GPIO32/33 = D2 P/N, GPIO34/35 = D1, GPIO36/37 = D0, GPIO38/39 = CLK
#define DVI_PIN_D0      36
#define DVI_PIN_D1      34
#define DVI_PIN_D2      32
#define DVI_PIN_CLK     38

// 640x480p60 needs a 252 MHz bit clock == system clock.
#define KZ80_SYS_CLK_KHZ     252000

// Stage selected at build time (CMake KZ80_STAGE). 3 is the release build;
// 4 and 5 replace KZ80-MSXMEM and are kept as debug options.
//   2 = monitor only (nothing is driven on the bus, HDMI shows colour bars)
//   3 = VDP           (remove the KZ80-TMS9918A board)
//   4 = VDP + ROM     (also remove the 28C256 from KZ80-MSXMEM)
//   5 = VDP + ROM + RAM (remove KZ80-MSXMEM)
//   6 = VDP + MSX2 memory map + clock chip (remove KZ80-MSXMEM): slot 0
//       MAIN ROM, expanded slot 3 (3-0 mapper RAM, 3-1 SUB ROM), RP5C01 at
//       I/O B4h/B5h. Prototype of the planned MSX2 memory board; see msx2.h.
//   7 = stage 6 + V9938 VDP instead of the TMS9918A (see v9938.h)
#ifndef KZ80_STAGE
#define KZ80_STAGE 3
#endif

#define KZ80_MSX2_MEM   (KZ80_STAGE >= 6)
#define KZ80_V9938      (KZ80_STAGE >= 7)

#ifndef KZ80_INT_ACTIVE_LOW
#define KZ80_INT_ACTIVE_LOW 0           // SBC8080 bus INT is active high
#endif

#endif
