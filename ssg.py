# -*- coding: utf-8 -*-
"""3-channel SSG layer (MID2VGM-style envelopes)."""
from __future__ import annotations

import math

from necopn_base import TICK_HZ, VELOCITY_TABLE
from ssg_env import SSG_ENV

PSG_TICK = 512.0 / 44100.0

# GBGM ch9: 15 SSG drums on SSG channel A.
# 8 bytes = tone_lo, tone_hi, noise, mixer, vol, env_lo, env_hi, shape.
GBGM_DRUM = {
    35: (176, 7, 30, 128, 16, 232, 3, 0),
    36: (31, 8, 26, 136, 16, 232, 3, 0),
    37: (94, 0, 0, 128, 16, 188, 2, 9),
    38: (225, 1, 11, 128, 16, 208, 7, 0),
    40: (144, 1, 18, 129, 16, 8, 7, 0),
    41: (176, 4, 11, 136, 16, 208, 7, 0),
    42: (19, 0, 0, 128, 16, 176, 4, 0),
    43: (188, 2, 11, 136, 16, 208, 7, 0),
    44: (24, 0, 0, 128, 16, 176, 4, 0),
    45: (38, 2, 0, 136, 16, 220, 5, 0),
    46: (18, 0, 0, 128, 16, 184, 11, 0),
    47: (224, 1, 0, 136, 16, 220, 5, 0),
    48: (164, 1, 0, 136, 16, 220, 5, 0),
    49: (221, 1, 0, 136, 0, 16, 39, 0),
    50: (94, 1, 0, 136, 16, 220, 5, 0),
}

# IBGM ch9: 5 SSG drums, 3 slots, VOL=0x10 on the current slot only.
# mixer is active-low: 0x88 = tone A on/noise A off; 0x80 = tone+noise.
IBGM_DRUM = {
    35: dict(tone=(128, 11), noise=12, mixer=0x88, vol=0x10, env=(243, 6), shape=0),
    36: dict(tone=(52, 11), noise=20, mixer=0x88, vol=0x10, env=(192, 3), shape=0),
    37: dict(tone=(94, 0), noise=2, mixer=0x80, vol=0x10, env=(208, 7), shape=0),
    38: dict(tone=(32, 1), noise=4, mixer=0x80, vol=0x10, env=(82, 8), shape=0),
    40: dict(tone=(78, 12), noise=12, mixer=0x80, vol=0x10, env=(159, 7), shape=0),
}


class SsgState:
    __slots__ = ("level", "target", "state", "env", "d1", "d2", "note", "drum_decay")

    def __init__(self):
        self.level = 0.0
        self.target = 0.0
        self.state = "idle"
        self.env = (14, 0x4D, 0x30, 15)
        self.d1 = 0
        self.d2 = 0
        self.note = 0.0
        self.drum_decay = 0.0


