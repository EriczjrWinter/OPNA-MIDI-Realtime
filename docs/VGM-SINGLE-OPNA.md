# Single-OPNA VGM output — merge the two 3-channel instances

Local working clone: `D:\music\OPNA-RT-VGM`
Baseline commit: `eeb9992` (`baseline: OPNA-RT before dual-OPNA VGM work`)

Correction after the design discussion: the target is **one ordinary YM2608
(OPNA)** playing a normal single-chip VGM, not a two-chip VGM with the
`0x40000000` “second YM2608” flag. NECOPN/IBGM’s `2 × 3` model has to be
**merged into one chip’s six FM channels** before writing the VGM. The
`mid2vgm -5` dual format is still useful as a contrast/control, but it is not
the output format we want.

The main `D:\music\OPNA-RT` and upload tree are untouched.

## 1. What the VGM stream should look like

For a single YM2608:

- header offset `0x48` = one YM2608 clock, **without** bit 30;
- VGM version `0x160`, **128-byte header** (VGM 1.60 canonical);
- data offset at `0x34`, relative to `0x34`; use `0x4C` so the stream starts at `0x80`;
- `0x18` = total wait samples; `0x24` is the **rate-scaling field**, not the
  sample rate; use `0` (or 50/60), never 44100;
- `0x56` = YM2608 port 0 (chip0: FM ch0-2, SSG, RHY);
- `0x57` = YM2608 port 1 (chip1: FM ch3-5 / ADPCM);
- `0x61 nn nn` wait, `0x62` 735 samples, `0x66` end;
- **no `0xA6/0xA7`** and **no `0x40000000`** — those are for a second
  physical YM2608, which ordinary OPNA hardware does not have.

The first prototype already used the canonical `0x80` header size / `0x4C`
data offset, but it wrote `rate=44100`. That is the wrong field: `0x24` is
rate scaling, so it must be `0`. The corrected prototype is:

```text
0x04 = EOF
0x08 = 0x160
0x18 = total wait samples (11025 in the test file)
0x24 = 0
0x34 = 0x4C   # data starts at 0x80
0x48 = YM2608 clock
```

