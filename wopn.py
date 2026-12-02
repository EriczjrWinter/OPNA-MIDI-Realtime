# -*- coding: utf-8 -*-
"""WOPN / WOPN2 bank loader (libOPNMIDI format, 69-byte instruments).

File layout (v2):
  11B "WOPN2-B2NK\\0"
  u16LE version
  u16BE melodic_banks, u16BE percussive_banks
  u8    (lfo_freq & 0x0F) | (chip_type & 1) << 4
  melodic_banks × (32B name, u8 lsb, u8 msb)
  melodic_banks × 128 × 69B instrument
  percussive_banks × (32B name, u8 lsb, u8 msb)
  percussive_banks × 128 × 69B instrument

Instrument:
  0..31 name, 32..33 s16BE note_offset, 34 percussion_key,
  35 fbalg, 36 lfosens,
  37+7*i .. +6: DT/ML, TL, KS/AR, AM/DR, D2R, SL/RR, SSG-EG
  65..66 u16BE delay_on_ms, 67..68 u16BE delay_off_ms
  delay_on == delay_off == 0 -> empty slot
"""
from __future__ import annotations

import os
import struct
from dataclasses import dataclass, field, replace
from typing import List, Optional

from necopn_base import Voice

MAGIC = b"WOPN2-B2NK\x00"
INS_SIZE = 69

# WOPN stores operators in the human-readable OP1..OP4 order, which maps
# directly to the Voice arrays / SLOT_OFFSET used by Fm6. NECOPN's own export
# packs them in hardware 0x30/0x34/0x38/0x3C order, so that bank needs a swap.
OP_ORDER = (0, 1, 2, 3)
NECOPN_ORDER = (0, 2, 1, 3)


def _name(raw: bytes) -> str:
    return raw.split(b"\x00", 1)[0].decode("ascii", "replace").strip()


@dataclass
class WopnInstrument:
    name: str
    note_offset: int
    perc_key: int
    fbalg: int
    lfosens: int
    ops: tuple          # 4 × (dtfm, tl, rsatk, amdr, d2r, susrel, ssgeg)
    delay_on: int
    delay_off: int
    voice: Voice
    raw: bytes = b""


@dataclass
class WopnBank:
    name: str
    lsb: int
    msb: int
    percussive: bool
    instruments: List[Optional[WopnInstrument]] = field(default_factory=list)


@dataclass
class WopnFile:
    path: str
    version: int
    chip_type: int
    lfo: int
    melodic: List[WopnBank] = field(default_factory=list)
    percussive: List[WopnBank] = field(default_factory=list)


def _voice_from_instrument(ins: bytes, op_order=OP_ORDER) -> Optional[Voice]:
    fbalg = ins[35]
    lfosens = ins[36]
    ops = []
    for i in range(4):
        base = 37 + i * 7
        ops.append(tuple(ins[base:base + 7]))
    delays = struct.unpack_from(">HH", ins, 65)
    if delays[0] == 0 and delays[1] == 0:
        return None

    # reorder WOPN slots -> Voice slot order
    ordered = [ops[i] for i in op_order]
    ar, dr, sr, sl, rr, tl, ks, ml, dt = [], [], [], [], [], [], [], [], []
    for (dtfm, level, rsatk, amdr, d2r, susrel, ssgeg) in ordered:
        dt.append((dtfm >> 4) & 0x07)
        ml.append(dtfm & 0x0F)
        tl.append(level & 0x7F)
        ks.append((rsatk >> 6) & 0x03)
        ar.append(rsatk & 0x1F)
        dr.append(amdr & 0x1F)
        sr.append(d2r & 0x1F)
        sl.append((susrel >> 4) & 0x0F)
        rr.append(susrel & 0x0F)

    return Voice(
        raw=ins,
        head=fbalg,
        ar=tuple(ar), dr=tuple(dr), sr=tuple(sr),
        sl=tuple(sl), rr=tuple(rr), tl=tuple(tl),
        ks=tuple(ks), ml=tuple(ml), dt=tuple(dt),
        slotmask=0x0F,
        shape=0,
        rate_a=0,
        rate_word=0,
        vib_a=0,
        vib_b=0,
        tlscale=0,
        knob=(0, 0, 0, 0),
    )


def _instrument(ins: bytes, op_order=OP_ORDER) -> Optional[WopnInstrument]:
    if len(ins) != INS_SIZE:
        raise ValueError("instrument size")
    voice = _voice_from_instrument(ins, op_order)
    if voice is None:
        return None
    return WopnInstrument(
        name=_name(ins[0:32]),
        note_offset=struct.unpack_from(">h", ins, 32)[0],
        perc_key=ins[34],
        fbalg=ins[35],
        lfosens=ins[36],
        ops=tuple(tuple(ins[37 + i * 7:37 + i * 7 + 7]) for i in range(4)),
        delay_on=struct.unpack_from(">H", ins, 65)[0],
        delay_off=struct.unpack_from(">H", ins, 67)[0],
        voice=voice,
        raw=ins,
    )


def load_wopn(path: str) -> WopnFile:
    data = open(path, "rb").read()
    off = 0

    def take(n: int) -> bytes:
        nonlocal off
        b = data[off:off + n]
        if len(b) != n:
            raise ValueError(f"{path}: truncated at {off:#x}")
        off += n
        return b

    magic = take(11)
    if magic != MAGIC:
        raise ValueError(f"{path}: not a WOPN2 bank ({magic!r})")
    version = struct.unpack("<H", take(2))[0]
    mel_n = struct.unpack(">H", take(2))[0]
    perc_n = struct.unpack(">H", take(2))[0]
    flags = take(1)[0]
    lfo = flags & 0x0F
    chip = (flags >> 4) & 1

    def read_descriptors(n: int) -> List[WopnBank]:
        out = []
        for _ in range(n):
            name = _name(take(32))
            lsb, msb = take(2)
            out.append(WopnBank(name=name, lsb=lsb, msb=msb,
                                percussive=False, instruments=[]))
        return out

    # WOPN2 v2: descriptors for all banks first, then all instruments.
    descriptors = read_descriptors(mel_n + perc_n)
    melodic = descriptors[:mel_n]
    percussive = descriptors[mel_n:]
    for bank in melodic:
        bank.percussive = False
        order = NECOPN_ORDER if "NECOPN" in bank.name.upper() else OP_ORDER
        for _ in range(128):
            bank.instruments.append(_instrument(take(INS_SIZE), order))
    for bank in percussive:
        bank.percussive = True
        order = NECOPN_ORDER if "NECOPN" in bank.name.upper() else OP_ORDER
        for _ in range(128):
            bank.instruments.append(_instrument(take(INS_SIZE), order))

    # NECOPN's WOPN export packs SL/RR as (RR<<4)|SL, unlike the standard
    # WOPN (SL<<4)|RR. Fix those banks so Fm6 writes the correct register.
    for bank in melodic + percussive:
        if "NECOPN" not in bank.name.upper():
            continue
        for inst in bank.instruments:
            if inst is None:
                continue
            v = inst.voice
            inst.voice = replace(v, sl=v.rr, rr=v.sl)

    if off != len(data):
        raise ValueError(f"{path}: trailing {len(data) - off} bytes")
    return WopnFile(path=path, version=version, chip_type=chip,
                    lfo=lfo, melodic=melodic, percussive=percussive)
