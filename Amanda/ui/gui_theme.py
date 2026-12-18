# -*- coding: utf-8 -*-
"""Theme and read-only/context-menu helpers for the Amanda window."""
import tkinter as tk

from lang.ru import gui_text

BG = "#2d2d2d"
BG_PANEL = "#252526"
BG_INPUT = "#1e1e1e"
BG_TAB_ON = "#094770"
BG_TAB_OFF = "#333333"
FG = "#e0e0e0"
FG_DIM = "#8a8a8a"
ACCENT = "#ff4081"

KIND_COLORS = {
    "status": "#d4d4d4",
    "ok": "#4ecdc4",
    "warn": "#e5c07b",
    "error": "#ff6b6b",
    "report": "#9cdcfe",
    "answer": "#e5c07b",
    "ask": "#c586c0",
    "user": "#dcdcaa",
}

_NAV = {
    "Left", "Right", "Up", "Down", "Prior", "Next", "Home", "End",
    "Shift_L", "Shift_R", "Control_L", "Control_R", "Caps_Lock", "Num_Lock",
    "Tab", "ISO_Left_Tab", "Escape",
}
_CTRL = {"c", "C", "Insert", "a", "A"}


def _ro_key(event):
    if event.state & 0x0004:
        return None if event.keysym in _CTRL else "break"
    if event.keysym in _NAV:
        return None
    return "break"


def make_readonly(widget):
    widget._l2_readonly = True
    widget.bind("<KeyPress>", _ro_key)
    widget.bind("<KeyRelease>", lambda e: None)
    for seq in ("<Delete>", "<BackSpace>"):
        widget.bind(seq, lambda e: "break")
    for virt in ("<<Cut>>", "<<Paste>>", "<<Clear>>", "<<Insert>>",
                 "<<Undo>>", "<<Redo>>"):
        widget.bind(virt, lambda e: "break")
    widget.bind("<Button-2>", lambda e: "break")
    return widget


class Clip:
    """Right-click menu for every Text/Entry, including read-only ones."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.target = None
        self.menu = tk.Menu(
            root, tearoff=0, bg="#3c3c3c", fg=FG, activebackground=ACCENT,
            activeforeground="#ffffff", relief="flat", bd=0,
            font=("DejaVu Sans", 9))
        for label, virt in ((gui_text.MENU_CUT, "<<Cut>>"),
                            (gui_text.MENU_COPY, "<<Copy>>"),
                            (gui_text.MENU_PASTE, "<<Paste>>")):
            self.menu.add_command(
                label=label, command=lambda v=virt: self._send(v))
        self.menu.add_separator()
        self.menu.add_command(
            label=gui_text.MENU_SELECT_ALL,
            command=self._select_all)
        self.menu.add_command(label=gui_text.MENU_CLEAR, command=self._clear)
        for cls in ("Text", "Entry"):
            self.root.bind_class(cls, "<Button-3>", self.popup)
            self.root.bind_class(cls, "<Control-Button-3>", self.popup)
            self.root.bind_class(cls, "<Button-1>", self.remember)
            self.root.bind_class(cls, "<FocusIn>", self.remember)
            self.root.bind_class(cls, "<Shift-Insert>",
                                 lambda e: self._send("<<Paste>>"))

    def remember(self, event):
        self.target = event.widget
        return None

    @staticmethod
    def _readonly(widget):
        return bool(getattr(widget, "_l2_readonly", False))

    def popup(self, event):
        self.target = event.widget
        readonly = self._readonly(event.widget)
        for label, enabled in (
                (gui_text.MENU_CUT, not readonly),
                (gui_text.MENU_PASTE, not readonly),
                (gui_text.MENU_CLEAR, not readonly),
                (gui_text.MENU_COPY, True),
                (gui_text.MENU_SELECT_ALL, True)):
            self.menu.entryconfig(
                label, state="normal" if enabled else "disabled")
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def _send(self, virtual: str):
        widget = self.target
        if widget is None:
            return
        try:
            widget.event_generate(virtual)
        except tk.TclError:
            pass

    def _clear(self):
        widget = self.target
        if widget is None:
            return
        try:
            widget.delete("1.0", "end")
        except tk.TclError:
            try:
                widget.delete(0, "end")
            except tk.TclError:
                pass

    def _select_all(self):
        widget = self.target
        if widget is None:
            return
        if isinstance(widget, tk.Text):
            widget.tag_add("sel", "1.0", "end-1c")
            return
        if isinstance(widget, tk.Entry):
            widget.selection_range(0, "end")
            widget.icursor("end")