Reference: [VGM Spec v1.60](https://www.smspower.org/uploads/Music/vgmspec160.txt),
[VGM Specification](https://vgmrips.net/wiki/VGM_Specification).

Our `ChipCore` uses `port 0` / `port 1` for the two 3-channel instances:

```text
port 0 = instance 0: FM ch0-2, SSG, RHY
port 1 = instance 1: FM ch3-5
reg bit 8 (0x100) = extended register group
```

So the merge is:

```python
chip = port & 1
if reg & 0x100:
    # extended group: keep separate / check against VGM later
    ...
cmd = 0x57 if chip else 0x56
vgm_reg = reg & 0xFF
```

**Key-on is a port-0 register.** The reference `AZUMI.VGM` has 2,790
`0x57` writes but **no `0x57 0x28`**; every key-on is `0x56 0x28` with
global channels 0-6. For the second 3-channel instance, the exporter must
move `0x28` to `0x56` and add 4 to the low nibble; other port-1 registers
stay on `0x57`.

In other words:

- instance 0 writes -> port 0 -> `0x56`;
- instance 1 writes -> port 1 -> `0x57`;
- no second chip instance is created in the VGM header;
- SSG/RHY are instance 0 only, so they stay on `0x56`.

## 2. Why this is not the `mid2vgm -5` format

`mid2vgm-beta5` supports `-5 = 2x YM2608`; its output was parsed as a control:

| file | size | clock @0x48 | 0x56 | 0x57 | 0xA6 | 0xA7 | data blocks |
|---|---:|---|---:|---:|---:|---:|---:|
| `5.mid`, `-5 -d2` | 31990 | `0x407A1200` | 3053 | 2458 | 2762 | 2045 | 0 |
| `Z1BG05.MID`, `-5 -d2` | 56782 | `0x407A1200` | 5714 | 3870 | 4353 | 3359 | 0 |

That is a **two-chip** VGM: bit 30 in the clock, and `0xA6/0xA7` for the
second chip. It is useful to prove how dual chips are encoded, but it is not
playable on a stock single-OPNA DOS VGM player/hardware.

The single-OPNA target instead uses only `0x56/0x57`; the two 3-channel
instances are folded into the one chip’s ch0-5.

## 3. RHY: not written as samples or “ROM data”

`Z1BG05`’s dual VGM contains **482 RHY register writes** and **0 `0x67` data
blocks**. The writes are ordinary `0x56` writes to chip0 registers:

```text
0x10, 0x11, 0x18, 0x19, 0x1A, 0x1B
```

The YM2608 rhythm samples are the chip’s built-in rhythm ROM. A standard VGM
player with a YM2608 core already has that ROM; the VGM itself only contains
the trigger/level/global-volume registers. This is why `mid2vgm` can emit RHY
with no data block.

For our player:

- Capture RHY register writes exactly like any other chip0 write; no sample
  data, no `RHY/*.wav` bytes, no data block;
- Our `RHY/*.wav` files are renderer-side samples for `YmfmCore`/`Rhythm`;
  they are **not** VGM data and cannot be written as `0x56` payload;
- If the target VGM player’s YM2608 rhythm ROM matches the one our WAVs came
  from, playback matches;
- A **custom** RHY sample set cannot be embedded in standard VGM. That would
  require a non-standard data block / player extension, not a normal
  “put the WAV in the VGM ROM” operation.

## 4. Proposed capture layer

Keep the profile/core untouched; put a VGM tee next to the core:

```text
Session/Renderer
  -> core.write(port, reg, val)
      -> YmfmCore.write(...)          # audio
      -> VgmCapture.write(...)        # 0x56/0x57 + 44100 waits
```

`VgmCapture`:

1. Receives the same `port/reg/val` as `ChipCore.write()`;
2. Maps `port 0/1` to `0x56/0x57`; no `0xA6/0xA7`;
3. Converts event time to 44100 samples and emits waits;
4. Emits `0x66` at end;
5. Builds a single-YM2608 header (`0x48 = clock`, no bit 30);
6. Never writes RHY WAV data.

The first prototype can wrap `YmfmCore` without changing `IbgmProfile`,
`NecopnSystem`, or the Renderer.

### 4.1 End-to-end capture result (2026-12-03)

Implemented in this clone:

- `vgm_capture.py` — `VgmCaptureCore` tee around `YmfmCore`;
- `vgm_export.py` — CLI (`midi out --profile ...`);
- `Session(vgm_path=...)` — writes the VGM while rendering;
- `Renderer` sets the capture timestamp before dispatch/tick.

Measured with `5.mid`, 2.0 s + 0.5 s tail, 8 MHz:

| profile | VGM size | clock | 0x56 | 0x57 | 0xA6/0xA7 | RHY writes | data blocks |
|---|---:|---|---:|---:|---:|---:|---:|
| `ibgm` | 11913 | 0x7A1200 | 2851 | 900 | 0 | 8 | 0 |
| `necopn` | 5364 | 0x7A1200 | 1662 | 56 | 0 | 12 | 0 |

Both files use the 128-byte header, data offset `0x4C`, total samples
`110250` (2.5 s at 44100), and no second-chip commands. `0x56` is the
single chip’s port 0, `0x57` its port 1. RHY is only `0x56`.

The capture path is now testable with:

```bash
python vgm_export.py D:\music\5.mid export_5.vgm \
  --profile ibgm --rhythm-dir RHY --duration 2
```

This still does not embed RHY WAV data; standard VGM playback uses the
YM2608 rhythm ROM.

## 5. Profile matrix

| profile | source model | VGM header | FM merge | SSG/RHY |
|---|---|---|---|---|
| `necopn` | 2×3 logical instances | one YM2608 clock | port0 + port1 = 6 FM | chip0 only |
| `ibgm` | 2×3 logical instances | one YM2608 clock | port0 + port1 = 6 FM | chip0 only |
| `gbgm` | one YM2608 | one YM2608 clock | port0 (ch0-2) | chip0 |
| `opn` | one YM2608 | one YM2608 clock | port0 (ch0-2) | chip0 |

For `necopn`/`ibgm`, the existing `_w()` already writes ch3-5 with `reg - 3`
on port 1; that is exactly the register number expected by the single
YM2608’s port 1. The VGM capture therefore does **not** renumber; it only
selects `0x56` vs `0x57`.

## 6. Open questions

1. **Extended registers (`reg & 0x100`)**: FM/SSG/RHY are below `0x100`.
   If ADPCM/extended writes appear, decide whether they belong on `0x57`
   or need a different VGM path. Do not silently fold them.
2. **Clock**: use the same clock as the profile’s audio core
   (`7,987,200` for GBGM reference; `8,000,000` for NECOPN/IBGM) and verify
   the VGM player’s pitch.
3. **RHY ROM**: confirm the DOS VGM player uses the standard YM2608 rhythm
   ROM. If it uses a modified ROM, we need a player-side ROM, not a VGM block.
4. **VGM 1.60**: confirm the DOS player accepts version `0x160`; the
   `mid2vgm` reference uses it.
5. **Hardware truth**: verify that NECOPN’s two 3-channel instances are
   really logical halves of one OPNA for the target; if a song relies on two
   physical OPNA chips, one-chip merging changes polyphony/routing.

## 7. Next steps

1. Update `vgm_writer.py` to single-OPNA header/commands.
2. Add a `VgmCapture` wrapper around `YmfmCore`.
3. Export a short `necopn`/`ibgm` sequence and inspect:
   - no `0xA6/0xA7`;
   - FM ch0-2 on `0x56`, ch3-5 on `0x57`;
   - RHY/SSG on `0x56`;
   - no data blocks.
4. Play it on a DOS VGM player with one OPNA and compare to the renderer.
5. Wire VGM export into `Session` and the CLI/GUI.

### 7.1 Additional coverage (after the first IBGM/NECOPN test)

- `gbgm` 2 s: 281301 B, clock `0x79E000`, 0x56/0x57 = 85883/27, no 0xA6/A7, no data blocks;
- `opn` 2 s (`GBGM_GM.WOPN`): 5925 B, clock `0x7A1200`, 0x56/0x57 = 1663/27, no 0xA6/A7;
- `rtplayer --vgm out.vgm --export out.wav` works;
- GUI has an `Export VGM` button next to `Export WAV`;
- `PGM_36` full 51.741 s: 187338 B, 0x56/0x57 = 42034/16635, RHY 1067, no blocks.

## 8. Reference files

- `D:\music\mid2vgm-beta5\mid2vgm.no` — `chipclocks.d`, `vgmheader`, command tables;
- `D:\music\mid2vgm-beta5\z1_dual.vgm` — dual-chip control (not target);
- `D:\music\mid2vgm-beta5\test_dual.vgm` — dual-chip control;
- this clone’s `vgm_writer.py` — single-OPNA prototype.
