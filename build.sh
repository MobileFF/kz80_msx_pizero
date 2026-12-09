#!/bin/bash
# Build the firmware.
#
#   ./build.sh [stage] [rom] [subrom]
#
#   stage : 3 = VDP (default, the release build), 2 = monitor only,
#           4 = VDP+ROM, 5 = VDP+ROM+RAM (debug options replacing KZ80-MSXMEM),
#           6 = VDP+MSX2 memory map (expanded slot 3, mapper, clock chip),
#           7 = stage 6 with the V9938 VDP
#   rom   : 32KB MSX BIOS+BASIC image (needed for stage 4-7)
#   subrom: 16KB/32KB MSX2 SUB ROM image for slot 3-1 (stage 6/7, optional)
#
# Needs PICO_SDK_PATH (Pico SDK 2.1.0 or later) and arm-none-eabi-gcc.
# Output: firmware/kz80_msx_pizero_stage<N>.uf2
set -euo pipefail

STAGE=${1:-3}
ROM=${2:-}
SUBROM=${3:-}
HERE=$(cd "$(dirname "$0")" && pwd)
BUILD="$HERE/build/stage$STAGE"

if [ -z "${PICO_SDK_PATH:-}" ]; then
    echo "PICO_SDK_PATH is not set" >&2
    exit 1
fi
abspath() { echo "$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; }
if [ "$STAGE" -ge 4 ] && [ -z "$ROM" ]; then
    echo "stage $STAGE needs a ROM image: ./build.sh $STAGE path/to/msx.rom" >&2
    exit 1
fi

ROM_ARG=()
if [ -n "$ROM" ]; then
    ROM_ARG=(-DKZ80_ROM_FILE="$(abspath "$ROM")")
fi
# Always pass the SUB ROM, so an empty value clears a cached one.
ROM_ARG+=(-DKZ80_SUBROM_FILE="${SUBROM:+$(abspath "$SUBROM")}")

cmake -S "$HERE" -B "$BUILD" -G Ninja -DCMAKE_BUILD_TYPE=Release \
      -DKZ80_STAGE="$STAGE" "${ROM_ARG[@]}"
cmake --build "$BUILD"

mkdir -p "$HERE/firmware"
cp "$BUILD/kz80_msx_pizero.uf2" "$HERE/firmware/kz80_msx_pizero_stage$STAGE.uf2"
echo "-> firmware/kz80_msx_pizero_stage$STAGE.uf2"
