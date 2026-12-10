# -*- coding: utf-8 -*-
"""GBGM 复刻：GM MIDI → YM2203（OPN）寄存器流。

规格来源：`docs/GBGM.md` §13（2026-12-01 活镜像反汇编）。数据表由
`tools/gbgm_extract_tables.py` 从同一个镜像导出。

驱动结构（地址相对 CS）：
    音序器 0x33B4：倒计数 [0x205B] = SMF delta 原值（**无 tempo 换算**）
    note 分派 0x353D：ch<3 → FM（0x3547）、ch3-5 → SSG（0x3615）、ch9 → 鼓（0x365B）
    通道状态表 0x21CF（6 槽 × 0x16）   音色表 0x0DE0 + program*32
    FM 音高 0x241B/0x24B3   SSG 音高 0x227B/0x2293   载波掩码 0x2413
    鼓表 0x27F5（16 项 × 4B）+ 参数流解释器 0x302D

用法：
    python drivers/gbgm/gbgm.py song.mid out.wav [--dump-regs regs.json]
"""
import argparse
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TABLES_PATH = HERE / 'gbgm_tables' / 'gbgm_code_tables.json'
PREAMBLE_PATH = HERE / 'gbgm_tables' / 'gbgm_preamble.json'

CLOCK = 8_000_000
# 8253 分频：驱动初始化时编程（前导没记下来，用实机采样率反推的常用值）
DEFAULT_PIT_DIV = 0x0800
N_SLOTS = 6
SLOT_SIZE = 0x16


def s8(b):
    b &= 0xFF
    return b - 256 if b & 0x80 else b


# ---------------------------------------------------------------------------
# SMF
# ---------------------------------------------------------------------------

class Ev:
    __slots__ = ('tick', 'kind', 'ch', 'a', 'b')

    def __init__(self, tick, kind, ch=0, a=0, b=0):
        self.tick, self.kind, self.ch, self.a, self.b = tick, kind, ch, a, b


def _vlq(data, i):
    v = 0
    while True:
        b = data[i]
        i += 1
        v = (v << 7) | (b & 0x7F)
        if not b & 0x80:
            return v, i


def parse_smf(data):
    """→ (division, [Ev])；format 1 合并成单轨，按绝对 tick 排序。"""
    assert data[:4] == b'MThd', '不是 SMF'
    hlen = struct.unpack_from('>I', data, 4)[0]
    _fmt, ntrk, div = struct.unpack_from('>HHH', data, 8)
    pos = 8 + hlen
    all_ev = []
    end_tick = 0
    for _ in range(ntrk):
        if data[pos:pos + 4] != b'MTrk':
            break
        tlen = struct.unpack_from('>I', data, pos + 4)[0]
        body = data[pos + 8:pos + 8 + tlen]
        pos += 8 + tlen
        i, tick, status = 0, 0, 0
        while i < len(body):
            delta, i = _vlq(body, i)
            tick += delta
            if i >= len(body):
                break
            b = body[i]
            if b == 0xFF:
                i += 1
                mtype = body[i]
                i += 1
                ln, i = _vlq(body, i)
                payload = body[i:i + ln]
                i += ln
                if mtype == 0x51 and ln >= 3:
                    all_ev.append(Ev(tick, 'tempo', 0, (payload[0] << 16) | (payload[1] << 8) | payload[2], 0))
                elif mtype == 0x2F:
                    end_tick = max(end_tick, tick)
                continue
            if b == 0xF0 or b == 0xF7:
                i += 1
                ln, i = _vlq(body, i)
                i += ln
                continue
            if b & 0x80:
                status = b
                i += 1
            st = status & 0xF0
            ch = status & 0x0F
            if st in (0xC0, 0xD0):
                a = body[i]
                i += 1
                kind = 'pc' if st == 0xC0 else 'cp'
                all_ev.append(Ev(tick, kind, ch, a, 0))
            else:
                a, b2 = body[i], body[i + 1]
                i += 2
                if st == 0x90:
                    all_ev.append(Ev(tick, 'note', ch, a, b2))
                elif st == 0x80:
                    all_ev.append(Ev(tick, 'note', ch, a, 0))
                elif st == 0xB0:
                    all_ev.append(Ev(tick, 'cc', ch, a, b2))
                elif st == 0xE0:
                    all_ev.append(Ev(tick, 'bend', ch, a, b2))
    all_ev.sort(key=lambda e: e.tick)
    return div, all_ev, end_tick


# ---------------------------------------------------------------------------
# 播放器
# ---------------------------------------------------------------------------

