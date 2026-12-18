# -*- coding: utf-8 -*-
"""Потокобезопасная и файловая логика главного окна без tkinter.

`main_gui.py` меняет виджеты только в главном потоке. Рабочие потоки пишут в
`Journal` и передают события через `queue.Queue`. Здесь нет ни одного импорта
Tk, поэтому контракты окна проверяются обычным unittest без дисплея.
"""
from __future__ import annotations

import os
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Deque, Dict, List, Optional, Tuple

from lang.ru import gui_text

JOURNAL_LIMIT = 2000
KIND_ANSWER = "answer"
KIND_REPORT = "report"


class Journal:
    """Ограниченный потокобезопасный журнал `(время, вид, текст)`."""

    def __init__(self, limit: int = JOURNAL_LIMIT):
        self._rows: Deque[Tuple[float, str, str]] = deque(maxlen=limit)
        self._lock = threading.Lock()
        self.dropped = 0
        self.limit = limit

    def add(self, text: str, kind: str = "status") -> Optional[Tuple[float, str, str]]:
        text = str(text).rstrip()
        if not text:
            return None
        row = (time.time(), kind, text)
        with self._lock:
            if len(self._rows) == self._rows.maxlen:
                self.dropped += 1
            self._rows.append(row)
        return row

    def rows(self) -> List[Tuple[float, str, str]]:
        with self._lock:
            return list(self._rows)

    def tail(self, n: int = 1) -> List[Tuple[float, str, str]]:
        with self._lock:
            return list(self._rows)[-n:]

    def last_status(self) -> str:
        with self._lock:
            for _ts, kind, text in reversed(self._rows):
                if kind in ("status", "error", "ask"):
                    return text
            return ""

    def clear(self) -> None:
        with self._lock:
            self._rows.clear()
            self.dropped = 0

    def __len__(self) -> int:
        with self._lock:
            return len(self._rows)


class AnswerBridge:
    """Блокирующий мост «учитель спрашивает — пользователь отвечает».

    `handler()` вызывается рабочим потоком, `submit()` — UI-потоком. Закрытие
    окна обязано разблокировать ожидание, иначе процесс остался бы живым.
    """

    def __init__(self, on_question: Callable[[str], None]):
        self._on_question = on_question
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._answer: Optional[str] = None
        self._question: Optional[str] = None
        self._closed = False
        self.pending = False

    def handler(self, prompt: str) -> Optional[str]:
        with self._lock:
            if self._closed:
                return None
            self._answer = None
            self._question = prompt
            self._event.clear()
            self.pending = True
        self._on_question(prompt)
        while not self._event.wait(0.1):
            with self._lock:
                if self._closed:
                    self.pending = False
                    return None
        with self._lock:
            self.pending = False
            return self._answer

    def submit(self, answer: Optional[str]) -> bool:
        with self._lock:
            if self._closed or not self.pending:
                return False
            self._answer = answer
        self._event.set()
        return True

    def current_question(self) -> Optional[str]:
        with self._lock:
            return self._question if self.pending else None

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self.pending = False
        self._event.set()


class JobController:
    """Одна фоновая работа: обучение и слияние пишут одни и те же JSON."""

    def __init__(self, journal: Journal, on_state: Callable[[bool], None],
                 on_done: Optional[Callable[[], None]] = None):
        self.journal = journal
        self.on_state = on_state
        self.on_done = on_done
        self._lock = threading.Lock()
        self.busy = False
        self.label = "работа"
        self.thread: Optional[threading.Thread] = None
        self.last_error: Optional[str] = None
        self.finished = 0

    def start(self, work: Callable[[], None], label: str = "работа") -> bool:
        with self._lock:
            if self.busy:
                self.journal.add(gui_text.STATUS_BUSY_REJECTED.format(
                    label=self.label), "warn")
                return False
            self.busy = True
            self.label = label
            self.last_error = None
        self.on_state(True)
        self.journal.add(gui_text.JOB_START.format(label=label), "status")

        def runner():
            started = time.time()
            try:
                work()
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                self.journal.add(gui_text.JOB_ERROR.format(
                    label=label, error=self.last_error), "error")
                import traceback
                detail = traceback.format_exc(limit=3).strip().splitlines()
                if detail:
                    self.journal.add(gui_text.JOB_ERROR_DETAIL.format(
                        detail=detail[-1]), "error")
            finally:
                seconds = time.time() - started
                with self._lock:
                    self.busy = False
                    self.finished += 1
                template = (gui_text.JOB_FINISH_ERROR if self.last_error
                            else gui_text.JOB_FINISH_OK)
                self.journal.add(template.format(label=label, seconds=seconds),
                                 "error" if self.last_error else "ok")
                self.on_state(False)
                if self.on_done:
                    try:
                        self.on_done()
                    except Exception as exc:
                        self.journal.add(gui_text.ON_DONE_ERROR.format(
                            error=f"{type(exc).__name__}: {exc}"), "warn")

        self.thread = threading.Thread(target=runner, daemon=True,
                                       name="amanda-gui-job")
        self.thread.start()
        return True


