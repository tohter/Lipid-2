# -*- coding: utf-8 -*-
"""МАРШРУТИЗАТОР РАЗБОРА (Задание 3, фаза 3).

Одна точка, где решается судьба разобранной единицы:

    base     — прямая запись в базу знаний;
    quarantine — связь-кандидат, ждёт сна (`candidate_edge`);
    episode  — журнал единичных случаев (`episode`);
    dropped  — не пишем совсем.

Прямая запись в базу разрешена ТОЛЬКО по правилам из «Решений владельца»:
доверенный тип источника (энциклопедия, словарь), шаблон определения и
уверенность не ниже порога. Всё остальное — в карантин. Это и есть главный
разрыв, найденный разведкой фазы 0: раньше прочие связи шли в базу мимо
карантина.

Модуль НЕ читает базу при ответах: карантин и эпизоды движку не видны.
Пороги берутся из `data/sleep_config.json`; в коде их нет.
"""
import json
import os
from typing import Any, Dict, List, Optional

BASE = "base"
QUARANTINE = "quarantine"
EPISODE = "episode"
DROPPED = "dropped"

CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "data", "sleep_config.json")

_CONFIG_CACHE: Optional[Dict] = None


def load_config(path: str = CONFIG_PATH) -> Dict:
    """Прочитать настройки маршрутизации (с кэшем в памяти)."""
    global _CONFIG_CACHE
    if _CONFIG_CACHE is not None and path == CONFIG_PATH:
        return _CONFIG_CACHE
    with open(path, encoding="utf-8") as handle:
        config = json.load(handle)
    if path == CONFIG_PATH:
        _CONFIG_CACHE = config
    return config


def reset_config_cache() -> None:
    """Сбросить кэш настроек (нужно тестам, которые подменяют файл)."""
    global _CONFIG_CACHE
    _CONFIG_CACHE = None


def source_weight(source_type: str, config: Optional[Dict] = None) -> float:
    """Вес типа источника из конфигурации (неизвестный — минимальный)."""
    config = config or load_config()
    table = config.get("source_types") or {}
    entry = table.get(source_type or "")
    if not entry:
        # Неизвестный тип не выбрасываем, но и не доверяем: вес минимальный
        # из известных. Порог тоже в данных, а не числом в коде.
        weights = [float(v.get("weight", 0)) for v in table.values()
                   if isinstance(v, dict)]
        return min(weights) if weights else 0.0
    return float(entry.get("weight", 0.0))


def source_trust(source_type: str, config: Optional[Dict] = None) -> float:
    """Доверие к типу источника из конфигурации."""
    config = config or load_config()
    entry = (config.get("source_types") or {}).get(source_type or "") or {}
    return float(entry.get("trust", 0.0))


def route(labels: Optional[Dict], source_type: str = "web",
          pattern: str = "", confidence: float = 0.0,
          config: Optional[Dict] = None) -> str:
    """Куда идёт единица: base / quarantine / episode / dropped.

    ``labels`` — словарь из `engine.labels.Labels.as_dict()`.
    ``confidence`` — уверенность экстрактора (0..1).
    """
    config = config or load_config()
    rules = config.get("routing") or {}
    labels = dict(labels or {})

    # 1. Объём: лишнее просто не пишем.
    kind = labels.get("kind") or "unknown"
    if kind in (rules.get("drop_kinds") or []):
        return DROPPED

    # 2. Эпизод — в журнал эпизодов, независимо от источника. Единичный
    #    случай не становится знанием, даже если он напечатан в энциклопедии.
    if kind in (rules.get("episode_kinds") or []):
        return EPISODE

    # 3. Прямая речь персонажа — тоже эпизод (её решали ярлыки, здесь только
    #    следствие).
    if labels.get("speech"):
        return EPISODE

    # 4. Ирреальное и отрицательное знание в базу не идёт никогда: это
    #    свойство мира или чужое мнение, а не факт. Проверка стоит ДО
    #    решения о базе — иначе доверенный источник протащил бы догадку.
    if labels.get("irrealis"):
        return QUARANTINE

    # 5. Прямая запись в базу: только очень надёжное.
    trusted_types = set(rules.get("direct_base_source_types") or [])
    trusted_patterns = set(rules.get("direct_base_patterns") or [])
    threshold = float(rules.get("direct_base_trust", 1.1))
    if (source_type in trusted_types
            and pattern in trusted_patterns
            and confidence >= threshold):
        return BASE

    # 6. Всё остальное — в карантин знаний.
    return QUARANTINE


def apply(store, child: str, rel: str, parent: str,
          labels: Optional[Dict] = None, source_type: str = "web",
          pattern: str = "", confidence: float = 0.0,
          document: str = "", sentence: str = "",
          sentence_hash: str = "", extractor_version: str = "3",
          polarity: int = 1, world: str = "real",
          modality: str = "must",
          conditions: Optional[List] = None,
          config: Optional[Dict] = None,
          stats: Optional[Dict] = None) -> str:
    """Разложить единицу по приёмникам и записать; вернуть решение.

    Движок базу не читает — функция вызывается ТОЛЬКО из учителя.
    `stats` — счётчик решений, если передан, пополняется.
    """
    labels = dict(labels or {})
    where = route(labels, source_type=source_type, pattern=pattern,
                  confidence=confidence, config=config)
    if stats is not None:
        stats[f"route_{where}"] = stats.get(f"route_{where}", 0) + 1
    if where == DROPPED:
        return where

    if where == EPISODE:
        store.add_episode(text=sentence or f"{child} {rel} {parent}",
                          labels=labels, document=document,
                          ordinal=int(labels.get("ordinal", 0) or 0),
                          source=source_type)
        return where

    if where == BASE:
        store.add_candidate_edge(
            child, rel, parent, polarity=polarity, world=world,
            modality=modality, conditions=conditions,
            kind=labels.get("kind", "unknown"), status="promoted",
            source={"document": document, "source_type": source_type,
                    "pattern": pattern,
                    "extractor_version": extractor_version,
                    "sentence_hash": sentence_hash,
                    "sentence": (sentence or "")[:300]},
            trust=confidence)
        return where

    store.add_candidate_edge(
        child, rel, parent, polarity=polarity, world=world,
        modality=modality, conditions=conditions,
        kind=labels.get("kind", "unknown"), status="quarantine",
        source={"document": document, "source_type": source_type,
                "pattern": pattern, "extractor_version": extractor_version,
                "sentence_hash": sentence_hash,
                "sentence": (sentence or "")[:300]},
        trust=confidence)
    return where