class Slot:
    """通道状态（0x21CF 的 Python 版）。"""

    def __init__(self):
        self.ch = 0               # 占着这个槽的 MIDI 通道
        self.note = 0
        self.prog = 0x7F          # 已加载到芯片的程序号
        self.pending_prog = 0x7F  # 最近一次 program change
        self.tl_vol = 0x7F
        self.note_byte = 0
        self.vel = 0
        self.vol = 0x7F
        self.bend = 0x2000        # 14-bit 中心
        self.range = 2
        self.pitch_off = 0        # [slot+0xC] 颤音/CSM 偏移
        self.phase = 0
        self.tl = [0x7F] * 4
        self.alg = 0
        self.extra = [0] * 4
        self.phase = 0            # [slot+0xD]：0xFF = 释放；0..0x2F 是颤音前的延时
        self.level = 0            # [slot+5] SSG 电平 word：低字节 = 小数，高字节 = 力度
        self.csm_word = 0         # [slot+0xF]（0x8000 = 静音）
        self.csm_inc = 0          # [slot+0xE]


class MidiState:
    """0x21AB：每个 MIDI 通道的输入态（program / 弯音 / 范围 / CC7 音量）。"""

    def __init__(self):
        self.prog = 0x7F
        self.bend = 0x2000
        self.range = 2
        self.vol = 0x7F
        # 播放器层（`--faithful` 时不用）
        self.expr = 0x7F        # CC11 表情
        self.mod = 0            # CC1 调制轮
        self.sustain = False    # CC64 延音踏板
        self.held = False       # 踏板挂着音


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


def _plan_channels(events):
    """通道规划：先保持驱动原映射（ch0-2 FM / ch3-5 SSG / ch9 鼓），
    只把溢出的通道（10-15 等）按音符数分给本曲没占用的槽位。"""
    cnt = {}
    for e in events:
        if e.kind == 'note' and e.b:
            cnt[e.ch] = cnt.get(e.ch, 0) + 1
    m = {}
    for ch in range(10):
        if cnt.get(ch, 0):
            m[ch] = ch
    free = [c for c in range(6) if cnt.get(c, 0) == 0]
    extra = sorted((ch for ch in cnt if ch not in m), key=lambda c: -cnt[c])
    for ch in extra:
        if not free:
            break
        m[ch] = free.pop(0)
    return m
