# UI visualization plan — HOOT-like panes

Status: implemented and merged into the main project (2026-12).

Baseline commit: `4d3a392` (`baseline: OPNA-RT before UI visualization work`).
The original experiments were done in `D:\music\OPNA-RT-UI-lab`.

Implemented: L0-L3 panes, DEBUG (mute/solo, RHY drums, FM state), playlist
drawer, recent files, CRT canvas filter, async WAV/VGM export with cancel,
keyboard transport and `ui_config.json` persistence.

Not implemented by choice: drag-and-drop, A/B loop region, L4 real PC-98
CPU/RAM. `WORK` remains a synthetic driver-work view.

## What HOOT actually shows

HOOT is a PC-98 **driver/CPU emulator** view. Its four visual areas are:

1. left: per-track piano rolls and note names;
2. center: architecture / driver / CPU registers;
3. right upper: spectrum analyzer;
4. right lower: driver work RAM as a hex grid.

The important distinction: HOOT displays a real emulated PC-98 CPU, RAM, and
I/O state. Our player has a **driver-behavior model**, not a PC-98 CPU.
So the “look” can be reproduced, but the CPU/RAM panes would be synthetic
unless we add a PC-98 emulator.

## Feasibility by layer

| layer | content | feasibility | notes |
|---|---|---|---|
| L0 | transport, time, profile, playhead, channel on/off | 100% | already parsed in `Session` |
| L1 | piano rolls, note bars, velocity, program, loop | 95% | use `Session.events`; color by MIDI channel or driver slot |
| L2 | oscilloscope, spectrum, peak/RMS, register log | 90% | audio block from `Renderer`; `core.write` tee |
| L3 | driver state: slots, voices, SSG levels, RHY, timers, synthetic work map | 70–80% | profiles expose enough state; the map is **synthetic**, not PC-98 RAM |
| L4 | real CPU registers, PC-98 RAM/IO map, driver work area | 0–20% | needs a PC-98 CPU/driver emulator; outside the current Python model |
| L2.5 | per-channel / per-slot waveform or spectrum | 50% | needs separate mute/solo renders or per-channel capture; expensive |

So: **L0–L2 can be complete, L3 can be a convincing synthetic version, L4
cannot be honest without an emulator.**

## Proposed layout

```text
+----------------------+-----------------------------+------------------+
| piano roll / tracks  | architecture / driver       | spectrum         |
| note bars, playhead  | profile, clock, tick, CPU?  | scope / peak     |
| channel 1..n         | register grid 0x00-0x1FF    +------------------+
|                      | driver slots / voices       | work RAM hex map |
+----------------------+-----------------------------+------------------+
```

For the first version, keep the HOOT **density and dark palette**, but label
the center/right panes as “driver model”, not “CPU”.

## Hook points

Add a small UI tap instead of putting UI code into profiles:

- `Renderer._dispatch` → note/CC/program events and current frame;
- `Renderer` audio chunk → scope/FFT;
- `Core.write` wrapper → `(time, port, reg, val)` ring buffer;
- `Session.profile` → slots, `midi`, `regs`, `vst`, `fm`, `rhythm`;
- `Session` → file/profile/tick/tempo/total.

The `VgmCaptureCore` wrapper already proves the register-tee pattern; a
`UiTapCore` can reuse it without touching the audio path.

## UI technology

- Tkinter Canvas is enough for 30 fps piano roll + scope + hex grid;
- if 60 fps/dense shading is required, use pygame as the drawing surface
  inside a Tkinter window, or a separate pygame app;
- keep `numpy` for FFT; no new heavyweight GUI dependency for the prototype.

## Incremental plan

1. **L0 + L1**: transport, channel activity, piano roll, playhead. No audio
   analysis yet.
2. **L2**: scope + spectrum + register log; use a ring buffer and 30 fps.
3. **L3**: driver slot table, SSG/FM/RHY meters, synthetic work map.
4. Only if still wanted: **L4** via a PC-98 emulator; this is a separate
   project, not a UI branch.

## Non-goals

- faking real CPU registers from our model;
- claiming the synthetic work map is PC-98 memory;
- replacing the existing transport/export UI in the main project before the
  experiment proves useful.

## Prototype status (implemented)

`ui_visualizer.py` now implements L0/L1/L2:

- L0: transport, time, profile, channel activity bars, playhead;
- L1: piano roll from `Session.events`, channel-colored note bars, click-to-seek;
- L2: oscilloscope, spectrum, and a 16x32 register map (port 0 / port 1);
- `UiTapCore` captures `core.write` and audio blocks without changing profiles.

Run:

```powershell
python ui_visualizer.py "D:\music\5.mid" --profile ibgm `
  --rhythm-dir "D:\music\necopn-drv-reverse-gai\RHY"
```

Known limitation: the register map is a live YM2608 register view, not PC-98
work RAM; the latter remains an L3 synthetic view.

## L3 prototype status

The right pane is now a notebook:

- `REGS`: live YM2608 register map (L2);
- `DRIVER`: driver-model slot table (slot, MIDI ch, note, velocity, level,
  phase, program, keyed state) plus tick/time (L3);
- `WORK`: synthetic driver work-area hex map (L3, clearly labelled; not
  PC-98 RAM).

The driver tab is a model view, not CPU/RAM emulation. L4 remains out of
scope.
