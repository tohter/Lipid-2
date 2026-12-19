#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ПУТИ К ДАННЫМ — из `data/paths.json` и переменных окружения, не из кода.

Находка аудита 19.12.2026 (R4): в коде были жёсткие абсолютные пути —
`/mnt/nvme/wikidump/…` (дамп Википедии), `/tmp/amanda_wikt_cache.json`
(кэш Викисловаря), `/tmp/answer_probe_base.json`. На другой машине
это место другое, а правка кода ради пути — хардкод.

Как читать путь:

    from engine import paths
    dump = paths.get("wiki_dump")            # из data/paths.json
    dump = paths.get("wiki_dump", required=True)   # упасть, если нет

Переменная окружения сильнее файла: `AMANDA_WIKI_DUMP=…`.
Специальный путь `"<tmp>/имя.json"` означает файл во временном
каталоге системы (`tempfile.gettempdir()`).
"""
from __future__ import annotations

import json
import os
import tempfile
from typing import Any, Dict, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CONFIG = os.path.join(_ROOT, "data", "paths.json")

#: Имя ключа → переменная окружения, которая его перебивает.
_ENV = {
    "wiki_dump": "AMANDA_WIKI_DUMP",
    "wiki_dump_index": "AMANDA_WIKI_DUMP_INDEX",
    "wiki_index": "AMANDA_WIKI_INDEX",
    "wiktionary_index": "AMANDA_WIKTIONARY_INDEX",
    "wikt_cache": "AMANDA_WIKT_CACHE",
}

_cache: Optional[Dict[str, Any]] = None


def load_config(force: bool = False) -> Dict[str, Any]:
    """Прочитать `data/paths.json` (один раз, если не force)."""
    global _cache
    if _cache is not None and not force:
        return _cache
    try:
        with open(_CONFIG, encoding="utf-8") as f:
            _cache = json.load(f)
    except Exception:
        _cache = {}
    return _cache


def reset_config_cache() -> None:
    """Сбросить кэш (для тестов)."""
    global _cache
    _cache = None


def _resolve(value: str) -> str:
    """Раскрыть `"<tmp>/имя"` и относительные пути от корня проекта."""
    value = str(value)
    if value.startswith("<tmp>/"):
        return os.path.join(tempfile.gettempdir(), value[len("<tmp>/"):])
    if not os.path.isabs(value):
        return os.path.join(_ROOT, value)
    return value


def get(name: str, default: Optional[str] = None,
        required: bool = False) -> Optional[str]:
    """Путь по имени: переменная окружения → data/paths.json → default."""
    env = _ENV.get(name)
    if env and os.environ.get(env):
        return _resolve(os.environ[env])
    raw = load_config().get(name)
    if raw:
        return _resolve(raw)
    if default is not None:
        return _resolve(default)
    if required:
        raise FileNotFoundError(
            f"Путь {name!r} не задан: нет ни в data/paths.json, "
            f"ни в переменной {env or '?'}")
    return None
