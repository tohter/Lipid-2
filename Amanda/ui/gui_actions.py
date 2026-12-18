# -*- coding: utf-8 -*-
"""Actions, worker events and UI pump for the Amanda window."""
import json
import os
import queue
import tempfile
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

import simulate
from lang.ru import gui_text
from lang.ru.split import split_hist_question
from ui.presenter import KIND_ANSWER, first_dropped_path
from ui.gui_report import ReportMixin
from ui.gui_theme import (ACCENT, BG, BG_INPUT, BG_PANEL, BG_TAB_OFF, Clip,
                          FG, FG_DIM, KIND_COLORS, make_readonly)

try:
    from tkinterdnd2 import DND_FILES
except Exception:
    DND_FILES = None


class ActionsMixin(ReportMixin):
    def _register_dnd(self):
        if DND_FILES is None:
            return
        try:
            for box in (self.learn_entry, self.sim_entry):
                box.drop_target_register(DND_FILES)
                box.dnd_bind("<<Drop>>", self._file_dropped)
        except Exception:
            pass

    def _file_dropped(self, event):
        path = first_dropped_path(event.data or "")
        if not path:
            return
        if self.tab == "sim":
            self._load_file_into_sim(path)
        else:
            self._load_file_into_learn(path)

    def _choose_file(self):
        path = filedialog.askopenfilename(
            title=gui_text.FILE_DIALOG_TITLE,
            filetypes=[(gui_text.FILE_TYPES_TEXT, "*.txt *.md *.text"),
                       (gui_text.FILE_TYPES_ALL, "*")])
        if path:
            self._load_file_into_learn(path)

    def _read_text_file(self, path):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                content = handle.read()
        except (OSError, UnicodeDecodeError) as exc:
            self.journal.add(gui_text.FILE_READ_ERROR.format(
                name=path,
                error="{}: {}".format(type(exc).__name__, exc)), "error")
            self._pending_status = gui_text.STATUS_FILE_NOT_OPENED
            return None
        if not content.strip():
            self.journal.add(gui_text.FILE_EMPTY_ERROR.format(
                name=os.path.basename(path)), "warn")
            self._pending_status = gui_text.STATUS_FILE_EMPTY
            return None
        return content

    def _load_file_into_learn(self, path):
        content = self._read_text_file(path)
        if content is None:
            return
        self.learn_entry.delete("1.0", "end")
        self.learn_entry.insert("1.0", content)
        self.journal.add(gui_text.FILE_LOADED_ROW.format(
            name=os.path.basename(path), words=len(content.split())), "status")
        self.do_learn()

    def _load_file_into_sim(self, path):
        content = self._read_text_file(path)
        if content is None:
            return
        self.sim_entry.delete("1.0", "end")
        self.sim_entry.insert("1.0", content)
        self.journal.add(gui_text.FILE_LOADED_SIM_ROW.format(
            name=os.path.basename(path), words=len(content.split())), "status")
        if "?" in content:
            self.do_ask()
        else:
            self._set_status(gui_text.SIM_FILE_LOADED_HINT)

    def do_learn(self):
        text = self._entry_text(self.learn_entry)
        if not text:
            self._set_status(gui_text.STATUS_EMPTY_LEARN)
            return
        self.journal.add(gui_text.LEARN_USER_ROW.format(text=text), "user")
        self.journal.add(gui_text.TRAIN_START.format(chars=len(text)), "status")
        started = self.jobs.start(
            lambda: self.trainer.train(
                text, use_wiki=bool(self.wiki_enabled)),
            label=gui_text.LEARN_BUTTON)
        if started:
            self.learn_entry.delete("1.0", "end")
            self._pending_status = gui_text.STATUS_TEACHING

    def do_ask(self):
        text = self._entry_text(self.sim_entry)
        if not text:
            self._set_status(gui_text.STATUS_EMPTY_ASK)
            return
        started = self.jobs.start(
            lambda: self._simulate(text), label=gui_text.JOB_SIMULATION)
        if not started:
            return
        self._append_chat(gui_text.USER_PREFIX + text, "user")
        self.sim_entry.delete("1.0", "end")

    def _simulate(self, text):
        result = simulate.ask(text)
        self._ui_q.put(("sim", result))

    def show_sim_state(self):
        if not self.last_sim_result:
            self._set_status(gui_text.TRACE_EMPTY)
            return
        _show_text_window(self.root, gui_text.SIM_STATE_TITLE,
                          self._format_report(self.last_sim_result))

    def _pump(self):
        try:
            while True:
                kind, payload = self._ui_q.get_nowait()
                handler = getattr(self, "_on_" + kind, None)
                if handler is not None:
                    try:
                        handler(payload)
                    except Exception as exc:
                        self.journal.add(gui_text.QUEUE_ERROR.format(
                            error="{}: {}".format(type(exc).__name__, exc)),
                            "error")
        except queue.Empty:
            pass
        rows = self.journal.rows()
        for _ts, kind, text in rows[self._shown:]:
            self._append(self.log, text, kind)
        self._shown = len(rows)
        self._update_status()
        self._pump_id = self.root.after(120, self._pump)

    def _on_busy(self, busy):
        state = "disabled" if busy else "normal"
        self.learn_btn.config(
            state=state,
            text=gui_text.LEARN_BUSY_BUTTON if busy else gui_text.LEARN_BUTTON)
        self.sim_btn.config(
            state=state,
            text=gui_text.SIM_BUSY_BUTTON if busy else gui_text.SIM_BUTTON)
        self.learn_file_btn.config(state=state)

    def _on_status(self, text):
        self._set_status(text)

    def _on_kb(self, _payload):
        self._refresh_kb()
        self._ctx_obj = None

    def _on_sim(self, result):
        self.last_sim_result = result
        self.sim_state_btn.config(state="normal")
        self._append_chat(gui_text.AMANDA_PREFIX + result.get("answer", ""),
                          KIND_ANSWER)
        status = gui_text.sim_summary(result)
        self.journal.add(status, "answer")
        self._set_status(status)

    def _append_chat(self, text, kind="status"):
        self._append(self.chat, text, kind)

    @staticmethod
    def _append(widget, text, kind="status"):
        widget.insert("end", text + "\n", kind)
        widget.see("end")

    @staticmethod
    def _style_text(widget):
        for kind, color in KIND_COLORS.items():
            widget.tag_config(kind, foreground=color)
        widget.tag_config("ts", foreground="#5a5a5a")
        widget.bind("<MouseWheel>",
                    lambda e: widget.yview_scroll(-1 * (e.delta // 120), "units"))
        widget.bind("<Button-4>",
                    lambda e: widget.yview_scroll(-4, "units"))
        widget.bind("<Button-5>",
                    lambda e: widget.yview_scroll(4, "units"))

    def _set_status(self, text, force=False):
        now = time.time()
        if not force and now < self._status_hold_until:
            self._pending_status = text
            return
        self._status_hold_until = now + 2.5
        self._pending_status = None
        self.statusbar.config(text=text)

    def _update_status(self):
        if (self._pending_status is not None
                and time.time() >= self._status_hold_until):
            text, self._pending_status = self._pending_status, None
            self.statusbar.config(text=text)

    def _refresh_kb(self):
        try:
            with open(simulate.DATA, "r", encoding="utf-8") as handle:
                base = json.load(handle)
            from teachers.amanda_writer import DRAFT_PATH
            try:
                with open(DRAFT_PATH, "r", encoding="utf-8") as handle:
                    draft = json.load(handle)
            except (OSError, ValueError):
                draft = {"entities": {}}
            self.lbl_kb.config(text=gui_text.KB_LABEL.format(
                entities=len(base.get("entities", {})),
                synapses=len(base.get("synapses", [])),
                draft_entities=len(draft.get("entities", {}))))
        except Exception as exc:
            self.lbl_kb.config(text=gui_text.KB_UNREADABLE.format(
                error=type(exc).__name__))

    def _cancel_pump(self):
        if getattr(self, "_pump_id", None) is not None:
            try:
                self.root.after_cancel(self._pump_id)
            except tk.TclError:
                pass
            self._pump_id = None

    def on_close(self):
        self._cancel_pump()
        self.bridge.close()
        self.root.destroy()


def _show_text_window(parent, title, text):
    window = tk.Toplevel(parent)
    window.title(title)
    window.geometry("900x620")
    window.configure(bg=BG)
    widget = scrolledtext.ScrolledText(
        window, wrap="word", bg=BG_INPUT, fg=FG,
        font=("DejaVu Sans Mono", 9), insertbackground=FG,
        selectbackground=ACCENT, selectforeground="#ffffff",
        relief="flat", padx=8, pady=6)
    make_readonly(widget)
    for kind, color in KIND_COLORS.items():
        widget.tag_config(kind, foreground=color)
    widget.insert("1.0", text)
    widget.pack(fill="both", expand=True)
    Clip(window)
