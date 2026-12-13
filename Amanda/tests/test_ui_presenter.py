# -*- coding: utf-8 -*-
"""Headless tests for the old-style window shell."""
import json
import os
import tempfile
import threading
import time
import unittest

import simulate
import pytest

from lang.ru import gui_text
from ui.gui_report import ReportMixin
from ui.presenter import (AnswerBridge, JobController, Journal,
                           TrainingEngine, discover_stories,
                           first_dropped_path, read_story, story_question)

pytestmark = pytest.mark.gui


class _Report(ReportMixin):
    def __init__(self):
        self._ctx_obj = None
        self._graph = None


def wait_for(predicate, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


class JournalTest(unittest.TestCase):
    def test_limit_and_dropped(self):
        journal = Journal(limit=3)
        for index in range(5):
            journal.add(str(index), "status")
        self.assertEqual([row[2] for row in journal.rows()],
                         ["2", "3", "4"])
        self.assertEqual(journal.dropped, 2)

    def test_last_status_ignores_ok(self):
        journal = Journal()
        journal.add("start", "status")
        journal.add("done", "ok")
        self.assertEqual(journal.last_status(), "start")

    def test_clear_resets_counter(self):
        journal = Journal(limit=1)
        journal.add("a")
        journal.add("b")
        journal.clear()
        self.assertEqual(len(journal), 0)
        self.assertEqual(journal.dropped, 0)


class AnswerBridgeTest(unittest.TestCase):
    def test_answer_reaches_worker(self):
        seen = []
        bridge = AnswerBridge(seen.append)
        result = []
        worker = threading.Thread(
            target=lambda: result.append(bridge.handler("what?")), daemon=True)
        worker.start()
        self.assertTrue(wait_for(lambda: bridge.pending))
        self.assertTrue(bridge.submit("answer"))
        worker.join(2)
        self.assertEqual(result, ["answer"])
        self.assertEqual(seen, ["what?"])

    def test_close_releases_worker(self):
        bridge = AnswerBridge(lambda prompt: None)
        result = []
        worker = threading.Thread(
            target=lambda: result.append(bridge.handler("what?")), daemon=True)
        worker.start()
        self.assertTrue(wait_for(lambda: bridge.pending))
        bridge.close()
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result, [None])


class JobControllerTest(unittest.TestCase):
    def test_single_job_and_rejection(self):
        journal = Journal()
        states = []
        jobs = JobController(journal, states.append)
        release = threading.Event()
        self.assertTrue(jobs.start(lambda: release.wait(2), "long"))
        self.assertFalse(jobs.start(lambda: None, "second"))
        self.assertTrue(any("уже работаю" in row[2] for row in journal.rows()))
        release.set()
        self.assertTrue(wait_for(lambda: not jobs.busy))
        self.assertEqual(states[0], True)
        self.assertEqual(states[-1], False)

    def test_error_is_visible_and_done_runs(self):
        journal = Journal()
        done = []
        jobs = JobController(journal, lambda busy: None,
                             on_done=lambda: done.append(True))

        def fail():
            raise RuntimeError("boom")

        jobs.start(fail, "bad")
        self.assertTrue(wait_for(lambda: not jobs.busy))
        self.assertIn("boom", jobs.last_error)
        self.assertTrue(any(row[1] == "error" for row in journal.rows()))
        self.assertEqual(done, [True])


class TrainingEngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.join(self.tmp.name, "base.json")
        self.draft = os.path.join(self.tmp.name, "draft.json")
        with open(self.base, "w", encoding="utf-8") as handle:
            json.dump({"entities": {}, "synapses": []}, handle,
                      ensure_ascii=False)
    def tearDown(self):
        self.tmp.cleanup()

    def test_train_writes_draft_and_logs_numbers(self):
        journal = Journal()
        engine = TrainingEngine(journal, base_path=self.base,
                                draft_path=self.draft, channel_budget=1)
        result = engine.train("Флогистон - это вымышленная субстанция.",
                              use_wiki=False, ask_user=False)
        self.assertTrue(os.path.exists(self.draft))
        with open(self.draft, "r", encoding="utf-8") as handle:
            draft = json.load(handle)
        self.assertIn("флогистон", draft["entities"])
        self.assertTrue(any(row[1] == "report" for row in journal.rows()))
        self.assertTrue(any("выключен" in row[2] for row in journal.rows()))

    def test_ask_user_adds_definition(self):
        journal = Journal()
        prompts = []

        def answer(prompt):
            prompts.append(prompt)
            return "вещество"

        engine = TrainingEngine(journal, base_path=self.base,
                                draft_path=self.draft, ask_handler=answer,
                                channel_budget=1)
        result = engine.train("Флогистон - это вымышленная субстанция.",
                              use_wiki=False, ask_user=True)
        self.assertTrue(prompts)
        self.assertEqual(result["channel_calls"]["ask"], 1)
        self.assertEqual(result["channel_found"]["ask"], 1)
        with open(self.draft, "r", encoding="utf-8") as handle:
            draft = json.load(handle)
        self.assertIn("флогистон", draft["entities"])

    def test_merge_is_explicit_and_clears_draft(self):
        journal = Journal()
        engine = TrainingEngine(journal, base_path=self.base,
                                draft_path=self.draft, channel_budget=0)
        engine.train("Флогистон - это вымышленная субстанция.")
        dry = engine.merge(dry_run=True)
        with open(self.base, "r", encoding="utf-8") as handle:
            before = json.load(handle)
        self.assertEqual(before["entities"], {})
        real = engine.merge(dry_run=False)
        self.assertEqual(real["added"], dry["added"])
        with open(self.base, "r", encoding="utf-8") as handle:
            after = json.load(handle)
        self.assertIn("флогистон", after["entities"])
        with open(self.draft, "r", encoding="utf-8") as handle:
            draft = json.load(handle)
        self.assertEqual(draft["entities"], {})


class StoryHelpersTest(unittest.TestCase):
    def test_report_contains_answer_and_no_none(self):
        result = simulate.ask(
            "Кошка дружно жила с канарейкой. Кошка разозлилась и сожрала "
            "канарейку. Почему кошка сожрала канарейку?")
        text = _Report()._format_report(result)
        self.assertIn(gui_text.SIM_BOXES_HEAD, text)
        self.assertNotIn("None", text)
        if result.get("answer"):
            self.assertIn(result["answer"], text)

    def test_discover_and_read(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "story.txt")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("Кошка видит канарейку.")
            stories = discover_stories(extra_dirs=[folder])
            self.assertIn(path, [story.path for story in stories])
            self.assertEqual(read_story(path), "Кошка видит канарейку.")

    def test_empty_story_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "empty.txt")
            open(path, "w", encoding="utf-8").close()
            with self.assertRaises(ValueError):
                read_story(path)

    def test_dropped_path_with_spaces(self):
        self.assertEqual(first_dropped_path("{/tmp/a b.txt} /tmp/c.txt"),
                         "/tmp/a b.txt")

    def test_story_question_keeps_question(self):
        self.assertEqual(story_question("Кошка.", "Почему?"),
                         "Кошка.\nПочему?")


if __name__ == "__main__":
    unittest.main()
