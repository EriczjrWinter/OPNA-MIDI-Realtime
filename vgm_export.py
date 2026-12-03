# -*- coding: utf-8 -*-
"""Export a single-OPNA VGM through the real player core.

This is the first end-to-end prototype: it renders the song through Session
with a VgmCaptureCore tee, writes the VGM, and discards the temporary WAV.
"""
from __future__ import annotations

import argparse
import os
import tempfile

from session import Config, Session


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="OPNA-RT single-OPNA VGM export")
    ap.add_argument("midi")
    ap.add_argument("out", help="output .vgm")
    ap.add_argument("--profile", default="ibgm",
                    choices=("necopn", "ibgm", "gbgm", "opn"))
    ap.add_argument("--chip-mode", default=None, choices=("opna", "opn"))
    ap.add_argument("--bank", action="append", default=[])
    ap.add_argument("--rhythm-dir", default="")
    ap.add_argument("--ssg-channels", default="3,4,5")
    ap.add_argument("--duration", type=float, default=10.0)
    ap.add_argument("--tail", type=float, default=0.5)
    ap.add_argument("--clock", type=int, default=0,
                    help="0 = 7,987,200 for gbgm, 8,000,000 otherwise")
    ap.add_argument("--gbgm-tick-hz", type=float, default=0.0)
    ap.add_argument("--remap", action="store_true",
                    help="IBGM static / GBGM static remap")
    ap.add_argument("--remap-dynamic", action="store_true",
                    help="IBGM dynamic remap")
    args = ap.parse_args(argv)

    chip = args.chip_mode or ("opn" if args.profile in ("gbgm", "opn") else "opna")
    clock = args.clock or (7_987_200 if args.profile == "gbgm" else 8_000_000)
    ibgm_remap = ("dynamic" if args.remap_dynamic
                  else ("static" if args.remap else "off"))
    cfg = Config(
        midi=args.midi,
        banks=args.bank,
        profile=args.profile,
        chip_mode=chip,
        rhythm_dir=args.rhythm_dir,
        ssg_channels=args.ssg_channels,
        duration=args.duration,
        tail=args.tail,
        clock=clock,
        vgm_path=args.out,
        gbgm_tick_hz=args.gbgm_tick_hz,
        remap=args.remap,
        ibgm_remap=ibgm_remap,
    )
    s = Session(cfg)
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    try:
        s.render_wav(tmp.name, sr_out=44_100)
    finally:
        s.close()
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
    print(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
