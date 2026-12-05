# -*- coding: utf-8 -*-
"""IBGM 的现代复刻：GM MIDI（SMF）→ YM2608(OPNA) 寄存器写流 / WAV。

规格来源：`docs/IBGM-CODE.md`（2026-12-01 全量反汇编）。本文件只依赖
`tables/ibgm_code_tables.json`（数据表）与 `tables/ibgm_preamble.json`
（固定前导，来自真实驱动的 -J 安装 + fn3 + fn2）。

覆盖：
  * MIDI ch0-5 → FM 六槽（音符/音色/力度/TL/频率/弯音/CC7/CC10/RPN/颤音）
  * MIDI ch6-8 → SSG 三槽（ch6→0x04/05、ch7→0x02/03、ch8→0x00/01）
  * MIDI ch9 → RHY 六面鼓（35-50 → 掩码/音量寄存器）
  * 无 RHY 时退回 SSG 鼓（参数流解释，0x2F0E）
  * INT 14 引擎（60.1 Hz）：颤音 / SSG 电平衰减与释放
  * 时序：1 INT08 = 1 MIDI tick；tick 时长 = 8253 分频 / 1.9968 MHz

用法：
    python drivers/ibgm/ibgm.py song.mid out.wav [--loops N] [--max-seconds S]
    python drivers/ibgm/ibgm.py song.mid --dump-regs regs.json
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
TABLES_PATH = HERE / 'ibgm_tables' / 'ibgm_code_tables.json'
PREAMBLE_PATH = HERE / 'ibgm_tables' / 'ibgm_preamble.json'

CLOCK_8253 = 1_996_800                  # PC-98 8253 ch0 输入时钟
INT14_HZ = 8_000_000 / ((1024 - 100) * 144)     # ≈60.13 Hz（HOOT ssFMTimer 同式）

N_SLOTS = 9
SLOT_SIZE = 0x16


# ---------------------------------------------------------------------------
# SMF
# ---------------------------------------------------------------------------

def _vlq(d, i):
    v = 0
    while True:
        b = d[i]
        i += 1
        v = (v << 7) | (b & 0x7F)
        if not b & 0x80:
            return v, i


@dataclass
class Event:
    tick: int
    kind: str          # note / cc / pc / bend / tempo / sysex / end
    ch: int = 0
    a: int = 0
    b: int = 0
    extra: bytes = b''


def parse_smf(data: bytes):
    """返回 (division, events)。format 0/1 都吃（多轨按 tick 稳定合并）。"""
    if data[:4] != b'MThd':
        raise ValueError('不是 SMF 文件')
    hdr_len, fmt, ntrk, div = struct.unpack_from('>IHHH', data, 4)
    if div & 0x8000:
        raise ValueError('不支持 SMPTE 时间格式')
    pos = 8 + hdr_len
    tracks = []
    for _ in range(ntrk):
        while pos + 4 <= len(data) and data[pos:pos + 4] != b'MTrk':
            pos += 1
        if pos + 8 > len(data):
            break
        ln = struct.unpack_from('>I', data, pos + 4)[0]
        start = pos + 8
        end = min(start + ln, len(data))
        tracks.append((start, end))
        pos = end

    events = []
    order = 0
    for ti, (i, end) in enumerate(tracks):
        tick = 0
        run = 0
        while i < end:
            delta, i = _vlq(data, i)
            tick += delta
            if i >= end:
                break
            st = data[i]
            if st < 0x80:
                if not run:
                    i += 1                     # 非法数据字节，跳过
                    continue
                st = run
            else:
                i += 1
            hi = st & 0xF0
            if st == 0xFF:
                mt = data[i]
                i += 1
                ln, i = _vlq(data, i)
                payload = data[i:i + ln]
                i += ln
                if mt == 0x51 and ln == 3:
                    events.append(Event(tick, 'tempo', extra=payload))
                elif mt == 0x2F:
                    events.append(Event(tick, 'end'))
                continue
            if st in (0xF0, 0xF7):
                ln, i = _vlq(data, i)
                payload = data[i:i + ln]
                i += ln
                if st == 0xF0:
                    events.append(Event(tick, 'sysex', extra=payload))
                continue
            run = st
            if hi in (0xC0, 0xD0):
                events.append(Event(tick, 'pc' if hi == 0xC0 else 'cpress',
                                    ch=st & 0x0F, a=data[i]))
                i += 1
            elif hi in (0x80, 0x90):
                events.append(Event(tick, 'note', ch=st & 0x0F,
                                    a=data[i], b=data[i + 1] if hi == 0x90 else 0))
                i += 2
            elif hi == 0xB0:
                events.append(Event(tick, 'cc', ch=st & 0x0F,
                                    a=data[i], b=data[i + 1]))
                i += 2
            elif hi == 0xE0:
                events.append(Event(tick, 'bend', ch=st & 0x0F,
                                    a=data[i], b=data[i + 1]))
                i += 2
            else:                              # 0xA0/0xD0：驱动忽略
                i += 2
            order += 1
    events.sort(key=lambda e: e.tick)          # 稳定排序：同 tick 保持文件顺序
    # format 1 每条轨都有自己的 FF 2F；只留最晚的那个当全曲结束（驱动只吃 format 0）
    ends = [e for e in events if e.kind == 'end']
    if len(ends) > 1:
        last = max(e.tick for e in ends)
        events = [e for e in events if e.kind != 'end']
        events.append(Event(last, 'end'))
        events.sort(key=lambda e: e.tick)
    return div, events


def tempo_divisor(tempo_us: int, division: int) -> int:
    """驱动的 8253 分频值（0x36F3-0x3714，含 ×0x41 的偏慢系数）。"""
    v = (tempo_us // (0x20 * division)) * 0x41
    return 0xFFFF if v > 0xFFFF else max(1, v)


# ---------------------------------------------------------------------------
# 槽
# ---------------------------------------------------------------------------

@dataclass
class Slot:
    note: int = 0            # +0（驱动实际存的是通道号，语义上无用）
    program: int = 0         # +1
    note_byte: int = 0       # +2  (octave<<4)|semitone
    raw: int = 0             # +3
    volume: int = 0x64       # +4
    level: int = 0           # +5/+6 16 位电平（SSG 用；高位 = 力度初值）
    velocity: int = 0        # +6（高位别名）
    bend: int = 0            # +7
    sens: int = 0x82         # +9
    rpn: int = 0xFF          # +0xA
    fine: int = 0            # +0xB
    vib: int = 0             # +0xC
    phase: int = 0           # +0xD（播放初始化清 0；0xFF = 颤音关闭）
    vib_gate: int = 0        # +0xE
    fnum_extra: int = 0      # +0xF
    tl: list = field(default_factory=lambda: [0, 0, 0, 0])   # +0x11..14
    alg: int = 0             # +0x15
    # ---- 播放器层（驱动没有这些） ----
    expr: int = 0x7F         # CC11 表情
    mod: int = 0             # CC1 调制轮 → 颤音深度
    sustain: bool = False    # CC64 延音踏板
    held: bool = False       # 踏板踩着时被"挂住"的音
    keyed: bool = False      # 当前这个槽是否处于 key-on 状态（重触发要看）

    def set_velocity(self, v):
        self.velocity = v & 0xFF
        self.level = (self.level & 0x00FF) | (self.velocity << 8)

    def level_hi(self):
        return (self.level >> 8) & 0xFF


# ---------------------------------------------------------------------------
# 播放器
# ---------------------------------------------------------------------------

def _gm_tl(vol: int, vel: int) -> int:
    """CC7/力度 → 载波 TL（1 TL = 0.75 dB）。GM 的 40·log10 曲线，钳在 0..0x7F。"""
    db = 0.0
    if vol < 127:
        db += 40.0 * math.log10(127.0 / max(vol, 1))
    if vel < 127:
        db += 40.0 * math.log10(127.0 / max(vel, 1))
    db = min(db, 60.0)          # 低端封在 60 dB：velocity=1 也还听得见，不直接静音
    return min(0x7F, max(0, int(round(db / 0.75))))


def _plan_channels(events):
    """通道规划：**先保持驱动原映射**，只给溢出的通道找空槽。

    驱动的固定映射是 ch0-5 → 6 FM、ch6-8 → 3 SSG、ch9 → 鼓。
    本曲用到的这些通道一律不动（为 IBGM 编写的曲子正是这么配器的）；
    只有 ch10-15 这类驱动放不了的通道，才按音符数分给本曲没占用的槽位。
    """
    cnt = {}
    for e in events:
        if e.kind == 'note' and e.b:
            cnt[e.ch] = cnt.get(e.ch, 0) + 1
    m = {}
    for ch in range(10):
        if cnt.get(ch, 0):
            m[ch] = ch
    free = [c for c in range(9) if cnt.get(c, 0) == 0]
    extra = sorted((ch for ch in cnt if ch not in m), key=lambda c: -cnt[c])
    for ch in extra:
        if not free:
            break
        m[ch] = free.pop(0)
    return m
GM_DRUM_MAP = {
    51: 49, 52: 49, 53: 49, 55: 49, 57: 49, 59: 49,
    54: 46, 56: 46, 58: 46,
    60: 50, 61: 50, 62: 50, 63: 50, 64: 50, 65: 50,
    66: 50, 67: 50, 68: 50, 69: 50, 70: 50, 71: 50,
    72: 50, 73: 50, 74: 50, 75: 50, 76: 50, 77: 50,
    78: 50, 79: 50, 80: 50, 81: 50,
}


def _map_drum(note: int) -> int:
    """GM 鼓（27-87）→ 这套 RHY 的 35-50。"""
    if 35 <= note <= 50:
        return note
    if note < 35:
        return 35
    return GM_DRUM_MAP.get(note, 50)


class IbgmPlayer:
    def __init__(self, tables=None, preamble=None, rhythm=True, opna=None,
                 fix_fm2=True, fix_rhy_oob=True, fix_ssg_a=True,
                 fix_volume=True, fix_noteoff=True, remap_channels=False, fix_drum_map=False, gm_extras=True,
                 poly=False, fix_retrigger=True):
        """rhythm=False：没有 RHY 的机器 → 走 SSG 鼓兜底；
        opna=False：不是 86 板（YM2203 / 26K）→ ch3-5 完全不出声、不做 pan。"""
        t = tables if tables is not None else json.loads(TABLES_PATH.read_text(encoding='utf-8'))
        self.voices = t['voices']
        self.tbl_fm_pitch = t['fm_pitch_base']
        self.tbl_fm_fnum = t['fm_fnum']
        self.tbl_ssg_pitch = t['ssg_pitch_base']
        self.tbl_ssg_tone = t['ssg_tone']
        self.carrier_mask = t['carrier_mask']
        self.vibrato = t['vibrato']
        self.rhy_map = t['rhy_map']
        self.ssg_decay_bitmap = t['ssg_decay_bitmap']
        self.ssg_drum_map = t['ssg_drum_map']
        self.ssg_drum_streams = t['ssg_drum_streams']
        self.ssg_drum_stream_base = t['ssg_drum_stream_base']
        self.timer_ctrl = t.get('timer_ctrl', 0x7F)   # INT14 尾部写的 0x27（各 build 不同）
        self.csm_ch2 = t.get('csm_ch2', True)         # ch2 的 CSM 分支（部分 build 没有）
        if preamble is None:
            preamble = json.loads(PREAMBLE_PATH.read_text(encoding='utf-8'))['preamble']
        # 允许传 [port, reg, val] 三元组（来自抓包）或已带时间戳的四元组
        self.preamble = []
        for item in preamble:
            if len(item) == 3:
                self.preamble.append((0.0, int(item[0]), int(item[1]), int(item[2])))
            else:
                self.preamble.append((0.0, int(item[1]), int(item[2]), int(item[3])))
        self.rhythm = rhythm
        self.opna = rhythm if opna is None else opna
        self.fix_fm2 = fix_fm2
        self.fix_rhy_oob = fix_rhy_oob
        self.fix_ssg_a = fix_ssg_a
        self.fix_volume = fix_volume
        self.fix_noteoff = fix_noteoff
        self.remap_channels = remap_channels
        self.fix_drum_map = fix_drum_map
        self.gm_extras = gm_extras
        self.fix_retrigger = fix_retrigger
        self.poly = ('steal' if poly == 'steal'
                     else ('borrow' if poly in (True, 'borrow') else False))
        self.poly_lane = {}        # (通道, 音高) -> 借来的槽
        self.ch_prog = {ch: 0 for ch in range(16)}       # 通道 -> program
        self.ch_vol = {ch: 0x64 for ch in range(16)}     # 通道 -> CC7
        self.ch_expr = {ch: 0x7F for ch in range(16)}    # 通道 -> CC11
        self.ch_pan = {ch: 0x40 for ch in range(16)}     # 通道 -> CC10
        self.lane_pan_dirty = set()  # 被借用/溢出改过 pan 的槽
        self.lane_pan_value = {}     # 槽 -> 最后写过的声像寄存器值
        self.lane_since = {}       # 槽 -> 最近 key-on tick
        self.poly_steals = 0
        self.poly_min_age = 8
        self.master_tl = 0
        self.chmap = {}
        # 动态溢出分配（remap_channels == 'dynamic' 时用）
        self.ov_prog = {}
        self.ov_vol = {}
        self.ov_lane = {}          # (ch, note) -> lane
        self.ov_owner = {}         # lane -> (ch, note)
        self.ov_serial = 0
        self.ov_order = {}         # lane -> 分配序号（抢占用）

        self.slots = [Slot() for _ in range(N_SLOTS)]
        self.out = []                     # [(t, port, reg, val)]
        self.drum_volume = 0x64           # [0x1F35]
        self.drum_velocity = 0x7F         # [0x1F34]
        self.mixer = 0x00                 # 我们自己的 0x07 寄存器文件
        self.ssg_drum_state = 1           # [0x1F3A]：fn3 的鼓复位把通道 A 占住
        self.ssg_drum_prio = 0xFF          # [0x1F39]
        self.ssg_drum = None               # 参数流状态（无 RHY 时）
        self.loop_tick = None
        self.loop_count = 1
        self.stopped = False
        self.t = 0.0
        self.cur_tick = 0
        self.dt = tempo_divisor(500000, 48) / CLOCK_8253
        self.next14 = 0.0
        self.end_of_stream = False

    # ---- 输出 ----
    def _emit(self, t, port, reg, val):
        self.out.append((round(t, 7), port & 1, reg & 0x1FF, val & 0xFF))

    def _w(self, ch, reg, val):
        """通道相关寄存器：ch<3 → 端口0/原寄存器号；ch>=3 → 端口1/reg-3。
        非 OPNA 机器上 ch>=3 的写会被驱动整条丢掉（0x2809 的 bit3 门）。"""
        if ch >= 3 and not self.opna:
            return
        if ch < 3:
            self._emit(self.t, 0, reg, val)
        else:
            self._emit(self.t, 1, reg - 3, val)
        if reg == 0x07:
            self.mixer = val & 0xFF

    def _w0(self, reg, val):
        self._emit(self.t, 0, reg, val)
        if reg == 0x07:
            self.mixer = val & 0xFF

    # ---- 时间 ----
    def _advance_to(self, tick):
        target = self.t + (tick - self.cur_tick) * self.dt if tick > self.cur_tick else self.t
        # INT 14 按自己的 60 Hz 时钟在区间内逐拍插入（时间戳用各自时刻）
        while self.next14 <= target + 1e-12:
            self.t = self.next14
            self.int14_tick()
            self.next14 += 1.0 / INT14_HZ
        self.t = target
        self.cur_tick = tick

    # ---- FM 音量/TL（0x2B1F） ----
    def write_tl(self, ch):
        s = self.slots[ch]
        mask = self.carrier_mask[s.alg & 7]
        for i in range(4):
            if mask & (1 << i):
                if self.fix_volume:
                    vol = (s.volume * s.expr) // 0x7F
                    tl = _gm_tl(vol, s.velocity)
                    tl = min(0x7F, tl + self.master_tl)
                else:
                    v = (s.volume * s.velocity * 2) >> 8
                    tl = 0 if v >= 100 else 100 - v
            else:
                tl = s.tl[i]
            self._w(ch, 0x40 + ch + 4 * i, tl)

    # ---- FM 音色加载（0x2A5D） ----
    def load_voice(self, ch):
        s = self.slots[ch]
        rec = self.voices[s.program & 0x7F]
        for i in range(4):                        # 先把旧音打成最快释放
            self._w(ch, 0x80 + ch + 4 * i, 0xFF)
        for i in range(4):
            self._w(ch, 0x30 + ch + 4 * i, rec[i])
        s.tl = list(rec[4:8])
        for i in range(16):
            self._w(ch, 0x50 + ch + 4 * i, rec[8 + i])
        self._w(ch, 0xB0 + ch, rec[24] & 0x3F)
        s.alg = rec[24] & 7
        s.fine = rec[25]
        s.phase = 0xFF if rec[26] == 0 else 0
        s.vib_gate = rec[27]
        self.write_tl(ch)

    # ---- FM 频率（0x2B70） ----
    def fm_fnum(self, ch, keyon=False):
        s = self.slots[ch]
        sem = s.note_byte & 0x0F
        octv = (s.note_byte >> 4) & 0x0F
        addr = self.tbl_fm_pitch[sem]                 # 表内字节偏移（JSON 里存的就是偏移）
        if s.bend:
            # 0x2BA4：imul(bend, sens*32) 后 >>12（算术移位 = 向下取整），奇数再 +1
            off = (s.bend * (s.sens & 0x7F) * 32) // 4096
            if off & 1:
                off += 1
            addr += off
        # 八度归一（0x2BC0 / 0x2BD2）：下溢或 block >= 8 → 静音（key off，不写频率）
        dl = ((octv & 0x0F) << 4) | sem
        while addr < 0:
            addr += 0x300
            if dl < 0x10:
                self._mute(ch)
                return
            dl = (dl - 0x10) & 0xFF
        while addr >= 0x300:
            addr -= 0x300
            dl = (dl + 0x10) & 0xFF
            if dl >= 0x80:
                self._mute(ch)
                return
        # 音色微调（音色表字节 25，加到音符号上；只有 16 的倍数才改 block）
        dl = (dl + s.fine) & 0xFF
        if dl >= 0x80:                     # 0x2BC0/0x2BD2：block >= 8 → 静音
            self._mute(ch)
            return
        octv = (dl >> 4) & 0x0F
        fnum = self.tbl_fm_fnum[addr // 2] + s.vib + s.fnum_extra
        if s.fnum_extra == 0x8000 or fnum < 0 or fnum >= 0x800:
            self._mute(ch)
            return
        hi = ((fnum >> 8) & 7) | (octv << 3)
        if ch != 2:
            self._w(ch, 0xA4 + ch, hi)
            self._w(ch, 0xA0 + ch, fnum & 0xFF)
        elif self.csm_ch2:
            # ch2 走 CSM 分支（0x2C3B）：先写自己的 A2/A6，再写 3 组 CSM 逐算子频率
            self._w(ch, 0xA6, hi)
            self._w(ch, 0xA2, fnum & 0xFF)
            rec = self.voices[s.program & 0x7F]
            for k, (rhi, rlo) in enumerate(((0xAD, 0xA9), (0xAE, 0xAA), (0xAC, 0xA8))):
                v = (fnum + _s8(rec[28 + k])) & 0x7FF
                self._w0(rhi, ((v >> 8) & 7) | ((octv & 0x0F) << 3))
                self._w0(rlo, v & 0xFF)
        else:
            self._w(ch, 0xA4 + ch, hi)
            self._w(ch, 0xA0 + ch, fnum & 0xFF)
        if keyon and s.vib == 0 and s.fnum_extra == 0:
            self.key_on(ch)

    def _mute(self, ch):
        """0x2CB5：把槽标记成静音并 key off（不写频率）。"""
        self.slots[ch].fnum_extra = 0x8000
        self.key_off(ch)

    # ---- 同通道 poly：借空闲 FM 槽 -------------------------------------
    def _ov_drop_lane(self, lane):
        key = self.ov_owner.pop(lane, None)
        if key is not None:
            self.ov_lane.pop(key, None)
        self.ov_order.pop(lane, None)

    def _poly_drop_lane(self, lane):
        for k in [k for k, v in self.poly_lane.items() if v == lane]:
            self.poly_lane.pop(k, None)

    def _pan_reg(self, ch):
        pv = self.ch_pan.get(ch, 0x40)
        return 0x80 if pv < 0x20 else (0xC0 if pv < 0x60 else 0x40)

    def _write_lane_pan(self, lane, source_ch, dirty=False):
        if lane >= 6 or not self.opna:
            return
        pan = self._pan_reg(source_ch)
        if self.lane_pan_value.get(lane) != pan:
            self._w(lane, 0xB4 + lane, pan)
            self.lane_pan_value[lane] = pan
        if dirty:
            self.lane_pan_dirty.add(lane)

    def _reclaim_fixed_lane(self, ch):
        """A fixed FM channel has priority over overflow/poly on its own lane."""
        had_ov = self.ov_owner.get(ch) is not None
        had_poly = any(v == ch and k[0] != ch for k, v in self.poly_lane.items())
        if not (had_ov or had_poly):
            return
        self._ov_drop_lane(ch)
        self._poly_drop_lane(ch)
        self.key_off(ch)
        self.slots[ch].fnum_extra = 0
        self.slots[ch].keyed = False

    def _poly_pick(self, ch):
        """在 FM 槽 0-5 里找一个当前没在响的（不碰 SSG）。"""
        for lane in range(6):
            if lane == ch:
                continue
            if not self.slots[lane].keyed:
                self._ov_drop_lane(lane)
                self._poly_drop_lane(lane)
                return lane
        if self.poly == 'steal':
            cand = []
            for lane in range(6):
                if lane == ch:
                    continue
                if not self.slots[lane].keyed:
                    continue
                age = self.cur_tick - self.lane_since.get(lane, 0)
                if age < self.poly_min_age:
                    continue
                owner = self.slots[lane].note
                cand.append((owner, age, lane))
            if cand:
                owner, age, lane = max(cand, key=lambda t: (t[0], -t[1]))
                if owner >= ch:
                    self.poly_steals += 1
                    self.key_off(lane)
                    self.slots[lane].fnum_extra = 0
                    self._ov_drop_lane(lane)
                    self._poly_drop_lane(lane)
                    return lane
        return None

    def _poly_on(self, ch, lane, note, vel):
        sl = self.slots[lane]
        home = self.slots[ch]
        sl.program = self.ch_prog.get(ch, home.program) & 0x7F
        sl.volume = self.ch_vol.get(ch, home.volume)
        sl.expr = self.ch_expr.get(ch, home.expr)
        sl.note = ch
        sl.raw = note
        sl.set_velocity(vel)
        sl.note_byte = self._note_byte(note)
        sl.vib = 0
        sl.fnum_extra = 0
        sl.held = False
        self.load_voice(lane)
        self.poly_lane[(ch, note)] = lane
        self.write_tl(lane)
        self._write_lane_pan(lane, ch, dirty=True)
        self.fm_fnum(lane, keyon=True)

    def _poly_release(self, ch):
        for key in [k for k in self.poly_lane if k[0] == ch]:
            lane = self.poly_lane.pop(key)
            self.key_off(lane)
            self.slots[lane].fnum_extra = 0
            self.slots[lane].held = False

    def _key(self, ch, data):
        """0x2841 的 key 寄存器写入。

        真驱动（0x2864）**只写第一颗芯片**：ch>=3 时把值 inc 成 0xF4/0xF5/0xF6，
        于是 key 的是第一颗芯片的 ch3-5 —— 而那几路的音色寄存器在第二颗芯片上，
        所以真驱动里 ch3-5 从来不发声（实测：只留端口 1 的写 = 数字静音）。
        当播放器用（fix_fm2=True，默认）改回第二颗芯片、值 0xF0|(ch-3)；
        fix_fm2=False 时逐字节照抄驱动，供对拍用。
        """
        if ch >= 3 and not self.opna:
            return
        if ch < 3:
            self._w0(0x28, data)
        elif self.fix_fm2:
            self._emit(self.t, 1, 0x28, data)      # 第二颗芯片的通道 0-2
        else:
            self._w0(0x28, (data & 0xF0) | (ch + 1))   # 照抄驱动（哑）

    def key_on(self, ch):
        # 0x2841：ch>=3 的 key on/off 也要求 OPNA（bit3）
        if self.fix_retrigger and ch < 6 and self.slots[ch].keyed:
            # 0x2CB5 的分支：通道已在响 → 先 key off，才能重触发包络
            self._key(ch, ch if ch < 3 else ch - 3)
        self._key(ch, 0xF0 | (ch if ch < 3 else ch - 3))
        if ch < 6:
            self.slots[ch].keyed = True
            self.lane_since[ch] = self.cur_tick

    def key_off(self, ch):
        self._key(ch, ch if ch < 3 else ch - 3)
        if ch < 6:
            self.slots[ch].keyed = False

    # ---- SSG（0x2CE7） ----
    SSG_CH = {6: (0x04, 0x0A, 0xFB, 0x20),
              7: (0x02, 0x09, 0xFD, 0x10),
              8: (0x00, 0x08, 0xFE, 0x08)}

    def ssg_note(self, ch):
        s = self.slots[ch]
        # 鼓引擎占用的通道要跳过（[0x1F3A] 1 = 占 ch8，2 = 占 ch6）
        if self.ssg_drum_state == 3:
            return
        if self.ssg_drum_state == 2 and ch != 6:
            return
        if self.ssg_drum_state == 1 and ch == 8 and not self.fix_ssg_a:
            return
        # fix_ssg_a：有 RHY 的机器上 SSG 鼓兜底永不执行，A 通道没必要被封
        tone_reg, vol_reg, cl, setb = self.SSG_CH[ch]
        sem = s.note_byte & 0x0F
        octv = (s.note_byte >> 4) & 0x0F
        addr = self.tbl_ssg_pitch[sem]                # 表内字节偏移（JSON 里存的就是偏移）
        if s.bend:
            # 0x2D3A：imul(bend, sens*16) 后 >>12（向下取整），奇数再 +1
            off = (s.bend * (s.sens & 0x7F) * 16) // 4096
            if off & 1:
                off += 1
            addr += off
        dl = ((octv & 0x0F) << 4) | sem
        while addr < 0:
            addr += 0x180
            if dl < 0x10:
                self._w0(vol_reg, 0)              # 0x2E06：只写音量 0
                return
            dl = (dl - 0x10) & 0xFF
        while addr >= 0x180:
            addr -= 0x180
            dl = (dl + 0x10) & 0xFF
            if dl >= 0x80:
                self._w0(vol_reg, 0)
                return
        octv = (dl >> 4) & 0x0F
        tone = self.tbl_ssg_tone[addr // 2] + s.vib * 4
        sh = octv - 1
        tone = tone >> sh if sh >= 0 else tone << (-sh)
        tone &= 0xFFFF
        if tone >= 0x1000:
            self._w0(vol_reg, 0)
            return
        lvl = s.level_hi()
        if lvl * s.volume == 0:
            vol = 0
        else:
            vol = min(15, ((lvl * s.volume) >> 10) + 3)
        self._w0(vol_reg, vol)
        self._w0(tone_reg, tone & 0xFF)
        self._w0(tone_reg + 1, (tone >> 8) & 0xFF)
        self._w0(0x07, (self.mixer & cl) | setb)

    # ---- 鼓（RHY） ----
    def rhy_note(self, note, velocity):
        """note 35..50 是正式的六面鼓；>50 驱动**没有边界检查**，会读到表后面的
        SSG 衰减位图（PGF_07 的 note 51 → 六面鼓齐发 + 写 reg 0xFF）。

        播放器默认按"越界即静音"处理（`fix_rhy_oob=True`）；`fix_rhy_oob=False`
        时逐字节照抄驱动的越界行为，供对拍用。
        """
        if self.fix_rhy_oob and (note < 35 or note > 50):
            return
        idx = note - 35
        if idx < 0 or idx >= len(self.rhy_map):
            return
        w = self.rhy_map[idx]
        mask = (w >> 8) & 0x3F
        high = (w >> 8) & 0xC0
        reg = w & 0xFF
        self._w0(0x11, (self.drum_volume >> 1) & 0xFF)
        self._w0(reg, ((velocity >> 2) & 0x3F) | high)
        self._w0(0x10, mask)

    # ---- 鼓（SSG 兜底） ----
    def ssg_drum_note(self, note):
        if not (35 <= note <= 50):
            return
        ent = self.ssg_drum_map[note - 35]
        if ent['priority'] > self.ssg_drum_prio:
            return
        self.ssg_drum_state = ent['id']
        self.ssg_drum_prio = ent['priority']
        self.ssg_drum = {'ptr': ent['stream'], 'start': ent['stream'], 'step': 0,
                         'count': 1, 'loop': 0, 'id': ent['id']}
        self.ssg_drum_step()

    def ssg_drum_step(self):
        """0x2F0E 的一步：从参数流读一组参数写 SSG。"""
        st = self.ssg_drum
        if st is None or self.ssg_drum_prio == 0xFF:
            return
        base = self.ssg_drum_stream_base
        i = st['ptr'] - base
        data = self.ssg_drum_streams
        if i < 0 or i >= len(data):
            self.ssg_drum = None
            return
        b = data[i]
        if b == 0xFF:
            if st['loop']:
                st['ptr'] = st['start']
                self.ssg_drum_step()
            else:
                self.ssg_drum = None
                self.ssg_drum_prio = 0xFF
                self.ssg_drum_state = 0
                self._w0(0x08, 0)
                if st['id'] == 2:
                    self._w0(0x09, 0)
            return
        if i + 16 > len(data):                 # 参数流越界（导出范围不够）→ 收尾
            self.ssg_drum = None
            self.ssg_drum_prio = 0xFF
            self.ssg_drum_state = 0
            return
        st['count'] = b
        two = (st['id'] == 2)                      # id==2 用 SSG B，否则 A
        tone_reg = 0x02 if two else 0x00
        vol_reg = 0x09 if two else 0x08
        p = i + 1
        self._w0(tone_reg, data[p])
        self._w0(tone_reg + 1, data[p + 1])
        p += 2
        if two:
            self._w0(0x02, data[p])
            self._w0(0x03, data[p + 1])
            p += 2
        self._w0(0x06, data[p])
        p += 1
        cl = (self.mixer | 0x1B) if two else (self.mixer | 9)
        self._w0(0x07, (data[p] & cl) | 0x80)
        p += 1
        self._w0(vol_reg, data[p])
        p += 1
        if two:
            self._w0(0x09, data[p])
            p += 1
        # 包络增量 + 周期（按力度缩放：0x2FF6-0x303B 那段）
        inc = data[p] | (data[p + 1] << 8)
        p += 2
        vel = self.drum_velocity
        if vel < 0x10:
            inc = (inc >> 4) + (inc >> 4) * 2
        elif vel < 0x20:
            inc >>= 2
        elif vel < 0x30:
            inc = (inc >> 3) + (inc >> 3) * 2
        elif vel < 0x40:
            inc >>= 1
        elif vel < 0x60:
            inc -= inc >> 2
        self._w0(0x0B, inc & 0xFF)
        self._w0(0x0C, (inc >> 8) & 0xFF)
        self._w0(0x0D, data[p])
        p += 1
        st['ptr'] = base + p
        st['step'] = 1

    # ---- INT 14 引擎 ----
    def int14_tick(self):
        # 1) FM 六槽：颤音 + fnum 附加项（0x2916-0x2988）
        for ch in range(6):
            s = self.slots[ch]
            changed = False
            ph = s.phase
            if ph != 0xFF:                     # 0xFF = 颤音关闭：相位不动
                if ph >= 0x30:
                    off = _s8(self.vibrato[ph - 0x30])
                    s.vib = -off if (ch & 1) else off
                    changed = True
                ph = (ph + 1) & 0xFF
                if ph == 0x3C:
                    ph = 0x30
                s.phase = ph
            if s.fnum_extra != 0x8000 and s.vib_gate:
                v = (s.fnum_extra + _s8(s.vib_gate)) & 0xFFFF
                s.fnum_extra = v - 0x10000 if v > 0x7FFF else v
                changed = True
            if changed:
                self.fm_fnum(ch, keyon=False)
        # 2) SSG 三槽：电平衰减 + 颤音（0x298A-0x2A34）
        for ch in range(6, 9):
            s = self.slots[ch]
            st = s.phase
            if st == 0xFF:
                s.level = max(0, s.level - 0x3000)      # 释放
                s.vib = 0
            else:
                if st <= 8:
                    s.level = max(0, s.level - 0x280)
                    s.vib = 0
                else:
                    prog = s.program & 0x7F
                    bit = self.ssg_decay_bitmap[prog >> 3] & (0x80 >> (prog & 7))
                    if bit:
                        s.level = max(0, s.level - 0xB0)
                        s.vib = 0                       # 0x29C2: xor al,al
                    elif st >= 0x30:
                        off = _s8(self.vibrato[st - 0x30])
                        s.vib = -off if (ch & 1) else off
                st = (st + 1) & 0xFF
                if st == 0x3C:
                    st = 0x30
                s.phase = st
            self.ssg_note(ch)
        # 3) 鼓参数流推进
        if self.ssg_drum is not None:
            d = self.ssg_drum
            d['count'] -= 1
            if d['count'] <= 0:
                self.ssg_drum_step()
        self._w0(0x27, self.timer_ctrl)

    # ---- 事件分派 ----
    def dispatch(self, ev: Event):
        k = ev.kind
        if k == 'tempo':
            self.dt = tempo_divisor((ev.extra[0] << 16) | (ev.extra[1] << 8) | ev.extra[2],
                                    self.division) / CLOCK_8253
            return
        if k == 'sysex':
            self._sysex(ev.extra)
            return
        if k == 'end':
            self._end_of_track()
            return
        if k == 'cpress':
            return
        orig_ch = ev.ch
        ch = orig_ch
        # 通道规划要在 'ch > 9 丢掉' 之前做，否则 ch10-15 永远到不了这里
        from_ov = False
        if ch >= 10 and self.remap_channels == 'dynamic':
            ch = self._ov(ch, ev)
            from_ov = True
            if ch is None:
                return
        elif self.chmap:
            ch = self.chmap.get(ch, ch)
            from_ov = orig_ch >= 10
            if ch is None:
                return
        if ch > 9:
            return
        s = self.slots[ch] if ch < N_SLOTS else None
        if (not from_ov) and self.chmap and orig_ch >= 10:
            pass
        elif from_ov and self.chmap and orig_ch >= 10 and k == 'note':
            # static remap is a fixed mapping; track lane ownership for this
            # overflow note so a fixed channel can reclaim it later.
            key = (orig_ch, ev.a)
            if ev.b:
                self._ov_drop_lane(ch)
                self._poly_drop_lane(ch)
                if ch < 6:
                    self.key_off(ch)
                    self.slots[ch].fnum_extra = 0
                    self.slots[ch].keyed = False
                self.ov_owner[ch] = key
                self.ov_lane[key] = ch
                self.ov_order.pop(ch, None)
            else:
                if self.ov_lane.get(key) == ch:
                    self.ov_lane.pop(key, None)
                    self.ov_owner.pop(ch, None)
                    self.ov_order.pop(ch, None)
        if k == 'pc':
            if orig_ch < 16:
                self.ch_prog[orig_ch] = ev.a & 0x7F
            if ch < 9:
                s.program = ev.a & 0x7F
            return
        if k == 'note':
            if ch < 6:
                if ev.b:
                    if not from_ov:
                        self._reclaim_fixed_lane(ch)
                    # A fixed channel may be reclaiming a lane that an
                    # overflow voice or poly borrow left its own state in.
                    # Restore channel state before load_voice/key-on.
                    if not from_ov:
                        if ch in self.ch_prog:
                            s.program = self.ch_prog[ch]
                        if ch in self.ch_vol:
                            s.volume = self.ch_vol[ch]
                        if ch in self.ch_expr:
                            s.expr = self.ch_expr[ch]
                        if ch in self.lane_pan_dirty:
                            self._write_lane_pan(ch, ch)
                            self.lane_pan_dirty.discard(ch)
                    if not from_ov and self.poly and s.keyed and s.raw != ev.a:
                        lane = self._poly_pick(ch)
                        if lane is not None:
                            self._poly_on(ch, lane, ev.a, ev.b)
                            return
                    s.note = ch
                    s.raw = ev.a
                    s.set_velocity(ev.b)
                    s.note_byte = self._note_byte(ev.a)
                    s.vib = 0
                    s.fnum_extra = 0
                    self.load_voice(ch)
                    self.fm_fnum(ch, keyon=True)
                else:
                    if self.poly:
                        lane = self.poly_lane.pop((ch, ev.a), None)
                        if lane is not None:
                            if self.gm_extras and s.sustain:
                                self.slots[lane].held = True
                                self.poly_lane[(ch, ev.a)] = lane
                                return
                            self.key_off(lane)
                            self.slots[lane].fnum_extra = 0
                            # 不 return：本通道自己的槽如果有同一个音也要放掉
                    # 驱动是"软释放"（0x3593 调 0x2B70，力度归零才 key off），
                    # 复刻这里直接 key off：GM 文件常用"先 on 新音、再 off 旧音"的
                    # 同 tick 顺序，那样会把刚起的新音立刻掐掉（HIRAGI_06 的整段静音）。
                    if self.fix_noteoff and s.raw != ev.a:
                        return
                    if self.gm_extras and s.sustain:
                        s.held = True                  # 踏板踩着：先挂着
                        return
                    self.key_off(ch)
                    s.fnum_extra = 0
                return
            if ch == 9:
                if ev.b:
                    self.drum_velocity = ev.b
                    if self.rhythm:
                        self.rhy_note(_map_drum(ev.a) if self.fix_drum_map else ev.a, ev.b)
                    else:
                        self.ssg_drum_note(ev.a)
                elif not self.rhythm:
                    self._w0(0x08, 0)          # 关 SSG 鼓（通道 A 音量）
                return
            # ch 6-8 → SSG：固定映射优先。占着这个槽的溢出音直接作废，
            # 否则它后面的 note-off 会把 ch6-8 的音掐掉。
            if not from_ov and self.ov_owner.get(ch) is not None:
                self._ov_drop_lane(ch)
                self.slots[ch].phase = 0xFF
                self.slots[ch].note = 0
                self.slots[ch].level = 0
                self._w0(self.SSG_CH[ch][1], 0)
            s.set_velocity(ev.b)
            if ev.b:
                s.raw = ev.a
                s.vib = 0
                s.phase = 0
                s.note_byte = self._note_byte(ev.a, ssg=True)
                self.ssg_note(ch)
            else:
                s.phase = 0xFF
            return
        if k == 'cc':
            self._cc(ch, ev.a, ev.b, orig_ch)
            return
        if k == 'bend':
            if ch >= 9:
                return
            s.bend = ((ev.b << 7) | ev.a) - 0x2000
            if ch < 6:
                self.fm_fnum(ch, keyon=False)
                if s.velocity == 0:
                    self.key_off(ch)
            return

    # ---- 动态溢出分配（ch10-15）----------------------------------------
    def _ov_busy(self, lane):
        """槽位当前是否在响（FM 用 keyed，SSG 用 note）。"""
        s = self.slots[lane]
        return s.keyed if lane < 6 else bool(s.note)

    def _ov_pick(self):
        for lane in list(range(6)) + [6, 7, 8]:
            if lane in self.ov_owner:
                continue
            if not self._ov_busy(lane):
                self._poly_drop_lane(lane)
                return lane
        # 没有空闲：抢最早分给溢出通道的那个
        if self.ov_order:
            lane = min(self.ov_order, key=lambda l: self.ov_order[l])
            key = self.ov_owner.pop(lane, None)
            if key is not None:
                self.ov_lane.pop(key, None)
            self._poly_drop_lane(lane)
            return lane
        return None

    def _ov(self, ch, ev):
        """把 ch10-15 的事件映射到一个槽；返回 None 表示这条事件丢掉。"""
        if ev.kind == 'pc':
            self.ov_prog[ch] = ev.a & 0x7F
            self.ch_prog[ch] = ev.a & 0x7F
            return None
        if ev.kind == 'cc':
            if ev.a == 7:
                self.ov_vol[ch] = ev.b
                self.ch_vol[ch] = ev.b
            elif ev.a == 11:
                self.ch_expr[ch] = ev.b
            elif ev.a == 10:
                self.ch_pan[ch] = ev.b
            elif ev.a in (0x78, 0x7B):
                for key in [k for k in self.ov_lane if k[0] == ch]:
                    lane = self.ov_lane.pop(key)
                    if self.ov_owner.get(lane) == key:
                        self.ov_owner.pop(lane, None)
                        self.ov_order.pop(lane, None)
                    if lane < 6:
                        self.key_off(lane)
                        self.slots[lane].fnum_extra = 0
                    else:
                        self.slots[lane].phase = 0xFF
                        self._w0(self.SSG_CH[lane][1], 0)
            return None                      # 其它 CC（含 pan）暂不处理
        if ev.kind != 'note':
            return None
        key = (ch, ev.a)
        if ev.b:
            lane = self.ov_lane.get(key)
            if lane is None:
                lane = self._ov_pick()
                if lane is None:
                    return None
                self.ov_lane[key] = lane
                self.ov_owner[lane] = key
                self.ov_serial += 1
                self.ov_order[lane] = self.ov_serial
                sl = self.slots[lane]
                sl.program = self.ch_prog.get(ch, self.ov_prog.get(ch, 0)) & 0x7F
                sl.volume = self.ch_vol.get(ch, self.ov_vol.get(ch, 0x64))
                sl.expr = self.ch_expr.get(ch, 0x7F)
                self._write_lane_pan(lane, ch, dirty=True)
            return lane
        lane = self.ov_lane.pop(key, None)
        if lane is not None and self.ov_owner.get(lane) == key:
            self.ov_owner.pop(lane, None)
            self.ov_order.pop(lane, None)
        return lane

    @staticmethod
    def _note_byte(note, ssg=False):
        """MIDI 音符 → (octave<<4)|semitone，**逐指令复刻驱动**。

        驱动两处实现不同（0x33D8 SSG / 0x343F FM）：FM 那条在循环前多减了一次 12，
        所以同一个音符 FM 的 block 比 SSG 小 1（实测：note 60 → FM block 4 / SSG 5，
        两者渲染出来都是 ~C4，见 tools/ibgm_pitchtest.py）。
        这里用 8 位减法重现 CF 判据，低音区（<12）会像驱动一样回绕——不修正。
        """
        dl = 0
        ah = note & 0xFF
        if not ssg:
            ah = (ah - 12) & 0xFF              # 0x3441 的额外一次 sub
        while True:
            cf = ah < 12
            ah = (ah - 12) & 0xFF
            if cf:
                break
            dl = (dl + 0x10) & 0xFF
        ah = (ah + 12) & 0xFF
        return (dl | ah) & 0xFF

    def _cc(self, ch, cc, val, state_ch=None):
        # 驱动 0x347B：ch >= 9 一律忽略（0x34AE 那个 [0x1F35] 写入实际到不了）
        if ch >= 9:
            return
        state_ch = ch if state_ch is None else state_ch
        s = self.slots[ch]
        if cc == 7:
            s.volume = val
            self.ch_vol[state_ch] = val
            if ch < 6:
                self.write_tl(ch)
            return
        if not self.gm_extras:                     # 播放器层关掉时保持驱动行为
            if cc == 6:
                if not (s.sens & 0x80):
                    s.sens = val
                return
            if cc == 10:
                if ch < 6 and self.opna:
                    pan = 0x80 if val < 0x20 else (0xC0 if val < 0x60 else 0x40)
                    self._w(ch, 0xB4 + ch, pan)
                return
            if cc == 100:
                s.rpn = val
                return
            if cc == 101:
                if s.rpn == 0 and val == 0:
                    s.sens = s.sens & 0x7F
                return
            return
        if cc == 11:                               # 表情
            s.expr = val
            self.ch_expr[state_ch] = val
            if ch < 6:
                self.write_tl(ch)
            return
        if cc == 1:                                # 调制轮 → 颤音深度
            s.mod = val
            return
        if cc == 64:                               # 延音踏板
            s.sustain = val >= 0x40
            if not s.sustain and s.held:
                s.held = False
                if ch < 6:
                    self.key_off(ch)
            if not s.sustain:
                self._poly_release(ch)
            return
        if cc in (0x78, 0x7B):                     # All Sound Off / All Notes Off
            s.held = False
            if ch < 6:
                self.key_off(ch)
            self._poly_release(ch)
            return
        if cc == 0x79:                             # Reset All Controllers
            s.volume, s.expr, s.mod, s.sustain = 0x64, 0x7F, 0, False
            self.ch_vol[state_ch] = 0x64
            self.ch_expr[state_ch] = 0x7F
            s.held = False
            s.bend = 0
            if ch < 6:
                self.write_tl(ch)
            return
        if cc == 6:
            if not (s.sens & 0x80):
                s.sens = val
            return
        if cc == 10:
            self.ch_pan[state_ch] = val
            if ch < 6:
                if self.opna:                      # 0x34DF 的 bit3 门
                    pan = 0x80 if val < 0x20 else (0xC0 if val < 0x60 else 0x40)
                    self._w(ch, 0xB4 + ch, pan)
                    self.lane_pan_value[ch] = pan
                    if state_ch != ch:
                        self.lane_pan_dirty.add(ch)
            return
        if cc == 100:
            if ch < 9:
                s.rpn = val
            return
        if cc == 101:
            if ch < 9:
                if s.rpn == 0 and val == 0:
                    s.sens = s.sens & 0x7F
                else:
                    s.rpn = 0xFF
                    s.sens = s.sens | 0x80
            return

    def _sysex(self, payload: bytes):
        """F0 <len> 43 ?? 15 0F … <次数> F7：设定循环次数与回跳点。

        驱动（0x374B）：`[0x1E13] = 最后一个数据字节`，回跳点 = F7 之后。
        次数语义：0 = 无限循环，N = 总共播 N 遍（1 = 不循环）。
        """
        if self.gm_extras and payload:
            # GM Reset: F0 7E 7F 09 01 F7
            if payload[0] == 0x7E and len(payload) >= 4 and payload[2] == 0x09:
                self._gm_reset()
                return
            # GS Reset: F0 41 10 42 12 40 00 7F 00 41 F7
            if payload[0] == 0x41 and len(payload) >= 10 and payload[5] == 0x40 and payload[6] == 0x00:
                if payload[7] == 0x7F:
                    self._gm_reset()
                    return
                if payload[7] == 0x04 and payload[8] == 0x01:      # 主音量
                    v = payload[9]
                    self.master_tl = _gm_tl(v, 0x7F)
                    return
        if len(payload) < 5 or payload[0] != 0x43:
            return
        if payload[2] != 0x15 or payload[3] != 0x0F:
            return
        self.loop_count = payload[-2]
        self.loop_tick = self.cur_tick
        self.loop_index = self.event_index_after

    def _gm_reset(self):
        """GM/GS Reset：把控制器状态清成初始值（驱动的 0x1E19 = 2 那段）。"""
        for sl in self.slots:
            sl.volume, sl.expr, sl.mod = 0x64, 0x7F, 0
            sl.sustain = sl.held = False
            sl.bend = 0
            sl.rpn, sl.fine = 0xFF, 0
        for ch in range(16):
            self.ch_vol[ch] = 0x64
            self.ch_expr[ch] = 0x7F
            self.ch_pan[ch] = 0x40
        self.master_tl = 0

    def _end_of_track(self):
        if self.loop_count == 0 or self.loop_count > 1:
            if self.loop_count:
                self.loop_count -= 1
            self._silence_all()                    # 0x368D：循环前静音（写 TL）
            if self.loop_tick is not None and self.loop_index is not None:
                self.jump_index = self.loop_index
                self.jump_tick_base = self.cur_tick - self.loop_tick
            else:
                self.stopped = True
            return
        self._stop()                               # 0x377B：真·停止
        self.stopped = True

    def _stop(self):
        """0x377B 的停止序列：SSG 三路音量归零 + 6 个 FM 通道 key off。"""
        for reg in (0x08, 0x09, 0x0A):
            self._w0(reg, 0)
        for ch in range(6):
            self.key_off(ch)
        self.poly_lane.clear()
        for ch in range(6, 9):                     # 0x37DD 后半：相位 → 0xFF
            self.slots[ch].phase = 0xFF

    def _silence_all(self):
        for ch in range(6):
            self.slots[ch].velocity = 0
            self.slots[ch].level = 0
            self.write_tl(ch)
        for ch in range(6, 9):
            self.slots[ch].level = 0
            self.ssg_note(ch)

    # ---- 主循环 ----
    def render(self, smf: bytes, max_seconds=600.0, max_events=None, max_loops=1):
        self.division, events = parse_smf(smf)
        if not self.division:
            self.division = 48
        self.dt = tempo_divisor(500000, self.division) / CLOCK_8253
        self.out = []
        self.t = 0.0
        self.cur_tick = 0
        self.next14 = 0.0
        self.stopped = False
        self.end_of_stream = False
        self.tick_base = 0
        self.loop_count = 1
        self.loop_tick = None
        self.loop_index = None
        # 固定前导（-J 安装 + fn3 + fn2 的全部写）
        # 注意：前导里 0x27（定时器控制）那条各 build 不同（0x7F / 0x3F），
        # 而它和 INT14 尾部写的是同一段代码常量 —— 统一用 tables JSON 里的 timer_ctrl。
        for t0, port, reg, val in self.preamble:
            if reg == 0x27:
                val = self.timer_ctrl
            self._emit(0.0, port, reg, val)
            if reg == 0x07 and port == 0:
                self.mixer = val & 0xFF
        # ---- 播放器层：16 通道 → 6 FM + 3 SSG + 鼓 ----
        self.chmap = _plan_channels(events) if self.remap_channels else {}
        i = 0
        passes = 0
        guard = 0
        while i < len(events):
            ev = events[i]
            self.event_index_after = i + 1
            self._advance_to(ev.tick + self.tick_base)
            if self.t > max_seconds or self.stopped:
                break
            self.dispatch(ev)
            i += 1
            if getattr(self, 'jump_index', None) is not None:
                i = self.jump_index
                self.tick_base += self.jump_tick_base
                self.jump_index = None
                passes += 1
                if passes >= max_loops:
                    break
                continue
            guard += 1
            if max_events and guard > max_events:
                break
        return self.out


def _s8(b):
    b &= 0xFF
    return b - 256 if b & 0x80 else b


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_events(smf_bytes, loops=1, max_seconds=600.0, rhythm=True):
    p = IbgmPlayer(rhythm=rhythm)
    p.render(smf_bytes, max_seconds=max_seconds)
    return p.out


def main():
    ap = argparse.ArgumentParser(
        description='IBGM 复刻：GM MIDI → YM2608 寄存器流 → WAV')
    ap.add_argument('song')
    ap.add_argument('out', nargs='?', default=None)
    ap.add_argument('--max-seconds', type=float, default=300.0)
    ap.add_argument('--max-loops', type=int, default=1, help='带循环点的曲子最多播几遍')
    ap.add_argument('--no-rhy', action='store_true', help='模拟没有 RHY 的机器（SSG 鼓兜底）')
    ap.add_argument('--no-opna', action='store_true', help='模拟非 86 板（ch3-5 不出声、不做 pan）')
    ap.add_argument('--no-gm-extras', action='store_true',
                    help='关掉 CC1/CC11/CC64/CC120-123 与 GS/GM Reset 支持')
    ap.add_argument('--poly', choices=('off', 'borrow', 'steal'), default='off',
                    help='同通道多声部：off / borrow / steal；只碰 FM 0-5')
    ap.add_argument('--remap-dynamic', action='store_true',
                    help='ch10-15 按“当下有没有在用”动态分配/抢占（NECOPN 式补偿）')
    ap.add_argument('--remap', action='store_true',
                    help='把驱动放不了的通道（ch6-8/ch10-15）按音符数塞进空槽；'
                         '默认关——驱动原本就是丢掉这些通道的')
    ap.add_argument('--gm-drums', action='store_true',
                    help='把 GM 鼓 27-87 映射到这套 RHY 的 35-50（默认关）')
    ap.add_argument('--faithful', action='store_true',
                    help='照抄真驱动的已知 bug（ch3-5 key-on 走错芯片、鼓 note>50 越界）')
    ap.add_argument('--dump-regs', default=None)
    ap.add_argument('--tables', default=None,
                    help='数据表 JSON（默认 tables/ibgm_code_tables.json；换 build 时用）')
    ap.add_argument('--preamble', default=None,
                    help='固定前导 JSON（默认 tables/ibgm_preamble.json）')
    ap.add_argument('--rhy-dir', default=None,
                    help='RHY 鼓采样目录（默认 build/_render，也可设 IBGM_RHYTHM_DIR）')
    ap.add_argument('--opna-core', default=None,
                    help='necopna_fmgen.dll 所在目录（也可设 IBGM_OPNA_CORE）')
    ap.add_argument('--clock', type=int, default=None, help='OPNA 主时钟（默认 8 MHz）')
    ap.add_argument('--rate', type=int, default=None, help='输出采样率（默认 44100）')
    args = ap.parse_args()

    data = Path(args.song).read_bytes()
    tables = json.loads(Path(args.tables).read_text(encoding='utf-8')) if args.tables else None
    preamble = (json.loads(Path(args.preamble).read_text(encoding='utf-8'))['preamble']
                if args.preamble else None)
    p = IbgmPlayer(tables=tables, preamble=preamble,
                   rhythm=not args.no_rhy, opna=False if args.no_opna else None,
                   fix_fm2=not args.faithful, fix_rhy_oob=not args.faithful,
                   fix_ssg_a=not args.faithful, fix_volume=not args.faithful,
                   fix_noteoff=not args.faithful,
                   remap_channels=('dynamic' if args.remap_dynamic else args.remap)
                   if not args.faithful else False,
                   fix_drum_map=args.gm_drums and not args.faithful,
                   gm_extras=not args.faithful and not args.no_gm_extras,
                   poly=({'borrow': True, 'steal': 'steal'}.get(args.poly, False))
                   if not args.faithful else False,
                   fix_retrigger=not args.faithful)
    out = p.render(data, max_seconds=args.max_seconds, max_loops=args.max_loops)
    print('曲: %s  寄存器写 %d 条（%.2f 秒）' % (Path(args.song).name, len(out), out[-1][0] if out else 0))
    if args.dump_regs:
        Path(args.dump_regs).write_text(json.dumps(out), encoding='utf-8')
        print('→ %s' % args.dump_regs)
    if args.out:
        sys.path.insert(0, str(HERE.parent.parent / 'tools'))
        import _opna_render as rt
        kw = {}
        if args.rhy_dir:
            kw['rhythm_dir'] = args.rhy_dir
        if args.opna_core:
            kw['core_dir'] = args.opna_core
        if args.clock:
            kw['clock'] = args.clock
        if args.rate:
            kw['rate'] = args.rate
        path, r = rt.render(out, args.out, **kw)
        print('→ %s（%d Hz，RHY 采样: %s）'
              % (path, r.rate, '已载入' if r.rhythm_loaded else '未载入 → 鼓静音'))


if __name__ == '__main__':
    main()

