"""
Boxes/engine.py — ЧИСТЫЙ движок ЯЩИКОВ (активные семантические контуры).

Это самостоятельный механизм, НЕ надстройка над социальным симулятором и НЕ
про эмоции. Построен с нуля по модели хозяина (2026-11-23):

  УЧИТЕЛЬ знает список ящиков (Доверие, Целостность, Положение в пространстве).
  Учитель вносит в базу слово («секрет») с полем Key_Box = имя ящика («Доверие»).
  В ящике уже лежат глаголы: какие повышают, какие понижают, какие обнуляют.
  ДВИЖОК, увидев в тексте любое слово с Key_Box, ВОЗБУЖДАЕТСЯ и ищет в том же
  тексте всё, что связано с этим ящиком: глаголы из его таблиц. Нашёл «поделилась»
  в начале — доверие выросло; «разболтала» в конце — обрушилось.

УНИВЕРСАЛЬНОСТЬ: движок НЕ знает имён ящиков заранее. Имя ящика он узнаёт из
поля Key_Box слов, а глаголы берёт из ящиков. Чтобы добавить НОВЫЙ ящик:
  (1) добавить слово с Key_Box в words.json;
  (2) добавить понятие-ящик с глаголами в boxes.json.
  Код движка при этом НЕ меняется. Это и есть «универсальность для любых ящиков».

ТРИ СЛОЯ данных:
  • words.json — слова-носители: слово -> Key_Box (какой ящик возбудить).
  • boxes.json — ящики: имя ящика -> raise/lower/betray (глаголы + шаги).
  • события — что произошло: (субъект, глагол, объект) или текст.

МОДЕЛЬ ШАГОВ (шкала 0..255, целые числа, как у хозяина):
  raise — малыми шагами (доверие ЗАСЛУЖИТЬ ТРУДНО);
  lower — резко (ОБРУШИТЬ В ОДИН МИГ);
  betray — полное обнуление до 0.
  Приоритет при пересечении ролей у одного глагола: betray > lower > raise.
"""
from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

BOX_MAX = 255
BOX_MIN = 0

_DATA_DIR = os.path.join(_ROOT, "data")
_WORDS_FILE = os.path.join(_DATA_DIR, "words.json")
_BOXES_FILE = os.path.join(_DATA_DIR, "boxes.json")

# Приоритет ролей: betray сильнее lower, lower сильнее raise.
_ROLE_PRIORITY = ("betray", "lower", "raise")

# ЗАХАРДКОЖЕННЫЕ ПАТТЕРНЫ ПРЕДАТЕЛЬСТВА (решение хозяина 2026-11-23).
# Пока движок ловит эти словосочетания как предательство (обнуление доверия).
# В будущем «рассказать» получит флаг private/public: private -> повышает,
# public -> обрушивает доверие. Пока паттерн = набор лемм, которые должны
# встретиться в тексте.
# ЗАХАРДКОЖЕННЫЕ ПАТТЕРНЫ ПРЕДАТЕЛЬСТВА (решение хозяина 2026-11-23).
# Пока движок ловит эти СЛОВОСОЧЕТАНИЯ как предательство (обнуление доверия).
# В будущем «рассказать» получит флаг private/public: private -> повышает
# доверие, public -> обрушивает. Сейчас паттерн — это набор лемм, которые
# должны встретиться в тексте (в любом порядке, в одном фрагменте).
# Ключ — понятное имя; значение — множество обязательных лемм.
_BETRAY_PHRASES = {
    "рассказывает на всю улицу": {"рассказывать", "улица"},
    "на всю улицу": {"улица"},
    "разболтала на всю улицу": {"разболтать", "улица"},
    "растрепала на всю улицу": {"растрепать", "улица"},
}


class BoxWorld:
    """Читает и держит данные ящиков и слов-носителей."""

    def __init__(self, words_path: Optional[str] = None,
                 boxes_path: Optional[str] = None):
        self.words_path = words_path or _WORDS_FILE
        self.boxes_path = boxes_path or _BOXES_FILE
        self.words: Dict[str, Dict] = self._load(_WORDS_FILE, words_path)
        self.boxes: Dict[str, Dict] = self._load(_BOXES_FILE, boxes_path)
        self._word_index = self._build_word_index()

    @staticmethod
    def _load(default_path: str, override: Optional[str]) -> Dict:
        path = override or default_path
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}
        if not isinstance(data, dict):
            return {}
        # выкинуть служебные ключи файла (начинаются с '_')
        return {k: v for k, v in data.items() if not str(k).startswith("_")}

    def _build_word_index(self) -> Dict[str, List[str]]:
        """Индекс: любое слово/синоним -> список ящиков (Key_Box).

        «секрет» -> ["Доверие"], «тайна» (синоним) -> ["Доверие"] и т.п.
        Нормализуем в нижний регистр.
        """
        idx: Dict[str, List[str]] = {}
        for word, entry in self.words.items():
            keys = entry.get("Key_Box") or []
            if isinstance(keys, str):
                keys = [keys]
            for name in [str(word)] + [str(s) for s in (entry.get("synonyms") or [])]:
                key = name.strip().lower()
                if not key:
                    continue
                idx.setdefault(key, [])
                for kb in keys:
                    if kb not in idx[key]:
                        idx[key].append(kb)
        return idx

    def boxes_for_word(self, word: str) -> List[str]:
        """Какие ящики возбуждает слово (по Key_Box + синонимам)."""
        return list(self._word_index.get(str(word).strip().lower(), []))

    def box_roles(self, box: str) -> Dict[str, Dict[str, int]]:
        """Таблица ролей ящика: {raise: {глагол: шаг}, lower: {...}, betray: {...}}."""
        body = self.boxes.get(box)
        if not isinstance(body, dict):
            return {}
        out = {}
        for role in _ROLE_PRIORITY:
            tab = body.get(role)
            if isinstance(tab, dict):
                out[role] = {str(v): int(s) for v, s in tab.items()}
            else:
                out[role] = {}
        return out


