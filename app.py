# -*- coding: utf-8 -*-
"""OPNA-RT GUI: WOPN/RHY paths, mixer sliders, seek, device memory."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from session import Config, Session


STRINGS = {
    "en": {
        "title": "OPNA-RT",
        "midi": "MIDI",
        "wopn": "WOPN",
        "drum_wopn": "Drum WOPN",
        "rhythm": "RHY directory",
        "profile": "Profile",
        "chip": "Chip",
        "drum": "Drum",
        "mixer": "Mixer (sliders)",
        "ssg_channels": "SSG channels (OPN only)",
        "ssg_volume": "SSG volume",
        "ssg_drums": "SSG drums",
        "rhy_volume": "RHY volume",
        "bank_gain": "Bank gain",
        "master": "Master",
        "volume": "Volume",
        "loop": "Loop",
        "ibgm_ssg": "IBGM SSG-drum fallback",
        "ibgm_remap": "IBGM REMAP",
        "device": "Device",
        "refresh": "Refresh devices",
        "play": "Play",
        "stop": "Stop",
        "export": "Export WAV",
        "export_vgm": "Export VGM",
        "ready": "Ready",
        "playing": "Playing",
        "stopped": "Stopped",
        "exporting": "Exporting…",
        "exported": "Exported: {path}",
        "exporting_vgm": "Exporting VGM…",
        "exported_vgm": "Exported VGM: {path}",
        "parameter_error": "Parameter error: {err}",
        "seek": "Seek",
        "language": "Language",
        "browse": "Browse",
        "all": "All",
        "default": "Default",
        "info_necopn": "NECOPN: 6 FM + native RHY; no SSG; built-in fixed_bank, no WOPN.",
        "info_ibgm": "IBGM native: ch0-5 FM, ch6-8 SSG, ch9 RHY; SSG-drum fallback when no RHY; no WOPN.",
        "info_opn": "OPN: 3 FM + 3 SSG; assignable SSG channels; no drums; uses WOPN.",
        "info_gbgm": "GBGM native: ch0-2 FM, ch3-5 SSG, ch9 SSG drums; built-in tables, no WOPN.",
    },
    "zh": {
        "title": "OPNA-RT",
        "midi": "MIDI",
        "wopn": "WOPN",
        "drum_wopn": "鼓 WOPN",
        "rhythm": "RHY 目录",
        "profile": "配置",
        "chip": "芯片",
        "drum": "鼓",
        "mixer": "混音（滑条）",
        "ssg_channels": "SSG 通道（仅 OPN）",
        "ssg_volume": "SSG 音量",
        "ssg_drums": "SSG 鼓",
        "rhy_volume": "RHY 音量",
        "bank_gain": "Bank 增益",
        "master": "主音量",
        "volume": "音量",
        "loop": "循环",
        "ibgm_ssg": "IBGM SSG 鼓兜底",
        "ibgm_remap": "IBGM REMAP",
        "device": "设备",
        "refresh": "刷新设备",
        "play": "播放",
        "stop": "停止",
        "export": "导出 WAV",
        "export_vgm": "导出 VGM",
        "ready": "就绪",
        "playing": "播放中",
        "stopped": "已停止",
        "exporting": "导出中…",
        "exported": "导出完成：{path}",
        "exporting_vgm": "导出 VGM 中…",
        "exported_vgm": "导出 VGM 完成：{path}",
        "parameter_error": "参数错误：{err}",
        "seek": "跳转",
        "language": "语言",
        "browse": "浏览",
        "all": "全部",
        "default": "默认",
        "info_necopn": "NECOPN：6 FM + 原生 RHY；SSG 不用；内置 fixed_bank，不读 WOPN。",
        "info_ibgm": "IBGM 原生：ch0-5 FM、ch6-8 SSG、ch9 RHY；无 RHY 时 SSG 鼓兜底；不读 WOPN。",
        "info_opn": "OPN：3 FM + 3 SSG；SSG 通道可调；无鼓；读 WOPN。",
        "info_gbgm": "GBGM 原生：ch0-2 FM、ch3-5 SSG、ch9 SSG 鼓；内置表，不读 WOPN。",
    },
}


class App:
    def __init__(self, root: tk.Tk, lang: str | None = None):
        self.root = root
        self.root.title("OPNA-RT")
        self.lang = lang if lang in STRINGS else self._read_saved_lang()
        self.session: Session | None = None
        self.playing = False
        self._after = None
        self._devices: list[int | None] = [None]
        self._updating = False

        self.midi_var = tk.StringVar()
        self.wopn_var = tk.StringVar()
        self.drum_wopn_var = tk.StringVar()
        self.rhythm_var = tk.StringVar()
        self.profile_var = tk.StringVar(value="ibgm")
        self.chip_var = tk.StringVar(value="opna")
        self.drum_var = tk.StringVar(value="rhy")
        self.ssg_channels_var = tk.StringVar(value="3,4,5")
        self.ssg_atten_var = tk.DoubleVar(value=10.0)   # gain UI: 0..12, atten = 12 - gain
        self.ssg_drum_atten_var = tk.DoubleVar(value=24.0)  # gain UI: 0..24
        self.drum_atten_var = tk.DoubleVar(value=24.0)      # gain UI: 0..24
        self.bank_gain_var = tk.DoubleVar(value=0.0)
        self.master_var = tk.DoubleVar(value=0.0)
        self.volume_var = tk.DoubleVar(value=1.0)
        self.loop_var = tk.BooleanVar(value=False)
        self.ibgm_ssg_var = tk.BooleanVar(value=False)
        self.remap_var = tk.StringVar(value="off")
        self.poly_var = tk.StringVar(value="off")
        self.device_var = tk.StringVar(value="Default")
        self.status_var = tk.StringVar(value=self.t("ready"))
        self.seek_var = tk.DoubleVar(value=0.0)

        self._build()
        self._refresh_devices()
        self._load_settings()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def t(self, key: str) -> str:
        return STRINGS[self.lang].get(key, key)

    def _read_saved_lang(self) -> str:
        try:
            d = json.load(open(self._settings_path(), encoding="utf-8"))
            v = d.get("lang", "en")
            return v if v in STRINGS else "en"
        except Exception:
            return "en"

    def _build(self):
        if getattr(self, "frm", None) is not None:
            self.frm.destroy()
        frm = ttk.Frame(self.root, padding=8)
        frm.grid(row=0, column=0, sticky="nsew")
        self.frm = frm
        self.root.columnconfigure(0, weight=1)
        frm.columnconfigure(1, weight=1)

        self.ssg_info_var = tk.StringVar(value="")
        ttk.Label(frm, text=self.t("midi")).grid(row=0, column=0, sticky="w")
        ttk.Entry(frm, textvariable=self.midi_var).grid(row=0, column=1, sticky="ew")
        ttk.Button(frm, text=self.t("browse"), command=self._browse_midi).grid(
            row=0, column=2)

        ttk.Label(frm, text=self.t("wopn")).grid(row=1, column=0, sticky="w")
        self.wopn_entry = ttk.Entry(frm, textvariable=self.wopn_var)
        self.wopn_entry.grid(row=1, column=1, sticky="ew")
        self.wopn_btn = ttk.Button(frm, text=self.t("browse"),
                                   command=self._browse_wopn)
        self.wopn_btn.grid(row=1, column=2)

        ttk.Label(frm, text=self.t("drum_wopn")).grid(row=2, column=0, sticky="w")
        self.drum_wopn_entry = ttk.Entry(frm, textvariable=self.drum_wopn_var)
        self.drum_wopn_entry.grid(row=2, column=1, sticky="ew")
        self.drum_wopn_btn = ttk.Button(frm, text=self.t("browse"),
                                        command=self._browse_drum_wopn)
        self.drum_wopn_btn.grid(row=2, column=2)

        ttk.Label(frm, text=self.t("rhythm")).grid(row=3, column=0, sticky="w")
        self.rhythm_entry = ttk.Entry(frm, textvariable=self.rhythm_var)
        self.rhythm_entry.grid(row=3, column=1, sticky="ew")
        self.rhythm_btn = ttk.Button(frm, text=self.t("browse"),
                                     command=self._browse_rhythm)
        self.rhythm_btn.grid(row=3, column=2)

        ttk.Label(frm, text=self.t("profile")).grid(row=4, column=0, sticky="w")
        pf = ttk.Frame(frm)
        pf.grid(row=4, column=1, columnspan=2, sticky="ew")
        self.profile_combo = ttk.Combobox(
            pf, textvariable=self.profile_var, width=10,
            values=("necopn", "ibgm", "opn", "gbgm"),
            state="readonly")
        self.profile_combo.pack(side="left")
        self.profile_combo.bind("<<ComboboxSelected>>",
                                lambda e: self._apply_profile_ui())
        ttk.Label(pf, text=self.t("chip")).pack(side="left", padx=(12, 2))
        self.chip_combo = ttk.Combobox(
            pf, textvariable=self.chip_var, width=8,
            values=("opna", "opn"), state="disabled")
        self.chip_combo.pack(side="left")
        ttk.Label(pf, text=self.t("drum")).pack(side="left", padx=(12, 2))
        self.drum_combo = ttk.Combobox(
            pf, textvariable=self.drum_var, width=6,
            values=("rhy", "fm", "ssg", "off"), state="readonly")
        self.drum_combo.pack(side="left")
        self.drum_combo.bind("<<ComboboxSelected>>",
                             lambda e: self._apply_profile_ui())
        ttk.Label(frm, textvariable=self.ssg_info_var,
                  foreground="#555", wraplength=300).grid(
            row=4, column=3, columnspan=2, sticky="w", padx=(8, 0))

        mix = ttk.LabelFrame(frm, text=self.t("mixer"), padding=6)
        mix.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(8, 0))
        for i in range(3):
            mix.columnconfigure(i * 2 + 1, weight=1)
        ttk.Label(mix, text=self.t("ssg_channels")).grid(row=0, column=0, sticky="e")
        self.ssg_channels_entry = ttk.Entry(
            mix, textvariable=self.ssg_channels_var, width=10)
        self.ssg_channels_entry.grid(row=0, column=1, sticky="w")
        self.ssg_scale = self._slider(
            mix, 0, 2, self.t("ssg_volume"), self.ssg_atten_var, 0, 12)
        self.ssg_drum_scale = self._slider(
            mix, 0, 4, self.t("ssg_drums"), self.ssg_drum_atten_var, 0, 24)
        self.rhy_scale = self._slider(
            mix, 1, 0, self.t("rhy_volume"), self.drum_atten_var, 0, 24)
        self.bank_scale = self._slider(
            mix, 1, 2, self.t("bank_gain"), self.bank_gain_var, -12, 12)
        self._slider(mix, 1, 4, self.t("master"), self.master_var, -12, 12)
        self._slider(mix, 2, 0, self.t("volume"), self.volume_var, 0, 4.0)

        ttk.Checkbutton(frm, text=self.t("loop"), variable=self.loop_var).grid(
            row=6, column=0, sticky="w", pady=(8, 0))
        self.ibgm_ssg_check = ttk.Checkbutton(
            frm, text=self.t("ibgm_ssg"), variable=self.ibgm_ssg_var,
            command=self._apply_profile_ui)
        self.ibgm_ssg_check.grid(row=6, column=1, sticky="w", pady=(8, 0))
        remap_pf = ttk.Frame(frm)
        remap_pf.grid(row=6, column=2, sticky="w", pady=(8, 0))
        ttk.Label(remap_pf, text="REMAP").pack(side="left", padx=(0, 2))
        self.remap_combo = ttk.Combobox(
            remap_pf, textvariable=self.remap_var, state="readonly", width=8,
            values=("off", "static", "dynamic"))
        self.remap_combo.pack(side="left")
        self.remap_combo.bind("<<ComboboxSelected>>",
                              lambda _e: self._apply_profile_ui())
        ttk.Label(remap_pf, text="POLY").pack(side="left", padx=(8, 2))
        self.poly_combo = ttk.Combobox(
            remap_pf, textvariable=self.poly_var, state="readonly", width=7,
            values=("off", "borrow", "steal"))
        self.poly_combo.pack(side="left")
        self.poly_combo.bind("<<ComboboxSelected>>",
                             lambda _e: self._apply_profile_ui())
        ttk.Label(frm, text=self.t("device")).grid(row=6, column=3, sticky="e")
        self.device_combo = ttk.Combobox(frm, textvariable=self.device_var,
                                         state="readonly")
        self.device_combo.grid(row=6, column=4, sticky="ew")
        ttk.Button(frm, text=self.t("refresh"),
                   command=self._refresh_devices).grid(
            row=6, column=5, sticky="w")

        ttk.Scale(frm, from_=0, to=1000, variable=self.seek_var,
                  command=self._on_seek).grid(
            row=7, column=0, columnspan=5, sticky="ew", pady=(8, 0))

        b = ttk.Frame(frm)
        b.grid(row=8, column=0, columnspan=5, sticky="ew", pady=(10, 0))
        ttk.Button(b, text=self.t("play"), command=self._play).pack(side="left")
        ttk.Button(b, text=self.t("stop"), command=self._stop).pack(
            side="left", padx=6)
        ttk.Button(b, text=self.t("export"), command=self._export).pack(side="left")
        ttk.Button(b, text=self.t("export_vgm"), command=self._export_vgm).pack(
            side="left", padx=6)

        ttk.Label(frm, textvariable=self.status_var).grid(
            row=9, column=0, columnspan=5, sticky="w", pady=(8, 0))

        ttk.Label(frm, text=self.t("language")).grid(
            row=10, column=0, sticky="w", pady=(8, 0))
        self.v_lang = tk.StringVar(
            value="中文" if self.lang == "zh" else "English")
        lcb = ttk.Combobox(frm, textvariable=self.v_lang, state="readonly",
                           values=["中文", "English"], width=10)
        lcb.grid(row=10, column=1, sticky="w", pady=(8, 0))
        lcb.bind("<<ComboboxSelected>>", lambda _e: self._on_lang())

        self._apply_profile_ui()

    def _slider(self, parent, row, col, label, var, lo, hi):
        ttk.Label(parent, text=label).grid(row=row, column=col, sticky="e")
        sc = ttk.Scale(parent, from_=lo, to=hi, variable=var,
                       orient="horizontal", length=110)
        sc.grid(row=row, column=col + 1, sticky="ew", padx=(2, 12))
        return sc

    def _apply_profile_ui(self) -> None:
        p = self.profile_var.get()
        if p not in ("necopn", "ibgm", "opn", "gbgm"):
            p = "ibgm"
            self.profile_var.set(p)
        chip = {"necopn": "opna", "ibgm": "opna",
                "opn": "opn", "gbgm": "opn"}.get(p, "opna")
        self.chip_var.set(chip)

        ssg_used = p in ("ibgm", "opn")
        ssg_drums = p == "ibgm" and self.ibgm_ssg_var.get()
        rhy_used = p in ("necopn", "ibgm")
        wopn_used = p == "opn"

        self.ssg_channels_entry.configure(
            state="normal" if p == "opn" else "disabled")
        if p != "opn":
            self.ssg_channels_var.set("3,4,5")
        self.ssg_scale.configure(state="normal" if ssg_used else "disabled")
        self.ssg_drum_scale.configure(state="normal" if ssg_drums else "disabled")
        self.rhy_scale.configure(state="normal" if rhy_used else "disabled")
        self.bank_scale.configure(state="normal" if wopn_used else "disabled")

        for w in (self.wopn_entry, self.wopn_btn):
            w.configure(state="normal" if wopn_used else "disabled")
        for w in (self.drum_wopn_entry, self.drum_wopn_btn):
            w.configure(state="disabled")
        for w in (self.rhythm_entry, self.rhythm_btn):
            w.configure(state="normal" if rhy_used else "disabled")

        self.chip_combo.configure(state="disabled")
        self.drum_combo.configure(state="disabled")
        if p == "ibgm":
            self.drum_var.set("rhy")
        elif p == "necopn":
            self.drum_var.set("rhy")
        elif p == "gbgm":
            self.drum_var.set("ssg")
        else:
            self.drum_var.set("off")

        self.ibgm_ssg_check.configure(
            state="normal" if p == "ibgm" else "disabled")
        self.remap_combo.configure(
            state="readonly" if p == "ibgm" else "disabled")
        self.poly_combo.configure(
            state="readonly" if p == "ibgm" else "disabled")

        self.ssg_info_var.set(self.t(f"info_{p}"))

    def _browse_midi(self):
        p = filedialog.askopenfilename(filetypes=[("MIDI", "*.mid *.midi"), (self.t("all"), "*.*")])
        if p:
            self.midi_var.set(p)

    def _browse_wopn(self):
        p = filedialog.askopenfilename(filetypes=[("WOPN", "*.wopn *.WOPN"), (self.t("all"), "*.*")])
        if p:
            self.wopn_var.set(p)

    def _browse_drum_wopn(self):
        p = filedialog.askopenfilename(filetypes=[("WOPN", "*.wopn *.WOPN"), (self.t("all"), "*.*")])
        if p:
            self.drum_wopn_var.set(p)

    def _browse_rhythm(self):
        p = filedialog.askdirectory()
        if p:
            self.rhythm_var.set(p)

    def _refresh_devices(self):
        current = self.device_combo.current() if hasattr(self, "device_combo") else 0
        self._devices = [None]
        labels = [self.t("default")]
        try:
            import sounddevice as sd
            for i, d in enumerate(sd.query_devices()):
                if d.get("max_output_channels", 0) > 0:
                    self._devices.append(i)
                    labels.append(f"{i}: {d['name']}")
        except Exception as e:
            labels = [self.t("default"), f"(sounddevice: {e})"]
        self.device_combo["values"] = labels
        if current < 0 or current >= len(labels):
            current = 0
        self.device_combo.current(current)

    def _current_device(self):
        i = self.device_combo.current()
        if i < 0 or i >= len(self._devices):
            return None
        return self._devices[i]

    def _config(self, vgm_path: str = "") -> Config:
        try:
            p = self.profile_var.get()
            banks = [self.wopn_var.get()] if p == "opn" and self.wopn_var.get() else []
            gains = [float(self.bank_gain_var.get())] * len(banks)
            rhythm_dir = self.rhythm_var.get() if p in ("necopn", "ibgm") else ""
            ssg_channels = self.ssg_channels_var.get() if p == "opn" else "3,4,5"
            return Config(
                midi=self.midi_var.get(), banks=banks, bank_gains=gains,
                profile=p, chip_mode=self.chip_var.get(),
                rhythm_dir=rhythm_dir, drum_engine=self.drum_var.get(),
                ssg_channels=ssg_channels,
                ssg_atten_db=12.0 - float(self.ssg_atten_var.get()),
                ssg_drum_atten_db=24.0 - float(self.ssg_drum_atten_var.get()),
                ibgm_rhy=not self.ibgm_ssg_var.get(),
                ibgm_remap=self.remap_var.get(),
                ibgm_poly=self.poly_var.get(),
                drum_atten_db=24.0 - float(self.drum_atten_var.get()),
                master_gain_db=float(self.master_var.get()),
                volume=float(self.volume_var.get()),
                clock=(7_987_200 if p == "gbgm" else 8_000_000),
                device=self._current_device(), loop=self.loop_var.get(),
                vgm_path=vgm_path,
            )
        except ValueError as e:
            raise ValueError(self.t("parameter_error").format(err=e))

    def _settings_path(self) -> str:
        if getattr(sys, "frozen", False):
            base = os.path.dirname(sys.executable)
        else:
            base = os.path.dirname(os.path.abspath(__file__))
        return os.path.join(base, "gui_config.json")

    def _load_settings(self) -> None:
        try:
            d = json.load(open(self._settings_path(), encoding="utf-8"))
        except Exception:
            return
        self.midi_var.set(d.get("midi", ""))
        self.wopn_var.set(d.get("wopn", ""))
        self.drum_wopn_var.set(d.get("drum_wopn", ""))
        self.rhythm_var.set(d.get("rhythm_dir", ""))
        p = d.get("profile", "ibgm")
        if p not in ("necopn", "ibgm", "opn", "gbgm"):
            p = "ibgm"
        self.profile_var.set(p)
        self.chip_var.set(d.get("chip_mode", "opna"))
        self.drum_var.set(d.get("drum_engine", "rhy"))
        self.ssg_channels_var.set(d.get("ssg_channels", "3,4,5"))
        self.ssg_atten_var.set(12.0 - float(d.get("ssg_atten_db", 2.0)))
        self.ssg_drum_atten_var.set(24.0 - float(d.get("ssg_drum_atten_db", 0.0)))
        self.drum_atten_var.set(24.0 - float(d.get("drum_atten_db", 0.0)))
        self.bank_gain_var.set(float(d.get("bank_gain_db", 0.0)))
        self.master_var.set(float(d.get("master_gain_db", 0.0)))
        self.volume_var.set(float(d.get("volume", 1.0)))
        self.loop_var.set(bool(d.get("loop", False)))
        self.ibgm_ssg_var.set(not bool(d.get("ibgm_rhy", True)))
        rm = d.get("ibgm_remap")
        if rm not in ("off", "static", "dynamic"):
            rm = "static" if d.get("remap") else "off"
        self.remap_var.set(rm)
        poly = d.get("ibgm_poly", "off")
        if poly not in ("off", "borrow", "steal"):
            poly = "off"
        self.poly_var.set(poly)
        self.v_lang.set("中文" if self.lang == "zh" else "English")
        idx = int(d.get("device_index", 0))
        if 0 <= idx < len(self._devices):
            self.device_combo.current(idx)
        self._apply_profile_ui()

    def _save_settings(self) -> None:
        d = {
            "midi": self.midi_var.get(),
            "wopn": self.wopn_var.get(),
            "drum_wopn": self.drum_wopn_var.get(),
            "rhythm_dir": self.rhythm_var.get(),
            "profile": self.profile_var.get(),
            "chip_mode": self.chip_var.get(),
            "drum_engine": self.drum_var.get(),
            "ssg_channels": self.ssg_channels_var.get(),
            "ssg_atten_db": 12.0 - float(self.ssg_atten_var.get()),
            "ssg_drum_atten_db": 24.0 - float(self.ssg_drum_atten_var.get()),
            "drum_atten_db": 24.0 - float(self.drum_atten_var.get()),
            "bank_gain_db": float(self.bank_gain_var.get()),
            "master_gain_db": float(self.master_var.get()),
            "volume": float(self.volume_var.get()),
            "loop": self.loop_var.get(),
            "lang": self.lang,
            "ibgm_rhy": not self.ibgm_ssg_var.get(),
            "ibgm_remap": self.remap_var.get(),
            "ibgm_poly": self.poly_var.get(),
            "remap": False,
            "device_index": max(0, self.device_combo.current()),
        }
        try:
            json.dump(d, open(self._settings_path(), "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
        except Exception:
            pass

    def _on_lang(self) -> None:
        self.lang = "en" if self.v_lang.get() == "English" else "zh"
        self._save_settings()
        self._build()
        self._refresh_devices()
        self.status_var.set(self.t("ready"))

    def _play(self):
        if self.playing:
            self._stop()
        try:
            self.session = Session(self._config())
            self.session.play()
        except Exception as e:
            self.session = None
            messagebox.showerror("OPNA-RT", str(e))
            return
        self.playing = True
        self.status_var.set(self.t("playing"))
        self._save_settings()
        self._tick()

    def _stop(self):
        if self._after is not None:
            self.root.after_cancel(self._after)
            self._after = None
        if self.session is not None:
            self.session.stop()
            self.session.close()
            self.session = None
        self.playing = False
        self.status_var.set(self.t("stopped"))

    def _tick(self):
        if self.session is None:
            return
        pos = self.session.position()
        self.status_var.set(f"{pos:6.2f} / {self.session.total_sec:6.2f}s")
        self._updating = True
        self.seek_var.set(0.0 if self.session.total_sec <= 0
                          else pos / self.session.total_sec * 1000.0)
        self._updating = False
        if not self.session.playing:
            self._stop()
            return
        if self.playing:
            self._after = self.root.after(200, self._tick)

    def _on_seek(self, value) -> None:
        if self._updating or self.session is None:
            return
        sec = float(value) / 1000.0 * self.session.total_sec
        self.session.seek(sec)
        self.status_var.set(f"{self.t('seek')} {sec:6.2f} / {self.session.total_sec:6.2f}s")

    def _export(self):
        p = filedialog.asksaveasfilename(defaultextension=".wav",
                                         filetypes=[("WAV", "*.wav")])
        if not p:
            return
        self._stop()
        try:
            s = Session(self._config())
            self._save_settings()
            self.status_var.set(self.t("exporting"))
            self.root.update()
            s.render_wav(p)
            s.close()
            self.status_var.set(self.t("exported").format(path=p))
        except Exception as e:
            messagebox.showerror("OPNA-RT", str(e))

    def _export_vgm(self):
        p = filedialog.asksaveasfilename(defaultextension=".vgm",
                                         filetypes=[("VGM", "*.vgm")])
        if not p:
            return
        self._stop()
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.close()
        s = None
        try:
            s = Session(self._config(vgm_path=p))
            self._save_settings()
            self.status_var.set(self.t("exporting_vgm"))
            self.root.update()
            s.render_wav(tmp.name)
            self.status_var.set(self.t("exported_vgm").format(path=p))
        except Exception as e:
            messagebox.showerror("OPNA-RT", str(e))
        finally:
            if s is not None:
                s.close()
            try:
                os.unlink(tmp.name)
            except OSError:
                pass

    def _on_close(self):
        self._save_settings()
        self._stop()
        self.root.destroy()


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=("zh", "en"), default=None)
    args = ap.parse_args()
    root = tk.Tk()
    App(root, args.lang)
    root.mainloop()


if __name__ == "__main__":
    main()


