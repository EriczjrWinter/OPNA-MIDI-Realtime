# -*- coding: utf-8 -*-
"""6 FM voices on two OPNA chips (slot 0-2 = chip0, 3-5 = chip1).

No software LFO: pitch/TL are only written on note-on, velocity, bend and
bank gain. The NECOPN software-LFO code is intentionally not used here; it is
fragile on the generic WOPN path.
"""
from __future__ import annotations

from typing import List, Optional

from necopn_base import (
    BEND_DELTA, FNUM_SEMITONE, OPMASK, SLOT_OFFSET, VELOCITY_TABLE, Voice,
)


class Fm6:
    def __init__(self, core):
        self.core = core
        self.voices: List[Optional[Voice]] = [None] * 6
        self.tl: List[Optional[tuple]] = [None] * 6

    def _w(self, slot: int, reg: int, val: int) -> None:
        self.core.write((slot // 3) & 1, reg & 0xFF, val & 0xFF)

    def load_voice(self, slot: int, voice: Voice) -> None:
        chip = slot % 3
        self._w(slot, 0xB0 + chip, voice.head & 0xFF)
        for i in range(4):
            s = SLOT_OFFSET[i]
            self._w(slot, 0x50 + s + chip,
                    ((voice.ks[i] & 3) << 6) | (voice.ar[i] & 0x1F))
        for i in range(4):
            s = SLOT_OFFSET[i]
            self._w(slot, 0x60 + s + chip, voice.dr[i] & 0x7F)
        for i in range(4):
            s = SLOT_OFFSET[i]
            self._w(slot, 0x70 + s + chip, voice.sr[i] & 0x1F)
        for i in range(4):
            s = SLOT_OFFSET[i]
            self._w(slot, 0x80 + s + chip,
                    ((voice.sl[i] & 0x0F) << 4) | (voice.rr[i] & 0x0F))
        # WOPN SSG-EG (0x90). NECOPN's fixed bank does not go through Fm6.
        if len(voice.raw) >= 69:
            for i in range(4):
                self._w(slot, 0x90 + SLOT_OFFSET[i] + chip,
                        voice.raw[37 + i * 7 + 6] & 0x0F)
        for i in range(4):
            s = SLOT_OFFSET[i]
            self._w(slot, 0x30 + s + chip,
                    ((voice.dt[i] & 7) << 4) | (voice.ml[i] & 0x0F))
        self.voices[slot] = voice
        self.tl[slot] = None

    def set_velocity(self, slot: int, level: int, gain_db: float = 0.0) -> None:
        voice = self.voices[slot]
        if voice is None:
            return
        alg = voice.head & 7
        # TL step is 0.75 dB; positive gain means less attenuation.
        atten = 0x7F - (level & 0x7F) - int(round(gain_db / 0.75))
        atten = max(0, min(0x7F, atten))
        vals = []
        chip = slot % 3
        for i in range(4):
            v = ((OPMASK[alg][i] & atten) + voice.tl[i]) & 0x7F
            vals.append(v)
            self._w(slot, 0x40 + SLOT_OFFSET[i] + chip, v)
        self.tl[slot] = tuple(vals)

    def set_pitch(self, slot: int, note: int, bend255: int = 0) -> None:
        note &= 0xFF
        bend255 &= 0xFF
        st = note % 12
        blk = note // 12
        fnum = FNUM_SEMITONE[st] + (BEND_DELTA[st] * bend255) // 0xFF
        word = (fnum & 0x7FF) | ((blk & 7) << 11)
        chip = slot % 3
        self._w(slot, 0xA4 + chip, (word >> 8) & 0xFF)
        self._w(slot, 0xA0 + chip, word & 0xFF)

    def key_on(self, slot: int, note: int = 0) -> None:
        voice = self.voices[slot]
        mask = voice.slotmask if voice is not None else 0x0F
        chip = slot % 3
        self._w(slot, 0x28, ((mask & 0x0F) << 4) | (chip & 7))

    def key_off(self, slot: int) -> None:
        chip = slot % 3
        self._w(slot, 0x28, chip & 7)
