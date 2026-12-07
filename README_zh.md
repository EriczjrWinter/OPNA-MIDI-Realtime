# OPNA-RT v1.5.1

[English](README.md) | [日本語](README_ja.md) | [简体中文](README_zh.md)

OPNA（YM2608）软件播放器：NECOPN 的完整驱动 + IBGM 的原生复刻，外加
OPN 模式的 3 FM + 3 SSG 和 GBGM 的 SSG 鼓。WOPN 只用于 OPN 模式；
OPNA 的 NECOPN / IBGM 不再依赖 WOPN。

## v1.5.1 更新

- 修复 SMF tempo 合法性检查过窄的问题；
- 支持完整 24-bit tempo 范围，慢速驱动导出的 MIDI 不再被当成 120 BPM；
- `tick_to_sec` 对 0 tempo 做保护，避免时间跳变和除零。

## v1.5 更新

- IBGM 的 `REMAP`（`off / static / dynamic`）和独立 `POLY`
  （`off / borrow / steal`）在两个播放器里都可以选；
- remap/poly 的归属隔离和通道状态隔离：固定通道收回借用槽时恢复
  program、volume、expression、pan；
- `OPNA-RT-UI.exe` 增加可视化、DEBUG 页、播放列表抽屉、CRT 滤镜、
  配置持久化和后台导出；
- 修复长时间运行 UI 内存增长和 DEBUG 重绘 churn。

## Profile

| profile | 芯片 | 声音 | WOPN | RHY | SSG |
|---|---|---|---|---|---|
| `necopn` | OPNA | 6 FM + 原生 RHY | 不用（内置 fixed_bank） | 有 | 不用 |
| `ibgm` | OPNA | 6 FM + 3 SSG + 原生 RHY | 不用（内置 IBGM 表） | 有 | ch6-8 固定 |
| `opn` | OPN | 3 FM + 3 SSG | 需要 | 无 | ch3-5 旋律，通道可调 |
| `gbgm` | OPN | 3 FM + 3 SSG + ch9 SSG 鼓 | 不用（内置 GBGM 表） | 无 | ch3-5 固定 |

`gm` / `max` 已移除：GM 的通用 WOPN 映射和 MAX 混合方案不再维护。

## 驱动原型与作者

