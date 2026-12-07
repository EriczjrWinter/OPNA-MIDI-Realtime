# OPNA-RT v1.5.1

[English](README.md) | [日本語](README_ja.md) | [简体中文](README_zh.md)

A software player for the Yamaha YM2608 (OPNA) and OPN family. OPNA modes use
faithful reimplementations of two PC-98 drivers: **NECOPN** and **IBGM**.
OPN mode keeps a generic 3 FM + 3 SSG voice layout and a GBGM-derived profile.

## v1.5.1 update

- Fixed the overly narrow SMF tempo validation.
- Accepts the full 24-bit tempo range, so slow-tempo driver MIDI files are no longer replayed at 120 BPM.
- Guarded `tick_to_sec` against zero tempo.

## v1.5 highlights

- IBGM `REMAP` (`off / static / dynamic`) and independent `POLY`
  (`off / borrow / steal`) are available in both players.
- Remap/poly ownership and channel-state isolation: program, volume, expression
  and pan are restored when a fixed channel reclaims a borrowed lane.
- `OPNA-RT-UI.exe` adds the visualizer, DEBUG page, playlist drawer, CRT filter,
  persistent settings and background export.
- Long-session UI memory growth and DEBUG redraw churn were fixed.

## Profiles

| Profile | Chip | Voices | WOPN | RHY | SSG |
|---|---|---|---|---|---|
| `necopn` | OPNA | 6 FM + native RHY | no (built-in `fixed_bank`) | yes | not used |
| `ibgm` | OPNA | 6 FM + 3 SSG + native RHY | no (built-in IBGM tables) | yes | fixed ch6-8 |
| `gbgm` | OPN | 3 FM + 3 SSG + ch9 SSG drums | no (built-in GBGM tables) | no | fixed ch3-5 |
| `opn` | OPN | 3 FM + 3 SSG | yes | no | assignable ch3-5 |

`gm` and `max` were removed. WOPN is now used only by the generic `opn` profile.

## Driver origins and credits

