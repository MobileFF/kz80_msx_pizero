/*
 * Board definition: Waveshare RP2350-PiZero (RP2350B, 16MB flash)
 * used as the KZ80 SBC8080-bus VDP + memory replacement.
 *
 * SPDX-License-Identifier: BSD-3-Clause
 */
#ifndef _BOARDS_KZ80_RP2350_PIZERO_H
#define _BOARDS_KZ80_RP2350_PIZERO_H

// pico_cmake_set PICO_PLATFORM=rp2350

#define KZ80_RP2350_PIZERO

// RP2350B (QFN-80, 48 GPIO)
#define PICO_RP2350A 0

// No user LED on GPIO (only a power LED). UART/I2C/SPI defaults are left
// undefined on purpose: GPIO0-27 are all used by the SBC8080 bus.

#define PICO_BOOT_STAGE2_CHOOSE_W25Q080 1

#ifndef PICO_FLASH_SPI_CLKDIV
#define PICO_FLASH_SPI_CLKDIV 2
#endif

// pico_cmake_set_default PICO_FLASH_SIZE_BYTES = (16 * 1024 * 1024)
#ifndef PICO_FLASH_SIZE_BYTES
#define PICO_FLASH_SIZE_BYTES (16 * 1024 * 1024)
#endif

// pico_cmake_set_default PICO_RP2350_A2_SUPPORTED = 1
#ifndef PICO_RP2350_A2_SUPPORTED
#define PICO_RP2350_A2_SUPPORTED 1
#endif

#endif