def role_step(box_roles: Dict[str, Dict[str, int]], verb: str
              ) -> Tuple[Optional[str], int]:
    """Роль и шаг глагола в таблице ролей (приоритет betray > lower > raise).

    Возвращает (role, step), role in {raise, lower, betray} или None если нет.
    """
    for role in _ROLE_PRIORITY:
        tab = box_roles.get(role) or {}
        if verb in tab:
            return role, int(tab[verb])
    return None, 0


def apply_step(trust: int, role: Optional[str], step: int) -> int:
    """Применить шаг роли к состоянию (целое, шкала 0..255).

    betray -> 0 (полное обнуление); lower -> max(0, t+step); raise -> min(255, t+step).
    """
    t = int(trust)
    if role == "betray":
        return BOX_MIN
    if role == "lower":
        return max(BOX_MIN, t + int(step))
    if role == "raise":
        return min(BOX_MAX, t + int(step))
    return t


def _match_betray_phrases(lem_words: List[str]) -> bool:
    """Поймать захардкоженный паттерн предательства (например «на всю улицу»).

    Паттерн (значение словаря _BETRAY_PHRASES) = набор обязательных лемм;
    все они должны встретиться в тексте. Если да — доверие обнуляется
    (решение хозяина 2026-11-23).
    """
    word_set = set(lem_words)
    for phrase in _BETRAY_PHRASES.values():
        if phrase <= word_set:
            return True
    return False


def tokenize(text: str) -> List[str]:
    """Леммы текста: по словам, нижний регистр, без пунктуации.

    Лемматизацию даёт core.morph (pymorphy3): «поделилась» -> «поделиться»,
    «секретом» -> «секрет», «разболтала» -> «разболтать». Это нужно, чтобы
    глаголы в ящиках (инфинитивы) совпадали с их формами в тексте. Сбой
    лемматизации оставляет исходное слово (движок не выдумывает).
    """
    import re
    try:
        # core живёт в корне проекта; добавь корень в sys.path, если ещё нет
        _proj_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if _proj_root not in sys.path:
            sys.path.insert(0, _proj_root)
        from core.morph import Morph as _M
    except Exception:
        _M = None
    out: List[str] = []
    for w in re.findall(r"[а-яёa-z0-9]+", (text or "").lower()):
        if _M is not None:
            try:
                lem = _M.lemma(w)
            except Exception:
                lem = w
        else:
            lem = w
        if lem:
            out.append(lem)
    return out


def _stem(word: str) -> str:
    """Один из возможных способов ловли словоформ без полного морфоразбора.

    Срез «поделилась»/«поделиться» через общий префикс. Здесь используем
    простой 4-префикс для поверхностных форм; полноценную лемматизацию можно
    подключать через core.morph, но движок намеренно стоит на лёгком слое.
    """
    return word[:5] if len(word) >= 5 else word


