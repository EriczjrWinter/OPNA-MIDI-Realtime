# -*- coding: utf-8 -*-
"""GBGM profile: use the full gbgm.py driver model (tables + preamble)."""
from __future__ import annotations

from gbgm_player import Ev, GbgmPlayer, _plan_channels
from necopn_base import TICK_HZ


class GbgmProfile:
    name = "gbgm"
    chip_mode = "opn"
    tick_hz = 3120.0

    def __init__(self, core, banks=None, rhythm=None, ssg=None,
                 tick_hz: float = 3120.0, remap_channels: bool = False, **kw):
        self.core = core
        self.player = GbgmPlayer(remap_channels=bool(remap_channels))
        self.tick_hz = float(tick_hz) if tick_hz and tick_hz > 0 else 3120.0
        self._reset_player()

    def _reset_player(self) -> None:
        p = self.player
        p.out = []
        p.regs = {}
        p.cur_tick = 0
        p.chmap = {}
        # Match the reference model: bend is applied immediately unless
        # bend_on_tick is explicitly enabled.
        p.bend_on_tick = False
        p._bend_dirty = set()
        for reg, val in p.preamble:
            p._w(reg, val)
        self._drain()

    def set_events(self, events, tpq: int = 480) -> None:
        evs = [Ev(0, "note", e.ch, e.d1, e.d2)
               for e in events if e.kind in ("on", "off")]
        if self.player.remap_channels:
            self.player.chmap = _plan_channels(evs)

    def _drain(self) -> None:
        p = self.player
        for _tick, port, reg, val in p.out:
            self.core.write(port, reg, val)
        p.out.clear()

    @property
    def time(self):
        return self.player.cur_tick / 1000.0

    @time.setter
    def time(self, value):
        self.player.cur_tick = int(round(float(value) * 1000.0))

    def note_on(self, midi_ch: int, note: int, velocity: int) -> None:
        self.player._note(midi_ch & 0x0F, note & 0x7F, velocity & 0x7F)
        self._drain()

    def note_off(self, midi_ch: int, note: int) -> None:
        self.player._note(midi_ch & 0x0F, note & 0x7F, 0)
        self._drain()

    def program_change(self, midi_ch: int, program: int) -> None:
        ch = midi_ch & 0x0F
        if ch < 16:
            self.player.midi[ch].prog = program & 0x7F
        self._drain()

    def control_change(self, midi_ch: int, cc: int, value: int) -> None:
        self.player._cc(midi_ch & 0x0F, cc & 0x7F, value & 0x7F)
        self._drain()

    def pitch_bend(self, midi_ch: int, lsb: int, msb: int) -> None:
        self.player._bend(midi_ch & 0x0F, lsb & 0x7F, msb & 0x7F)

    def tick(self) -> None:
        self.time += 1.0 / self.tick_hz
        self.player._int14()
        self.player._flush_bend()
        self._drain()