class TrainingEngine:
    """Обучение Amanda: текст/Вики/человек -> черновик -> явное слияние."""

    def __init__(self, journal: Journal, base_path: Optional[str] = None,
                 draft_path: Optional[str] = None,
                 ask_handler: Optional[Callable[[str], Optional[str]]] = None,
                 channel_budget: int = 3):
        from teachers.amanda_writer import BASE_PATH, DRAFT_PATH
        self.journal = journal
        self.base_path = base_path or BASE_PATH
        self.draft_path = draft_path or DRAFT_PATH
        self.ask_handler = ask_handler
        self.channel_budget = max(0, int(channel_budget))
        self.last_result: Dict = {}
        self._store_obj = None

    def _store(self):
        """Рабочая база — Store (SQLite), JSON только импорт/экспорт."""
        if self._store_obj is None:
            from engine.store import open_store_for_base
            self._store_obj = open_store_for_base(self.base_path)
        return self._store_obj

    def _writer(self):
        from teachers.amanda_writer import AmandaWriter
        return AmandaWriter(base_path=self.base_path, draft_path=self.draft_path,
                            store=self._store())

    def unknown_words(self, text: str, writer=None) -> List[str]:
        """Леммы, которых нет ни сущностями, ни синонимами в базе/черновике."""
        from teachers.train_text import PREPOSITIONS, _WORD_RE, _lemma
        writer = writer or self._writer()
        result = []
        seen = set()
        for match in _WORD_RE.finditer(text):
            raw = match.group(0).lower()
            if raw in PREPOSITIONS:
                continue
            word = _lemma(raw)
            if not word or word in seen:
                continue
            seen.add(word)
            _canon, card = writer.find_existing(word)
            if card is None:
                result.append(word)
        return result

    def train(self, text: str, use_wiki: bool = False,
              ask_user: bool = False) -> Dict:
        from teachers.train_text import TextTeacher

        writer = self._writer()
        unknown = self.unknown_words(text, writer)
        calls = {"wiki": 0, "ask": 0}
        found = {"wiki": 0, "ask": 0}
        additions = []
        candidates = unknown[: self.channel_budget]

        if use_wiki and candidates:
            from teachers.teacher_wiki_amanda import AmandaWikiTeacher
            wiki = AmandaWikiTeacher(writer=writer)
            for word in candidates:
                calls["wiki"] += 1
                try:
                    data = wiki.fetch_concept(word)
                    if data and wiki.write_to_world(data):
                        found["wiki"] += 1
                    else:
                        self.journal.add(gui_text.CHANNEL_WIKI_MISS.format(
                            word=word), "warn")
                except Exception as exc:
                    self.journal.add(gui_text.CHANNEL_WIKI_ERROR.format(
                        word=word, error=f"{type(exc).__name__}: {exc}"), "error")

        if ask_user and candidates and self.ask_handler is not None:
            for word in candidates:
                calls["ask"] += 1
                answer = self.ask_handler(gui_text.ASK_PROMPT.format(word=word))
                if answer and str(answer).strip():
                    answer = str(answer).strip().rstrip(".")
                    additions.append(f"{word} — это {answer}.")
                    found["ask"] += 1
                    self.journal.add(gui_text.TRAIN_USER_DEFINITION.format(
                        word=word, answer=answer), "user")
                else:
                    self.journal.add(gui_text.CHANNEL_ASK_REFUSED.format(
                        word=word), "warn")
        elif unknown:
            self.journal.add(gui_text.CHANNEL_ASK_OFF.format(
                count=len(unknown)), "warn")

        full_text = text
        if additions:
            full_text = text.rstrip() + "\n" + "\n".join(additions)
        stats = TextTeacher(writer=writer).train(full_text)
        writer.save()
        self.last_result = {
            "stats": stats, "unknown": unknown,
            "channel_calls": calls, "channel_found": found,
            "draft_path": self.draft_path,
        }
        self.journal.add(gui_text.train_report(stats, unknown, calls, found),
                         KIND_REPORT)
        return self.last_result

    def merge(self, dry_run: bool = False) -> Dict:
        from teachers.amanda_writer import merge_learned
        stats = merge_learned(base_path=self.base_path,
                              draft_path=self.draft_path, dry_run=dry_run,
                              store=self._store())
        self.journal.add(gui_text.MERGE_DONE.format(**stats),
                         "status" if dry_run else "ok")
        return stats


@dataclass(frozen=True)
class StoryFile:
    path: str
    title: str

    def label(self) -> str:
        return self.title


def discover_stories(extra_dirs: Optional[List[str]] = None,
                     root: Optional[str] = None) -> List[StoryFile]:
    """Рассказы ищутся на диске, список имён не зашит в окно."""
    if root is None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dirs = [os.path.join(root, "experiments")]
    env = os.environ.get("AMANDA_STORY_DIRS", "")
    dirs.extend(p for p in env.split(os.pathsep) if p)
    dirs.extend(extra_dirs or [])
    stories = []
    seen = set()
    for directory in dirs:
        if not os.path.isdir(directory):
            continue
        for current, subdirs, files in os.walk(directory):
            subdirs[:] = sorted(d for d in subdirs if not d.startswith("."))
            for filename in sorted(files):
                if not filename.lower().endswith((".txt", ".md", ".text")):
                    continue
                path = os.path.abspath(os.path.join(current, filename))
                if path in seen:
                    continue
                seen.add(path)
                rel = os.path.relpath(path, directory)
                stories.append(StoryFile(path=path, title=rel))
    stories.sort(key=lambda item: (item.title.lower(), item.path))
    return stories


def read_story(path: str) -> str:
    with open(path, "r", encoding="utf-8") as handle:
        text = handle.read().strip()
    if not text:
        raise ValueError("empty story")
    return text


def first_dropped_path(data: str) -> Optional[str]:
    """Первый путь из события tkdnd: `{путь с пробелами} /другой/путь`."""
    for braced, bare in re.findall(r"\{([^{}]+)\}|(\S+)", data or ""):
        candidate = (braced or bare).strip()
        if candidate:
            return candidate
    return None


def story_question(story: str, question: str) -> str:
    """Вопрос добавляется отдельной строкой; существующий `?` не дублируется."""
    story, question = story.strip(), question.strip()
    if not question:
        return story
    if "?" in story:
        return story + "\n" + question
    return story + "\n" + question
