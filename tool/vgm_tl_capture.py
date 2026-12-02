# -*- coding: utf-8 -*-
"""Capture the raw TL (0x40+op) of each FM drum patch from its source VGM.

The markdown table only stores a representative TL. This tool parses the
actual .vgz, finds the first register state whose non-TL fields match the
patch (DT/MUL, KS/AR, AM/D1R, D2R, SL/RR, ALG/FB), and records the TL values
currently loaded for those four operators. Output: drums/vgm_tl.json.
"""
from __future__ import annotations

import glob
import gzip
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MD = r"D:\DSH\FM_DRUM_PATCHES.md"
MUSIC = r"D:\music"
OUT = os.path.join(HERE, "drums", "vgm_tl.json")

# VGM command operand lengths for opcode skipping (0 = no operand)
LEN = {
    0x4F: 1, 0x50: 1, 0x51: 1, 0x52: 2, 0x53: 2, 0x54: 2, 0x55: 2,
    0x56: 2, 0x57: 2, 0x58: 2, 0x59: 2, 0x5A: 2, 0x5B: 2, 0x5C: 2,
    0x5D: 2, 0x5E: 2, 0x5F: 2, 0x60: 0, 0x61: 2, 0x62: 0, 0x63: 0,
    0x64: 3, 0x65: 0, 0x66: 0, 0x68: 0, 0x70: 0, 0x71: 0, 0x72: 0,
    0x73: 0, 0x74: 0, 0x75: 0, 0x76: 0, 0x77: 0, 0x78: 0, 0x79: 0,
    0x7A: 0, 0x7B: 0, 0x7C: 0, 0x7D: 0, 0x7E: 0, 0x7F: 0,
    0x80: 1, 0x81: 1, 0x82: 1, 0x83: 1, 0x84: 1, 0x85: 1, 0x86: 1,
    0x87: 1, 0x88: 1, 0x89: 1, 0x8A: 1, 0x8B: 1, 0x8C: 1, 0x8D: 1,
    0x8E: 1, 0x8F: 1, 0x90: 1, 0x91: 1, 0x92: 1, 0x93: 1, 0x94: 1,
    0x95: 1, 0xA0: 2, 0xC0: 3, 0xE0: 4,
}


def parse_vgm(path: str):
    raw = gzip.open(path, "rb").read()
    off = struct.unpack_from("<I", raw, 0x34)[0] + 0x34
    i = off
    kind = None
    writes = []
    while i < len(raw):
        c = raw[i]
        i += 1
        if c in (0x54, 0x55, 0x56, 0x57, 0x58):
            reg = raw[i]
            val = raw[i + 1]
            i += 2
            if c == 0x54:
                kind = "opm"
                writes.append((reg, val))
            elif c == 0x55:
                kind = "opn"
                writes.append((reg, val))
            elif c == 0x56:
                kind = "opna"
                writes.append((reg, val))
            # 0x57/0x58: SSG/ADPCM, ignored
            continue
        if c == 0x67:
            # 67 66 type size[4] data
            i += 2  # 0x66, type
            size = struct.unpack_from("<I", raw, i)[0]
            i += 4 + size
            continue
        if c in LEN:
            i += LEN[c]
            continue
        # unknown opcode: stop; patches are usually early
        break
    return kind, writes


def parse_patches():
    text = open(MD, encoding="utf-8").read()
    parts = re.split(r"(?m)^### (\d+)\. (.+)$", text)
    patches = []
    for i in range(1, len(parts), 3):
        num, title, body = int(parts[i]), parts[i + 1], parts[i + 2]
        sm = re.search(r"来源：(.+)", body)
        if not sm:
            continue
        source_text = sm.group(1)
        chunks = re.findall(r"`([^`]+)`", source_text)
        sources = []
        for chunk in chunks:
            sources += [x.strip() for x in chunk.split(",") if x.strip()]
        if not sources:
            sources = [x.strip() for x in source_text.split(",")
                       if x.strip().endswith(".vgz")]
        if not sources:
            continue
        m = re.search(r"ALG=(\d+).*?FB=(\d+)", body)
        if not m:
            continue
        fbalg = (int(m.group(1)) & 7) | ((int(m.group(2)) & 7) << 3)
        rows = re.findall(
            r"^\|\s*(\d)\s*\|\s*(0x[0-9A-Fa-f]+)[^|]*\|\s*(\d+)[^|]*\|"
            r"\s*(0x[0-9A-Fa-f]+)[^|]*\|\s*(0x[0-9A-Fa-f]+)[^|]*\|"
            r"\s*(0x[0-9A-Fa-f]+)[^|]*\|\s*(0x[0-9A-Fa-f]+)[^|]*\|",
            body, re.M)
        if len(rows) != 4:
            continue
        ops = []
        for (_op, dtfm, tl, rsatk, amdr, d2r, susrel) in rows:
            ops.append((int(dtfm, 16), int(tl), int(rsatk, 16),
                        int(amdr, 16), int(d2r, 16), int(susrel, 16), 0))
        patches.append(dict(num=num, title=title, sources=sources,
                            fbalg=fbalg, ops=tuple(ops)))
    return patches


