# -*- coding: utf-8 -*-
"""OPNA-RT session: banks + profile + realtime engine / export."""
from __future__ import annotations

import os
import wave
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np

from bank import BankSet
from necopn_base import TICK_HZ
from necopn_core import YmfmCore
from opna_rt import init_core
from profiles import PROFILES
from rhythm import Rhythm
from rt_engine import Engine, Renderer, Resampler, Ticker
from smf import parse_smf, first_tempo
from ssg import Ssg3


@dataclass
class Config:
    midi: str = ""
    banks: List[str] = field(default_factory=list)
    bank_gains: List[float] = field(default_factory=list)
    profile: str = "gm"
    chip_mode: str = "opna"
    rhythm_dir: str = ""
    drum_engine: str = "rhy"
    ssg_channels: str = "3,4,5"
    ssg_atten_db: float = 2.0
    ssg_drum_atten_db: float = 0.0
    ibgm_rhy: bool = True
    gbgm_tick_hz: float = 0.0
    remap: bool = False
    ibgm_remap: str = "off"
    ibgm_poly: str = "off"
    drum_atten_db: float = 0.0
    master_gain_db: float = 0.0
    volume: float = 1.0
    device: Optional[int] = None
    blocksize: int = 256
    sr_out: int = 48_000
    clock: int = 8_000_000
    vgm_path: str = ""
    tail: float = 1.0
    loop: bool = False
    duration: Optional[float] = None


