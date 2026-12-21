#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Языковые таблицы из `data/lang_tables.json` (аудит 19.12.2026, R6).

Страж R6 считает «большие таблицы в lang/ кандидатами в data-файлы».
Такие таблицы — это ЯЗЫК (знаки изменения свойства, пары вида глагола),
а не знание о мире, поэтому они лежат в data/, а код их только читает.

Чтение ленивое и с кэшем по времени изменения файла — как `frames_policy`.
Если файла нет, таблица пустая: язык не угадывается, а не выдумывается.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
PATH = os.path.join(_ROOT, "data", "lang_tables.json")

_cache: Dict[str, Any] = {"mtime": None, "data": {}}


def _load() -> dict:
    try:
        mtime = os.path.getmtime(PATH)
    except OSError:
        return {}
    if _cache["mtime"] == mtime and _cache["data"]:
        return _cache["data"]
    try:
        with open(PATH, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    _cache["mtime"], _cache["data"] = mtime, data
    return data


def change_verbs() -> Dict[str, int]:
    """Знак изменения свойства: лемма → +1 (растёт) / -1 (падает)."""
    out = _load().get("change_verbs")
    if not isinstance(out, dict):
        return {}
    return {str(k): int(v) for k, v in out.items() if int(v) in (1, -1)}


def aspect_perfective() -> Dict[str, str]:
    """Совершенный вид → несовершенный (каноническая форма)."""
    out = _load().get("aspect_perfective")
    return dict(out) if isinstance(out, dict) else {}


def aspect_imperfective() -> frozenset:
    """Множество несовершенных форм."""
    out = _load().get("aspect_imperfective")
    return frozenset(out) if isinstance(out, (list, tuple)) else frozenset()


def nominalisations() -> Dict[str, str]:
    """Глагол → существительное-номинализация (язык словообразования)."""
    out = _load().get("nominalisations")
    if not isinstance(out, dict):
        return {}
    return {str(k).lower(): str(v).lower() for k, v in out.items()}
