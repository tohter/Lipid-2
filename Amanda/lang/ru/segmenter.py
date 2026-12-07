# -*- coding: utf-8 -*-
"""РАЗДЕЛКА НА ПРЕДЛОЖЕНИЯ: адаптер `Segmenter` (фаза 4 задания 2).

Две реализации одного интерфейса:

* `RegexSegmenter` — наш регулярный разбор (старое поведение
  `TextTeacher.sentences()`): запасной вариант, работает без зависимостей;
* `RazdelSegmenter` — библиотека `razdel` (правила, MIT, без зависимостей):
  лучше на сокращениях («т.е.», «т.д.»), инициалах («С. Иванов»),
  десятичных дробях («3.14»), кавычках и «?!».

Поверх любого разбиения действует НАШ фильтр заголовков: короткая строка
без конечной точки (до ~12 слов) — заголовок, в разбор не идёт. Без него
«Физика:\\nКвантовая декогеренция...» становилось одним «предложением».

Выбор реализации — переменная окружения `AMANDA_SEGMENTER`:
  * `auto` (по умолчанию): пробовать razdel, при ImportError — regex;
  * `regex`: только наш разбор (откат к старому поведению);
  * `razdel`: только razdel (падать, если библиотека не установлена).

`razdel` НЕ устанавливается в общий `.venv` (правило задания 2): адаптер
импортирует его опционально, поэтому проект работает и без него.
"""
import os
import re
from typing import List

_SENT_RE = re.compile(r"[^.!?]+[.!?]")
_WORD_RE = re.compile(r"[а-яёА-ЯЁ]+(?:-[а-яёА-ЯЁ]+)?")

# Конечная точка предложения: по ней заголовок отличается от тела.
_SENT_END = (".", "!", "?")


class Segmenter:
    """Интерфейс разбивки: текст -> список предложений."""

    def sentences(self, text: str) -> List[str]:
        raise NotImplementedError


def _is_heading(line: str) -> bool:
    """Короткая строка без конечной точки — заголовок (наш фильтр)."""
    return (len(_WORD_RE.findall(line)) <= 12
            and not line.endswith(_SENT_END))


class RegexSegmenter(Segmenter):
    """Наш регулярный разбор — точное старое поведение TextTeacher."""

    def sentences(self, text: str) -> List[str]:
        out = []
        for chunk in _SENT_RE.findall(text or ""):
            # внутри одного «предложения» могут быть переводы строк:
            # отделяем строки-заголовки (без конечной точки)
            lines = [l.strip() for l in chunk.split("\n") if l.strip()]
            for ln in lines:
                if _is_heading(ln):
                    continue
                out.append(ln)
        return out


class RazdelSegmenter(Segmenter):
    """Разбиение на предложения библиотекой razdel + наш фильтр заголовков.

    Обработка идёт по строкам: строка-заголовок отбрасывается фильтром,
    остальные разбиваются `razdel.sentenize`. Так заголовки не склеиваются
    с телом абзаца (razdel этого не делает сам), а сокращения, инициалы,
    дроби, кавычки и «?!» разбираются правильно.
    """

    def __init__(self):
        import razdel  # опциональная зависимость: ImportError -> откат
        self._sentenize = razdel.sentenize

    def sentences(self, text: str) -> List[str]:
        out = []
        for line in (text or "").split("\n"):
            line = line.strip()
            if not line or _is_heading(line):
                continue
            out.extend(part.text for part in self._sentenize(line))
        return out


_CACHE = {}


def get_segmenter(name: str = None) -> Segmenter:
    """Фабрика сегментеров.

    `name`: `auto` (по умолчанию, из `AMANDA_SEGMENTER`), `regex`, `razdel`.
    Результат кэшируется по имени.
    """
    if name is None:
        name = os.environ.get("AMANDA_SEGMENTER", "auto").strip().lower()
    if name not in ("auto", "regex", "razdel"):
        raise ValueError(
            "AMANDA_SEGMENTER должен быть auto|regex|razdel, получено %r" % name)
    if name in _CACHE:
        return _CACHE[name]

    seg = None
    if name == "regex":
        seg = RegexSegmenter()
    elif name == "razdel":
        seg = RazdelSegmenter()  # ImportError не глотаем: явный выбор
    else:  # auto: пробовать razdel, при отсутствии — regex
        try:
            seg = RazdelSegmenter()
        except ImportError:
            seg = RegexSegmenter()
    _CACHE[name] = seg
    return seg


__all__ = ["Segmenter", "RegexSegmenter", "RazdelSegmenter", "get_segmenter"]
