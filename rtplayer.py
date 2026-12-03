# -*- coding: utf-8 -*-
"""OPNA-RT realtime CLI."""
from __future__ import annotations

import argparse
import os
import sys
import time

from session import Config, Session


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="OPNA-RT realtime player")
    ap.add_argument("midi", nargs="?", default="")
    ap.add_argument("--bank", action="append", default=[])
    ap.add_argument("--bank-gain-db", action="append", type=float, default=[])
    ap.add_argument("--profile", default="ibgm",
                    choices=("necopn", "ibgm", "gbgm", "opn"))
    ap.add_argument("--chip-mode", default="opna", choices=("opna", "opn"))
    ap.add_argument("--rhythm-dir", default="")
    ap.add_argument("--drum-engine", default="rhy", choices=("rhy", "fm", "off"))
    ap.add_argument("--ssg-channels", default="3,4,5")
    ap.add_argument("--ssg-atten-db", type=float, default=2.0)
    ap.add_argument("--ssg-drum-atten-db", type=float, default=0.0)
    ap.add_argument("--ibgm-ssg-drums", action="store_true",
                    help="IBGM: force SSG-drum fallback instead of RHY")
    ap.add_argument("--gbgm-tick-hz", type=float, default=0.0,
                    help="GBGM host tick rate; 0 = auto from first tempo/division")
    ap.add_argument("--remap", action="store_true",
                    help="IBGM static ch10-15 remap; GBGM static remap")
    ap.add_argument("--remap-dynamic", action="store_true",
                    help="IBGM dynamic ch10-15 remap (not used by GBGM)")
    ap.add_argument("--drum-atten-db", type=float, default=0.0)
    ap.add_argument("--master-gain-db", type=float, default=0.0)
    ap.add_argument("--volume", type=float, default=1.0)
    ap.add_argument("--device", type=int, default=None)
    ap.add_argument("--blocksize", type=int, default=256)
    ap.add_argument("--sr", type=int, default=48_000)
    ap.add_argument("--tail", type=float, default=1.0)
    ap.add_argument("--duration", type=float, default=None)
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--export", default="")
    ap.add_argument("--vgm", default="",
                    help="also write a single-OPNA VGM while exporting/playing")
    ap.add_argument("--list-devices", action="store_true")
    ap.add_argument("--gui", action="store_true")
    return ap.parse_args(argv)


def list_devices() -> None:
    import sounddevice as sd
    print(sd.query_devices())


def make_session(args) -> Session:
    if not args.midi or not os.path.exists(args.midi):
        raise SystemExit(f"MIDI not found: {args.midi}")
    if not args.bank and args.profile not in ("necopn", "ibgm", "gbgm"):
        raise SystemExit("至少需要一个 --bank <file.wopn>")
    cfg = Config(
        midi=args.midi, banks=args.bank, bank_gains=args.bank_gain_db,
        profile=args.profile, chip_mode=args.chip_mode,
        rhythm_dir=args.rhythm_dir, drum_engine=args.drum_engine,
        ssg_channels=args.ssg_channels, ssg_atten_db=args.ssg_atten_db,
        ssg_drum_atten_db=args.ssg_drum_atten_db,
        ibgm_rhy=not args.ibgm_ssg_drums,
        gbgm_tick_hz=args.gbgm_tick_hz,
        ibgm_remap=("dynamic" if args.remap_dynamic
                    else ("static" if args.remap else "off")),
        remap=args.remap,
        drum_atten_db=args.drum_atten_db,
        master_gain_db=args.master_gain_db, volume=args.volume,
        clock=(7_987_200 if args.profile == "gbgm" else 8_000_000),
        device=args.device, blocksize=args.blocksize, sr_out=args.sr,
        tail=args.tail, loop=args.loop, duration=args.duration,
        vgm_path=args.vgm,
    )
    return Session(cfg)


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.list_devices:
        list_devices()
        return 0
    if args.gui:
        from app import main as app_main
        app_main()
        return 0

    s = make_session(args)
    if args.export:
        print(f"export -> {args.export}  {s.total_sec:.1f}s + {args.tail:.1f}s tail")
        s.render_wav(args.export, sr_out=args.sr,
                     progress=lambda p: print(f"\r{p*100:5.1f}%", end="", flush=True))
        print()
        s.close()
        return 0

    s.play()
    print(f"playing: {os.path.basename(args.midi)}  "
          f"{args.profile}/{args.chip_mode}  {s.total_sec:.1f}s  "
          f"dev={args.device if args.device is not None else 'default'}")
    try:
        while s.playing:
            time.sleep(0.1)
            print(f"\r{s.position():6.2f} / {s.total_sec:6.2f}s", end="", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        s.stop()
        s.close()
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
