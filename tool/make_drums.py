# -*- coding: utf-8 -*-
"""Build WOPN2 percussive banks from:
  - D:\\Foobar2000\\soundfont\\FM_drums.txt  (FMMIDI drum kit)
  - D:\\DSH\\FM_DRUM_PATCHES.md              (VGM log patches)

Outputs:
  drums/fmmidi_drums.wopn   full FMMIDI kit (35-81)
  drums/vgm_drums.wopn      VGM patches mapped to GM drum notes (sparse)
  drums/combo_drums.wopn    FMMIDI base + VGM overrides

The WOPN files are local generated data; do not commit them if the source
kits have distribution restrictions.
"""
from __future__ import annotations

import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

FMMIDI_TXT = r"D:\Foobar2000\soundfont\FM_drums.txt"
VGM_MD = r"D:\DSH\FM_DRUM_PATCHES.md"
OUT_DIR = os.path.join(HERE, "drums")

MAGIC = b"WOPN2-B2NK\x00"
EMPTY = bytes(69)


def inst(name: str, fbalg: int, ops, perc_key: int = 0,
         note_offset: int = 0) -> bytes:
    b = bytearray(69)
    nb = name.encode("ascii", "replace")[:31]
    b[0:len(nb)] = nb
    struct.pack_into(">h", b, 32, note_offset)
    b[34] = perc_key & 0x7F
    b[35] = fbalg & 0x3F
    b[36] = 0
    for i, (dtfm, tl, rsatk, amdr, d2r, susrel, ssgeg) in enumerate(ops):
        q = 37 + i * 7
        b[q:q + 7] = bytes([dtfm & 0xFF, tl & 0x7F, rsatk & 0xFF,
                            amdr & 0xFF, d2r & 0xFF, susrel & 0xFF,
                            ssgeg & 0x0F])
    struct.pack_into(">HH", b, 65, 1, 1)
    return bytes(b)


def write_wopn(path: str, perc_name: str, perc: dict[int, bytes]) -> None:
    melodic_name = "OPNA-RT melodic (empty)"
    out = bytearray()
    out += MAGIC
    out += struct.pack("<H", 2)
    out += struct.pack(">HH", 1, 1)          # 1 melodic + 1 percussive bank
    out += bytes([0x10])                     # lfo=0, chip_type=1 (OPNA)
    out += melodic_name.encode("ascii")[:31].ljust(32, b"\x00") + bytes([0, 0])
    out += perc_name.encode("ascii")[:31].ljust(32, b"\x00") + bytes([0, 0])
    out += EMPTY * 128
    for note in range(128):
        out += perc.get(note, EMPTY)
    open(path, "wb").write(bytes(out))
    print(f"{path}: {len(out)} bytes, {len(perc)} drum notes")


def fmmidi_patches() -> dict[int, tuple[int, tuple]]:
    ns = {}
    exec(open(FMMIDI_TXT, encoding="utf-8").read(), ns)
    bank = ns["DRUM_BANK"]
    out = {}
    for note, e in bank.items():
        ops = []
        for op in e["operators"]:
            ops.append((
                ((op.get("dt", 0) & 7) << 4) | (op.get("mul", 0) & 0x0F),
                op.get("tl", 0) & 0x7F,
                ((op.get("ks", 0) & 3) << 6) | (op.get("ar", 31) & 0x1F),
                (0 << 5) | (op.get("dr", 0) & 0x1F),
                op.get("sr", 0) & 0x1F,
                ((op.get("sl", 0) & 0x0F) << 4) | (op.get("rr", 0) & 0x0F),
                0,
            ))
        fbalg = (e.get("alg", 0) & 7) | ((e.get("fb", 0) & 7) << 3)
        out[note] = (fbalg, tuple(ops))
    return out


def vgm_patches() -> dict[int, tuple[int, tuple, str, int]]:
    tl_map = {}
    tl_path = os.path.join(OUT_DIR, "vgm_tl.json")
    if os.path.exists(tl_path):
        tl_map = json.load(open(tl_path, encoding="utf-8"))
        print(f"raw TL: {len(tl_map)} patches from {tl_path}")
    text = open(VGM_MD, encoding="utf-8").read()
    parts = re.split(r"(?m)^### (\d+)\. (.+)$", text)
    patches = []
    for i in range(1, len(parts), 3):
        num, title, body = int(parts[i]), parts[i + 1], parts[i + 2]
        kind = title.split("（", 1)[0].strip()
        m = re.search(r"ALG=(\d+).*?FB=(\d+)", body)
        if not m:
            continue
        alg, fb = int(m.group(1)), int(m.group(2))
        fbalg = (alg & 7) | ((fb & 7) << 3)
        rows = re.findall(
            r"^\|\s*(\d)\s*\|\s*(0x[0-9A-Fa-f]+)[^|]*\|\s*(\d+)[^|]*\|"
            r"\s*(0x[0-9A-Fa-f]+)[^|]*\|\s*(0x[0-9A-Fa-f]+)[^|]*\|"
            r"\s*(0x[0-9A-Fa-f]+)[^|]*\|\s*(0x[0-9A-Fa-f]+)[^|]*\|",
            body, re.M)
        if len(rows) != 4:
            print(f"skip patch {num}: {len(rows)} rows")
            continue
        ops = []
        for (op, dtfm, tl, rsatk, amdr, d2r, susrel) in rows:
            ops.append((int(dtfm, 16), int(tl), int(rsatk, 16),
                        int(amdr, 16), int(d2r, 16), int(susrel, 16), 0))
        freq = int(re.search(r"出现 (\d+) 次", body).group(1))
        patches.append((num, kind, fbalg, tuple(ops), freq))
    # group by kind, assign to GM notes
    notes_for = {
        "Kick / Low drum": [35, 36],
        "Low tom / Snare": [36, 38, 40, 41, 43],
        "Mid tom / Snare": [45, 47, 48],
        "High tom / Perc": [48, 50],
        "Hat / Cymbal": [42, 44, 46, 49, 51, 57],
    }
    groups = {}
    for p in patches:
        groups.setdefault(p[1], []).append(p)
    out = {}
    for kind, notes in notes_for.items():
        ps = groups.get(kind, [])
        if not ps:
            continue
        ps.sort(key=lambda x: -x[4])
        for j, note in enumerate(notes):
            num, _kind, fbalg, ops, _freq = ps[j % len(ps)]
            raw = tl_map.get(str(num))
            if raw:
                tl = raw["tl"]
                ops = tuple((op[0], tl[i] & 0x7F, op[2], op[3], op[4], op[5], op[6])
                            for i, op in enumerate(ops))
            out[note] = (fbalg, ops, kind, note)
    return out


def main() -> int:
    os.makedirs(OUT_DIR, exist_ok=True)
    fm = fmmidi_patches()
    vg = vgm_patches()
    print(f"FMMIDI notes: {len(fm)}  VGM mapped notes: {len(vg)}")

    fm_inst = {n: inst(f"FMMIDI {n}", fbalg, ops, n) for n, (fbalg, ops) in fm.items()}
    vg_inst = {n: inst(f"VGM {v[2]} {n}", v[0], v[1], n) for n, v in vg.items()}

    write_wopn(os.path.join(OUT_DIR, "fmmidi_drums.wopn"), "FMMIDI drums", fm_inst)
    write_wopn(os.path.join(OUT_DIR, "vgm_drums.wopn"), "VGM drums", vg_inst)

    combo = dict(fm_inst)
    combo.update(vg_inst)
    write_wopn(os.path.join(OUT_DIR, "combo_drums.wopn"), "FMMIDI+VGM combo", combo)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