class Ssg3:
    def __init__(self, core, atten_db: float = 2.0, chip: int = 0,
                 drum_atten_db: float = 0.0):
        self.core = core
        self.chip = chip
        self.atten_db = float(atten_db)
        self.drum_atten_db = float(drum_atten_db)
        self.states = [SsgState() for _ in range(3)]
        self.drum_slots = [[0, 0.0, 0] for _ in range(3)]  # note, busy_until, serial
        self.accum = 0.0
        self._tp = []
        for note in range(128):
            f = 440.0 * 2 ** ((note - 69) / 12.0)
            self._tp.append(int(round(2_000_000 / (16.0 * f))))

    def _w(self, reg: int, val: int) -> None:
        self.core.write(self.chip, reg & 0xFF, val & 0xFF)

    def _note(self, note: int) -> int:
        n = note
        while n < 128 and self._tp[n] > 0xFFF:
            n += 12
        return max(0, min(127, n))

    def _volume(self, velocity: int) -> float:
        lin = 15.0 * (VELOCITY_TABLE[velocity & 0x7F] & 0x7F) / 127.0
        lin *= 10 ** (-self.atten_db / 20.0)
        return max(0.0, min(15.0, lin))

    def _write_pitch(self, gch: int, note: float) -> None:
        # YM2608 SSG: f = SSG_clock / (16 * TP), SSG_clock = 8 MHz / 4.
        # TP = 0 behaves as 4096, same convention as PCEPSG's F == 0.
        n = note
        while n < 128:
            f = 440.0 * 2 ** ((n - 69) / 12.0)
            tp = int(round(2_000_000 / (16.0 * f)))
            if tp <= 0xFFF:
                break
            n += 12
        tp = 0 if tp >= 4096 else max(1, tp)
        self._w(gch * 2, tp & 0xFF)
        self._w(gch * 2 + 1, (tp >> 8) & 0x0F)

    def _reg_vol(self, st: SsgState) -> int:
        return max(0, min(15, int(round(st.target * st.level / 15.0))))

    def _update_mixer(self) -> None:
        mask = 0
        for i, st in enumerate(self.states):
            if st.state != "idle":
                mask |= 1 << i
        self._w(0x07, 0x38 | ((~mask) & 0x07))

    def note_on(self, gch: int, note: int, velocity: int, program: int = 0) -> None:
        n = self._note(note)
        st = self.states[gch]
        env = SSG_ENV[program & 0x7F]
        st.env = env
        st.target = self._volume(velocity)
        st.level = float(env[0])
        st.state = "attack" if st.level < env[3] else "decay1"
        st.d1 = 0
        st.d2 = 0
        st.note = float(n)
        self._write_pitch(gch, float(n))
        self._w(0x08 + gch, self._reg_vol(st))
        self._update_mixer()

    def note_off(self, gch: int) -> None:
        st = self.states[gch]
        if st.state not in ("idle", "drum"):
            st.state = "decay2"
            st.d2 = 0

    def gbgm_drum(self, note: int) -> None:
        """GBGM ch9 → SSG channel A drum (software envelope, gainable)."""
        e = GBGM_DRUM.get(note)
        if e is None:
            return
        lo, hi, noise, mixer, vol, env_lo, env_hi, _shape = e
        self._w(0x00, lo & 0xFF)
        self._w(0x01, hi & 0x0F)
        self._w(0x06, noise & 0x1F)
        self._w(0x07, mixer & 0xFF)
        self._start_drum(0, self._drum_vol(vol, (env_lo, env_hi)),
                         (env_lo, env_hi))

    def _drum_vol(self, vol: int, env) -> int:
        base = 15.0 if (vol & 0x10) else float(vol & 0x0F)
        base *= 10 ** (-self.drum_atten_db / 20.0)
        return max(0, min(15, int(round(base))))

    def _start_drum(self, gch: int, vol: int, env) -> None:
        period = (env[0] & 0xFF) | ((env[1] & 0xFF) << 8)
        dur = max(0.06, min(0.45, 0.06 + (period / 65535.0) * 0.39))
        st = self.states[gch]
        st.state = "drum"
        st.level = float(vol)
        st.target = 0.0
        st.drum_decay = 15.0 / max(1.0, dur / PSG_TICK)
        self._w(0x0B, 0x00)
        self._w(0x0C, 0x00)
        self._w(0x0D, 0x00)
        self._w(0x08 + gch, vol & 0x0F)

    def set_pitch(self, gch: int, note_float: float) -> None:
        self._write_pitch(gch, note_float)

    def ibgm_drum(self, note: int, now: float) -> None:
        """IBGM ch9 → 3 SSG slots; VOL=0x10 only on the current slot."""
        e = IBGM_DRUM.get(note)
        if e is None:
            return
        free = [i for i, s in enumerate(self.drum_slots) if s[1] <= now]
        if free:
            idx = free[0]
        else:
            idx = min(range(3), key=lambda i: (self.drum_slots[i][1],
                                               self.drum_slots[i][2]))
        slot = self.drum_slots[idx]
        slot[0] = note
        slot[1] = now + 0.30
        slot[2] += 1
        lo, hi = e["tone"]
        self._w(0x00 + idx * 2, lo & 0xFF)
        self._w(0x01 + idx * 2, hi & 0x0F)
        self._w(0x06, e["noise"] & 0x1F)
        self._w(0x07, e["mixer"] & 0xFF)
        for i in range(3):
            self._w(0x08 + i, 0x00)
        self._start_drum(idx, self._drum_vol(e["vol"], e["env"]), e["env"])

    def tick(self) -> None:
        self.accum += 1.0 / TICK_HZ
        if self.accum < PSG_TICK:
            return
        self.accum -= PSG_TICK
        for gch, st in enumerate(self.states):
            if st.state == "drum":
                st.level = max(0.0, st.level - st.drum_decay)
                self._w(0x08 + gch, int(round(st.level)) & 0x0F)
                if st.level <= 0:
                    st.state = "idle"
                    self._w(0x08 + gch, 0x00)
                    self._update_mixer()
                continue
            if st.state == "idle":
                continue
            attack, d1, d2, param = st.env
            if st.state == "attack":
                st.level += 1
                if st.level >= param:
                    st.level = float(param)
                    st.state = "decay1"
                    st.d1 = 0
            elif st.state == "decay1":
                st.d1 += 1
                if st.d1 >= (d1 >> 4) + 1:
                    st.d1 = 0
                    st.level -= 1
                    sustain = d1 & 0x0F
                    if st.level <= sustain:
                        st.level = float(sustain)
                        st.state = "decay2"
                        st.d2 = 0
            elif st.state == "decay2":
                st.d2 += 1
                if st.d2 >= d2 + 1:
                    st.d2 = 0
                    st.level -= 1
                    if st.level <= 0:
                        st.level = 0.0
                        st.state = "idle"
                        self._update_mixer()
            self._w(0x08 + gch, self._reg_vol(st))
