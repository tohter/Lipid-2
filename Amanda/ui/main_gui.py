#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Main Amanda window: old Lipid-2 layout, new Amanda engine."""
from __future__ import annotations

import os
import queue
import sys
import tkinter as tk
from typing import Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lang.ru import gui_text
from ui.gui_actions import ActionsMixin
from ui.gui_tabs import TabsMixin
from ui.gui_theme import BG, Clip
from ui.presenter import (AnswerBridge, JobController, Journal,
                          TrainingEngine)

try:
    from tkinterdnd2 import TkinterDnD
except Exception:
    TkinterDnD = None


class AmandaGUI(TabsMixin, ActionsMixin):
    """Old window shell; worker state lives in ui.presenter."""

    def __init__(self, root: tk.Tk,
                 trainer: Optional[TrainingEngine] = None):
        self.root = root
        root.title(gui_text.WINDOW_TITLE)
        root.geometry("1040x740")
        root.minsize(860, 580)
        root.configure(bg=BG)

        self.journal = Journal()
        self._ui_q = queue.Queue()
        self._shown = 0
        self._pending_status = None
        self._status_hold_until = 0.0
        self.last_sim_result = None
        self._graph = None
        self._ctx_obj = None
        self.tab = None

        self.clip = Clip(root)
        self.jobs = JobController(
            self.journal,
            on_state=lambda busy: self._ui_q.put(("busy", busy)),
            on_done=lambda: self._ui_q.put(("kb", None)))
        self.bridge = AnswerBridge(
            on_question=lambda question: None)
        self.trainer = trainer or TrainingEngine(self.journal)
        self.trainer.journal = self.journal

        self.var_wiki = tk.BooleanVar(value=True)
        self.wiki_enabled = True

        self._pump_id = None
        self._build_ui()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._pump()

    def _build_ui(self):
        self._build_header()
        self._build_tabbar()
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=8, pady=(0, 4))
        self.panels = {}
        self._build_learn_tab(body)
        self._build_sim_tab(body)
        self._build_bottom()
        self._show_tab("learn")
        self._refresh_kb()


def _root():
    if TkinterDnD is not None:
        try:
            return TkinterDnD.Tk()
        except Exception:
            pass
    return tk.Tk()


def main():
    root = _root()
    AmandaGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
