# -*- coding: utf-8 -*-
"""OPNA ADPCM-A rhythm (native fmgen rhythm ROM)."""
from __future__ import annotations

from necopn_base import DRUM_MAP, VELOCITY_TABLE


class Rhythm:
    def __init__(self, core, atten_db: float = 0.0):
        self.core = core
        self.atten_db = float(atten_db)
        self.loaded = bool(getattr(core, "rhythm_loaded", False))
        self.triggers = 0

    def note_on(self, note: int, velocity: int = 100) -> None:
        inst = DRUM_MAP.get(note, 0x7F)
        if inst == 0x7F:
            return
        level = VELOCITY_TABLE[velocity & 0x7F] >> 2
        if self.atten_db:
            level = max(0, min(0x1F, int(round(level * 10 ** (-self.atten_db / 20.0)))))
        self.core.write(0, 0x18 + inst, 0xC0 | (level & 0x1F))
        self.core.write(0, 0x10, 1 << (inst & 7))
        self.triggers += 1
