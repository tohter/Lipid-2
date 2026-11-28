#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""БАЗОВЫЙ КОНТЕКСТ: метаданные из бинарной базы для понималки и подписей.

Числовой движок (BoxHandler) с содержанием не работает — он видит только
числа. Понималке и стенду нужны обратные метки (лемма <-> id), множество
одушевлённых, ключевые слова ящиков и прочие карточки из метаданных
бинарника .amnda. Всё это — чистые чтения graph.meta, без какой-либо
сюжетной логики. Класс BaseContext заменяет старый ActiveEngine в роли
языкового контекста.
"""
from typing import Dict, List, Optional, Set

from .graph import Graph


class BaseContext:
    """Метаданные базы: лемма<->id, одушевлённые, подписи, контекст понималки."""

    def __init__(self, graph: Graph):
        self.graph = graph
        self.base = graph.meta          # карточки сущностей + ящики
        self.eid: Dict[str, int] = {}   # лемма -> id
        self.lemma: Dict[int, str] = {} # id -> лемма
        self.animated: Set[int] = set()
        self.key_box: Dict[int, str] = {}     # id слова -> имя ящика
        self._build()

    @classmethod
    def from_binary(cls, blob: bytes) -> "BaseContext":
        g = Graph()
        g.load_binary(blob)
        return cls(g)

    @classmethod
    def from_file(cls, path: str) -> "BaseContext":
        g = Graph()
        g.load_file(path)
        return cls(g)

    def _build(self):
        for lem, meta in self.base.get("entities", {}).items():
            if not isinstance(meta, dict) or "id" not in meta:
                continue
            eid = int(meta["id"])
            self.eid[lem] = eid
            self.lemma[eid] = lem
            if meta.get("animated"):
                self.animated.add(eid)
            if meta.get("key_box"):
                self.key_box[eid] = meta["key_box"]

    def label(self, eid: int) -> str:
        """id -> лемма (для подписей; пустая строка, если нет)."""
        return self.lemma.get(eid, "")

    def ctx(self) -> Dict:
        """Контекст для понималки: лемма->id, ключевые слова, глаголы общения,
        варианты, маркеры отрицания, публичные слова, наречия-настроения."""
        eid = self.eid
        key_box_words = {lem for lem, meta in self.base["entities"].items()
                         if meta.get("key_box")}
        # глаголы общения — из декларативной семантики сущностей
        comm_verbs = {lem for lem, meta in self.base["entities"].items()
                      if meta.get("semantic") == "communication"}
        variants = {}
        for lem, meta in self.base["entities"].items():
            for variant in meta.get("variants", []):
                variants[variant] = lem
        # синонимы: имя-синоним -> каноническая лемма (данные-управляемо)
        synonyms = {}
        for lem, meta in self.base["entities"].items():
            for syn in meta.get("synonyms", []):
                synonyms[syn] = lem
        # родительский признак: категория -> [леммы-потомки] из поля parent
        parents = {}
        for lem, meta in self.base["entities"].items():
            par = meta.get("parent")
            if par:
                parents.setdefault(par, []).append(lem)
        negation_markers = set(self.base.get("boxes", {})
                               .get("relations", {})
                               .get("expectation", {})
                               .get("negation_markers", []))
        public_keywords = self.base.get("publicity", {}).get(
            "public", {}).get("keywords", [])
        mood_words = {lem: int(meta["id"]) for lem, meta in
                      self.base["entities"].items()
                      if meta.get("semantic") == "mood" and meta.get("id")}
        return {"eid": eid, "key_box_words": key_box_words,
                "comm_verbs": comm_verbs, "variants": variants,
                "synonyms": synonyms, "parents": parents,
                "negation_markers": negation_markers,
                "public_keywords": public_keywords,
                "mood_words": mood_words}