def index_vgm():
    idx = {}
    for root, _dirs, files in os.walk(MUSIC):
        for fn in files:
            if fn.lower().endswith(".vgz"):
                idx.setdefault(fn, []).append(os.path.join(root, fn))
    return idx


def match_one(kind: str, writes, patch):
    ops = patch["ops"]
    fbalg = patch["fbalg"]
    if kind == "opm":
        opoff = (0, 8, 16, 24)
        base_dt, base_ks, base_am, base_d2, base_sl = 0x20, 0x60, 0x80, 0xA0, 0xC0
        base_tl, base_alg = 0x40, 0xE0
        nch = 8
    else:
        opoff = (0, 4, 8, 12)
        base_dt, base_ks, base_am, base_d2, base_sl = 0x30, 0x50, 0x60, 0x70, 0x80
        base_tl, base_alg = 0x40, 0xB0
        nch = 6
    regs = {}
    for reg, val in writes:
        regs[reg] = val
        for c in range(nch):
            if regs.get(base_alg + c) != fbalg:
                continue
            ok = True
            for j in range(4):
                t = ops[j]
                if (regs.get(base_dt + opoff[j] + c) != (t[0] & 0xFF) or
                        regs.get(base_ks + opoff[j] + c) != (t[2] & 0xFF) or
                        regs.get(base_am + opoff[j] + c) != (t[3] & 0xFF) or
                        regs.get(base_d2 + opoff[j] + c) != (t[4] & 0xFF) or
                        regs.get(base_sl + opoff[j] + c) != (t[5] & 0xFF)):
                    ok = False
                    break
            if not ok:
                continue
            tl = []
            for j in range(4):
                v = regs.get(base_tl + opoff[j] + c)
                if v is None:
                    ok = False
                    break
                tl.append(v)
            if ok:
                return tl, c
    return None


def main() -> int:
    patches = parse_patches()
    idx = index_vgm()
    result = {}
    for p in patches:
        found = None
        for src in p["sources"]:
            for path in idx.get(src, []):
                try:
                    kind, writes = parse_vgm(path)
                except Exception as e:
                    print(f"patch {p['num']}: {src}: {e}")
                    continue
                if kind is None:
                    continue
                got = match_one(kind, writes, p)
                if got:
                    found = (got, kind, path)
                    break
            if found:
                break
        if found:
            (tl, ch), kind, path = found
            result[str(p["num"])] = {"tl": tl, "channel": ch,
                                     "kind": kind, "source": os.path.basename(path),
                                     "path": path}
            print(f"patch {p['num']:2d}: TL={tl} ch={ch} {kind} {os.path.basename(path)}")
        else:
            print(f"patch {p['num']:2d}: NO MATCH ({p['sources']})")
            # global fallback: the table's source attribution can be wrong
            paths = []
            seen = set()
            for src in p["sources"]:
                for path in idx.get(src, []):
                    if path not in seen:
                        seen.add(path)
                        paths.append(path)
            for fn, plist in idx.items():
                for path in plist:
                    if path not in seen:
                        seen.add(path)
                        paths.append(path)
            for path in paths:
                try:
                    kind, writes = parse_vgm(path)
                except Exception:
                    continue
                if kind is None:
                    continue
                got = match_one(kind, writes, p)
                if got:
                    (tl, ch) = got
                    result[str(p["num"])] = {"tl": tl, "channel": ch,
                                             "kind": kind,
                                             "source": os.path.basename(path),
                                             "path": path,
                                             "global_search": True}
                    print(f"  -> global: TL={tl} ch={ch} {kind} "
                          f"{os.path.basename(path)}")
                    break
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(result, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(result)}/{len(patches)} -> {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
