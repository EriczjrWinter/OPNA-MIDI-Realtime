# -*- coding: utf-8 -*-
"""Mapping profiles: necopn / gm (phase 1), opn / ibgm / gbgm (later)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from bank import BankSet
from fixed_bank import FMOCTAVE, VOICES_DATA
from fm import Fm6
from gbgm_profile import GbgmProfile
from ibgm_profile import IbgmProfile
from necopn_base import BEND_RANGE_DEFAULT, TICK_HZ, VELOCITY_TABLE, Voice
from necopn_driver import NecopnSystem, Voice as NecopnVoice
from rhythm import Rhythm
from ssg import Ssg3


@dataclass
class Slot:
    midi_ch: int = 0
    note: int = 0
    active: bool = False
    velocity: int = 0
    tl: list = None
    alg: int = 0
    serial: int = 0
    voice: object = None
    note_offset: int = 0
    program: int = 0

    def __post_init__(self):
        if self.tl is None:
            self.tl = []


class BaseProfile:
    chip_mode = "opna"
    name = "base"

    def __init__(self, core, banks: BankSet, rhythm: Optional[Rhythm] = None,
                 ssg: Optional[Ssg3] = None, bend_range: int = BEND_RANGE_DEFAULT):
        self.core = core
        self.banks = banks
        self.rhythm = rhythm
        self.ssg = ssg
        self.fm = Fm6(core)
        self.bend_range = bend_range
        self.programs = [0] * 16
        self.bank_lsb = [0] * 16
        self.bank_msb = [0] * 16
        self.bend14 = [8192] * 16
        self.serial = 0
        self.time = 0.0
        self.drum_active = False
        self.drum_off_at = 0.0
        self.drum_slot = None

    def _drum(self, note: int, velocity: int) -> None:
        if self.rhythm is not None:
            self.rhythm.note_on(note, velocity)

    def _bend255(self, midi_ch: int):
        rng = self.bend_range
        step = 8191 // rng + 1
        base = step * rng - 8192
        total = base + self.bend14[midi_ch]
        return total // step, ((total % step) * 255) // step

    def note_on(self, midi_ch: int, note: int, velocity: int) -> None:
        raise NotImplementedError

    def note_off(self, midi_ch: int, note: int) -> None:
        raise NotImplementedError

    def program_change(self, midi_ch: int, program: int) -> None:
        midi_ch &= 0x0F
        program &= 0x7F
        self.programs[midi_ch] = program
        for i, s in enumerate(getattr(self, "slots", [])):
            if s.active and s.midi_ch == midi_ch:
                self.fm.key_off(i)
                s.active = False
                s.note = 0

    def control_change(self, midi_ch: int, cc: int, value: int) -> None:
        midi_ch &= 0x0F
        if cc == 0:
            self.bank_msb[midi_ch] = value & 0x7F
        elif cc == 32:
            self.bank_lsb[midi_ch] = value & 0x7F
        elif cc >= 123:
            for i, s in enumerate(getattr(self, "slots", [])):
                if s.active and s.midi_ch == midi_ch:
                    self.fm.key_off(i)
                    s.active = False
                    s.note = 0

    def pitch_bend(self, midi_ch: int, lsb: int, msb: int) -> None:
        midi_ch &= 0x0F
        bend14 = ((msb & 0x7F) << 7) | (lsb & 0x7F)
        self.bend14[midi_ch] = bend14
        for i, s in enumerate(getattr(self, "slots", [])):
            if not s.active or s.midi_ch != midi_ch:
                continue
            n2 = s.note + s.note_offset
            delta, bend255 = self._bend255(midi_ch)
            self.fm.set_pitch(i, (n2 + delta) & 0xFF, bend255)

    def tick(self) -> None:
        self.time += 1.0 / TICK_HZ
        if self.drum_active and self.time >= self.drum_off_at:
            if self.drum_slot is not None:
                self.fm.key_off(self.drum_slot)
            self.drum_active = False
        if self.ssg is not None:
            self.ssg.tick()


class ChipPort:
    """Adapt OPNA-RT's two-chip core to NecopnSystem's per-chip core."""

    def __init__(self, core, port: int):
        self.core = core
        self.port = port

    def write(self, port: int, reg: int, val: int) -> None:
        self.core.write(self.port, reg & 0xFF, val & 0xFF)

    def read(self, port: int, reg: int) -> int:
        return self.core.read(self.port, reg & 0xFF)

    def sample_rate(self) -> int:
        return self.core.sample_rate()


class NecopnProfile:
    """Full NECOPN.DRV behavior: NecopnSystem, fixed_bank, software LFO, RHY."""
    name = "necopn"
    chip_mode = "opna"

    def __init__(self, core, banks=None, rhythm=None, ssg=None, **kw):
        self.core = core
        self.banks = banks
        self.rhythm = rhythm
        self.ssg = ssg
        self.system = NecopnSystem(
            [ChipPort(core, 0), ChipPort(core, 1)],
            clock=8_000_000, lfo_enabled=False,
        )
        self.system.load_bank(
            [NecopnVoice.from_record(bytes(r)) for r in VOICES_DATA], FMOCTAVE)
        self.system.native_rhythm = bool(getattr(core, "rhythm_loaded", False))
        self.system.ssg = None
        self.system.ssg_drums = False
        self.system.pcm = None

    @property
    def time(self):
        return self.system.time

    @time.setter
    def time(self, value):
        self.system.time = value

    def note_on(self, midi_ch: int, note: int, velocity: int) -> None:
        self.system.note_on(midi_ch, note, velocity)

    def note_off(self, midi_ch: int, note: int) -> None:
        self.system.note_off(midi_ch, note)

    def control_change(self, midi_ch: int, cc: int, value: int) -> None:
        self.system.control_change(midi_ch, cc, value)

    def program_change(self, midi_ch: int, program: int) -> None:
        self.system.program_change(midi_ch, program)

    def pitch_bend(self, midi_ch: int, lsb: int, msb: int) -> None:
        self.system.pitch_bend(midi_ch, lsb, msb)

    def tick(self) -> None:
        self.system.tick()


class GmProfile(BaseProfile):
    """6 FM dynamic + bank select + native RHY or FM drum bank."""
    name = "gm"
    chip_mode = "opna"

    def __init__(self, *a, drum_engine: str = "rhy", **kw):
        super().__init__(*a, **kw)
        self.slots = [Slot() for _ in range(6)]
        self.drum_engine = drum_engine
        self.drum_slot = 5 if drum_engine == "fm" else None

    def _allocate(self, midi_ch: int) -> int:
        limit = 5 if self.drum_engine == "fm" else 6
        for i in range(limit):
            s = self.slots[i]
            if not s.active and s.midi_ch == midi_ch:
                return i
        for i in range(limit):
            if not self.slots[i].active:
                return i
        return min(range(limit), key=lambda i: self.slots[i].serial)

    def _bank_voice(self, midi_ch: int):
        program = self.programs[midi_ch]
        got = self.banks.select_melodic(program, self.bank_lsb[midi_ch],
                                        self.bank_msb[midi_ch])
        if got is None:
            return None, 0, 0.0
        _ref, inst = got
        if inst is None:
            first = _ref.bank.instruments[0] if _ref.bank.instruments else None
            if first is None:
                return None, 0, 0.0
            inst = first
        return inst, inst.note_offset, _ref.gain_db

    def _fm_drum(self, note: int, velocity: int) -> None:
        got = self.banks.select_percussive(note, self.bank_lsb[9], self.bank_msb[9])
        if got is None:
            return
        ref, inst = got
        if inst is None or self.drum_slot is None:
            return
        slot = self.drum_slot
        if self.drum_active:
            self.fm.key_off(slot)
        self.fm.load_voice(slot, inst.voice)
        self.fm.set_velocity(slot, VELOCITY_TABLE[velocity & 0x7F], ref.gain_db)
        self.fm.set_pitch(slot, (note + inst.note_offset) & 0xFF)
        self.fm.key_on(slot)
        self.drum_active = True
        self.drum_off_at = self.time + 0.20

    def note_on(self, midi_ch: int, note: int, velocity: int) -> None:
        midi_ch &= 0x0F
        note &= 0x7F
        velocity &= 0x7F
        if midi_ch in (9, 15):
            if velocity:
                if self.drum_engine == "fm":
                    self._fm_drum(note, velocity)
                elif self.drum_engine == "rhy":
                    self._drum(note, velocity)
                elif self.drum_engine == "ibgm":
                    self.ssg.ibgm_drum(note, self.time)
            return
        if velocity == 0:
            self.note_off(midi_ch, note)
            return
        inst, offset, gain = self._bank_voice(midi_ch)
        if inst is None:
            return
        slot = self._allocate(midi_ch)
        s = self.slots[slot]
        if s.active:
            self.fm.key_off(slot)
        s.midi_ch = midi_ch
        s.note = note
        s.active = True
        s.note_offset = offset
        s.program = self.programs[midi_ch]
        s.voice = inst.voice
        self.serial += 1
        s.serial = self.serial
        n2 = note + offset
        self.fm.load_voice(slot, inst.voice)
        self.fm.set_velocity(slot, VELOCITY_TABLE[velocity], gain)
        if n2 < 0x5C:
            self.fm.set_pitch(slot, n2, 0)
            self.fm.key_on(slot, n2)

    def note_off(self, midi_ch: int, note: int) -> None:
        midi_ch &= 0x0F
        note &= 0x7F
        for i, s in enumerate(self.slots):
            if s.active and s.midi_ch == midi_ch and s.note == note:
                self.fm.key_off(i)
                s.active = False
                s.note = 0
                return


class OpnProfile(BaseProfile):
    """OPN mode: 3 FM + 3 SSG melody, no drums (ch9/15 dropped)."""
    name = "opn"
    chip_mode = "opn"

    def __init__(self, *a, ssg_channels=(3, 4, 5), **kw):
        super().__init__(*a, **kw)
        self.slots = [Slot() for _ in range(6)]
        self.ssg_channels = set(ssg_channels)
        self.group = {ch: ("ssg" if ch in self.ssg_channels else "fm")
                      for ch in range(16)}

    def _allocate(self, midi_ch: int) -> int:
        group = self.group.get(midi_ch & 0x0F, "fm")
        idxs = range(0, 3) if group == "fm" else range(3, 6)
        for i in idxs:
            s = self.slots[i]
            if not s.active and s.midi_ch == (midi_ch & 0x0F):
                return i
        for i in idxs:
            if not self.slots[i].active:
                return i
        best_midi = -1
        best_serial = 1 << 60
        found = -1
        for i in idxs:
            s = self.slots[i]
            if s.midi_ch > best_midi:
                best_midi, best_serial, found = s.midi_ch, s.serial, i
            elif s.midi_ch == best_midi and s.serial < best_serial:
                best_serial, found = s.serial, i
        if found < 0 or best_midi < (midi_ch & 0x0F):
            return -1
        return found

    def _stop_slot(self, i: int) -> None:
        s = self.slots[i]
        if i < 3:
            self.fm.key_off(i)
        else:
            self.ssg.note_off(i - 3)
        s.active = False
        s.note = 0
        self.serial += 1
        s.serial = self.serial

    def _bank_voice(self, midi_ch: int):
        program = self.programs[midi_ch]
        got = self.banks.select_melodic(program, self.bank_lsb[midi_ch],
                                        self.bank_msb[midi_ch])
        if got is None:
            return None, 0, 0.0
        _ref, inst = got
        if inst is None:
            return None, 0, 0.0
        return inst, inst.note_offset, _ref.gain_db

    def note_on(self, midi_ch: int, note: int, velocity: int) -> None:
        midi_ch &= 0x0F
        note &= 0x7F
        velocity &= 0x7F
        if midi_ch in (9, 15):
            return
        if velocity == 0:
            self.note_off(midi_ch, note)
            return
        group = self.group.get(midi_ch, "fm")
        slot = self._allocate(midi_ch)
        if slot < 0:
            return
        s = self.slots[slot]
        if s.active:
            self._stop_slot(slot)
        s.midi_ch = midi_ch
        s.note = note
        s.velocity = velocity
        s.active = True
        s.program = self.programs[midi_ch]
        self.serial += 1
        s.serial = self.serial
        if group == "fm":
            inst, offset, gain = self._bank_voice(midi_ch)
            if inst is None:
                s.active = False
                return
            s.voice = inst.voice
            s.note_offset = offset
            self.fm.load_voice(slot, inst.voice)
            self.fm.set_velocity(slot, VELOCITY_TABLE[velocity], gain)
            s.tl = list(self.fm.tl[slot] or inst.voice.tl)
            s.alg = inst.voice.head & 7
            n2 = note + offset
            if n2 < 0x5C:
                self.fm.set_pitch(slot, n2, 0)
                self.fm.key_on(slot, n2)
        else:
            inst, offset, _gain = self._bank_voice(midi_ch)
            if inst is None:
                s.active = False
                return
            s.voice = None
            s.tl = []
            s.alg = 0
            s.note_offset = offset
            self.ssg.note_on(slot - 3, note + offset, velocity,
                             self.programs[midi_ch])

    def note_off(self, midi_ch: int, note: int) -> None:
        midi_ch &= 0x0F
        note &= 0x7F
        if midi_ch in (9, 15):
            return
        for i, s in enumerate(self.slots):
            if s.active and s.midi_ch == midi_ch and s.note == note:
                self._stop_slot(i)
                return

    def program_change(self, midi_ch: int, program: int) -> None:
        midi_ch &= 0x0F
        if midi_ch in (9, 15):
            return
        self.programs[midi_ch] = program & 0x7F
        for i, s in enumerate(self.slots):
            if s.active and s.midi_ch == midi_ch:
                self._stop_slot(i)

    def control_change(self, midi_ch: int, cc: int, value: int) -> None:
        midi_ch &= 0x0F
        if midi_ch in (9, 15):
            return
        if cc == 0:
            self.bank_msb[midi_ch] = value & 0x7F
        elif cc == 32:
            self.bank_lsb[midi_ch] = value & 0x7F
        elif cc >= 123:
            for i, s in enumerate(self.slots):
                if s.active and s.midi_ch == midi_ch:
                    self._stop_slot(i)

    def pitch_bend(self, midi_ch: int, lsb: int, msb: int) -> None:
        midi_ch &= 0x0F
        if midi_ch in (9, 15):
            return
        self.bend14[midi_ch] = ((msb & 0x7F) << 7) | (lsb & 0x7F)
        delta, bend255 = self._bend255(midi_ch)
        for i, s in enumerate(self.slots):
            if not s.active or s.midi_ch != midi_ch:
                continue
            n2 = s.note + s.note_offset
            final = n2 + delta
            if i < 3:
                self.fm.set_pitch(i, final & 0xFF, bend255)
            else:
                self.ssg.set_pitch(i - 3, final + bend255 / 255.0)


class LegacyGbgmProfile(OpnProfile):
    """Old SSG/Ssg3 GBGM experiment; kept unused."""
    name = "gbgm"
    chip_mode = "opn"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.ssg_channels = {3, 4, 5}
        self.group = {0: "fm", 1: "fm", 2: "fm",
                      3: "ssg", 4: "ssg", 5: "ssg"}

    def note_on(self, midi_ch: int, note: int, velocity: int) -> None:
        midi_ch &= 0x0F
        note &= 0x7F
        velocity &= 0x7F
        if midi_ch == 9:
            if velocity:
                self.ssg.gbgm_drum(note)
            return
        if midi_ch not in (0, 1, 2, 3, 4, 5):
            return
        super().note_on(midi_ch, note, velocity)

    def note_off(self, midi_ch: int, note: int) -> None:
        if (midi_ch & 0x0F) not in (0, 1, 2, 3, 4, 5):
            return
        super().note_off(midi_ch, note)

    def program_change(self, midi_ch: int, program: int) -> None:
        if (midi_ch & 0x0F) not in (0, 1, 2, 3, 4, 5):
            return
        super().program_change(midi_ch, program)

    def control_change(self, midi_ch: int, cc: int, value: int) -> None:
        if (midi_ch & 0x0F) not in (0, 1, 2, 3, 4, 5):
            return
        super().control_change(midi_ch, cc, value)

    def pitch_bend(self, midi_ch: int, lsb: int, msb: int) -> None:
        if (midi_ch & 0x0F) not in (0, 1, 2, 3, 4, 5):
            return
        super().pitch_bend(midi_ch, lsb, msb)


class LegacyIbgmProfile(GmProfile):
    """Old SSG-fallback/overflow IBGM experiment; kept unused."""
    name = "ibgm"
    chip_mode = "opna"

    def __init__(self, *a, layer_rhy: bool = True, **kw):
        kw["drum_engine"] = "rhy"
        super().__init__(*a, **kw)
        self.layer_rhy = bool(layer_rhy)
        self.ssg_slots = [Slot() for _ in range(3)]

    def _allocate(self, midi_ch: int) -> int:
        # IBGM's probe suggests free-slot allocation by arrival order,
        # not per-channel fixed slots.
        for i, s in enumerate(self.slots):
            if not s.active:
                return i
        return min(range(6), key=lambda i: self.slots[i].serial)

    def _ssg_alloc(self, midi_ch: int) -> int:
        for i, s in enumerate(self.ssg_slots):
            if not s.active:
                return i
        return min(range(3), key=lambda i: self.ssg_slots[i].serial)

    def _ssg_stop(self, i: int) -> None:
        s = self.ssg_slots[i]
        self.ssg.note_off(i)
        s.active = False
        s.note = 0
        self.serial += 1
        s.serial = self.serial

    def _ssg_note_on(self, midi_ch: int, note: int, velocity: int) -> None:
        inst, offset, _gain = self._bank_voice(midi_ch)
        if inst is None:
            return
        slot = self._ssg_alloc(midi_ch)
        s = self.ssg_slots[slot]
        if s.active:
            self._ssg_stop(slot)
        s.midi_ch = midi_ch
        s.note = note
        s.note_offset = offset
        s.active = True
        s.program = self.programs[midi_ch]
        self.serial += 1
        s.serial = self.serial
        self.ssg.note_on(slot, note + offset, velocity, self.programs[midi_ch])

    def note_on(self, midi_ch: int, note: int, velocity: int) -> None:
        midi_ch &= 0x0F
        note &= 0x7F
        velocity &= 0x7F
        if midi_ch == 9:
            if velocity:
                if self.layer_rhy and self.rhythm is not None:
                    self._drum(note, velocity)
                else:
                    self.ssg.ibgm_drum(note, self.time)
            return
        if velocity == 0:
            self.note_off(midi_ch, note)
            return
        # IBGM uses FM first; when all 6 are busy, SSG takes the overflow.
        if any(not s.active for s in self.slots):
            super().note_on(midi_ch, note, velocity)
        else:
            self._ssg_note_on(midi_ch, note, velocity)

    def note_off(self, midi_ch: int, note: int) -> None:
        midi_ch &= 0x0F
        note &= 0x7F
        if midi_ch == 9:
            return
        super().note_off(midi_ch, note)
        for i, s in enumerate(self.ssg_slots):
            if s.active and s.midi_ch == midi_ch and s.note == note:
                self._ssg_stop(i)
                return

    def program_change(self, midi_ch: int, program: int) -> None:
        midi_ch &= 0x0F
        if midi_ch == 9:
            return
        for i, s in enumerate(self.ssg_slots):
            if s.active and s.midi_ch == midi_ch:
                self._ssg_stop(i)
        super().program_change(midi_ch, program)

    def control_change(self, midi_ch: int, cc: int, value: int) -> None:
        midi_ch &= 0x0F
        if midi_ch == 9:
            return
        if cc >= 123:
            for i, s in enumerate(self.ssg_slots):
                if s.active and s.midi_ch == midi_ch:
                    self._ssg_stop(i)
        super().control_change(midi_ch, cc, value)

    def pitch_bend(self, midi_ch: int, lsb: int, msb: int) -> None:
        midi_ch &= 0x0F
        if midi_ch == 9:
            return
        self.bend14[midi_ch] = ((msb & 0x7F) << 7) | (lsb & 0x7F)
        delta, bend255 = self._bend255(midi_ch)
        for i, s in enumerate(self.ssg_slots):
            if s.active and s.midi_ch == midi_ch:
                final = s.note + s.note_offset + delta
                self.ssg.set_pitch(i, final + bend255 / 255.0)
        super().pitch_bend(midi_ch, lsb, msb)


class MaxProfile(GmProfile):
    """MAX: 6 FM + 3 SSG melody (chip0) + 3 SSG drums (chip1)."""
    name = "max"
    chip_mode = "opna"

    def __init__(self, *a, **kw):
        kw["drum_engine"] = "max"
        super().__init__(*a, **kw)
        self.ssg_channels = {3, 4, 5}
        self.ssg_slots = [Slot() for _ in range(3)]
        self.ssg_drums = Ssg3(self.core, self.ssg.atten_db, chip=1,
                              drum_atten_db=self.ssg.drum_atten_db)

    def _ssg_alloc(self, midi_ch: int) -> int:
        for i, s in enumerate(self.ssg_slots):
            if not s.active and s.midi_ch == (midi_ch & 0x0F):
                return i
        for i, s in enumerate(self.ssg_slots):
            if not s.active:
                return i
        return min(range(3), key=lambda i: self.ssg_slots[i].serial)

    def _ssg_stop(self, i: int) -> None:
        s = self.ssg_slots[i]
        self.ssg.note_off(i)
        s.active = False
        s.note = 0
        self.serial += 1
        s.serial = self.serial

    def _ssg_note_on(self, midi_ch: int, note: int, velocity: int) -> None:
        inst, offset, _gain = self._bank_voice(midi_ch)
        if inst is None:
            return
        slot = self._ssg_alloc(midi_ch)
        s = self.ssg_slots[slot]
        if s.active:
            self._ssg_stop(slot)
        s.midi_ch = midi_ch
        s.note = note
        s.note_offset = offset
        s.active = True
        s.program = self.programs[midi_ch]
        self.serial += 1
        s.serial = self.serial
        self.ssg.note_on(slot, note + offset, velocity, self.programs[midi_ch])

    def note_on(self, midi_ch: int, note: int, velocity: int) -> None:
        midi_ch &= 0x0F
        note &= 0x7F
        velocity &= 0x7F
        if midi_ch == 9:
            if velocity:
                self.ssg_drums.ibgm_drum(note, self.time)
            return
        if midi_ch in (3, 4, 5):
            if velocity:
                self._ssg_note_on(midi_ch, note, velocity)
            else:
                self.note_off(midi_ch, note)
            return
        super().note_on(midi_ch, note, velocity)

    def note_off(self, midi_ch: int, note: int) -> None:
        midi_ch &= 0x0F
        note &= 0x7F
        if midi_ch == 9:
            return
        if midi_ch in (3, 4, 5):
            for i, s in enumerate(self.ssg_slots):
                if s.active and s.midi_ch == midi_ch and s.note == note:
                    self._ssg_stop(i)
                    return
            return
        super().note_off(midi_ch, note)

    def program_change(self, midi_ch: int, program: int) -> None:
        midi_ch &= 0x0F
        if midi_ch == 9:
            return
        if midi_ch in (3, 4, 5):
            self.programs[midi_ch] = program & 0x7F
            for i, s in enumerate(self.ssg_slots):
                if s.active and s.midi_ch == midi_ch:
                    self._ssg_stop(i)
            return
        super().program_change(midi_ch, program)

    def control_change(self, midi_ch: int, cc: int, value: int) -> None:
        midi_ch &= 0x0F
        if midi_ch == 9:
            return
        if midi_ch in (3, 4, 5):
            if cc == 0:
                self.bank_msb[midi_ch] = value & 0x7F
            elif cc == 32:
                self.bank_lsb[midi_ch] = value & 0x7F
            elif cc >= 123:
                for i, s in enumerate(self.ssg_slots):
                    if s.active and s.midi_ch == midi_ch:
                        self._ssg_stop(i)
            return
        super().control_change(midi_ch, cc, value)

    def pitch_bend(self, midi_ch: int, lsb: int, msb: int) -> None:
        midi_ch &= 0x0F
        if midi_ch == 9:
            return
        self.bend14[midi_ch] = ((msb & 0x7F) << 7) | (lsb & 0x7F)
        if midi_ch in (3, 4, 5):
            delta, bend255 = self._bend255(midi_ch)
            for i, s in enumerate(self.ssg_slots):
                if s.active and s.midi_ch == midi_ch:
                    final = s.note + s.note_offset + delta
                    self.ssg.set_pitch(i, final + bend255 / 255.0)
            return
        super().pitch_bend(midi_ch, lsb, msb)


PROFILES = {
    "necopn": (NecopnProfile, "opna"),
    "ibgm": (IbgmProfile, "opna"),
    "opn": (OpnProfile, "opn"),
    "gbgm": (GbgmProfile, "opn"),
}