class Session:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.playing = False
        self.stream = None
        self._seek_sec: Optional[float] = None
        self._ssg_channels = self._parse_ssg(cfg.ssg_channels)

        if cfg.profile not in PROFILES:
            raise ValueError(f"unknown profile: {cfg.profile}")
        cls, mode = PROFILES[cfg.profile]
        if mode != cfg.chip_mode:
            raise ValueError(f"profile {cfg.profile} is for {mode}, not {cfg.chip_mode}")
        self._profile_cls = cls
        self._build_runtime()

        data = open(cfg.midi, "rb").read()
        events, _tpq, total = parse_smf(data)
        self.tpq = _tpq
        self.first_tempo = first_tempo()
        if cfg.duration:
            events = [e for e in events if e.t <= cfg.duration]
            total = min(total, float(cfg.duration))
        self.events = events
        self.total_sec = total
        if hasattr(self.profile, "set_events"):
            self.profile.set_events(self.events, self.tpq)
        self._apply_gbgm_auto_tick()
        self._make_renderer()

    def _apply_gbgm_auto_tick(self) -> None:
        if self.cfg.profile != "gbgm" or self.cfg.gbgm_tick_hz > 0:
            return
        tempo = int(getattr(self, "first_tempo", 500_000) or 500_000)
        tpq = int(getattr(self, "tpq", 480) or 480)
        if tempo > 0 and tpq > 0:
            self.profile.tick_hz = 1_000_000.0 * tpq / tempo

    def _build_runtime(self) -> None:
        cfg = self.cfg
        self.banks = BankSet.load(cfg.banks, cfg.bank_gains or None)
        base_core = YmfmCore(clock=cfg.clock, rhythm_rom=cfg.rhythm_dir or None)
        if cfg.vgm_path:
            from vgm_capture import VgmCaptureCore
            self.core = VgmCaptureCore(base_core, cfg.vgm_path, clock=cfg.clock)
        else:
            self.core = base_core
        init_core(self.core)
        self.rhythm = Rhythm(self.core, cfg.drum_atten_db) if cfg.rhythm_dir else None
        self.ssg = Ssg3(self.core, cfg.ssg_atten_db,
                        drum_atten_db=cfg.ssg_drum_atten_db)
        kwargs = {}
        if cfg.profile == "gm":
            kwargs["drum_engine"] = cfg.drum_engine
        elif cfg.profile == "opn":
            kwargs["ssg_channels"] = self._ssg_channels
        elif cfg.profile == "ibgm":
            kwargs["rhythm_on"] = bool(cfg.rhythm_dir) and cfg.ibgm_rhy
            kwargs["remap_channels"] = cfg.ibgm_remap
            kwargs["poly"] = cfg.ibgm_poly
        elif cfg.profile == "gbgm":
            kwargs["remap_channels"] = cfg.remap
            if cfg.gbgm_tick_hz > 0:
                kwargs["tick_hz"] = cfg.gbgm_tick_hz
        self.profile = self._profile_cls(self.core, self.banks, self.rhythm,
                                         self.ssg, **kwargs)
        if hasattr(self, "events") and hasattr(self.profile, "set_events"):
            self.profile.set_events(self.events, getattr(self, "tpq", 480))
        self._apply_gbgm_auto_tick()

    def _reset_runtime(self) -> None:
        try:
            self.core.close()
        except Exception:
            pass
        self._build_runtime()

    @staticmethod
    def _parse_ssg(text: str) -> List[int]:
        return [int(x) for x in text.replace(" ", "").split(",") if x.isdigit()]

    def _pre_roll(self, seconds: float) -> None:
        """Replay MIDI/tick state up to `seconds` without generating audio."""
        if seconds <= 0:
            return
        r = self.renderer
        target = int(seconds * r.sr)
        while r.ei < len(r.ev) and r.ev[r.ei][1] <= target:
            e = r.ev[r.ei]
            if hasattr(r.core, "set_capture_time"):
                r.core.set_capture_time(target / r.sr)
            r.system.time = e[0]
            r._dispatch(e)
            r.ei += 1
        for _ in range(int(seconds * getattr(self.profile, "tick_hz", TICK_HZ))):
            if hasattr(r.core, "set_capture_time"):
                r.core.set_capture_time(target / r.sr)
            r.system.tick()
        r.frame = target
        r.done = False
        if r.ticker is not None:
            r.ticker.skip_to_time(seconds)

    def _make_renderer(self) -> None:
        master = (10 ** (self.cfg.master_gain_db / 20.0)) * self.cfg.volume
        self.renderer = Renderer(
            self.core, self.profile, self.events, self.total_sec,
            tail=self.cfg.tail, ssg=None, pcm=None, master=master,
            ticker=Ticker(getattr(self.profile, "tick_hz", TICK_HZ),
                          self.profile.tick), core_shift=0,
        )
        if self._seek_sec:
            sec = max(0.0, min(float(self._seek_sec), self.total_sec))
            self._pre_roll(sec)
        self._seek_sec = None
        self.engine = Engine(self.renderer, sr_out=self.cfg.sr_out,
                             blocksize=self.cfg.blocksize, target_blocks=6)

    def _callback(self, outdata, frames, time_info, status) -> None:
        import sounddevice as sd
        blk = self.engine.pull(frames)
        outdata[:] = blk
        if self.engine.finished():
            if self.cfg.loop:
                self._restart()
            else:
                self.playing = False
                raise sd.CallbackStop

    def _restart(self) -> None:
        self.engine.stop()
        self._seek_sec = 0.0
        self._reset_runtime()
        self._make_renderer()
        self.engine.start()

    def play(self) -> None:
        import sounddevice as sd
        if self.playing:
            return
        self._reset_runtime()
        self._make_renderer()
        self.engine.start()
        self.stream = sd.OutputStream(
            samplerate=self.cfg.sr_out, channels=2, dtype="int16",
            blocksize=self.cfg.blocksize, device=self.cfg.device,
            latency="low", callback=self._callback,
        )
        self.stream.start()
        self.playing = True

    def stop(self) -> None:
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        if getattr(self, "engine", None) is not None:
            self.engine.stop()
        self.playing = False

    def close(self) -> None:
        self.stop()
        if hasattr(self.core, "finish"):
            try:
                self.core.finish(self.total_sec + self.cfg.tail)
            except Exception:
                pass
        self.core.close()

    def seek(self, seconds: float) -> None:
        sec = max(0.0, min(float(seconds), self.total_sec))
        was = self.playing
        if was:
            self.stop()
        self._seek_sec = sec
        if was:
            self.play()

    def position(self) -> float:
        if not self.playing and self._seek_sec is not None:
            return self._seek_sec
        if getattr(self, "renderer", None) is None:
            return 0.0
        return self.renderer.frame / self.renderer.sr

    def render_wav(self, path: str, sr_out: Optional[int] = None,
                   progress=None, cancel=None) -> str:
        sr = int(sr_out or self.cfg.sr_out)
        self._reset_runtime()
        self._make_renderer()
        r = self.renderer
        res = Resampler(r.sr, sr)
        total = max(1, r.total_frames)
        peak = 0
        with wave.open(path, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(sr)
            while not r.done:
                if cancel is not None and cancel():
                    break
                chip = r.render(512)
                out = res.process(chip)
                if out.shape[0]:
                    w.writeframes(out.tobytes())
                    peak = max(peak, int(np.abs(out).max()))
                if progress is not None:
                    progress(min(1.0, r.frame / total))
        return path
