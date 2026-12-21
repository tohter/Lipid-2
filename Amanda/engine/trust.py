"""ДОВЕРИЕ К ЗНАНИЮ и КАРАНТИН.

Идея хозяина (ночь §22): надёжная связь сразу идёт в базу, а сомнительная —
в карантин, где ждёт подтверждения (в режиме сна учитель/движок идёт в
интернет и ищет подтверждение).

Этот модуль — только арифметика доверия и раскладка «база / карантин».
Словарей предметных слов здесь нет: доверие считается из
`data/sleep_config.json` (`source_types.*.trust`) и из того, КАК связь
получена (тип вывода = pattern).

Поля в JSON-базе (карточки и синапсы):
    confidence : float 0..1   — степень доверия (меняется во сне)
    origin     : str          — откуда пришло («text», «rwn_sense_name», …)
    evidence   : int          — сколько раз подтверждено (сон добавляет)

Карантин — отдельный список в JSON (`quarantine`):
    {"source","target","rel", "confidence", "origin", "quote",
     "source_type", "condition", "checks": [...]}

Порог: `sleep.direct_base_trust` из sleep_config.json (0.85). Он же —
«надёжно». Всё, что ниже, уходит в карантин и не видно движку.
"""
from __future__ import annotations

import json
import os
from typing import Dict, Optional

CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "data", "sleep_config.json")

_CONFIG_CACHE: Optional[Dict] = None


def load_config(path: str = CONFIG_PATH) -> Dict:
    """Настройки сна/доверия (кэш в памяти)."""
    global _CONFIG_CACHE
    if _CONFIG_CACHE is not None and path == CONFIG_PATH:
        return _CONFIG_CACHE
    try:
        with open(path, encoding="utf-8") as handle:
            cfg = json.load(handle)
    except (OSError, json.JSONDecodeError):
        cfg = {}
    if path == CONFIG_PATH:
        _CONFIG_CACHE = cfg
    return cfg


def reset_config_cache() -> None:
    """Сбросить кэш настроек (для тестов)."""
    global _CONFIG_CACHE
    _CONFIG_CACHE = None


def threshold(config: Optional[Dict] = None) -> float:
    """Порог «надёжно» из данных (sleep.routing.direct_base_trust)."""
    cfg = config or load_config()
    routing = cfg.get("routing") or {}
    try:
        return float(routing.get("direct_base_trust", 0.85))
    except (TypeError, ValueError):
        return 0.85


def source_trust(source_type: str, config: Optional[Dict] = None) -> float:
    """Доверие к типу источника из данных (prose 0.45, wiki/энцикл. 0.9)."""
    cfg = config or load_config()
    table = cfg.get("source_types") or {}
    entry = table.get(source_type or "") or {}
    try:
        return float(entry.get("trust", 0.0))
    except (TypeError, ValueError):
        return 0.0


# Как получена связь: тип вывода влияет на доверие.
#   frame_*   — языковая рамка, есть предложение-цитата (надёжно)
#   rwn_sense — связь из имени смысла RuWordNet (эвристика знака) — сомнительно
#   relation  — из реестра отношений (синонимы/гиперонимы)
ORIGIN_FACTOR = {
    "frame": 1.0,
    "condition": 1.0,
    "relation": 0.9,
    "wiki": 0.9,
    "rwn_sense": 0.45,
    "homonym": 0.3,
}
DEFAULT_FACTOR = 0.7


def origin_factor(origin: str) -> float:
    """Множитель доверия по способу вывода."""
    return ORIGIN_FACTOR.get((origin or "").strip().lower(), DEFAULT_FACTOR)


def edge_confidence(source_type: str, origin: str = "frame",
                    config: Optional[Dict] = None) -> float:
    """Доверие к ребру = доверие источника × тип вывода.

    Языковая рамка из прозы: 0.45 × 1.0 = 0.45 -> карантин.
    Языковая рамка из вики/справочника: 0.9 × 1.0 = 0.9 -> сразу в базу.
    Имя смысла RuWordNet из прозы: 0.45 × 0.45 = 0.2 -> карантин.
    """
    value = source_trust(source_type, config) * origin_factor(origin)
    return round(max(0.0, min(1.0, value)), 4)


