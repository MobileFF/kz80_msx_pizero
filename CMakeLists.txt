cmake_minimum_required(VERSION 3.13)

# Waveshare RP2350-PiZero (RP2350B). Board header lives in ./boards.
set(PICO_BOARD_HEADER_DIRS ${CMAKE_CURRENT_LIST_DIR}/boards)
set(PICO_BOARD kz80_rp2350_pizero CACHE STRING "Board type")
set(PICO_PLATFORM rp2350-arm-s CACHE STRING "Platform")

include(pico_sdk_import.cmake)

project(kz80_msx_pizero C CXX ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)

pico_sdk_init()

# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------
set(KZ80_STAGE 3 CACHE STRING
    "Stage: 3=VDP (release), 2=monitor only, 4=VDP+ROM, 5=VDP+ROM+RAM (debug), 6=VDP+MSX2 memory map, 7=6 with V9938")
set(KZ80_ROM_FILE "" CACHE FILEPATH
    "32KB MSX BIOS+BASIC image for slot 0 (empty = no ROM in this build)")
set(KZ80_SUBROM_FILE "" CACHE FILEPATH
    "Stage 6/7: 16KB or 32KB MSX2 SUB ROM image for slot 3-1 (empty = 3-1 is empty)")
set(KZ80_MAPPER_KB 128 CACHE STRING
    "Stage 6/7: memory mapper RAM in slot 3-0, KB (64, 128 or 256)")
option(KZ80_INT_ACTIVE_LOW "Drive INT active low instead of active high" OFF)

# ROM image -> rom_data.S (incbin). Empty ROM if no file is given.
set(KZ80_ROM_ASM ${CMAKE_CURRENT_BINARY_DIR}/rom_data.S)
if(KZ80_ROM_FILE)
    get_filename_component(KZ80_ROM_ABS ${KZ80_ROM_FILE} ABSOLUTE)
    if(NOT EXISTS ${KZ80_ROM_ABS})
        message(FATAL_ERROR "KZ80_ROM_FILE not found: ${KZ80_ROM_ABS}")
    endif()
    file(SIZE ${KZ80_ROM_ABS} KZ80_ROM_SIZE)
    if(NOT KZ80_ROM_SIZE EQUAL 32768)
        message(FATAL_ERROR "KZ80_ROM_FILE must be exactly 32768 bytes (got ${KZ80_ROM_SIZE})")
    endif()
    set(KZ80_ROM_INCBIN ".incbin \"${KZ80_ROM_ABS}\"")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${KZ80_ROM_ABS})
    message(STATUS "KZ80: ROM image ${KZ80_ROM_ABS}")
else()
    set(KZ80_ROM_INCBIN "")
    message(STATUS "KZ80: no ROM image (set -DKZ80_ROM_FILE=... for stage 4/5)")
endif()

# SUB ROM (stage 6)
if(KZ80_SUBROM_FILE)
    if(KZ80_STAGE LESS 6)
        message(FATAL_ERROR "KZ80_SUBROM_FILE needs KZ80_STAGE 6 or 7")
    endif()
    get_filename_component(KZ80_SUBROM_ABS ${KZ80_SUBROM_FILE} ABSOLUTE)
    if(NOT EXISTS ${KZ80_SUBROM_ABS})
        message(FATAL_ERROR "KZ80_SUBROM_FILE not found: ${KZ80_SUBROM_ABS}")
    endif()
    file(SIZE ${KZ80_SUBROM_ABS} KZ80_SUBROM_SIZE)
    if(NOT (KZ80_SUBROM_SIZE EQUAL 16384 OR KZ80_SUBROM_SIZE EQUAL 32768))
        message(FATAL_ERROR "KZ80_SUBROM_FILE must be 16384 or 32768 bytes (got ${KZ80_SUBROM_SIZE})")
    endif()
    set(KZ80_SUBROM_INCBIN ".incbin \"${KZ80_SUBROM_ABS}\"")
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${KZ80_SUBROM_ABS})
    message(STATUS "KZ80: SUB ROM image ${KZ80_SUBROM_ABS}")
else()
    set(KZ80_SUBROM_INCBIN "")
endif()
if(NOT KZ80_MAPPER_KB MATCHES "^(64|128|256)$")
    message(FATAL_ERROR "KZ80_MAPPER_KB must be 64, 128 or 256 (got ${KZ80_MAPPER_KB})")
endif()
configure_file(${CMAKE_CURRENT_LIST_DIR}/src/rom_data.S.in ${KZ80_ROM_ASM} @ONLY)
message(STATUS "KZ80: stage ${KZ80_STAGE}")

# ---------------------------------------------------------------------------
# Firmware
# ---------------------------------------------------------------------------
set(LIBDVI ${CMAKE_CURRENT_LIST_DIR}/lib/libdvi)
set(VREMU  ${CMAKE_CURRENT_LIST_DIR}/lib/vrEmuTms9918)

add_executable(kz80_msx_pizero
    src/main.c
    src/bus.c
    src/video.c
    src/console.c
    src/msx2.c
    src/v9938.c
    src/v9938_cmd.c
    src/usb_descriptors.c
    ${KZ80_ROM_ASM}
    ${VREMU}/vrEmuTms9918.c
    ${LIBDVI}/dvi.c
    ${LIBDVI}/dvi_serialiser.c
    ${LIBDVI}/dvi_timing.c
    ${LIBDVI}/tmds_encode.c
    ${LIBDVI}/tmds_encode.S
)

pico_generate_pio_header(kz80_msx_pizero ${LIBDVI}/dvi_serialiser.pio)
pico_generate_pio_header(kz80_msx_pizero ${LIBDVI}/tmds_encode_1bpp.pio)

target_include_directories(kz80_msx_pizero PRIVATE
    ${CMAKE_CURRENT_LIST_DIR}/src
    ${LIBDVI}
    ${VREMU}
)

target_compile_definitions(kz80_msx_pizero PRIVATE
    KZ80_STAGE=${KZ80_STAGE}
    KZ80_MAPPER_KB=${KZ80_MAPPER_KB}
    KZ80_INT_ACTIVE_LOW=$<BOOL:${KZ80_INT_ACTIVE_LOW}>
    PICO_BUILD=1
    # libdvi
    DVI_VERTICAL_REPEAT=2
    DVI_N_TMDS_BUFFERS=4
    DVI_SYMBOLS_PER_WORD=2
    # core1 runs snprintf in the console
    PICO_CORE1_STACK_SIZE=0x1000
    # no stdio at all (GPIO0/1 belong to the bus, USB is our own CDC)
    PICO_STDIO_ENABLE_CRLF_SUPPORT=0
)

target_compile_options(kz80_msx_pizero PRIVATE -Wall -O2)

target_link_libraries(kz80_msx_pizero
    pico_stdlib
    pico_multicore
    pico_unique_id
    hardware_dma
    hardware_interp
    hardware_pio
    hardware_pwm
    hardware_vreg
    hardware_clocks
    tinyusb_device
)

pico_enable_stdio_uart(kz80_msx_pizero 0)
pico_enable_stdio_usb(kz80_msx_pizero 0)

# Everything runs from SRAM: no flash cache misses in the bus loop or in
# the VDP code called from it.
pico_set_binary_type(kz80_msx_pizero copy_to_ram)

pico_add_extra_outputs(kz80_msx_pizero)
