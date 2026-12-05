# -*- coding: utf-8 -*-
"""IBGM profile: use the full ibgm.py driver model (tables + preamble)."""
from __future__ import annotations

from ibgm_player import (Event, IbgmPlayer, INT14_HZ, CLOCK_8253,
                         _plan_channels, tempo_divisor)
from necopn_base import TICK_HZ


class IbgmProfile:
    name = "ibgm"
    chip_mode = "opna"

    def __init__(self, core, banks=None, rhythm=None, ssg=None,
                 rhythm_on: bool = True, remap_channels: bool | str = False,
                 poly: bool | str = False, **kw):
        self.core = core
        mode = remap_channels if remap_channels in ("static", "dynamic") else False
        self.player = IbgmPlayer(rhythm=bool(rhythm_on), opna=True,
                                 remap_channels=mode, poly=poly)
        self._reset_player()

    def _reset_player(self) -> None:
        p = self.player
        p.division = 480
        p.dt = tempo_divisor(500000, p.division) / CLOCK_8253
        p.out = []
        p.t = 0.0
        p.cur_tick = 0
        p.next14 = 0.0
        p.stopped = False
        p.end_of_stream = False
        p.tick_base = 0
        p.loop_count = 1
        p.loop_tick = None
        p.loop_index = None
        p.jump_index = None
        p.jump_tick_base = 0
        p.chmap = {}
        p.ov_prog = {}
        p.ov_vol = {}
        p.ov_lane = {}
        p.ov_owner = {}
        p.ov_serial = 0
        p.ov_order = {}
        p.event_index_after = 0
        p.master_tl = 0
        p.mixer = 0
        for _t0, port, reg, val in p.preamble:
            if reg == 0x27:
                val = p.timer_ctrl
            p._emit(0.0, port, reg, val)
            if reg == 0x07 and port == 0:
                p.mixer = val & 0xFF
        self._drain()

    def set_events(self, events, tpq: int = 480) -> None:
        p = self.player
        p.division = int(tpq or 480)
        p.dt = tempo_divisor(500000, p.division) / CLOCK_8253
        evs = [Event(0, "note", e.ch, e.d1, e.d2)
               for e in events if e.kind in ("on", "off")]
        p.ov_prog = {}
        p.ov_vol = {}
        p.ov_lane = {}
        p.ov_owner = {}
        p.ov_serial = 0
        p.ov_order = {}
        if p.remap_channels:
            p.chmap = _plan_channels(evs)
        else:
            p.chmap = {}

    def _drain(self) -> None:
        p = self.player
        for _t, port, reg, val in p.out:
            self.core.write(port, reg, val)
        p.out.clear()

    @property
    def time(self):
        return self.player.t

    @time.setter
    def time(self, value):
        self.player.t = float(value)

    def note_on(self, midi_ch: int, note: int, velocity: int) -> None:
        self.player.t = self.time
        self.player.dispatch(Event(0, "note", midi_ch & 0x0F,
                                   note & 0x7F, velocity & 0x7F))
        self._drain()

    def note_off(self, midi_ch: int, note: int) -> None:
        self.player.t = self.time
        self.player.dispatch(Event(0, "note", midi_ch & 0x0F,
                                   note & 0x7F, 0))
        self._drain()

    def control_change(self, midi_ch: int, cc: int, value: int) -> None:
        self.player.t = self.time
        self.player.dispatch(Event(0, "cc", midi_ch & 0x0F,
                                   cc & 0x7F, value & 0x7F))
        self._drain()

    def program_change(self, midi_ch: int, program: int) -> None:
        self.player.t = self.time
        self.player.dispatch(Event(0, "pc", midi_ch & 0x0F,
                                   program & 0x7F, 0))
        self._drain()

    def pitch_bend(self, midi_ch: int, lsb: int, msb: int) -> None:
        self.player.t = self.time
        self.player.dispatch(Event(0, "bend", midi_ch & 0x0F,
                                   lsb & 0x7F, msb & 0x7F))
        self._drain()

    def sysex(self, payload: bytes) -> None:
        self.player.t = self.time
        self.player.dispatch(Event(0, "sysex", extra=bytes(payload)))
        self._drain()

    def tick(self) -> None:
        self.time += 1.0 / TICK_HZ
        p = self.player
        while p.next14 <= self.time + 1e-12:
            p.t = p.next14
            p.int14_tick()
            p.next14 += 1.0 / INT14_HZ
        p.t = self.time
        self._drain()
