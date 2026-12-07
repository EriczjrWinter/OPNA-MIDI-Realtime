# -*- coding: utf-8 -*-
"""OPNA-RT phase 1: offline renderer with WOPN banks, 6 FM + RHY, profiles."""
from __future__ import annotations

import argparse
import os
import struct
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from bank import BankSet  # noqa: E402
from necopn_base import TICK_HZ  # noqa: E402
from necopn_core import YmfmCore  # noqa: E402
from profiles import PROFILES  # noqa: E402
from rhythm import Rhythm  # noqa: E402
from smf import parse_smf, first_tempo  # noqa: E402
from ssg import Ssg3  # noqa: E402
from version import VERSION  # noqa: E402


def init_core(core) -> None:
    for port in (0, 1):
        for reg in range(0x90, 0x9F):
            if reg in (0x93, 0x97, 0x9B):
                continue
            core.write(port, reg, 0x00)
        for ch in range(3):
            core.write(port, 0xB4 + ch, 0xC0)
        core.write(port, 0x22, 0x00)
        core.write(port, 0x27, 0x30)
        core.write(port, 0x26, 0xE3)
        core.write(port, 0x25, 0x00)
        core.write(port, 0x12, 0x00)
        core.write(port, 0x11, 0x30)
        for i in range(6):
            core.write(port, 0x18 + i, 0xC4)
    # SSG off initially
    core.write(0, 0x07, 0x3F)
    for i in range(3):
        core.write(0, 0x08 + i, 0x00)
        core.write(0, 0x00 + i * 2, 0x00)
        core.write(0, 0x01 + i * 2, 0x00)
    core.write(0, 0x06, 0x1F)
    core.write(0, 0x0B, 0x00)
    core.write(0, 0x0C, 0x00)
    core.write(0, 0x0D, 0x00)


