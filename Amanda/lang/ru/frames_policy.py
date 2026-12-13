#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ПОЛИТИКА РАМОК: какие рамки разбора вправе писать связи.

Решение Виктора (фаза 4.7): рамка с точностью ниже порога на размеченных
выборках ОТКЛЮЧАЕТСЯ от записи даже в карантин, пока не исправлена.
Остальные включаются по одной.

Политика — данные: `data/frames_policy.json`. Здесь только чтение и ответ
на вопрос «эта рамка включена?». Никаких имён рамок в коде — иначе новая
рамка не сможет быть добавлена без правки кода.
"""
from __future__ import annotations

import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(_HERE))
POLICY = os.path.join(ROOT, "data", "frames_policy.json")

_cache: dict = {"mtime": None, "policy": None}


def load_policy(path: str = None) -> dict:
    """Прочитать политику; кэш по времени изменения файла."""
    path = path or POLICY
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return {}
    if _cache["mtime"] == mtime and _cache["policy"] is not None:
        return _cache["policy"]
    try:
        with open(path, encoding="utf-8") as handle:
            policy = json.load(handle)
    except (OSError, ValueError):
        policy = {}
    _cache["mtime"], _cache["policy"] = mtime, policy
    return policy


def is_enabled(frame: str, path: str = None) -> bool:
    """Вправе ли рамка писать связь.

    Политики нет (файла нет или он пуст) — не отключаем ничего: отсечение
    должно быть решением данных, а не сюрпризом от отсутствия файла.
    """
    policy = load_policy(path)
    enabled = policy.get("enabled")
    if not enabled:
        return True
    return frame in set(enabled)


def disabled_frames(path: str = None) -> set:
    policy = load_policy(path)
    return set(policy.get("disabled") or ())
