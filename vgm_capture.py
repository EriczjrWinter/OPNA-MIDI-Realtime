# -*- coding: utf-8 -*-
"""Capture the player's YM2608 register writes as a single-OPNA VGM.

NECOPN/IBGM use two logical 3-channel instances (port 0/1). For a normal
single-YM2608 VGM they are folded into port 0 (`0x56`) and port 1 (`0x57`)
of one chip. No second-chip commands (0xA6/0xA7) are emitted.
"""
from __future__ import annotations

from vgm_writer import VgmWriter


class VgmCaptureCore:
    """ChipCore-compatible tee: audio goes to the real core, writes to VGM."""

    def __init__(self, core, path, clock: int = 8_000_000):
        self.core = core
        self.writer = VgmWriter(path, clock=clock)
        self.time = 0.0
        self._finished = False

    # -- capture timestamp -------------------------------------------------
    def set_capture_time(self, seconds: float) -> None:
        self.time = float(seconds)

    # -- ChipCore ----------------------------------------------------------
    def write(self, port: int, reg: int, val: int) -> None:
        self.core.write(port, reg, val)
        self.writer.write(self.time, port, reg, val)

    def read(self, port: int, reg: int) -> int:
        return self.core.read(port, reg)

    def sample_rate(self) -> int:
        return self.core.sample_rate()

    def generate_into(self, n: int, buf) -> None:
        self.core.generate_into(n, buf)

    def close(self) -> None:
        self.finish()
        self.core.close()

    def finish(self, end_seconds: float | None = None) -> None:
        if self._finished:
            return
        if end_seconds is not None:
            self.writer.wait_to(end_seconds)
        self.writer.finish()
        self._finished = True

    def __getattr__(self, name):
        return getattr(self.core, name)
