# OPNA-RT

[English](README.md) | [日本語](README_ja.md) | [简体中文](README_zh.md)

Yamaha YM2608 (OPNA) / OPN ファミリ向けのソフトウェア・プレイヤーです。
OPNA モードは PC-98 ドライバ **NECOPN** と **IBGM** の忠実な再実装、
OPN モードは汎用の 3 FM + 3 SSG と GBGM 由来のプロファイルです。

## プロファイル

| プロファイル | チップ | 音源 | WOPN | RHY | SSG |
|---|---|---|---|---|---|
| `necopn` | OPNA | 6 FM + 内蔵 RHY | 不要（内蔵 `fixed_bank`） | あり | 不使用 |
| `ibgm` | OPNA | 6 FM + 3 SSG + 内蔵 RHY | 不要（IBGM テーブル） | あり | ch6-8 固定 |
| `gbgm` | OPN | 3 FM + 3 SSG + ch9 SSG ドラム | 不要（GBGM テーブル） | なし | ch3-5 固定 |
| `opn` | OPN | 3 FM + 3 SSG | 必要 | なし | ch3-5 可変 |

`gm` / `max` は削除しました。WOPN を使うのは `opn` のみです。

## ドライバ原型とクレジット

| モデル | 原型ドライバ | 作者 / 出典 | リバース資料 |
|---|---|---|---|
| `necopn` | `NECOPN.DRV` | NEC PC-9821 / Windows 95 MIDI ドライバ | [necopn-drv-reverse](https://github.com/EriczjrWinter/necopn-drv-reverse) |
| `ibgm` | `IBGM.EXE`（17 KB） | **Kuni & T.Ike**、photog_98（Sunsoft） | [pc98-midi-drivers](https://github.com/EriczjrWinter/pc98-midi-drivers) |
| `gbgm` | `GBGM.EXE`（16448 B）+ `gbgmp.com` | **Glodia / ZAVAS II -メヒテの大予言-**（内部署名なし） | [pc98-midi-drivers](https://github.com/EriczjrWinter/pc98-midi-drivers) |
| `opn` | Yamaha YM2608 の 3 FM + 3 SSG | Yamaha | 本プロジェクトの汎用プロファイル |

- `fmgen` / `core/necopna_fmgen.dll`：**cisc**、`core/LICENSE-fmgen.txt` を参照。
- WOPN 形式：**Vitaliy Novichkov (Wohlstand)**、libOPNMIDI / OPN2BankEditor。
- リバース資料は [necopn-drv-reverse](https://github.com/EriczjrWinter/necopn-drv-reverse) と
  [pc98-midi-drivers](https://github.com/EriczjrWinter/pc98-midi-drivers) にあります。
- 本リポジトリはレジスタデータと再実装コードのみを含み、原ドライバ、WOPN 音色庫、
  RHY サンプルは含みません。

## 必要環境

```
python -m pip install -r requirements.txt
```

`core/necopna_fmgen.dll`、`ibgm_tables/`、`gbgm_tables/` が必要です。
WOPN、RHY、FM ドラムデータはユーザーが用意してください。

## 使い方

```bash
# NECOPN（WOPN 不要）
python opna_rt.py song.mid -o necopn.wav \
  --profile necopn --chip-mode opna --rhythm-dir RHY

# IBGM（WOPN 不要）
python opna_rt.py song.mid -o ibgm.wav \
  --profile ibgm --chip-mode opna --rhythm-dir RHY

# RHY なしの IBGM（SSG ドラムで代替）
python opna_rt.py song.mid -o ibgm_ssg.wav \
  --profile ibgm --chip-mode opna --ibgm-ssg-drums

# IBGM の任意チャンネル再マップ（ch10-15 のみ、既定はオフ）
python opna_rt.py song.mid -o ibgm_remap.wav \
  --profile ibgm --rhythm-dir RHY --remap

# GBGM（WOPN 不要、tick レートは任意）
python opna_rt.py song.mid -o gbgm.wav \
  --profile gbgm --chip-mode opn --gbgm-tick-hz 105

# OPN（WOPN 必須）
python opna_rt.py song.mid -o opn.wav \
  --profile opn --chip-mode opn \
  --bank GBGM_GM.WOPN --ssg-channels 3,4,5

# リアルタイム / エクスポート / デバイス / GUI
python rtplayer.py song.mid --profile ibgm --rhythm-dir RHY --export out48.wav
python rtplayer.py --list-devices
python rtplayer.py --gui
```

`--ssg-channels` は `opn` のみ有効です。`ibgm` / `gbgm` の SSG は固定です。
`--remap` は `ibgm` / `gbgm` の任意オプションで、既定はオフです。

## GUI

GUI は既定で英語、下部に中国語/英語の切り替えがあります。
`python app.py --lang zh`（または `--lang en`）で明示指定でき、
選択は `gui_config.json` に保存されます。WOPN、ドラム WOPN、RHY ディレクトリはパス入力です。

- `necopn`：WOPN なし、RHY あり、SSG なし；
- `ibgm`：WOPN なし、RHY あり、SSG は ch6-8 固定、
  `IBGM SSG-drum fallback` と `IBGM REMAP` を使用可能；
- `gbgm`：WOPN なし、GBGM 内蔵テーブル、SSG ch3-5 + ch9 ドラム固定；
- `opn`：WOPN 必須、SSG チャンネルを編集可能。

`Volume` は 0..4（+12 dB）、`Master` / `Bank gain` は ±12 dB。
SSG / RHY のスライダーはゲイン（右で大きい）です。
デバイス、ループ、シーク、エクスポート、設定は `gui_config.json` に保存されます。

## WOPN 読み込み

WOPN は `opn` 専用です。

- 標準 WOPN の `operators[0..3]` は人間向け OP1..OP4 順で、`Fm6` はそのまま書きます。
- `susrel_80` は `(SL<<4)|RR`。
- NECOPN 書き出しの WOPN はハードウェア順 + `(RR<<4)|SL` なので、
  `wopn.py` は bank 名に `NECOPN` を含む場合だけ交換します。
- `Fm6` は `0x90` の SSG-EG（`ssgeg`）も書きます。
- `BankSet` は melodic / percussive、`perc_key`、`note_offset` で選択します。
- WOPN v2（`WOPN2-B2NK`）対応。v1 と `delay_on/off` は未対応です。

## SSG 音程

OPNA SSG：`f = 2 MHz / (16 * TP)`、A4 は TP = 284、TP = 0 は 4096 扱い。
`opn` の SSG は FM と同じ WOPN `note_offset` を使うため、音程がずれません。
PCEPSG-RT の `divider_for_note()` と同じ考え方です。

## IBGM

`ibgm.py` は修正済みモデルで、`fix_*` は既定で有効です。

- ch3-5 の key-on/off を chip1 の `0x28` に書く；
- GM の両側 dB カーブを TL に使う；
- note-off は同じ音だけを切る；
- RHY の 35-50 外はミュート；
- RHY がある場合も SSG A を塞がない；
- 再トリガは先に key-off；
- block >= 8 は fine 後にミュート；
- CC7=0 でも減衰、CC120/123 は実音で解放；
- GM カーブの下端は 60 dB でクランプ；
- CC11 / CC1 / CC64 / CC120-123、GM/GS リセット sysex、GS マスター音量に対応；
- CC0/32 バンク選択は非対応、CC91/93 は無視。

### REMAP（任意、既定オフ）

- ch0-9 はそのまま（identity）；
- ch10-15 だけを音数順に、空いている 0-8 のスロットへ；
- 空きが足りない場合、音数が最も少ない溢れチャンネルを捨てる；
- ch0-9 だけの曲は on/off でバイト単位に同一；
- 既定オフの理由：復元した声部は bank 0 音色で、GS バリエーションに合わず
  「電子音っぽい」色になるため。必要ならユーザーが有効化；
- TH08_09 の例：ch12 ピアノ / ch13 リード / ch14 フルートが空き 3/4/5 を埋め、
  130-160 秒区間が +2.6..3.6 dB；
- CLI `--remap`、GUI `IBGM REMAP`。

## GBGM

`gbgm.py` は修正済みモデルです。

- 1 チップ：ch0-2 FM、ch3-5 SSG、ch9 SSG ドラム；
- SSG の 16 ビットレベルは毎 tick 0x280/0xB0/0x3000 で減衰；
- ドラム包絡はベロシティで段階変化、掃引増分は符号付き、毎 tick 先にセグメントを進める；
- ビブラートは signed 8-bit（`255 = -1`）、SSG 位相は attack/sustain を進む；
  SSG スロットは note-on で `s.prog` を設定、`pitch_off` は signed（SSG は x4）；
- ドラム再生中も SSG A を凍結せず、`_ssg_apply(5)` の下发だけをスキップ（ドライバ通り）；
- ピッチベンドは値を保存し、次の INT14 tick で反映；
- 再トリガは key-off、`_write_tl` は vol=0 でも減衰、CC120/123 は実音で解放；
- block >= 8 は 1 オクターブ下げる；
- チャンネル再マップは既定オフ（ch6-8 にスロットなし、ch6-8 と ch10-15 が溢れ）；
- tick レートはホスト指定で、既定は曲の最初の tempo/division から **自動**：
  5.mid 3120 Hz、Z1BG05 112 Hz、Z2BG11 105.6 Hz、Z2BOS 105 Hz；
  CLI `--gbgm-tick-hz`、0 で自動。

参考の faithful レジスタ対比は、ビブラート/位相/program 修正後 **339 → 6667** 条一致
（`GBGM-SSG-DRUM-REPORT.md`）。

レンダリングは fmgen のネイティブ `clock/144 = 55555 Hz` で生成し、
48 kHz / 44.1 kHz へリサンプルします。44.1 kHz で直接生成すると
全体が 4 半音低くなります。

## テスト

- FM モデルのセルフテスト：IBGM 18 + GBGM 16 ケースが通っています。
- 参考モデルはデュアルポート / ストレステストも通過。
- `06 Access` 60 秒：8539 / 1640。
- `PGF_03` 10 秒：32720 / 8217。
- `Z1BG05` 112 Hz、5 秒：6248 / 930。
- `Z2BG11` 105.6 Hz（自動）、全曲：9934 / 1436（参考 9209 / 1421.4）。
- 5.mid：IBGM 5345 / 1806、GBGM 6049 / 818（参考 6024 / 707）。
- XENON_17 の `--remap` on/off は MD5 同一（ch0-9 のみの曲）。

## 制限

- IBGM/NECOPN の RHY は 0 dB までしか減衰できず、増幅はできません。
- WOPN v1 と `delay_on/off` は未対応です。
- `seek` は pre-roll で状態を再構築し、ループはコア / ドライバをリセットします。
- 固定 OPNA レイアウトのモデルであり、汎用の無限ポリフォニー GM シンセではありません。

## ライセンスと謝辞

コードは MIT。fmgen は cisc の条件（`core/LICENSE-fmgen.txt`）。
WOPN 形式は Wohlstand / libOPNMIDI。NECOPN と IBGM/GBGM のモデルは
[necopn-drv-reverse](https://github.com/EriczjrWinter/necopn-drv-reverse) と
[pc98-midi-drivers](https://github.com/EriczjrWinter/pc98-midi-drivers) に基づきます。
WOPN 音色庫、RHY サンプル、FM ドラムデータは同梱しません。