class GbgmPlayer:
    def __init__(self, tables=None, preamble=None, remap_channels=False,
                 fix_drum_map=False, gm_extras=True, fix_retrigger=True):
        t = tables if tables is not None else json.loads(TABLES_PATH.read_text(encoding='utf-8'))
        self.voices = t['voices']
        self.fm_base = t['fm_pitch_base']
        self.fm_pitch = t['fm_pitch']
        self.ssg_base = t['ssg_pitch_base']
        self.ssg_pitch = t['ssg_pitch']
        self.carrier = t['carrier_mask']
        self.vibrato = t['vibrato']
        self.ssg_bitmap = t['ssg_decay_bitmap']
        self.drums = {d['note']: d for d in t['drums']}
        self.streams = {int(k): v for k, v in t['drum_streams'].items()}
        # 播放器层：通道重映射 + GM 鼓映射（--faithful 时关掉）
        self.remap_channels = remap_channels
        self.bend_on_tick = False
        self._bend_dirty = set()
        self.fix_drum_map = fix_drum_map
        self.gm_extras = gm_extras
        self.fix_retrigger = fix_retrigger
        self.chmap = {}

        pre = preamble if preamble is not None else json.loads(
            PREAMBLE_PATH.read_text(encoding='utf-8'))['preamble']
        self.preamble = [tuple(x) for x in pre]

        self.slots = [Slot() for _ in range(N_SLOTS)]
        # FM 三槽的占用者（0x218B 表）：None = 空闲
        self.fm_owner = [None, None, None]
        self.midi = [MidiState() for _ in range(16)]
        self.drum_prio = 0xFF          # [0x225B]：0xFF = 空闲
        self.drum_ptr = None           # [0x225D] 参数流基址
        self.drum_id = 0               # [0x225C]
        self.drum_vel = 0              # [0x2253]
        self.drum_step = 0             # [0x225F]
        self.ssg_dual = 0              # [0x2259]（0x2F3D 会置 2）
        self.sw_tone = 0               # [0x2268]
        self.sw_tone_on = False        # [0x2262]
        self.sw_tone_period = 1        # [0x2261]
        self.sw_tone_step = 0          # [0x2260]
        self.sw_tone_inc = 0           # [0x2263]
        self.sw_noise = 0              # [0x226A]
        self.sw_noise_on = False       # [0x2266]
        self.sw_noise_period = 0       # [0x2265]
        self.sw_noise_step = 0         # [0x2264]
        self.sw_noise_inc = 0          # [0x2267]
        self.drum_pos = 0              # 当前段在流里的偏移
        self.out = []             # (tick, port, reg, val)
        self.regs = {}            # 影子寄存器（0x07 混音器读-改-写要用）
        self.cur_tick = 0

    # -- 输出 --------------------------------------------------------------
    def _w(self, reg, val):
        self.out.append((self.cur_tick, 0, reg & 0xFF, val & 0xFF))
        self.regs[reg & 0xFF] = val & 0xFF

    # -- 音高 --------------------------------------------------------------
    def _note_byte(self, note):
        """0x370C：先减 12，再每次减 12；每步 +0x10 —— FM 路径。"""
        ah = note & 0xFF
        dl = 0
        ah = (note - 12) & 0xFF
        dl = 0
        while True:
            if ah < 12:                     # CF：本次减法借位 → 结束
                ah = (ah - 12) & 0xFF
                break
            ah = (ah - 12) & 0xFF
            dl = (dl + 0x10) & 0xFF
        return (dl | ((ah + 12) & 0xFF)) & 0xFF

    def _note_byte_ssg(self, note):
        """0x363C：没有预减，每次减 12、每步 +0x10（8 位回绕）。"""
        ah = note & 0xFF
        dl = 0
        while True:
            if ah < 12:
                break
            ah = (ah - 12) & 0xFF
            dl = (dl + 0x10) & 0xFF
        return dl | ah

    def _flush_bend(self):
        """把挂起的弯音在 tick 边界落到 0xA0/A4（驱动由 INT14 重算 fnum）。"""
        if not self._bend_dirty:
            return
        for ch in list(self._bend_dirty):
            if ch < 3:
                for i, own in enumerate(self.fm_owner):
                    if own == ch and self.slots[i].note:
                        fnum, octv = self._fm_fnum(i)
                        if 0 <= fnum < 0x800:
                            self._w(0xA4 + i, ((fnum >> 8) & 7) | ((octv & 0x0F) << 3))
                            self._w(0xA0 + i, fnum & 0xFF)
                        break
            elif ch < 6:
                if self.slots[ch].note:
                    self._ssg_apply(ch)
        self._bend_dirty.clear()

    def _bend_offset(self, s, shift):
        """bend * range * 32 >> 12，奇数向上取整（0x2D33 / 0x2E2E）。"""
        b = s.bend - 0x2000
        rng = s.range & 0x7F
        off = (b * rng * 32) >> 12
        if off & 1:
            off += 1
        return off

    def _fm_fnum(self, slot_i):
        s = self.slots[slot_i]
        m = self.midi[s.ch]
        sem = s.note_byte & 0x0F
        octv = s.note_byte >> 4
        idx = self.fm_base[sem] + self._bend_offset(m, 5)
        # 越界归一：±0x300 字节（一个八度）+ 八度 ±1
        while idx < 0:
            idx += 0x300
            octv -= 1
        while idx >= 0x300:
            idx -= 0x300
            octv += 1
        fnum = self.fm_pitch[idx // 2] + s.pitch_off
        while octv >= 8:                     # block 7 是上限，再高就整体降八度
            octv -= 1
            fnum >>= 1
        return fnum, octv

    def _ssg_tone(self, slot_i):
        s = self.slots[slot_i]
        m = self.midi[s.ch]
        sem = s.note_byte & 0x0F
        octv = s.note_byte >> 4
        idx = self.ssg_base[sem] + self._bend_offset(m, 4)
        while idx < 0:
            idx += 0x180
            octv -= 1
        while idx >= 0x180:
            idx -= 0x180
            octv += 1
        tone = self.ssg_pitch[idx // 2] + s.pitch_off * 4
        # 八度移位：cl = octv - 1
        sh = octv - 1
        if sh >= 0:
            tone >>= sh
        else:
            tone <<= -sh
        return tone

    # -- FM ----------------------------------------------------------------
    def _load_voice(self, i, prog):
        """0x2BEE：整条音色写入。"""
        s = self.slots[i]
        s.prog = prog & 0x7F
        rec = self.voices[s.prog]
        for k in range(4):                       # 0x80+4k = 0xFF（最快释放旧音）
            self._w(0x80 + 4 * k + i, 0xFF)
        for k in range(4):                       # DT/MUL
            self._w(0x30 + 4 * k + i, rec[k])
        s.tl = [rec[4], rec[5], rec[6], rec[7]]
        for k in range(16):                      # KS/AR, DR, SR, SL/RR
            self._w(0x50 + 4 * k + i, rec[8 + k])
        self._w(0xB0 + i, rec[24] & 0x3F)
        s.alg = rec[24] & 7
        s.extra[0] = rec[25]
        s.extra[1] = rec[26]
        s.extra[2] = rec[27]
        s.phase = 0xFF if rec[26] == 0 else 0     # 0x2C79
        s.tl_vol = s.vol
        self._write_tl(i)

    def _write_tl(self, i):
        """0x2C90：载波 = 音色 TL + (0x7F−vol)/2 + (0x7F−vel)/2 − 10，封顶 0x7F。"""
        s = self.slots[i]
        m = self.midi[s.ch]
        vol = (m.vol * getattr(m, 'expr', 0x7F)) // 0x7F if self.gm_extras else m.vol
        mask = self.carrier[s.alg & 7]
        for k in range(4):
            v = s.tl[k]
            if (mask >> k) & 1:
                v += (0x7F - vol) // 2          # vol=0 时也要减（否则 CC7=0 反而更响）
                if s.vel:
                    v += (0x7F - s.vel) // 2
                v -= 10
            if v < 0:
                v = 0
            if v > 0x7F:
                v = 0x7F
            self._w(0x40 + 4 * k + i, v & 0xFF)

    def _alloc_fm(self, ch):
        """0x354E/0x358C/0x35AD：同通道优先 → 空闲槽 → 抢"槽字节最小"的那个。"""
        for i, own in enumerate(self.fm_owner):
            if own == ch:
                return i
        for i, own in enumerate(self.fm_owner):
            if own is None:
                return i
        best = 0
        for i in range(1, 3):
            if (self.fm_owner[i] if self.fm_owner[i] is not None else 0xFF) < \
               (self.fm_owner[best] if self.fm_owner[best] is not None else 0xFF):
                best = i
        return best

    def _fm_note_on(self, ch, note, vel):
        i = self._alloc_fm(ch)
        self.fm_owner[i] = ch
        s = self.slots[i]
        m = self.midi[ch]
        s.ch = ch
        s.note = note
        s.vel = vel
        s.note_byte = self._note_byte(note)
        # 同通道重叠触发时，槽还在响：OPN 的 0x28 对已 key 的通道再写 key-on
        # **不会重触发包络**，必须先 key off（驱动 0x35DC 的 key off 分支）。
        if self.fix_retrigger and s.note:
            self._w(0x28, i & 3)
        # [0x21AB+1] 存的是 program|0x80，槽里存的是 &0x7F —— 两者永不相等，
        # 所以**每次 note-on 都整条重写音色**（0x2BEE）
        self._load_voice(i, m.prog)
        fnum, octv = self._fm_fnum(i)
        if fnum < 0 or fnum >= 0x800:
            self._w(0x28, i & 3)
            return
        self._w(0xA4 + i, ((fnum >> 8) & 7) | ((octv & 0x0F) << 3))
        self._w(0xA0 + i, fnum & 0xFF)
        self._w(0x28, 0xF0 | (i & 3))

    def _fm_note_off(self, ch, note):
        """0x35DC：按 (通道, 音符) 找到槽 → key off。"""
        for i, own in enumerate(self.fm_owner):
            if own == ch and self.slots[i].note == note:
                self._w(0x28, i & 3)
                self.slots[i].note = 0
                self.fm_owner[i] = None
                return

    # -- SSG ---------------------------------------------------------------
    SSG_CH = {3: (0x04, 0x0A, 0x20), 4: (0x02, 0x09, 0x10), 5: (0x00, 0x08, 0x08)}
    SSG_MASK = {3: 0xFB, 4: 0xFD, 5: 0xFE}

    def _ssg_volume(self, s):
        """0x2EBD：先按力度（= [slot+6]，会随电平衰减）、再叠加 CC7，钳在 0..15。"""
        vol = self.midi[s.ch].vol
        vel = (s.level >> 8) & 0xFF        # [si+6]
        if vel == 0:
            return 0                       # 0x2EC1-0x2EC3: level 0 -> volume 0
        a = ((0x7F - vel) >> 3) * 3 // 4
        v = 0
        if vol:
            v = ((vol >> 3) * 3 // 4) - a + 4
            if v < 0:
                v = 0
            elif v >= 0x10:
                v = 0x0F
        return v

    def _ssg_note_on(self, ch, note, vel):
        s = self.slots[ch]
        s.ch = ch
        s.note = note
        s.vel = vel
        s.level = (vel & 0xFF) << 8        # [si+5..6]：高字节 = 力度
        s.note_byte = self._note_byte_ssg(note)
        s.prog = self.midi[ch].prog & 0x7F      # 0x36FA-0x36FD：slot+1 = program
        s.phase = 0
        s.pitch_off = 0
        tone = self._ssg_tone(ch)
        if tone >= 0x1000:
            return
        treg, vreg, mixbit = self.SSG_CH[ch]
        vol = self._ssg_volume(s)
        self._w(vreg, vol)
        self._w(treg, tone & 0xFF)
        self._w(treg + 1, (tone >> 8) & 0x0F)
        mask = self.SSG_MASK[ch]
        mix = (self.regs.get(0x07, 0) & mask) | mixbit
        self._w(0x07, mix & 0xFF)

    def _ssg_note_off(self, ch):
        self.slots[ch].phase = 0xFF
        self.slots[ch].note = 0

    # -- SSG 旋律（0x2DDD 主体）------------------------------------------
    SSG_CH = {3: (0x04, 0x0A, 0xFB, 0x20),
              4: (0x02, 0x09, 0xFD, 0x10),
              5: (0x00, 0x08, 0xFE, 0x08)}

    def _ssg_apply(self, ch):
        """0x2DDD：算音高 → 越界写 0 音量；否则 音量 → tone lo → tone hi → mixer。"""
        s = self.slots[ch]
        treg, vreg, clearmask, setbit = self.SSG_CH[ch]
        tone = self._ssg_tone(ch)
        if tone >= 0x1000:
            self._w(vreg, 0x00)                    # 0x2F21 静音分支
            return
        self._w(vreg, self._ssg_volume(s))
        self._w(treg, tone & 0xFF)
        self._w(treg + 1, (tone >> 8) & 0x0F)
        cur = self.regs.get(0x07, 0xFF)
        self._w(0x07, ((cur & clearmask) | setbit) & 0xFF)   # 0x2F13

    def _ssg_note_on(self, ch, note, vel):
        s = self.slots[ch]
        s.ch = ch
        s.note = note
        s.vel = vel
        s.level = (vel & 0xFF) << 8        # [si+5..6]：高字节 = 力度
        s.note_byte = self._note_byte_ssg(note)
        s.phase = 0
        s.pitch_off = 0
        s.tone = self._ssg_tone(ch)
        self._ssg_apply(ch)

    def _ssg_note_off(self, ch):
        self.slots[ch].phase = 0xFF
        self.slots[ch].note = 0

    # -- 鼓（0x2FE5 触发 + 0x302D 解释器 + 0x31C1 扫频）-------------------
    def _drum(self, note, vel):
        """0x2FE5：note 35..50 查表；优先级数值比当前大就丢。"""
        ent = self.drums.get(note)
        if not ent:
            return
        if ent['priority'] > self.drum_prio:
            return
        self.drum_prio = ent['priority']
        self.drum_ptr = ent['stream']
        self.drum_pos = 0
        self.drum_id = ent['id']
        self.drum_vel = vel
        self.drum_step = 1
        self._drum_advance()

    def _drum_tick(self):
        """每 tick：先推进步计数（0x302D/0x3043），再扫频（0x31C1）。

        INT14 分派里的顺序是 `call 0x302D` → `call 0x31C1`（0x2A77/0x2A7A），
        而且 0x31C1 开头就 `cmp [0x225B],0xFF / je` —— 段正好在这一 tick 结束时，
        扫频一次都不写。
        """
        if self.drum_ptr is None:
            return
        self.drum_step -= 1
        if self.drum_step == 0:
            self._drum_advance()
        if self.drum_ptr is None:
            return
        if self.sw_tone_on:
            self.sw_tone_step -= 1
            if self.sw_tone_step == 0:
                self.sw_tone_step = self.sw_tone_period
                self.sw_tone += self.sw_tone_inc
                self._w(0x00, self.sw_tone & 0xFF)
                self._w(0x01, (self.sw_tone >> 8) & 0xFF)
        if self.sw_noise_on:
            self.sw_noise_step -= 1
            if self.sw_noise_step == 0:
                self.sw_noise_step = self.sw_noise_period
                self.sw_noise = (self.sw_noise + self.sw_noise_inc) & 0xFF
                self._w(0x06, self.sw_noise)

    def _drum_env_scale(self, env):
        """0x3120-0x314D：按力度分档缩放包络周期（注意 0x30-0x3F 与 0x20-0x2F 落同一档）。"""
        v = self.drum_vel
        if v < 0x10:
            return (env >> 4) * 3
        if v < 0x20:
            return env >> 2
        if v < 0x40:
            return (env >> 3) * 3
        if v < 0x60:
            return (env >> 2) * 3
        return env

    @staticmethod
    def _s8(b):
        b &= 0xFF
        return b - 256 if b & 0x80 else b

    def _drum_advance(self):
        st = self.streams.get(self.drum_ptr)
        if not st:
            self.drum_ptr = None
            return
        i = self.drum_pos
        b = st[i]
        i += 1
        if b == 0xFF:
            self._w(0x08, 0x00)              # 0x306D：只压 A 的音量
            if self.drum_id == 2:
                self._w(0x09, 0x00)
            self.drum_prio = 0xFF
            self.drum_ptr = None
            self.sw_tone_on = False
            self.sw_noise_on = False
            return
        self.drum_step = b
        self.sw_tone = st[i] | (st[i + 1] << 8)
        self._w(0x00, st[i]); i += 1
        self._w(0x01, st[i]); i += 1
        if self.drum_id == 2:
            self._w(0x02, st[i]); i += 1
            self._w(0x03, st[i]); i += 1
        self._w(0x06, st[i]); i += 1
        self.sw_noise = st[i - 1]
        mixbyte = st[i]; i += 1
        cur = self.regs.get(0x07, 0xFF)
        mask = cur | (0x1B if self.drum_id == 2 else 0x09)
        mix = (mixbyte & mask) | 0x80
        if self.ssg_dual and self.drum_id != 2:
            mix |= 0x12
        self._w(0x07, mix & 0xFF)
        self._w(0x08, st[i]); i += 1
        if self.drum_id == 2:
            self._w(0x09, st[i]); i += 1
        env = st[i] | (st[i + 1] << 8)
        i += 2
        v = self._drum_env_scale(env)
        self._w(0x0B, v & 0xFF)
        self._w(0x0C, (v >> 8) & 0xFF)
        self._w(0x0D, st[i]); i += 1
        tsweep = st[i]; i += 1
        if tsweep:
            self.sw_tone_on = True
            self.sw_tone_period = 1
            self.sw_tone_step = 1
            self.sw_tone_inc = self._s8(tsweep)      # cbw：按有符号字节
        else:
            self.sw_tone_on = False
        nb = st[i]; i += 1
        if (nb & 0x0F) and (nb >> 4):
            self.sw_noise_on = True
            self.sw_noise_period = nb & 0x0F
            self.sw_noise_step = nb & 0x0F
            self.sw_noise_inc = self._s8((nb >> 4) << 4) >> 4   # 高半字节按有符号扩
        else:
            self.sw_noise_on = False
        self.drum_pos = i

    # -- INT 14 引擎（0x2A95，和 IBGM 的是同一套）---------------------------
    def _vib(self, ph, idx):
        """0x219B 表存的是原始字节，**用到时才符号扩展**（FM 0x2D74 / SSG 0x2E70 都是 cwde）。"""
        v = self._s8(self.vibrato[(ph - 0x30) % 12])
        return -v if (idx & 1) else v

    def _int14(self):
        """0x2A51 的顺序：鼓推进(0x302D) → 扫频(0x31C1) → FM/SSG 引擎(0x2A95) → 0x27=0x3F。"""
        self._drum_tick()
        for i in range(3):
            s = self.slots[i]
            ph = s.phase
            refresh = False
            if ph != 0xFF:
                if ph >= 0x30:
                    s.pitch_off = self._vib(ph, i)
                    refresh = True            # 0x2AD2：颤音路径置 bh=1
                ph += 1
                if ph == 0x3C:
                    ph = 0x30
                s.phase = ph
            if s.csm_word != 0x8000 and s.csm_inc:
                s.csm_word += s.csm_inc
                refresh = True
            if refresh:
                self._fm_refresh(i)
        for k in range(3, 6):
            s = self.slots[k]
            prog = s.prog & 0x7F
            bit = 0x80 >> (prog & 7)
            decay = self.ssg_bitmap[prog >> 3] & bit
            ph = s.phase
            if ph == 0xFF:
                s.level = max(0, s.level - 0x3000)
                s.pitch_off = 0
            elif ph <= 8:
                s.level = max(0, s.level - 0x280)
                s.pitch_off = 0
                ph += 1                      # 0x2B4E → 0x2B9F：这条分支也 inc
                if ph == 0x3C:
                    ph = 0x30
                s.phase = ph
            else:
                if decay:
                    s.level = max(0, s.level - 0xB0)
                    s.pitch_off = 0
                elif ph >= 0x30:
                    s.pitch_off = self._vib(ph, k)
                ph += 1
                if ph == 0x3C:
                    ph = 0x30
                s.phase = ph
            # 有鼓在播时，SSG A（slot 5）走 0x2F3D 的双音分支，不下发 0x08
            if k == 5 and self.drum_ptr is not None:
                continue
            self._ssg_apply(k)
        self._w(0x27, 0x3F)          # 0x2BC0：清 Timer A/B 标志

    def _fm_refresh(self, i):
        """0x2CFE + [0x2CFD]=0：只重算 fnum（不 key-on）。"""
        fnum, octv = self._fm_fnum(i)
        if fnum < 0 or fnum >= 0x800:
            return
        self._w(0xA4 + i, ((fnum >> 8) & 7) | ((octv & 0x0F) << 3))
        self._w(0xA0 + i, fnum & 0xFF)

    # -- 事件 --------------------------------------------------------------
    def _note(self, ch, note, vel):
        if self.chmap:
            ch = self.chmap.get(ch, ch)
        if ch < 3:
            if vel:
                self._fm_note_on(ch, note, vel)
            else:
                self._fm_note_off(ch, note)
        elif ch < 6:
            if vel:
                self._ssg_note_on(ch, note, vel)
            else:
                self._ssg_note_off(ch)
        elif ch == 9:
            if vel:
                self._drum(_map_drum(note) if self.fix_drum_map else note, vel)
            else:
                self._ssg_apply(3)          # 0x3679：鼓 note-off 会顺手下发 SSG C

    def _cc(self, ch, cc, val):
        """0x376B：ch>=6 一律忽略；ch<3 只有 CC7 会在有音时重写 TL。"""
        if ch >= 6:
            return
        m = self.midi[ch]
        if self.gm_extras and cc == 11:            # 表情
            m.expr = val
            for i, own in enumerate(self.fm_owner):
                if own == ch and self.slots[i].note:
                    self._write_tl(i)
                    break
            return
        if self.gm_extras and cc == 64:            # 延音踏板
            m.sustain = val >= 0x40
            if not m.sustain and m.held:
                m.held = False
                self._fm_note_off(ch, 0)
            return
        if self.gm_extras and cc in (0x78, 0x7B):
            m.held = False
            # 释放这个通道上所有在响的槽（原来传 note=0，永远匹配不到）
            for i, own in enumerate(self.fm_owner):
                if own == ch:
                    self._w(0x28, i & 3)
                    self.slots[i].note = 0
                    self.fm_owner[i] = None
            return
        if self.gm_extras and cc == 0x79:          # Reset All Controllers
            m.vol, m.expr, m.mod, m.sustain = 0x64, 0x7F, 0, False
            m.held = False
            return
        if cc == 7:
            m.vol = val
            if ch < 3:
                for i, own in enumerate(self.fm_owner):
                    if own == ch and self.slots[i].note:
                        self.slots[i].tl_vol = val
                        self._write_tl(i)
                        break
        elif cc == 6:
            m.range = val & 0x7F

    def _bend(self, ch, lo, hi):
        if ch >= 16:
            return
        m = self.midi[ch]
        m.bend = ((hi & 0x7F) << 7) | (lo & 0x7F)
        if self.bend_on_tick:
            # 驱动只把弯音值存进 0x21AB，fnum 要等下一个 INT14 才重算，
            # 所以这里也延后到下一 tick（否则快滑音会早 1 tick，差出上百音分）。
            self._bend_dirty.add(ch)
            return
        if ch < 3:
            for i, own in enumerate(self.fm_owner):
                if own == ch and self.slots[i].note:
                    fnum, octv = self._fm_fnum(i)
                    if 0 <= fnum < 0x800:
                        self._w(0xA4 + i, ((fnum >> 8) & 7) | ((octv & 0x0F) << 3))
                        self._w(0xA0 + i, fnum & 0xFF)
                    break
        elif ch < 6:
            if self.slots[ch].note:
                tone = self._ssg_tone(ch)
                treg = self.SSG_CH[ch][0]
                self._w(treg, tone & 0xFF)
                self._w(treg + 1, (tone >> 8) & 0x0F)

    # -- 主循环 ------------------------------------------------------------
    def render(self, data, max_ticks=None):
        div, evs, end_tick = parse_smf(data)
        limit = int(max_ticks) if max_ticks is not None else end_tick + 1
        self.chmap = _plan_channels(evs) if self.remap_channels else {}
        self.out = []
        self.cur_tick = 0
        for reg, val in self.preamble:
            self._w(reg, val)
        i = 0
        tick = 0
        n = len(evs)
        while tick < limit:
            tick += 1
            self.cur_tick = tick          # 鼓引擎的每 tick 写也要盖当前 tick 的时间戳
            self._int14()
            self._flush_bend()
            while i < n and evs[i].tick < tick:
                e = evs[i]
                i += 1
                self.cur_tick = tick
                if e.kind == 'note':
                    self._note(e.ch, e.a, e.b)
                elif e.kind == 'pc':
                    self.midi[e.ch].prog = e.a & 0x7F
                elif e.kind == 'cc':
                    self._cc(e.ch, e.a, e.b)
                elif e.kind == 'bend':
                    self._bend(e.ch, e.a, e.b)
            if i >= n and tick > end_tick:
                break
        return self.out


def build_events(data, max_ticks=None):
    p = GbgmPlayer()
    return p.render(data, max_ticks=max_ticks)


def main():
    ap = argparse.ArgumentParser(description='GBGM 复刻：GM MIDI → OPN 寄存器流/WAV')
    ap.add_argument('song')
    ap.add_argument('out', nargs='?', default=None)
    ap.add_argument('--max-ticks', type=int, default=None,
                    help='默认按 MIDI 最后一 tick 播完，不截断')
    ap.add_argument('--dump-regs', default=None)
    ap.add_argument('--tick-rate', type=float, default=None,
                    help='每秒多少 tick（默认按曲子第一个 tempo 与 division 换算）')
    ap.add_argument('--clock', type=float, default=None,
                    help='芯片主时钟，默认 7987200（= HOOT 用的 2×3,993,600）')
    ap.add_argument('--remap', action='store_true',
                    help='把驱动放不了的通道（ch6-8/ch10-15）按音符数塞进空槽；'
                         '默认关——驱动原本就是丢掉这些通道的')
    ap.add_argument('--gm-drums', action='store_true',
                    help='把 GM 鼓 27-87 映射到 35-50（默认关）')
    ap.add_argument('--faithful', action='store_true',
                    help='照抄驱动：固定的 ch0-2/ch3-5/ch9 映射、不做 GM 鼓映射')
    args = ap.parse_args()

    data = Path(args.song).read_bytes()
    p = GbgmPlayer(remap_channels=args.remap,
                   fix_drum_map=args.gm_drums and not args.faithful,
                   gm_extras=not args.faithful, fix_retrigger=not args.faithful)
    out = p.render(data, max_ticks=args.max_ticks)
    print('曲: %s  tick %d  寄存器写 %d 条' % (Path(args.song).name, p.cur_tick, len(out)))
    if args.dump_regs:
        Path(args.dump_regs).write_text(json.dumps(out), encoding='utf-8')
        print('→ %s' % args.dump_regs)
    if args.out:
        sys.path.insert(0, str(HERE.parent.parent / 'tools'))
        import _opna_render as rt
        if args.tick_rate:
            sec = 1.0 / args.tick_rate
        else:
            # 驱动自己不换算 tempo（delta 原值当 tick），所以 tick 时长取
            # 「曲子第一个 tempo + division」= 作曲者想要的速度
            div, evs, _end = parse_smf(data)
            tempo = next((e.a for e in evs if e.kind == 'tempo'), 500000)
            sec = tempo / 1e6 / max(div, 1)
        print('tick = %.3f ms（%.1f Hz）' % (sec * 1000, 1 / sec))
        events = [(t * sec, port, reg, val) for t, port, reg, val in out]
        # 时钟：HOOT 的 PC-98 驱动统一用 7,987,200（=2×3,993,600）。
        # 默认 8,000,000 会让整体偏高约 2.8 音分，与 HOOT 录音对不齐。
        clock = int(round(args.clock or 7_987_200))
        path, r = rt.render(events, args.out, clock=clock)
        print('→ %s（%d Hz，时钟 %d，%.2f 秒，单颗 OPN 模型）'
              % (path, r.rate, clock, len(r.pcm) / 4 / (r.native or r.rate)))


if __name__ == '__main__':
    main()