| 模型 | 驱动原型 | 作者/出处 | 逆向资料 |
|---|---|---|---|
| `necopn` | `NECOPN.DRV` | NEC PC-9821 / Windows 95 的 MIDI 驱动 | [necopn-drv-reverse](https://github.com/EriczjrWinter/necopn-drv-reverse)（`REPORT.md`） |
| `ibgm` | `IBGM.EXE`（17 KB） | **Kuni & T.Ike**；photog_98（Sunsoft） | [pc98-midi-drivers](https://github.com/EriczjrWinter/pc98-midi-drivers)（`IBGM-CODE.md`） |
| `gbgm` | `GBGM.EXE`（16448 B）+ `gbgmp.com` | **Glodia / ZAVAS II -メヒテの大予言-**；驱动内部无署名，按游戏方标注 | [pc98-midi-drivers](https://github.com/EriczjrWinter/pc98-midi-drivers)（`GBGM.md`） |
| `opn` | Yamaha YM2608 (OPNA/OPN) 的 3 FM + 3 SSG 通用形态 | Yamaha | 本项目通用 profile |

- `fmgen` / `core/necopna_fmgen.dll`：**cisc**，条款见 `core/LICENSE-fmgen.txt`。
- WOPN 格式与解析思路来自 **Vitaliy Novichkov (Wohlstand)** 的 libOPNMIDI / OPN2BankEditor。
- `NECOPN.DRV`、`IBGM.EXE`、`GBGM.EXE` 的逆向文档与表由 [pc98-midi-drivers](https://github.com/EriczjrWinter/pc98-midi-drivers) /
  [necopn-drv-reverse](https://github.com/EriczjrWinter/necopn-drv-reverse) 项目整理；
  本项目只带寄存器参数和复刻代码，不带原驱动、WOPN 音色库或 RHY 采样。
- RHY 采样的版权归 Yamaha/NEC；本仓库不附带。

## 架构

```
core/necopna_fmgen.dll     fmgen OPNA ×2（6 FM + SSG + 原生 RHY）
wopn.py / bank.py          WOPN2 bank 解析 / 多库与 bank select
fm.py / ssg.py / rhythm.py OPNA FM、SSG、RHY 寄存器层
necopn_driver.py           NECOPN.DRV 动态行为（NecopnSystem）
fixed_bank.py              NECOPN 原始 128 音色 + FMOCTAVE
ibgm_player.py             IBGM 原生复刻（ch0-5 FM / ch6-8 SSG / ch9 RHY）
ibgm_profile.py            IBGM profile 适配 Renderer
ibgm_tables/*.json         IBGM 128 音色、RHY/SSG 鼓、preamble
gbgm_player.py             GBGM 原生复刻（ch0-2 FM / ch3-5 SSG / ch9 SSG 鼓）
gbgm_profile.py            GBGM profile 适配 Renderer
gbgm_tables/*.json         GBGM 128 音色、SSG 鼓流、preamble
profiles.py                necopn / ibgm / opn / gbgm
rt_engine.py               Renderer + 55 555 → 48 000 + 生产者线程
session.py                 Config / Session、pre-roll seek、loop 重置
rtplayer.py                实时 CLI / 导出 / 设备列表
app.py                     tkinter GUI
build_exe.ps1              PyInstaller 单文件 EXE
```

## 依赖

```
python -m pip install -r requirements.txt
```

需要 `core/necopna_fmgen.dll`；IBGM 的 `ibgm_tables/` 随仓库分发。
WOPN、RHY 采样和 FM 鼓数据不随仓库分发，由用户自备。

## 用法

```bash
# NECOPN：不需要 WOPN
python opna_rt.py song.mid -o necopn.wav \
  --profile necopn --chip-mode opna \
  --rhythm-dir RHY

# IBGM 原生：不需要 WOPN
python opna_rt.py song.mid -o ibgm.wav \
  --profile ibgm --chip-mode opna \
  --rhythm-dir RHY

# IBGM 在无 RHY 的机器上走 SSG 鼓兜底
python opna_rt.py song.mid -o ibgm_ssg.wav \
  --profile ibgm --chip-mode opna --ibgm-ssg-drums

# OPN：3 FM + 3 SSG，SSG 通道可调
python opna_rt.py song.mid -o opn.wav \
  --profile opn --chip-mode opn \
  --bank GBGM_GM.WOPN --ssg-channels 3,4,5

# GBGM 原生：不需要 WOPN
python opna_rt.py song.mid -o gbgm.wav \
  --profile gbgm --chip-mode opn

# 实时 / 导出
python rtplayer.py song.mid --profile ibgm --rhythm-dir RHY --export out48.wav
python rtplayer.py --list-devices
python rtplayer.py --gui
```

`--ssg-channels` 只对 `opn` 有意义；`ibgm`/`gbgm` 的 SSG 分配是固定的，
`necopn` 不用 SSG。

## GUI

默认英文，底部有 `中文 / English` 语言选项，切换后立即重建界面；
`python app.py --lang zh`（或 `--lang en`）可显式指定，选择写进 `gui_config.json`。
WOPN、鼓 WOPN、RHY 目录都是路径输入。

- `WOPN` / `鼓 WOPN` / `RHY 目录` 都是路径输入；
- profile 切换后自动启用/禁用控件：
  - `necopn`：不读 WOPN，RHY 可用，SSG 禁用；
  - `ibgm`：不读 WOPN，RHY 可用，SSG 固定 ch6-8，`IBGM SSG 鼓兜底` 可勾；
  - `opn`：读 WOPN，SSG 通道可编辑；
  - `gbgm`：不读 WOPN，使用内置 GBGM 表，SSG ch3-5 + ch9 鼓固定。
- SSG/RHY 滑条都是“往右更响”的增益；`Volume` 0..4（最大 +12 dB），
  `Master`/`Bank gain` ±12 dB；
- 设备、循环、seek、导出、`gui_config.json` 记忆都在。

## VGM 导出

VGM 导出的是 **单颗 YM2608（OPNA）**，不是双芯片 VGM：

```bash
python rtplayer.py song.mid --profile ibgm --rhythm-dir RHY \
  --export out.wav --vgm out.vgm

python vgm_export.py song.mid out.vgm --profile ibgm --rhythm-dir RHY
```

  `0x56` = port 0，`0x57` = port 1，不写 `0xA6/0xA7`；
- `gbgm`/`opn` 本来就是单芯片；
- RHY 只写寄存器（`0x10/0x11/0x18-0x1B`），采样来自 YM2608 内置 rhythm ROM；
  `RHY/*.wav` 不会写进 VGM，标准 VGM 也没有 RHY ROM 数据块；
- GUI 的 `Export VGM` 按钮可以直接导出。

### VGM 教训：`0x28` 是 port 0 寄存器

YM2608 的 key-on `0x28` 属于 port 0，通道位是全局 0-6；port 1 的 `0x28`
不是 key-on。第二个 3 通道实例必须把 `0x57 0x28` 搬到 `0x56 0x28`，
低四位 +4；其余 port 1 写继续走 `0x57`。

已知可用的单 OPNA VGM（`AZUMI.VGM`）有 2,790 条 `0x57` 写，但
`0x57 0x28` 是 0；所有 key-on 都是 `0x56 0x28`，通道 0-6。
寄存器数量/逐字节一致不能证明播放正确，必须用已知正常文件和最小探针验证。

## UI 播放器（可选）

`OPNA-RT-UI.exe` 是可視化播放器版，`OPNA-RT.exe` 仍然是简洁版。UI 版仅支持 Windows。IBGM 的 `REMAP` / `POLY` 组合说明见 [docs/IBGM-REMAP-POLY-STATE-ISOLATION.md](docs/IBGM-REMAP-POLY-STATE-ISOLATION.md)。

UI 版增加：

- **L0/L1**：播放控制、seek、时间、通道状态、钢琴卷帘、缩放、follow。
- **L2**：示波器、频谱、寄存器日志。
- **L3**：`REGS` / `DRIVER` / `WORK` / `DEBUG`。`WORK` 是合成的驱动工作区视图，不是 PC-98 RAM；`DEBUG` 提供槽位 mute/solo、RHY 六个鼓、FM program/algorithm/TL，以及由寄存器估算的 REG LVL。
- **播放列表**：`PLAYLIST` 打开抽屉，扫描当前 MIDI 目录；双击或回车加载，`<` / `>` 切换，`Esc` 关闭。
- **最近文件**：`File > Recent`，最多 10 条。
- **CRT**：可选的 Canvas 内扫描线和红/蓝色差；不使用会挡鼠标的覆盖窗口。
- **导出**：WAV/VGM 在后台线程导出，带进度和取消。

操作：

- 空格：播放/暂停；左右键：±5 秒；Home/End：开头/结尾；Ctrl+O：打开。
- `LOOP` 是整首循环；`FOLLOW` 让钢琴卷帘按页跟随播放头。

配置单独保存在 `%APPDATA%\OPNA-RT-UI\ui_config.json`：profile、bank、RHY、设备、音量、SSG/RHY 衰减、loop、remap、follow、缩放、窗口尺寸、最近文件、CRT。

已知限制：

- 不支持拖入文件；
- 不支持 A/B 区间循环，只有整首 Loop；
- 播放列表只是当前目录扫描，不会保存成播放列表；
- L4（真实 PC-98 CPU/RAM）有意不做。

构建：

```powershell
powershell -ExecutionPolicy Bypass -File build_exe_ui.ps1
```

内置 OFL-1.1 的 Cubic 11 点阵字体，见 `fonts/Cubic-11-NOTICE.txt` 和
<https://github.com/ACh-K/Cubic-11>。

## WOPN 加载

WOPN 现在只给 `opn` 用；`necopn` / `ibgm` / `gbgm` 都用各自的驱动表。

- 标准 WOPN 的 `operators[0..3]` 是 OP1..OP4 人类序，`Fm6` 直接写；
- `susrel_80` 标准是 `(SL<<4)|RR`；
- NECOPN 导出的 WOPN 是硬件操作符序 + `(RR<<4)|SL`，`wopn.py` 只在
  bank 名含 `NECOPN` 时做这两处交换；
- `Fm6` 也写 `0x90` 的 SSG-EG（`ssgeg`）；
- `BankSet` 按 melodic/percussive、`perc_key`、`note_offset` 选择；
- 当前只支持 WOPN v2（`WOPN2-B2NK`）；v1 老 bank 和 `delay_on/off` 还没排程。

## SSG 音高

OPNA SSG: `f = 2 MHz / (16 × TP)`，A4 TP = 284；`TP = 0` 按 4096。
`opn` 的 SSG 和 FM 共用 WOPN 的 `note_offset`，不会再出现 FM 移调、SSG 不移调。
这个映射参考 `PCEPSG-RT/pcepsg_core.py` 的 `divider_for_note()`。

## IBGM 说明

`ibgm.py` 是修好驱动 bug 的复刻，`fix_*` 默认全开：

- ch3-5 的 key-on/off 写 chip1 的 0x28，不再永久无声；
- CC7/力度用 GM 双边 dB 曲线，不再用驱动那条过陡的 TL 曲线；
- note-off 只掐当前正在响的同一音高，避免“先 on 新音、再 off 旧音”把新音掐死；
- RHY 鼓笔 >50 直接静音，不再越界；
- 有 RHY 时不再永久封 SSG A（ch8）；
- 重触发先 key off，避免“只有第一个音响、后面一路衰减”；
- 音高 block ≥ 8 在 fine 之后静音，不再写非法 block；
- CC7=0 仍走衰减，CC120/123 按真实音高释放；
- ch0-9 保持驱动固定映射；**REMAP 是 IBGM 的三档选项，默认 off**：
  - `static`：整首统计，ch0-8 整首没音的空槽按音符数填 ch10-15；空位不够丢音数最少的；
  - `dynamic`：按事件当下分配。ch10-15 的 program/CC7 缓存；note-on 先找空闲 FM 0-5，
    再 SSG 6-8；全忙只抢“最早分配给溢出通道”的槽，绝不抢驱动通道正在响的；
    拿不到就丢音；note-off 按 (ch, note) 释放；
  - 两档都只碰 ch10-15；只用到 ch0-9 的曲子开关前后逐字节相同（XENON/5.mid 已验证）；
  - OWA 205-210 秒：off/static −38.3 → dynamic **−19.4 dBFS**；寄存器写 314584 → 372393；
  - 代价：溢出音会落 SSG（OWA 31%）、抢占约 0.1%、溢出通道只带 program+CC7、
    借用释放中的槽会截断尾音；
  - CLI `--remap`（static）/ `--remap-dynamic`（dynamic）；GUI `IBGM REMAP` 下拉框；
  - GBGM 只保留 static `--remap`、默认关，不要搬 dynamic；
- GM 曲线低端封 60 dB，velocity=1 只到很轻而不是直接静音；
- 播放器层支持 CC11/CC1/CC64/CC120/121/123、GM/GS Reset sysex、GS 主音量；
- 音色、SSG 音高、RHY 映射全部来自 `ibgm_tables/ibgm_code_tables.json`；
- 驱动前导来自 `ibgm_tables/ibgm_preamble.json`。

`tools/model_selftest.py` 覆盖 IBGM 18 例 + GBGM 16 例，全部通过。

参考：`drivers/ibgm/docs/IBGM-PLAYBACK.md`、`drivers/ibgm/ibgm.py` 和
`docs/OPNA-PLAYER-HANDOFF.md`。

## GBGM 说明
- SSG 电平为 0 时显式写音量 0（驱动 `0x2EC1-0x2EC3`），避免无限延音；
  由 `tests/test_gbgm_ssg_volume.py` 覆盖；

`gbgm.py` 也是修复版：

- 单芯片，ch0-2 FM、ch3-5 SSG、ch9 SSG 鼓；
- SSG 的 16 位电平每 tick 按 0x280/0xB0/0x3000 衰减，note-off 后不会一直响；
- 鼓包络按力度分档，扫频增量按有符号字节，每 tick 先推进段再扫频；
- 颤音表按 signed 8-bit（`255 = -1`）；SSG 相位走过 attack/sustain；
  SSG note-on 写 `s.prog`；`pitch_off` 按 signed（SSG ×4）；
- 鼓播放时不冻结 SSG A，只跳过 `_ssg_apply(5)` 的下发，和驱动一致；
- 弯音只存 `0x21AB`，fnum 在 tick 边界由 INT14 重算；
- 重触发先 key off；`_write_tl` 在 vol=0 时仍衰减；CC120/123 按真实音高释放；
- 音高 block ≥ 8 整体降八度，不写非法 block；
- 默认关闭通道规划（ch6-8 没有槽位，驱动原本就丢弃 ch6-8/10-15）；
  需要补齐时用 `--remap`；GBGM 只有静态，不要搬 dynamic；
- 鼓走 SSG A，和 ch5 旋律冲突是硬件限制；
- tick 率由宿主决定，默认按曲子第一个 tempo/division **自动**：
  5.mid 3120 Hz，Z1BG05 112 Hz，Z2BG11 105.6 Hz，Z2BOS 105 Hz；
  CLI 用 `--gbgm-tick-hz` 指定，0 = 自动。

参考忠实档寄存器对拍在颤音/相位/program 修复后从 **339 条**提升到 **6667 条**
（`GBGM-SSG-DRUM-REPORT.md`）。

开关默认：`gm_extras=开`、`fix_retrigger=开`、`remap_channels=关`、`fix_drum_map=关`。

渲染采样率用 fmgen 原生 `clock/144 = 55555 Hz` 生成，再重采样到 48 kHz/44.1 kHz；
不能按 44.1 kHz 生成样本数，否则会整体低 4 个半音。

## 测试

5.mid 5 秒：

| 版本 | peak | RMS |
|---|---:|---:|
| `ibgm` 原生 + RHY | 5345 | 1806 |
| `ibgm` 原生 + SSG 鼓 | 5710 | 643 |
| `ibgm.py` 参考实现 + RHY | 5331 | 1787 |
| `necopn` 完整 NecopnSystem | 4806 | 490 |
| `gbgm` 原生 + SSG 鼓 | 6049 | 818 |
| `gbgm.py` 参考实现 | 6024 | 707 |
| `Z1BG05` 112 Hz，5 秒 | 6248 | 930 |
| `Z2BG11` 105.6 Hz（自动），全曲 | 9934 | 1436 |
| `Z2BG11` 参考 | 9209 | 1421.4 |
| `PGF_03` 修复版 IBGM 10 秒 | 32720 | 8217 |
| `PGF_03` fixed `ibgm.py` 参考 | 32768 | 7620 |
| `06 Access` 60 秒，默认 vs `--faithful` | 后半段默认明显更满 |
| `tools/model_selftest.py` | IBGM 18 + GBGM 16 全过 |
| `opn` FM/SSG 同音高测试 | — | 主峰均 523 Hz |

## 限制

- `ibgm` / `necopn` 的 RHY 音量最大是 0 dB 衰减，不能再往上推；
- WOPN v1 和 `delay_on/off` 未实现；
- `seek` 用 pre-roll 重建当前音符；loop 会重置核心/驱动。

## 许可

代码 MIT；fmgen 见 `core/LICENSE-fmgen.txt`；IBGM 驱动逆向代码来自
`pc98-midi-drivers`，按其许可使用。WOPN、RHY 和 FM 鼓数据由用户自备。
