#!/usr/bin/env python3
"""
Type a text file (a BASIC program) into the MSX through the PiZero's USB
console (command B, stage 6 and later). The text goes into the BIOS
keyboard buffer as if typed, so the MSX must be waiting for input (the
BASIC "Ok" prompt) and nobody should type on its keyboard meanwhile.

  tools/send_basic.py basic/vdp_cmd_test.bas            # NEW first, then the file
  tools/send_basic.py --run basic/vdp_cmd_test.bas      # ... and RUN
  tools/send_basic.py --no-new --port /dev/ttyACM0 file.bas
  tools/send_basic.py --char-delay 0.03 --line-delay 0.5 file.bas   # slower

The text is sent slowly (by default 20 ms per character, 300 ms after
each line): MSX BASIC can lose keys typed ahead while it stores a line.

Only standard library (Linux/macOS termios). Close other programs that
have the port open (screen, minicom ...) first.

SPDX-License-Identifier: MIT
"""
import argparse
import os
import sys
import termios
import time
import tty


def read_until(fd, marks, timeout):
    end = time.time() + timeout
    out = b''
    while time.time() < end:
        try:
            b = os.read(fd, 4096)
        except BlockingIOError:
            b = b''
        if b:
            out += b
            for m in marks:
                if m in out:
                    return out
        else:
            time.sleep(0.02)
    return out


def write_all(fd, data):
    while data:
        try:
            n = os.write(fd, data)
            data = data[n:]
        except BlockingIOError:
            time.sleep(0.01)        # the PiZero takes text only as the MSX reads it


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('file')
    ap.add_argument('--port', default='/dev/ttyACM0')
    ap.add_argument('--run', action='store_true', help='type RUN at the end')
    ap.add_argument('--no-new', action='store_true', help='do not type NEW first')
    ap.add_argument('--char-delay', type=float, default=0.02,
                    help='seconds after each character (default 0.02)')
    ap.add_argument('--line-delay', type=float, default=0.3,
                    help='seconds after each line (default 0.3)')
    a = ap.parse_args()

    text = open(a.file, 'rb').read().replace(b'\r\n', b'\n')
    if b'\x1a' in text:                     # old MSX files end with Ctrl-Z
        text = text[:text.index(b'\x1a')]
    if not text.endswith(b'\n'):
        text += b'\n'
    if not a.no_new:
        text = b'NEW\n' + text
    if a.run:
        text += b'RUN\n'

    fd = os.open(a.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        tty.setraw(fd)
        termios.tcflush(fd, termios.TCIOFLUSH)
        # The console ignores input for 0.5 s after the port opens.
        time.sleep(0.8)
        read_until(fd, [], 0.2)
        os.write(fd, b'B')
        r = read_until(fd, [b'end with Ctrl-Z', b'not slot 3-0'], 3)
        if b'end with Ctrl-Z' not in r:
            sys.exit('no answer to B (stage 6 or later firmware? MSX at the Ok prompt?)\n' +
                     r.decode(errors='replace'))
        t0 = time.time()
        lines = text.split(b'\n')[:-1]
        for n, line in enumerate(lines, 1):
            for ch in line + b'\n':
                write_all(fd, bytes([ch]))
                termios.tcdrain(fd)
                time.sleep(a.char_delay)
            time.sleep(a.line_delay)
            print('\r%d/%d lines' % (n, len(lines)), end='', flush=True)
        print()
        write_all(fd, b'\x1a')
        r = read_until(fd, [b'typed,'], 30)
        line = [l for l in r.decode(errors='replace').splitlines() if 'typed' in l]
        print(line[-1].strip() if line else 'no end message from the PiZero',
              '(%.1f s)' % (time.time() - t0))
    finally:
        os.close(fd)


if __name__ == '__main__':
    main()
