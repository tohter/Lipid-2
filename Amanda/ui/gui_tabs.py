# -*- coding: utf-8 -*-
"""Widget construction for the Amanda window."""
import tkinter as tk
from tkinter import scrolledtext, ttk

from lang.ru import gui_text

from .gui_theme import (ACCENT, BG, BG_INPUT, BG_PANEL, BG_TAB_OFF, BG_TAB_ON,
                        FG, FG_DIM, KIND_COLORS, make_readonly)


class TabsMixin:
    def _build_header(self):
        head = tk.Frame(self.root, bg=BG)
        head.pack(fill="x", padx=8, pady=(8, 2))
        left = tk.Frame(head, bg=BG)
        left.pack(side="left")
        tk.Label(left, text=gui_text.APP_NAME, bg=BG, fg=ACCENT,
                 font=("DejaVu Sans", 13, "bold")).pack(anchor="w")
        tk.Label(left, text=gui_text.ENGINE_LABEL, bg=BG, fg=FG_DIM,
                 font=("DejaVu Sans", 8), anchor="w").pack(anchor="w")
        self.lbl_kb = tk.Label(
            left, text=gui_text.KB_LABEL.format(
                entities="-", synapses="-", draft_entities="-"),
            bg=BG, fg=FG_DIM, font=("DejaVu Sans", 8), anchor="w")
        self.lbl_kb.pack(anchor="w")

    def _build_tabbar(self):
        bar = tk.Frame(self.root, bg=BG)
        bar.pack(fill="x", padx=8, pady=(6, 0))
        self.tab_btns = {}
        for key, title in (("learn", gui_text.TAB_LEARN),
                           ("sim", gui_text.TAB_SIM)):
            button = tk.Button(
                bar, text=title, relief="flat", bd=0, bg=BG_TAB_OFF, fg=FG,
                cursor="hand2", activebackground=BG_TAB_ON,
                activeforeground="#ffffff",
                font=("DejaVu Sans", 10, "bold"), padx=16, pady=6,
                command=lambda k=key: self._show_tab(k))
            button.pack(side="left")
            self.tab_btns[key] = button
        tk.Frame(bar, bg=BG_TAB_ON, height=2).pack(fill="x", side="bottom")

    def _show_tab(self, key):
        if key not in self.panels:
            return
        self.tab = key
        for name, panel in self.panels.items():
            if name == key:
                panel.pack(fill="both", expand=True)
            else:
                panel.pack_forget()
        for name, button in self.tab_btns.items():
            button.config(bg=BG_TAB_ON if name == key else BG_TAB_OFF,
                         fg="#ffffff" if name == key else FG)
        for child in self.entry_host.winfo_children():
            child.pack_forget()
        entry, button = {
            "sim": (self.sim_entry, self.sim_btn),
        }.get(key, (self.learn_entry, self.learn_btn))
        button.pack(side="right", padx=(6, 0))
        if key == "learn":
            self.learn_file_btn.pack(side="right", padx=(0, 4))
        entry.pack(fill="x", expand=True)
        entry.focus_set()

    def _build_learn_tab(self, parent):
        panel = tk.Frame(parent, bg=BG)
        self.panels["learn"] = panel
        top = tk.Frame(panel, bg=BG)
        top.pack(fill="x", pady=(6, 4))
        check = tk.Checkbutton(
            top, text=gui_text.LEARN_CHANNEL_WIKI, variable=self.var_wiki,
            bg=BG, fg=FG, selectcolor=BG_PANEL, activebackground=BG,
            activeforeground=FG, highlightthickness=0, bd=0,
            font=("DejaVu Sans", 9), anchor="w",
            command=lambda: self._sync_flag("wiki_enabled", self.var_wiki))
        check.pack(side="left", padx=(0, 14))
        tk.Label(top, text=gui_text.LEARN_CHANNEL_NOTE, bg=BG, fg=FG_DIM,
                 font=("DejaVu Sans", 8)).pack(side="left")
        self.log = scrolledtext.ScrolledText(
            panel, wrap="word", bg=BG_INPUT, fg=KIND_COLORS["status"],
            font=("DejaVu Sans Mono", 9), insertbackground=FG,
            selectbackground=ACCENT, selectforeground="#ffffff",
            relief="flat", padx=8, pady=6)
        make_readonly(self.log)
        self.log.pack(fill="both", expand=True)
        self._style_text(self.log)

    def _sync_flag(self, attr, var):
        setattr(self, attr, bool(var.get()))

    def _build_sim_tab(self, parent):
        panel = tk.Frame(parent, bg=BG)
        self.panels["sim"] = panel
        note = tk.Frame(panel, bg=BG_PANEL)
        note.pack(fill="x", pady=(8, 6), ipadx=8, ipady=4)
        tk.Label(note, text="*  " + gui_text.SIM_NOTE, bg=BG_PANEL, fg="#98c379",
                 font=("DejaVu Sans", 10, "bold"), anchor="w", justify="left",
                 wraplength=900).pack(fill="x", padx=8, pady=(6, 2))
        self.sim_state_btn = tk.Button(
            note, text=gui_text.SIM_STATE_BUTTON, command=self.show_sim_state,
            bg=BG_TAB_OFF, fg=FG, relief="flat", bd=0, cursor="hand2",
            font=("DejaVu Sans", 9), padx=10, pady=3, state="disabled")
        self.sim_state_btn.pack(anchor="e", padx=8, pady=(0, 6))
        self.chat = scrolledtext.ScrolledText(
            panel, wrap="word", bg=BG_INPUT, fg=KIND_COLORS["status"],
            font=("DejaVu Sans Mono", 9), insertbackground=FG,
            selectbackground=ACCENT, selectforeground="#ffffff",
            relief="flat", padx=8, pady=6)
        make_readonly(self.chat)
        self.chat.pack(fill="both", expand=True)
        self._style_text(self.chat)

    def _build_bottom(self):
        self.entry_host = tk.Frame(self.root, bg=BG, padx=8, pady=6)
        self.entry_host.pack(fill="x")
        self.learn_entry = self._make_input(gui_text.LEARN_HINT)
        self.learn_btn = self._make_button(
            gui_text.LEARN_BUTTON, self.do_learn)
        self.learn_file_btn = tk.Button(
            self.entry_host, text=gui_text.LEARN_FILE_BUTTON,
            command=self._choose_file, bg=BG_PANEL, fg=FG, relief="flat",
            bd=0, cursor="hand2", font=("DejaVu Sans", 10), padx=10, pady=6)
        self.sim_entry = self._make_input(gui_text.SIM_HINT)
        self.sim_btn = self._make_button(gui_text.SIM_BUTTON, self.do_ask)
        self.statusbar = tk.Label(
            self.root, text=gui_text.STATUS_START, anchor="w", bg=BG_TAB_ON,
            fg="#dcdcaa", font=("DejaVu Sans", 9), padx=8, pady=4)
        self.statusbar.pack(fill="x", side="bottom")
        self.hint_lbl = tk.Label(
            self.root, text="", anchor="w", bg=BG, fg=FG_DIM,
            font=("DejaVu Sans", 8), padx=10, pady=2)
        self.hint_lbl.pack(fill="x", side="bottom")
        self.entry_host.pack_forget()
        self.entry_host.pack(fill="x", side="bottom", after=self.hint_lbl)

    def _make_input(self, hint):
        box = tk.Text(
            self.entry_host, height=2, wrap="word", bg=BG_INPUT, fg=FG,
            insertbackground=FG, selectbackground=ACCENT,
            selectforeground="#ffffff", relief="flat", bd=6,
            font=("DejaVu Sans", 10))
        box._hint = hint
        box.bind("<FocusIn>", self._entry_focus_in)
        box.bind("<FocusOut>", self._entry_focus_out)
        box.bind("<Return>", self._entry_return)
        box.bind("<Shift-Return>", lambda e: None)
        return box

    def _make_button(self, text, command):
        return tk.Button(
            self.entry_host, text=text, command=command, bg=BG_TAB_ON, fg=FG,
            relief="flat", bd=0, cursor="hand2",
            font=("DejaVu Sans", 10, "bold"), padx=18, pady=6)

    def _entry_focus_in(self, event):
        self.clip.remember(event)
        self.hint_lbl.config(text=event.widget._hint)

    def _entry_focus_out(self, event):
        self.hint_lbl.config(text="")

    def _entry_return(self, event):
        if self.tab == "sim":
            self.do_ask()
        else:
            self.do_learn()
        return "break"

    @staticmethod
    def _entry_text(box):
        return box.get("1.0", "end").strip()
