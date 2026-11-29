#!/bin/bash
# Build the firmware.
#
#   ./build.sh [stage] [rom]
#
#   stage : 2 = monitor only (default), 3 = VDP, 4 = VDP+ROM, 5 = VDP+ROM+RAM
#   rom   : 32KB MSX BIOS+BASIC image (needed for stage 4/5)
#
# Needs PICO_SDK_PATH (Pico SDK 2.1.0 or later) and arm-none-eabi-gcc.
# Output: firmware/kz80_msx_pizero_stage<N>.uf2
set -euo pipefail

STAGE=${1:-2}
ROM=${2:-}
HERE=$(cd "$(dirname "$0")" && pwd)
BUILD="$HERE/build/stage$STAGE"

if [ -z "${PICO_SDK_PATH:-}" ]; then
    echo "PICO_SDK_PATH is not set" >&2
    exit 1
fi
if [ "$STAGE" -ge 4 ] && [ -z "$ROM" ]; then
    echo "stage $STAGE needs a ROM image: ./build.sh $STAGE path/to/msx.rom" >&2
    exit 1
fi

ROM_ARG=()
if [ -n "$ROM" ]; then
    ROM_ARG=(-DKZ80_ROM_FILE="$(cd "$(dirname "$ROM")" && pwd)/$(basename "$ROM")")
fi

cmake -S "$HERE" -B "$BUILD" -G Ninja -DCMAKE_BUILD_TYPE=Release \
      -DKZ80_STAGE="$STAGE" "${ROM_ARG[@]}"
cmake --build "$BUILD"

mkdir -p "$HERE/firmware"
cp "$BUILD/kz80_msx_pizero.uf2" "$HERE/firmware/kz80_msx_pizero_stage$STAGE.uf2"
echo "-> firmware/kz80_msx_pizero_stage$STAGE.uf2"
