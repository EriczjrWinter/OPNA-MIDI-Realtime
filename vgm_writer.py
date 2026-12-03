# -*- coding: utf-8 -*-
"""Minimal single-YM2608 (OPNA) VGM writer prototype.

The target is an ordinary one-chip OPNA VGM: NECOPN/IBGM's two 3-channel
instances are merged into port 0 + port 1 of one YM2608, not written as a
two-chip VGM. Not wired into the player yet.
"""
from __future__ import annotations

import struct
from pathlib import Path


class VgmWriter:
    HEADER_SIZE = 0x80
    DATA_OFFSET = 0x4C

    def __init__(self, path: str | Path, clock: int = 7_987_200,
                 rate: int = 44_100):
        self.path = Path(path)
        self.clock = int(clock)
        self.rate = int(rate)
        self.samples = 0
        self.data = bytearray()
        self.fh = open(self.path, "wb")
        self.fh.write(b"\x00" * self.HEADER_SIZE)

    def wait_to(self, seconds: float) -> None:
        target = max(0, int(round(seconds * self.rate)))
        n = target - self.samples
        if n <= 0:
            return
        self.samples = target
        while n:
            chunk = min(n, 0xFFFF)
            self.data += bytes((0x61, chunk & 0xFF, chunk >> 8))
            n -= chunk

    def write(self, t: float, port: int, reg: int, val: int) -> None:
        self.wait_to(t)
        if reg & 0x100:
            raise ValueError(f"extended register 0x{reg:03X} needs a VGM decision")
        # port 0 = one OPNA's first bank; port 1 = ch3-5 / second bank.
        # No 0xA6/0xA7: this is a single YM2608, not a second chip.
        cmd = 0x57 if (port & 1) else 0x56
        r = reg & 0xFF
        v = val & 0xFF
        if cmd == 0x57 and r == 0x28:
            # YM2608 key-on is a port-0 register with global channel
            # bits 0-6. A second 3-channel instance stores local ch0-2,
            # so move it to port 0 and add 4 to the low nibble.
            cmd = 0x56
            v = (v & 0xF0) | ((v & 0x0F) + 4)
        self.data += bytes((cmd, r, v))

    def finish(self) -> None:
        self.data += b"\x66"
        end = self.HEADER_SIZE + len(self.data)
        h = bytearray(self.HEADER_SIZE)
        h[0:4] = b"Vgm "
        struct.pack_into("<I", h, 0x04, end - 4)
        struct.pack_into("<I", h, 0x08, 0x160)
        struct.pack_into("<I", h, 0x18, self.samples)  # total samples
        struct.pack_into("<I", h, 0x24, 0)  # rate scaling, not sample rate
        struct.pack_into("<I", h, 0x34, self.DATA_OFFSET)
        struct.pack_into("<I", h, 0x48, self.clock)
        self.fh.seek(0)
        self.fh.write(h)
        self.fh.write(self.data)
        self.fh.close()


if __name__ == "__main__":
    out = Path(__file__).with_name("single_test.vgm")
    w = VgmWriter(out, clock=7_987_200)
    w.wait_to(0.0)
    w.write(0.0, 0, 0x28, 0xF0)      # port0: FM ch0 key-on
    w.write(0.0, 1, 0x28, 0xF1)      # port1: FM ch3 key-on
    w.write(0.0, 0, 0x11, 0x37)      # port0: RHY global volume
    w.write(0.0, 0, 0x18, 0x1F)      # port0: RHY level
    w.write(0.25, 0, 0x28, 0x00)
    w.write(0.25, 1, 0x28, 0x01)
    w.finish()
    print(out)
