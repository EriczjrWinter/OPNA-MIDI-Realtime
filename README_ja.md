# OPNA-RT v1.5.1

[English](README.md) | [日本語](README_ja.md) | [简体中文](README_zh.md)

Yamaha YM2608 (OPNA) / OPN ファミリ向けのソフトウェア・プレイヤーです。
OPNA モードは PC-98 ドライバ **NECOPN** と **IBGM** の忠実な再実装、
OPN モードは汎用の 3 FM + 3 SSG と GBGM 由来のプロファイルです。

## v1.5.1 アップデート

- SMF の tempo 妥当性チェックが狭すぎる問題を修正；
- 24-bit tempo 全体を受理し、低速テンポのドライバ出力 MIDI が 120 BPM 扱いにならない；
- `tick_to_sec` で 0 tempo を保護。

## v1.5 ハイライト

- IBGM の `REMAP`（`off / static / dynamic`）と独立した `POLY`
  （`off / borrow / steal`）を両プレイヤーで選択可能；
- remap / poly の所有権とチャネル状態の分離：固定チャネルが借用スロットを
  取り戻すとき、program / volume / expression / pan を復元；
- `OPNA-RT-UI.exe` に可視化、DEBUG ページ、プレイリスト、CRT フィルター、
  設定保存、バックグラウンド書き出しを追加；
- 長時間動作時の UI メモリ増加と DEBUG 再描画 churn を修正。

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
IBGM の remap は `off` / `static` / `dynamic` の三段（既定 off）：
`--remap` = static、`--remap-dynamic` = dynamic。GBGM は static `--remap` のみ、
既定オフ。GBGM に dynamic は使わない。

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

## VGM エクスポート

VGM は **1 チップの YM2608 (OPNA)** として出力します（2 チップ VGM ではない）：

```bash
python rtplayer.py song.mid --profile ibgm --rhythm-dir RHY \
  --export out.wav --vgm out.vgm

python vgm_export.py song.mid out.vgm --profile ibgm --rhythm-dir RHY
```

  `0x56` = port 0、`0x57` = port 1、`0xA6/0xA7` は使わない；
- `gbgm`/`opn` は元から 1 チップ；
- RHY はレジスタ（`0x10/0x11/0x18-0x1B`）だけ。YM2608 の内蔵リズム ROM が
  チップ/コア側にあり、`RHY/*.wav` は VGM データとして埋め込まない；
- GUI の `Export VGM` ボタンからも出力可能。

### VGM の教訓：`0x28` は port 0 のレジスタ

YM2608 の key-on `0x28` は port 0 側で、チャンネルビットは global 0-6。
port 1 の `0x28` は key-on ではない。2 つ目の 3 チャンネル・インスタンスは
`0x57 0x28` を `0x56 0x28` に移し、下位 4 bit を +4 する必要がある。
それ以外の port 1 書き込みは `0x57` のまま。

既知の正常な単一 OPNA VGM（`AZUMI.VGM`）は `0x57` を 2,790 回書くが
`0x57 0x28` は 0 回で、key-on はすべて `0x56 0x28` のチャンネル 0-6。
レジスタ数が一致しても再生を保証しない。既知の正常ファイルと最小プローブで
必ず確認する。

## UI プレイヤー（任意）

`OPNA-RT-UI.exe` は可視化プレイヤー版、`OPNA-RT.exe` は簡易版のままです。
UI 版は Windows 専用です。IBGM の `REMAP` / `POLY` の組み合わせは [docs/IBGM-REMAP-POLY-STATE-ISOLATION.md](docs/IBGM-REMAP-POLY-STATE-ISOLATION.md) を参照してください。

追加されるもの：

- **L0/L1**: トランスポート、シーク、時間、チャンネル状態、ピアノロール、ズーム、フォロー。
- **L2**: オシロスコープ、スペクトル、レジスタログ。
- **L3**: `REGS` / `DRIVER` / `WORK` / `DEBUG`。`WORK` は合成されたドライバ作業ビューで、PC-98 RAM ではありません。`DEBUG` には slot mute/solo、RHY 6 ドラム、FM program/algorithm/TL、レジスタ由来のレベルバーがあります。
- **プレイリスト**: `PLAYLIST` で現在の MIDI フォルダを走査するドロワーを開きます。ダブルクリック/Enter で再生、`<` / `>` で移動、`Esc` で閉じます。
- **最近使ったファイル**: `File > Recent`、最大 10 件。
- **CRT**: Canvas 内だけの走査線と赤/青の色収差。入力を塞ぐオーバーレイは使いません。
- **エクスポート**: WAV/VGM をワーカースレッドで書き出し、進捗表示とキャンセルに対応。

操作：

- Space: 再生/一時停止、Left/Right: 5 秒シーク、Home/End: 先頭/末尾、Ctrl+O: 開く。
- `LOOP` は曲全体、`FOLLOW` はピアノロールのページ追従です。

設定は `%APPDATA%\OPNA-RT-UI\ui_config.json` に別保存されます（profile、bank、RHY、device、音量、SSG/RHY、loop、remap、follow、zoom、geometry、最近使ったファイル、CRT）。

既知の制限：

- ドラッグ＆ドロップ非対応；
- A/B 区間ループ非対応（曲全体ループのみ）；
- プレイリストはフォルダ走査のみで永続化されません；
- L4（実 PC-98 CPU/RAM）は意図的に未実装です。

ビルド：

```powershell
powershell -ExecutionPolicy Bypass -File build_exe_ui.ps1
```

OFL-1.1 の Cubic 11 ピクセルフォントを同梱しています。
`fonts/Cubic-11-NOTICE.txt` と <https://github.com/ACh-K/Cubic-11> を参照。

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

両モードとも **ch0-9 は identity のまま**、**ch10-15 だけ**を扱います：

- `static`：曲全体を集計し、ch0-8 で一度も使われない空きスロットへ
  ch10-15 を音数順に配置。ch0-9 だけの曲は on/off でバイト同一。
- `dynamic`：イベント時の空きに割り当て。ch10-15 の program/CC7 をキャッシュし、
  note-on は FM 0-5 → SSG 6-8 の空きへ。全部埋まっていたら
  「溢出に割り当てた中で最も古いスロット」だけを奪い、ドライバ通道は奪わない。
  空きがなければその音を捨てる。note-off は `(ch, note)` で解放。
- `One Winged Angel` の 205-210 秒：off/static -38.3 → dynamic -19.4 dBFS。
- 代償：溢出音が SSG に落ちる（OWA 31%）、奪いは約 0.1%、
  溢出通道は program + CC7 のみ（pan/CC11/bend は追わない）、
  解放中のスロットを奪うと尾音が切れる。
- CLI `--remap` / `--remap-dynamic`、GUI `IBGM REMAP`（off/static/dynamic）。
- GBGM は dynamic 非対応（ch6-8 が正規スロットでない）。static `--remap` のみ、既定オフ。

## GBGM
- SSG レベル 0 は音量 0 を明示的に書く（ドライバ `0x2EC1-0x2EC3`）。
  無限延音バグを防ぐ；`tests/test_gbgm_ssg_volume.py` で検証；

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
- チャンネル再マップは static のみ（ch6-8 にスロットなし、ch6-8 と ch10-15 が溢れ）；
  既定オフ、GBGM に dynamic はなし；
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
- XENON_17 の `--remap` / `--remap-dynamic` on/off は MD5 同一（ch0-9 のみの曲）。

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
