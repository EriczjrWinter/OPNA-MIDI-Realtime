# -*- coding: utf-8 -*-
"""Multiple WOPN banks + MIDI CC0/32 bank select."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from wopn import WopnBank, WopnFile, WopnInstrument, load_wopn


@dataclass
class BankRef:
    file: WopnFile
    bank: WopnBank
    gain_db: float = 0.0

    @property
    def label(self) -> str:
        kind = "perc" if self.bank.percussive else "mel"
        return f"{kind}:{self.bank.name or '?'} lsb={self.bank.lsb} msb={self.bank.msb}"


class BankSet:
    def __init__(self):
        self.melodic: List[BankRef] = []
        self.percussive: List[BankRef] = []

    @classmethod
    def load(cls, paths: Sequence[str], gains_db: Optional[Sequence[float]] = None):
        self = cls()
        for i, path in enumerate(paths):
            f = load_wopn(path)
            gain = float(gains_db[i]) if gains_db and i < len(gains_db) else 0.0
            for b in f.melodic:
                self.melodic.append(BankRef(f, b, gain))
            for b in f.percussive:
                self.percussive.append(BankRef(f, b, gain))
        return self

    @staticmethod
    def _real(refs: List[BankRef]) -> List[BankRef]:
        out = []
        for r in refs:
            for inst in r.bank.instruments:
                # A blank WOPN slot can have delay=1/1 and all-zero operators;
                # require at least one non-zero operator byte.
                if inst is not None and any(any(op) for op in inst.ops):
                    out.append(r)
                    break
        return out

    @staticmethod
    def _match(refs: List[BankRef], lsb: int, msb: int) -> Optional[BankRef]:
        for r in refs:
            if r.bank.lsb == lsb and r.bank.msb == msb:
                return r
        return None

    def select_melodic(self, program: int, lsb: int = 0, msb: int = 0):
        refs = self._real(self.melodic)
        if not refs:
            return None
        ref = self._match(refs, lsb, msb) or refs[0]
        return ref, ref.bank.instruments[program & 0x7F]

    def select_percussive(self, note: int, lsb: int = 0, msb: int = 0):
        refs = self._real(self.percussive)
        if not refs:
            return None
        # Prefer banks that actually set percussion_key; this skips the
        # "(empty)" OPN2 melodic bank that NECOPN's WOPN export leaves
        # in the percussive slot.
        keyed = [r for r in refs
                 if any(i is not None and i.perc_key for i in r.bank.instruments)]
        if keyed:
            refs = keyed
        with_note = [r for r in refs
                     if any(i is not None and i.perc_key == note
                            for i in r.bank.instruments)]
        if with_note:
            refs = with_note
        ref = self._match(refs, lsb, msb) or refs[0]
        for inst in ref.bank.instruments:
            if inst is not None and inst.perc_key == note:
                return ref, inst
        return ref, ref.bank.instruments[note & 0x7F]

    def describe(self) -> str:
        lines = []
        for ref in self.melodic:
            lines.append(f"  mel  {ref.label}  gain={ref.gain_db:+.1f} dB  {ref.file.path}")
        for ref in self.percussive:
            lines.append(f"  perc {ref.label}  gain={ref.gain_db:+.1f} dB  {ref.file.path}")
        return "\n".join(lines)