| Model | Original driver | Author / origin | Reverse-engineering source |
|---|---|---|---|
| `necopn` | `NECOPN.DRV` | NEC PC-9821 / Windows 95 MIDI driver | [necopn-drv-reverse](https://github.com/EriczjrWinter/necopn-drv-reverse) |
| `ibgm` | `IBGM.EXE` (17 KB) | **Kuni & T.Ike**; photog_98 (Sunsoft) | [pc98-midi-drivers](https://github.com/EriczjrWinter/pc98-midi-drivers) |
| `gbgm` | `GBGM.EXE` (16448 B) + `gbgmp.com` | **Glodia / ZAVAS II -メヒテの大予言-**; no internal signature, credited to the game | [pc98-midi-drivers](https://github.com/EriczjrWinter/pc98-midi-drivers) |
| `opn` | Yamaha YM2608 (OPNA/OPN), 3 FM + 3 SSG | Yamaha | generic profile in this project |

- `fmgen` / `core/necopna_fmgen.dll`: **cisc**; see `core/LICENSE-fmgen.txt`.
- WOPN format and bank layout: **Vitaliy Novichkov (Wohlstand)**, libOPNMIDI / OPN2BankEditor.
- The reverse-engineering documents and tables are maintained in
  [necopn-drv-reverse](https://github.com/EriczjrWinter/necopn-drv-reverse) and
  [pc98-midi-drivers](https://github.com/EriczjrWinter/pc98-midi-drivers).
- This repository ships register data and reimplementation code only. It does not
  ship the original drivers, WOPN melody banks, or RHY samples.

## Architecture

```
core/necopna_fmgen.dll     fmgen OPNA x2 (6 FM + SSG + native RHY)
wopn.py / bank.py          WOPN2 parser / multi-bank and bank select
fm.py / ssg.py / rhythm.py OPNA FM, SSG and RHY register layer
necopn_driver.py           NECOPN.DRV behavior (NecopnSystem)
fixed_bank.py              NECOPN 128-voice register bank + FMOCTAVE
ibgm_player.py             IBGM native model (ch0-5 FM / ch6-8 SSG / ch9 RHY)
ibgm_profile.py            IBGM adapter for the Renderer
ibgm_tables/*.json         IBGM 128 voices, RHY/SSG drums, preamble
gbgm_player.py             GBGM native model (ch0-2 FM / ch3-5 SSG / ch9 drums)
gbgm_profile.py            GBGM adapter for the Renderer
gbgm_tables/*.json         GBGM 128 voices, SSG drum streams, preamble
profiles.py                necopn / ibgm / gbgm / opn registry
rt_engine.py               sample-accurate Renderer, 55 555 -> 48 000 resampler
session.py                 Config / Session, pre-roll seek, loop reset
rtplayer.py                realtime CLI / export / device list
app.py                     tkinter GUI (Chinese/English selector)
build_exe.ps1              PyInstaller one-file EXE
```

## Requirements

```
python -m pip install -r requirements.txt
```

`core/necopna_fmgen.dll` and the `ibgm_tables/` / `gbgm_tables/` JSON files are
required. WOPN banks, RHY samples and FM drum data are user-supplied.

## Usage

```bash
# NECOPN: no WOPN
python opna_rt.py song.mid -o necopn.wav \
  --profile necopn --chip-mode opna \
  --rhythm-dir RHY

# IBGM native: no WOPN
python opna_rt.py song.mid -o ibgm.wav \
  --profile ibgm --chip-mode opna \
  --rhythm-dir RHY

# IBGM without RHY: SSG-drum fallback
python opna_rt.py song.mid -o ibgm_ssg.wav \
  --profile ibgm --chip-mode opna --ibgm-ssg-drums

# IBGM optional channel remap (ch10-15 only; default off)
python opna_rt.py song.mid -o ibgm_remap.wav \
  --profile ibgm --rhythm-dir RHY --remap

# dynamic remap (per-event allocation; static/dynamic only differ on 16-ch files)
python opna_rt.py song.mid -o ibgm_dynamic.wav \
  --profile ibgm --rhythm-dir RHY --remap-dynamic

# GBGM native: no WOPN; host tick rate optional
python opna_rt.py song.mid -o gbgm.wav \
  --profile gbgm --chip-mode opn --gbgm-tick-hz 105

# OPN: 3 FM + 3 SSG; WOPN required
python opna_rt.py song.mid -o opn.wav \
  --profile opn --chip-mode opn \
  --bank GBGM_GM.WOPN --ssg-channels 3,4,5

# Realtime / export / devices / GUI
python rtplayer.py song.mid --profile ibgm --rhythm-dir RHY --export out48.wav
python rtplayer.py --list-devices
python rtplayer.py --gui
```

`--ssg-channels` only affects `opn`. `ibgm`/`gbgm` use fixed SSG maps.
IBGM remap is three-state (`off` / `static` / `dynamic`, default off):
`--remap` = static, `--remap-dynamic` = dynamic. GBGM keeps only static
`--remap` and defaults to off; do not use dynamic for GBGM.

## GUI

The GUI defaults to English and has a Chinese/English language selector at the
bottom. `python app.py --lang zh` (or `--lang en`) sets it explicitly; the choice
is saved in `gui_config.json`. WOPN, drum WOPN and RHY directory are path fields.
Controls enable/disable per profile:

- `necopn`: no WOPN, RHY available, SSG disabled;
- `ibgm`: no WOPN, RHY available, SSG fixed ch6-8, `IBGM SSG-drum fallback`
  and `IBGM REMAP` available;
- `gbgm`: no WOPN, built-in GBGM tables, fixed SSG ch3-5 + ch9 drums;
- `opn`: WOPN required, SSG channels editable.

`Volume` is 0..4 (+12 dB); `Master` and `Bank gain` are ±12 dB. SSG/RHY sliders
are gains (right = louder). Device, loop, seek, export and settings are stored
in `gui_config.json`.

## VGM export

VGM export writes a **single YM2608 (OPNA)** stream, not a two-chip VGM:

```bash
python rtplayer.py song.mid --profile ibgm --rhythm-dir RHY \
  --export out.wav --vgm out.vgm

python vgm_export.py song.mid out.vgm --profile ibgm --rhythm-dir RHY
```

- `necopn`/`ibgm` use two logical 3-channel instances; they are merged into
  one chip: `0x56` = port 0, `0x57` = port 1, no `0xA6/0xA7`;
- `gbgm`/`opn` are already single-chip;
- RHY is register writes only (`0x10/0x11/0x18-0x1B`); the YM2608
  rhythm ROM is built into the chip/core. Our `RHY/*.wav` files are not VGM
  data and are not embedded; standard VGM has no RHY-ROM data block;
- GUI has an `Export VGM` button next to `Export WAV`.

### VGM lesson: `0x28` is a port-0 register

YM2608 key-on `0x28` belongs to port 0; its channel bits are global 0-6.
Port 1 `0x28` is not a key-on. For the second 3-channel instance, the VGM
exporter must move `0x57 0x28` to `0x56 0x28` and add 4 to the low nibble;
all other port-1 writes stay on `0x57`.

A known-good single-OPNA VGM (`AZUMI.VGM`) has 2,790 `0x57` writes but zero
`0x57 0x28`; every key-on is `0x56 0x28` with channels 0-6. Byte-identical
register counts do not prove playback: always verify with a known-good file
and a minimal probe.

## UI player (optional)

`OPNA-RT-UI.exe` is the visualizer/player build; `OPNA-RT.exe` remains the
simple player. The UI build is Windows-only. For the IBGM `REMAP` / `POLY` combinations, see [docs/IBGM-REMAP-POLY-STATE-ISOLATION.md](docs/IBGM-REMAP-POLY-STATE-ISOLATION.md).

What it adds:

- **L0/L1**: transport, seek, time, channel activity, piano roll, zoom, follow.
- **L2**: oscilloscope, spectrum and register log.
- **L3**: `REGS`, `DRIVER`, `WORK` and `DEBUG` panes. `WORK` is a synthetic
  driver-work view, not PC-98 RAM. `DEBUG` has slot mute/solo, six RHY drum
  lamps, FM program/algorithm/TL, and a register-derived level bar.
- **Playlist**: `PLAYLIST` opens a drawer that scans the current MIDI folder;
  double-click or Enter loads a track, `<` / `>` steps, `Esc` closes it.
- **Recent files**: `File > Recent`, up to 10 entries.
- **CRT**: optional canvas-only scanlines plus red/blue chromatic fringing.
  It never uses a blocking overlay window.
- **Export**: WAV/VGM export runs in a worker thread with progress and cancel.

Transport:

- Space: play/pause; Left/Right: seek 5 s; Home/End: start/end; Ctrl+O: open.
- `LOOP` loops the whole song; `FOLLOW` pages the piano roll with the playhead.

Settings persist in `%APPDATA%\OPNA-RT-UI\ui_config.json` (profile, bank, RHY,
device, volume, SSG/RHY attenuation, loop, remap, follow, zoom, geometry,
recent files, CRT).

Known limitations:

- no drag-and-drop;
- no A/B loop region, only whole-song loop;
- the playlist is a folder scan and is not persisted;
- L4 (real PC-98 CPU/RAM) is intentionally not implemented.

Build:

```powershell
powershell -ExecutionPolicy Bypass -File build_exe_ui.ps1
```

The UI bundles the OFL-1.1 Cubic 11 pixel font; see
`fonts/Cubic-11-NOTICE.txt` and <https://github.com/ACh-K/Cubic-11>.

## WOPN loading

WOPN is used only by `opn`.

- Standard WOPN `operators[0..3]` is human OP1..OP4 order; `Fm6` writes it directly.
- `susrel_80` is `(SL<<4)|RR`.
- NECOPN-exported WOPN uses hardware operator order and `(RR<<4)|SL`; `wopn.py`
  swaps those fields only for banks whose name contains `NECOPN`.
- `Fm6` also writes the `0x90` SSG-EG (`ssgeg`) byte.
- `BankSet` selects melodic/percussive banks by `perc_key` and `note_offset`.
- WOPN v2 (`WOPN2-B2NK`) is supported; v1 and `delay_on/off` scheduling are not.

## SSG pitch

OPNA SSG: `f = 2 MHz / (16 * TP)`, A4 TP = 284; TP = 0 behaves as 4096.
`opn` SSG uses the same WOPN `note_offset` as FM, so the two sections stay in tune.
The mapping follows PCEPSG-RT's `divider_for_note()`.

## IBGM

`ibgm.py` is the fixed model; `fix_*` defaults are on:

- ch3-5 key-on/off writes chip1 `0x28` (the driver wrote chip0 only);
- GM two-sided dB TL curve instead of the driver's steep curve;
- note-off only cuts the matching note, so overlapping on/off is safe;
- RHY notes outside 35-50 are muted;
- SSG A is not blocked when RHY exists;
- retrigger does key-off first;
- block >= 8 is muted after fine tuning;
- CC7=0 still attenuates; CC120/123 release by real note;
- GM low end is clamped to 60 dB;
- MIDI/GS: CC11, CC1, CC64, CC120/121/123, GM/GS reset sysex, GS master volume;
- CC0/32 bank select is not handled; CC91/93 are ignored.

### REMAP (optional, default off)

Both modes keep **ch0-9 identity-mapped** and only touch **ch10-15**:

- `static`: count the whole song; free = ch0-8 slots with no notes; sort ch10-15
  by note count and fill those slots; drop the rest. Songs that only use ch0-9
  are byte-identical with remap on/off.
- `dynamic`: per-event allocation. Cache ch10-15 program/CC7; on note-on use a
  free FM slot 0-5 first, then SSG 6-8; if all busy, steal only the oldest
  overflow slot (never a driver-owned slot); drop the note if nothing is free;
  note-off releases by `(ch, note)`.
- `One Winged Angel` (16-channel) is the only sample that separates the modes:
  205-210 s goes -38.3 (off/static) -> -19.4 dBFS (dynamic); register writes
  314584 -> 372393.
- Tradeoffs: overflow notes can land on SSG (31% on OWA); steals are ~0.1%;
  overflow channels only carry program + CC7 (no pan/CC11/bend); stealing a
  releasing slot can cut its tail.
- CLI `--remap` / `--remap-dynamic`; GUI `IBGM REMAP` selector (off/static/dynamic).
- GBGM has no dynamic mode: its ch6-8 are not legal slots; keep static `--remap`
  off by default.

## GBGM
- SSG level 0 writes volume 0 explicitly (driver `0x2EC1-0x2EC3`), which prevents
  the infinite-sustain bug; covered by `tests/test_gbgm_ssg_volume.py`;

`gbgm.py` is the fixed model:

- one chip: ch0-2 FM, ch3-5 SSG, ch9 SSG drums;
- SSG 16-bit level decays by 0x280/0xB0/0x3000 per tick, so SSG notes stop;
- drum envelope is velocity-scaled; sweep increment is signed; segment advances before sweep;
- vibrato is signed 8-bit (`255 = -1`); SSG phase advances through attack/sustain;
  SSG slots set `s.prog` on note-on; `pitch_off` is signed (SSG x4);
- SSG A is not frozen while drums play; only `_ssg_apply(5)` is skipped, matching the driver;
- pitch bend is stored and applied at the next INT14 tick;
- retrigger key-off; `_write_tl` attenuates at vol=0; CC120/123 release by real note;
- block >= 8 is transposed down an octave;
- static channel remap only (ch6-8 have no slot; ch6-8 and ch10-15 are overflow);
  off by default and no dynamic mode for GBGM;
- tick rate is host-controlled and defaults to **auto** from the song's first
  tempo/division: 5.mid 3120 Hz, Z1BG05 112 Hz, Z2BG11 105.6 Hz, Z2BOS 105 Hz;
  CLI `--gbgm-tick-hz`, 0 = auto.

The reference faithful register comparison now matches **339 → 6667** entries after the
vibrato/phase/program fixes (`GBGM-SSG-DRUM-REPORT.md`).

Renderer sampling uses the fmgen native rate (`clock/144 = 55555 Hz`) and
resamples to 48 kHz / 44.1 kHz. Generating at 44.1 kHz directly would detune
everything by four semitones.

## Tests

- If the FM model self-test is run: IBGM 18 + GBGM 16 cases pass.
- The reference model passed dual-port and stress tests.
- `06 Access` 60 s: 8539 / 1640.
- `PGF_03` 10 s: 32720 / 8217.
- `Z1BG05` at 112 Hz, 5 s: 6248 / 930.
- `Z2BG11` at 105.6 Hz (auto), full: 9934 / 1436 (reference 9209 / 1421.4).
- 5.mid: IBGM 5345 / 1806; GBGM 6049 / 818 (reference 6024 / 707).
- XENON_17 with and without `--remap` / `--remap-dynamic`: MD5 identical (ch0-9 only).

## Limitations

- IBGM/NECOPN RHY level can only attenuate to 0 dB; it cannot boost.
- WOPN v1 and `delay_on/off` are not implemented.
- `seek` restores state with a pre-roll; loop resets the core and driver.
- The model is a fixed OPNA layout, not a generic infinite-polyphony GM synth.

## License and attribution

Code: MIT. fmgen: cisc terms, see `core/LICENSE-fmgen.txt`. WOPN format:
Wohlstand / libOPNMIDI. NECOPN and IBGM/GBGM models come from
[necopn-drv-reverse](https://github.com/EriczjrWinter/necopn-drv-reverse) and
[pc98-midi-drivers](https://github.com/EriczjrWinter/pc98-midi-drivers).
WOPN banks, RHY samples and FM drum data are not included.