def render(profile, events, total_sec: float, sr: int, tail: float) -> bytes:
    core = profile.core
    total_frames = int((total_sec + tail) * sr)
    tick_iv = 1.0 / TICK_HZ
    next_tick = 0.0
    frames = 0
    ei = 0
    out = bytearray()
    while frames < total_frames:
        now = frames / sr
        while ei < len(events) and events[ei].t <= now:
            e = events[ei]
            if e.kind == "on":
                if e.d2 > 0:
                    profile.note_on(e.ch, e.d1, e.d2)
                else:
                    profile.note_off(e.ch, e.d1)
            elif e.kind == "off":
                profile.note_off(e.ch, e.d1)
            elif e.kind == "cc":
                profile.control_change(e.ch, e.d1, e.d2)
            elif e.kind == "prog":
                profile.program_change(e.ch, e.d1)
            elif e.kind == "bend":
                profile.pitch_bend(e.ch, e.d1, e.d2)
            ei += 1
        while next_tick <= now:
            profile.tick()
            next_tick += tick_iv
        nb = int(next_tick * sr)
        if nb <= frames:
            nb = frames + 1
        n = min(nb - frames, 512, total_frames - frames)
        out += core.generate(n)
        frames += n
    return bytes(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="OPNA-RT (phase 1, offline)")
    ap.add_argument("--version", action="version", version=f"OPNA-RT {VERSION}")
    ap.add_argument("midi")
    ap.add_argument("-o", "--out", default="opna.wav")
    ap.add_argument("--chip-mode", choices=("opna", "opn"), default="opna")
    ap.add_argument("--profile", choices=("necopn", "ibgm", "gbgm", "opn"),
                    default="ibgm")
    ap.add_argument("--bank", action="append", default=[],
                    help="WOPN/WOPN2 路径；可重复")
    ap.add_argument("--bank-gain-db", action="append", type=float, default=[],
                    help="每个 --bank 对应的增益 dB；可重复")
    ap.add_argument("--master-gain-db", type=float, default=0.0,
                    help="最终混音总增益 dB（16-bit 限幅）")
    ap.add_argument("--rhythm-dir", default=None,
                    help="RHY 目录（2608_bd.wav 等）；缺省无鼓")
    ap.add_argument("--drum-engine", choices=("rhy", "fm", "off"), default="rhy",
                    help="gm profile 的鼓引擎：rhy=原生 ADPCM、fm=WOPN 打击乐、off=无鼓")
    ap.add_argument("--ssg-channels", default="3,4,5",
                    help="opn profile 走 SSG 的 MIDI 通道，如 3,4,5")
    ap.add_argument("--ssg-atten-db", type=float, default=2.0)
    ap.add_argument("--ssg-drum-atten-db", type=float, default=0.0,
                    help="GBGM/IBGM/MAX 的 SSG 鼓衰减 dB")
    ap.add_argument("--ibgm-ssg-drums", action="store_true",
                    help="IBGM: force the old SSG-drum fallback instead of RHY")
    ap.add_argument("--gbgm-tick-hz", type=float, default=0.0,
                    help="GBGM host tick rate; 0 = auto from first tempo/division")
    ap.add_argument("--remap", action="store_true",
                    help="IBGM static ch10-15 remap; GBGM static remap")
    ap.add_argument("--remap-dynamic", action="store_true",
                    help="IBGM dynamic ch10-15 remap (not used by GBGM)")
    ap.add_argument("--poly", default="off", choices=("off", "borrow", "steal"),
                    help="IBGM same-channel polyphony: off/borrow/steal (FM 0-5 only)")
    ap.add_argument("--drum-atten-db", type=float, default=0.0)
    ap.add_argument("--clock", type=int, default=0,
                    help="chip clock; 0 = 7,987,200 for gbgm, 8,000,000 otherwise")
    ap.add_argument("--tail", type=float, default=1.0)
    ap.add_argument("--duration", type=float, default=None)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args(argv)

    if args.profile not in PROFILES:
        print(f"profile {args.profile!r} not implemented in phase 1 "
              f"(available: {', '.join(PROFILES)})", file=sys.stderr)
        return 2
    cls, mode = PROFILES[args.profile]
    if mode != args.chip_mode:
        print(f"profile {args.profile} is for {mode}, not {args.chip_mode}",
              file=sys.stderr)
        return 2
    if not args.bank and args.profile not in ("necopn", "ibgm", "gbgm"):
        print("至少需要一个 --bank <file.wopn>", file=sys.stderr)
        return 2
    for p in args.bank:
        if not os.path.exists(p):
            print(f"bank not found: {p}", file=sys.stderr)
            return 2

    banks = BankSet.load(args.bank, args.bank_gain_db or None) if args.bank else BankSet()
    if args.list:
        print(banks.describe())
        print("profiles:", ", ".join(PROFILES))
        return 0
    if not banks.melodic and args.profile not in ("necopn", "ibgm", "gbgm"):
        print("WOPN 里没有 melodic bank", file=sys.stderr)
        return 2

    core = YmfmCore(clock=(args.clock or (7_987_200 if args.profile == "gbgm"
                                           else 8_000_000)),
                    rhythm_rom=args.rhythm_dir or None)
    init_core(core)
    rhythm = Rhythm(core, args.drum_atten_db) if args.rhythm_dir else None
    ssg = Ssg3(core, args.ssg_atten_db,
               drum_atten_db=args.ssg_drum_atten_db)
    kwargs = {}
    if args.profile == "opn":
        ssg_ch = [int(x) for x in args.ssg_channels.replace(" ", "").split(",")
                  if x.strip().isdigit()]
        kwargs["ssg_channels"] = ssg_ch
    elif args.profile == "ibgm":
        kwargs["rhythm_on"] = (not args.ibgm_ssg_drums) and bool(args.rhythm_dir)
        kwargs["remap_channels"] = ("dynamic" if args.remap_dynamic
                                    else ("static" if args.remap else False))
    elif args.profile == "gbgm":
        kwargs["remap_channels"] = args.remap
        if args.gbgm_tick_hz > 0:
            kwargs["tick_hz"] = args.gbgm_tick_hz
    profile = cls(core, banks, rhythm, ssg, **kwargs)

    data = open(args.midi, "rb").read()
    events, _tpq, total_sec = parse_smf(data)
    if args.duration:
        events = [e for e in events if e.t <= args.duration]
        total_sec = min(total_sec, float(args.duration))
    if hasattr(profile, "set_events"):
        profile.set_events(events, _tpq)
    if args.profile == "gbgm" and args.gbgm_tick_hz <= 0:
        profile.tick_hz = 1_000_000.0 * _tpq / max(first_tempo(), 1)

    print(f"banks: {len(banks.melodic)} melodic / {len(banks.percussive)} percussive")
    print(f"profile: {args.profile}  chip={args.chip_mode}  "
          f"rhythm={'yes' if (rhythm and rhythm.loaded) else 'no'}  "
          f"drum={args.drum_engine}  ssg={args.ssg_channels}  "
          f"MIDI {total_sec:.1f}s")
    pcm = render(profile, events, total_sec, core.sample_rate(), args.tail)
    if args.master_gain_db:
        g = 10 ** (args.master_gain_db / 20.0)
        a = np.frombuffer(pcm, dtype="<i2").astype(np.float64) * g
        pcm = np.clip(a, -32768, 32767).astype("<i2").tobytes()
    with wave.open(args.out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(core.sample_rate())
        w.writeframes(pcm)
    a = np.frombuffer(pcm, dtype="<i2")
    peak = int(abs(a).max()) if a.size else 0
    rms = float(np.sqrt((a.astype(np.float64) ** 2).mean())) if a.size else 0.0
    print(f"WAV -> {args.out}  {core.sample_rate()}Hz / "
          f"{total_sec + args.tail:.2f}s  peak={peak}/32767  rms={rms:.0f}")
    core.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
