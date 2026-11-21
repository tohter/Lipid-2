"""
brain/verb_entails.py — направленное семантическое родство глаголов (ENTAILS).

Зачем
-----
Человек спрашивает «Почему кошка СОЖРАЛА канарейку?», а в рассказе событие
записано леммой «съесть» («Кошка съела канарейку»). Точная лемма не совпадает,
но по смыслу «сожрать» — экспрессивный вариант «съесть». Это направленное
лексическое отношение: если действие «сожрать» произошло, то произошло и
«съесть», но НЕ наоборот.

Механизм Жозефины (решение владельца): связывать глаголы НЕ поиском по корню
(корни у «есть» и «жрать» разные) и НЕ обычным графом IS_A (лексическое
отношение не путать с отношениями между сущностями мира), а отдельной колонкой
данных ENTAILS, читаемой тонкой прослойкой ДО матчинга события.

Куда это кладётся
-----------------
Данные — колонка `entails` в data/social/verb_classification.csv (там же, где
уже лежат классы сожрать/съесть). Направленность в самих данных: у «сожрать»
entails=съесть, у «съесть» пусто. Код не выдумывает обратное.

Ядро (парсер, схемы, граф, core.morph) НЕ трогается. Этот модуль — тонкая
прослойка, читается и social_sim.py, и lipid2_brain.py до матчинга событий.
"""
from __future__ import annotations

import csv
import os
from typing import Dict, FrozenSet

# Путь к данным: этот модуль лежит в brain/, данные — в data/social/.
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ENTAILS_FILE = os.path.join(_ROOT, "data", "social", "verb_classification.csv")


def _load_entails() -> Dict[str, FrozenSet[str]]:
    """Читает колонку entails из данных: lemma -> set(лемм-целей).

    Направленно: если в строке сожрать стоит entails=съесть, это значит
    «сожрать влечёт съесть». Обратное в данные не пишется и кодом не
    достраивается. Нет файла/колонки — пустой словарь (матчинг остаётся
    точным, честный отказ, не выдумка).
    """
    rel: Dict[str, FrozenSet[str]] = {}
    try:
        with open(_ENTAILS_FILE, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                lemma = (row.get("lemma") or "").strip()
                targets = (row.get("entails") or "").strip()
                if lemma and targets:
                    rel[lemma] = frozenset(
                        t.strip() for t in targets.split(";") if t.strip())
    except (FileNotFoundError, KeyError):
        pass
    return rel


_ENTAILS = _load_entails()


def entails_targets(lemma: str) -> FrozenSet[str]:
    """Во что влечёт lemma (направленно). Пусто — отношения нет."""
    return _ENTAILS.get((lemma or "").strip(), frozenset())


def verbs_match(query_lemma: str, event_lemma: str) -> bool:
    """Одно ли это действие для матчинга события.

    True, если:
      1) леммы совпали точно; ЛИБО
      2) query_lemma направленно влечёт event_lemma (сожрать -> съесть).

    Обратное (query=съесть, event=сожрать) — False: вопрос про нейтральное
    «съесть» НЕ должен подхватывать агрессивное «сожрать» (иначе подменим
    оттенок). Пустые аргументы — False.
    """
    q = (query_lemma or "").strip()
    e = (event_lemma or "").strip()
    if not q or not e:
        return False
    if q == e:
        return True
    return e in _ENTAILS.get(q, frozenset())