class Engine:
    """Самодостаточный движок ящиков."""

    def __init__(self, world: Optional[BoxWorld] = None):
        self.world = world or BoxWorld()
        # живое состояние: {(ящик, a, b): int 0..255}
        self.state: Dict[Tuple[str, str, str], int] = defaultdict(int)
        # траектория: список шагов (для ответа «почему»)
        self.trace: List[Dict] = []

    def reset(self) -> None:
        self.state.clear()
        self.trace = []

    # ── ОБНАРУЖЕНИЕ ВОЗБУЖДЁННЫХ ЯЩИКОВ ─────────────────────
    def find_boxes_in_text(self, text: str) -> List[str]:
        """Ящики, возбуждённые текстом.

        Ящик возбуждается, если в тексте есть:
          (1) слово-носитель с Key_Box (например «секрет» -> Доверие); ЛИБО
          (2) любой глагол из этого ящика (например «доверять», «разболтать»),
              потому что вопрос «больше не доверяет» должен возбуждать Доверие.
        Это и есть «оба связаны с доверием» из модели хозяина.
        """
        lem_words = set(tokenize(text))
        excited: List[str] = []
        for word in tokenize(text):
            for box in self.world.boxes_for_word(word):
                if box not in excited:
                    excited.append(box)
        for box in self.world.boxes:
            for role in self.world.box_roles(box).values():
                for verb in role:
                    if verb in lem_words and box not in excited:
                        excited.append(box)
                        break
        return excited

    # ── ПОСТРОЕНИЕ ДИНАМИКИ ──────────────────────────────────
    def feed_text(self, text: str, holder: str = "актор",
                  target: str = "другой") -> Dict[str, Dict[str, int]]:
        """Прогнать текст: найти возбуждённые ящики и применить глаголы.

        Для каждого ящика, найденного в тексте (через Key_Box слов), обходим
        леммы текста и применяем шаги глаголов из этого ящика к живой
        переменной (holder -> target). Возвращает итоговые состояния.
        """
        self.reset()
        lem_words = tokenize(text)
        excited = self.find_boxes_in_text(text)
        # захардкоженный паттерн предательства («на всю улицу»): обнуляет доверие
        betray = _match_betray_phrases(lem_words)
        for box in excited:
            roles = self.world.box_roles(box)
            cur = 0
            if betray:
                self.trace.append({
                    "box": box, "word": "на всю улицу", "role": "betray",
                    "step": -255, "before": cur, "after": 0,
                })
                cur = 0
            else:
                for word in lem_words:
                    role, step = role_step(roles, word)
                    if role is None:
                        continue
                    nxt = apply_step(cur, role, step)
                    if nxt != cur:
                        self.trace.append({
                            "box": box, "word": word, "role": role,
                            "step": step, "before": cur, "after": nxt,
                        })
                        cur = nxt
            self.state[(box, holder, target)] = cur
        return {b: self.state[(b, holder, target)] for b in excited}

    # ── ПОСЛЕДОВАТЕЛЬНОСТЬ СОБЫТИЙ (по предложениям) ────────
    def feed_events(self, events: List[Dict],
                    ) -> Dict[Tuple[str, str, str], int]:
        """События [(subject, action, obj)] с НАПРАВЛЕННОСТЬЮ.

        Направленность: субъект -> объект (как у хозяина: «кошка доверила
        канарейке» меняет доверие кошки к канарейке, а не наоборот).
        Возбуждение ящика определяется по слову-носителю (obj или в тексте
        события). Событие без глагола из ящика состояния не меняет.
        """
        self.reset()
        for ev in events:
            subj = str(ev.get("subject") or "").strip().lower()
            obj = str(ev.get("obj") or "").strip().lower()
            action = str(ev.get("action") or "").strip().lower()
            evidence = str(ev.get("text") or ev.get("evidence") or "")
            # какие ящики возбуждены этим событием: по объекту-носителю,
            # либо по любому слову-носителю в тексте события
            excited = self.world.boxes_for_word(obj)
            if not excited:
                excited = self.find_boxes_in_text(evidence)
            if not excited:
                continue
            for box in excited:
                roles = self.world.box_roles(box)
                role, step = role_step(roles, action)
                if role is None:
                    continue
                key = (box, subj, obj)
                nxt = apply_step(self.state.get(key, 0), role, step)
                self.trace.append({
                    "box": box, "subj": subj, "obj": obj, "verb": action,
                    "role": role, "step": step,
                    "before": self.state.get(key, 0), "after": nxt,
                })
                self.state[key] = nxt
        return dict(self.state)

    # ── ОТВЕТ НА ВОПРОС ──────────────────────────────────────
    def answer(self, question: str, holder: str = "актор",
               target: str = "другой") -> Optional[str]:
        """Ответить на вопрос, если он связан с возбуждённым ящиком.

        Если в вопросе или тексте есть слово с Key_Box — возбуждаем ящик,
        читаем траекторию доверия и объясняем по шагам. Если связи нет —
        None (честный отказ, а не выдумка).
        """
        excited_q = self.find_boxes_in_text(question)
        if not excited_q:
            return None
        lines = [f"[ящик возбуждён: {' / '.join(excited_q)}]"]
        for step in self.trace:
            if step.get("box") not in excited_q:
                continue
            role = step.get("role")
            if role == "betray":
                words = "предательство — обнулил доверие"
            elif role == "lower":
                words = "понизил доверие"
            else:
                words = "повысил доверие"
            lines.append(f"  «{step.get('word') or step.get('verb')}» "
                         f"({role}) {words}: {step['before']} -> {step['after']}")
        if len(lines) == 1:
            lines.append("  (в тексте не нашлось глаголов из ящика)")
        return "\n".join(lines)


if __name__ == "__main__":
    print("Демонстрация чистого движка ящиков (Boxes/engine.py):")
    story = (
        "Кошка и канарейка дружили. "
        "Кошка поделилась с канарейкой секретом. "
        "Канарейка разболтала секрет. "
    )
    eng = Engine()
    states = eng.feed_text(story, holder="кошка", target="канарейка")
    print("возбуждённые ящики:", eng.find_boxes_in_text(story))
    print("траектория:")
    for t in eng.trace:
        print(f"  {t['word']} ({t['role']} {t['step']:+d}): "
              f"{t['before']} -> {t['after']}")
    print("итог доверия кошка->канарейка:", states.get("Доверие"))
    print()
    print(eng.answer("Почему кошка больше не доверяет канарейке?"))