def is_reliable(confidence: float, config: Optional[Dict] = None) -> bool:
    """Доверие выше порога — можно писать в граф напрямую."""
    return float(confidence or 0.0) >= threshold(config)


def edge_key(source: int, target: int, rel: str) -> tuple:
    """Ключ ребра для дедупликации и поиска в карантине."""
    return (int(source), int(target), str(rel).upper())


def ensure_quarantine(base: Dict) -> list:
    """Список карантина в JSON-базе (создаёт при отсутствии)."""
    q = base.get("quarantine")
    if not isinstance(q, list):
        q = []
        base["quarantine"] = q
    return q


def witness_key(edge: Dict) -> str:
    """Ключ независимого свидетельства для ребра карантина.

    Одно и то же предложение (хэш/нормализованный текст) в другом документе —
    копия, а не второе свидетельство. Если предложения нет — берём
    документ. Пустой ключ значит «независимость неизвестна» (старый формат).
    """
    import hashlib
    import re
    sh = str(edge.get("sentence_hash") or "").strip()
    if sh:
        return "h:" + sh
    text = (edge.get("sentence") or edge.get("quote") or "").strip()
    if text:
        norm = re.sub(r"\s+", " ", text.lower().replace("ё", "е")).strip()
        return "t:" + hashlib.sha1(norm.encode("utf-8")).hexdigest()
    doc = str(edge.get("document") or "").strip().lower()
    if doc:
        return "d:" + doc
    return ""


def _item_witnesses(item: Dict) -> list:
    """Список ключей независимых свидетельств записи карантина."""
    ws = item.get("witnesses")
    if isinstance(ws, list):
        return ws
    return []


def quarantine_add(base: Dict, edge: Dict) -> bool:
    """Положить сомнительную связь в карантин. Возвращает True, если новая.

    Одно ребро — одна запись: повтор в НЕЗАВИСИМОМ свидетельстве (другое
    предложение/документ) поднимает `evidence` и пересчитывает доверие (не
    выше 1.0). Копия того же предложения свидетельством не считается.
    """
    q = ensure_quarantine(base)
    key = edge_key(edge["source"], edge["target"], edge["rel"])
    wkey = witness_key(edge)
    incoming = list(edge.get("witnesses") or []) \
        if isinstance(edge.get("witnesses"), list) else []
    if not incoming and wkey:
        incoming = [wkey]
    for item in q:
        if edge_key(item["source"], item["target"], item["rel"]) == key:
            # старые записи без списка свидетелей: первый известный ключ
            # самого item'а становится его первым свидетелем
            if not isinstance(item.get("witnesses"), list):
                old_key = witness_key(item)
                item["witnesses"] = [old_key] if old_key else []
            witnesses = item["witnesses"]
            new_keys = [k for k in incoming if k not in witnesses]
            if not incoming:
                # независимость не доказана — evidence не растёт
                if edge.get("quote") and not item.get("quote"):
                    item["quote"] = edge["quote"]
                return False
            if not new_keys:
                if edge.get("quote") and not item.get("quote"):
                    item["quote"] = edge["quote"]
                return False
            if not witnesses:
                # первое известное свидетельство: фиксируем ключи, но
                # повторность не выдумываем (это всё то же наблюдение)
                witnesses.extend(new_keys)
                if edge.get("quote") and not item.get("quote"):
                    item["quote"] = edge["quote"]
                return False
            witnesses.extend(new_keys)
            item["evidence"] = (int(item.get("evidence", 1))
                                + len(new_keys))
            old = float(item.get("confidence", 0.0))
            item["confidence"] = round(min(
                1.0, max(old, float(edge.get("confidence", 0.0)))
                + 0.1 * len(new_keys)), 4)
            if edge.get("quote") and not item.get("quote"):
                item["quote"] = edge["quote"]
            checks = item.setdefault("checks", [])
            if "repeat" not in checks:
                checks.append("repeat")
            return False
    new_item = dict(edge)
    new_item.setdefault("evidence", 1)
    if incoming:
        new_item["witnesses"] = incoming
    q.append(new_item)
    return True


def quarantine_since(base: Dict) -> Dict:
    """Сводка карантина по типам вывода (для отчётов и сна)."""
    out: Dict[str, int] = {}
    for item in base.get("quarantine") or []:
        origin = item.get("origin") or "?"
        out[origin] = out.get(origin, 0) + 1
    return out
