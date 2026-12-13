# -*- coding: utf-8 -*-
"""Live window smoke tests. Run under xvfb-run; skipped without DISPLAY."""
import json
import os
import tempfile
import time
import unittest
import pytest

import ui.main_gui as main_gui
from lang.ru import gui_text
from ui.presenter import StoryFile, TrainingEngine

pytestmark = pytest.mark.gui

ROOTS = []


def pump(root, predicate, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        root.update()
        if predicate():
            return True
        time.sleep(0.01)
    root.update()
    return predicate()


@unittest.skipUnless(os.environ.get("DISPLAY"), "GUI needs a display")
class WindowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.join(self.tmp.name, "base.json")
        self.draft = os.path.join(self.tmp.name, "draft.json")
        with open(self.base, "w", encoding="utf-8") as handle:
            json.dump({"entities": {}, "synapses": []}, handle)
        self.root = main_gui._root()
        ROOTS.append(self.root)
        self.gui = main_gui.AmandaGUI(self.root)
        self.trainer = TrainingEngine(
            self.gui.journal, base_path=self.base, draft_path=self.draft,
            ask_handler=self.gui.bridge.handler, channel_budget=1)
        self.gui.trainer = self.trainer
        self.root.update()

    def tearDown(self):
        self.gui._cancel_pump()
        self.gui.bridge.close()
        # destroy, а не только withdraw — освобождает ресурсы X11
        self.root.destroy()
        self.tmp.cleanup()

    def test_tabs_share_bottom_input(self):
        self.assertEqual(self.gui.tab, "learn")
        self.assertTrue(self.gui.learn_entry.winfo_ismapped())
        self.assertFalse(self.gui.sim_entry.winfo_ismapped())
        self.gui._show_tab("sim")
        self.root.update()
        self.assertFalse(self.gui.learn_entry.winfo_ismapped())
        self.assertTrue(self.gui.sim_entry.winfo_ismapped())
        self.assertLess(self.gui.tab_btns["sim"].winfo_y(),
                        self.gui.sim_entry.winfo_y())
        self.assertGreater(self.gui.statusbar.winfo_y(),
                           self.gui.sim_entry.winfo_y())
        self.assertLess(self.gui.hint_lbl.winfo_y(),
                        self.gui.statusbar.winfo_y())
        self.assertEqual(
            self.gui.statusbar.winfo_y() + self.gui.statusbar.winfo_height(),
            self.root.winfo_height())
        self.gui._show_tab("sleep")
        self.root.update()
        self.assertFalse(self.gui.sim_entry.winfo_ismapped())
        self.gui._show_tab("learn")
        self.gui._on_question("проверка моста")
        self.root.update()
        self.assertTrue(self.gui.askbar.winfo_ismapped())
        self.assertLess(self.gui.askbar.winfo_y(),
                        self.gui.entry_host.winfo_y())

    def test_right_click_menu_readonly(self):
        menu = self.gui.clip.menu
        self.assertEqual(menu.entrycget(0, "label"), gui_text.MENU_CUT)
        self.assertEqual(menu.entrycget(1, "label"), gui_text.MENU_COPY)
        self.assertEqual(menu.entrycget(2, "label"), gui_text.MENU_PASTE)
        self.assertTrue(self.gui.clip._readonly(self.gui.log))
        self.assertTrue(self.gui.clip._readonly(self.gui.chat))
        self.gui.log.insert("1.0", "секрет кошки")
        self.gui.clip.target = self.gui.log
        self.gui.clip.menu.invoke(4)
        self.root.update()
        self.assertTrue(self.gui.log.tag_ranges("sel"))
        self.gui.log.event_generate("<<Copy>>")
        self.root.update()
        self.assertIn("секрет", self.root.clipboard_get())
        self.gui.ask_entry.insert(0, "ответ")
        self.gui.clip.target = self.gui.ask_entry
        self.gui.clip.menu.invoke(4)
        self.root.update()
        self.assertEqual(self.gui.ask_entry.selection_get(), "ответ")

    def test_simulation_answer_reaches_chat(self):
        self.gui._show_tab("sim")
        story = (
            "Кошка дружно жила с канарейкой и весело с ней играла. "
            "Кошка разрабатывала искусственный интеллект и поделилась "
            "секретами проекта с канарейкой, просила никому не рассказывать. "
            "В один прекрасный день кошка видит, как канарейка сидит у "
            "открытой форточки и на всю улицу рассказывает детали своего "
            "проекта. Кошка разозлилась и сожрала канарейку. "
            "Почему кошка сожрала канарейку?")
        self.gui.sim_entry.insert("1.0", story)
        self.gui.do_ask()
        self.assertTrue(pump(
            self.root,
            lambda: not self.gui.jobs.busy
            and self.gui.last_sim_result is not None))
        self.root.update()
        self.assertEqual(self.gui.last_sim_result["answer_status"], "explained")
        self.assertIn("предательство", self.gui.chat.get("1.0", "end"))
        self.assertEqual(self.gui.sim_state_btn["state"], "normal")

    def test_story_load_embedded_question(self):
        story_text = (
            "Кошка дружно жила с канарейкой и весело с ней играла. "
            "Кошка разрабатывала искусственный интеллект и поделилась "
            "секретами проекта с канарейкой, просила никому не рассказывать. "
            "В один прекрасный день кошка видит, как канарейка сидит у "
            "открытой форточки и на всю улицу рассказывает детали своего "
            "проекта. Кошка разозлилась и сожрала канарейку. "
            "Почему кошка сожрала канарейку?")
        path = os.path.join(self.tmp.name, "story.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(story_text)
        self.gui.stories = [StoryFile(path=path, title="story.txt")]
        self.gui.story_combo["values"] = ["story.txt"]
        self.gui.story_combo.current(0)
        self.gui.load_story()
        self.root.update()
        self.assertNotIn(self.gui.story_text, "")
        self.assertTrue(self.gui.story_text.endswith("канарейку."))
        self.assertIn("Почему", self.gui.story_entry.get("1.0", "end"))
        self.gui.do_ask_story()
        self.assertTrue(pump(
            self.root,
            lambda: not self.gui.jobs.busy
            and self.gui.last_story_result is not None))
        self.root.update()
        self.assertEqual(
            self.gui.last_story_result["answer_status"], "explained")
        self.assertIn("предательство",
                      self.gui.story_chat.get("1.0", "end"))
        self.assertEqual(self.gui.story_trace_btn["state"], "normal")

    def test_training_writes_draft(self):
        self.gui._show_tab("learn")
        self.gui.wiki_enabled = False
        self.gui.ask_enabled = False
        self.gui.var_wiki.set(False)
        self.gui.var_ask.set(False)
        self.gui.learn_entry.insert(
            "1.0", "Флогистон - это вымышленная субстанция.")
        self.gui.do_learn()
        self.assertTrue(pump(
            self.root,
            lambda: not self.gui.jobs.busy
            and "флогистон" in self.gui.log.get("1.0", "end")))
        self.root.update()
        self.assertTrue(os.path.exists(self.draft))
        self.assertEqual(self.gui.learn_entry.get("1.0", "end").strip(), "")


class SourceGuardTest(unittest.TestCase):
    def test_window_is_amanda_only(self):
        folder = os.path.dirname(main_gui.__file__)
        source = ""
        for name in ("main_gui.py", "gui_actions.py", "gui_tabs.py",
                     "gui_report.py", "gui_theme.py", "presenter.py"):
            with open(os.path.join(folder, name), "r",
                      encoding="utf-8") as handle:
                source += handle.read()
        for forbidden in ("import brain", "import core", "from brain",
                          "from core", "sentence_transformers"):
            self.assertNotIn(forbidden, source)
        for required in ("simulate", "trace_stand", "Clip", "gui_text",
                         "TAB_LEARN"):
            self.assertIn(required, source)


if __name__ == "__main__":
    unittest.main()
