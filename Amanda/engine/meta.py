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
from typing import Dict, Optional, Set

from .graph import Graph


import re


_TAG_RE = re.compile(r"\[\[[^]]+]]|\[[^]]+]")


def _strip_word_tags(word: str) -> str:
    """Снять квадратно-скобочные теги ([slang], [[fem]]) со строки синонима."""
    return _TAG_RE.sub("", str(word)).strip()


class BaseContext:
    """Метаданные базы: лемма<->id, одушевлённые, подписи, контекст понималки."""

    def __init__(self, graph: Optional[Graph] = None,
                 base: Optional[Dict] = None):
        self.graph = graph
        self.base = base if base is not None else (
            graph.meta if graph is not None else {})
        self.eid: Dict[str, int] = {}   # лемма -> id
        self.lemma: Dict[int, str] = {} # id -> лемма
        self.animated: Set[int] = set()
        self.key_box: Dict[int, str] = {}     # id слова -> имя ящика
        self.attribute_of: Dict[int, int] = {}  # id атрибута -> id носителя
        self.boxes_by_name: Dict[str, int] = {} # имя ящика(вкл key_box) -> id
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

    @classmethod
    def from_store(cls, store, graph: Optional[Graph] = None,
                   base: Optional[Dict] = None) -> "BaseContext":
        """Построить контекст из Store (SQLite), без чтения JSON-файла.

        Граф уже скомпилирован из Store; его `meta` содержит и карточки, и
        производные таблицы компилятора (например, `edge_modality`), поэтому
        при наличии графа берём именно его.
        """
        if base is None:
            base = graph.meta if graph is not None else store.export_to_json()
        return cls(graph=graph, base=base)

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
            ao = meta.get("attribute_of")
            if ao:
                self.attribute_of[eid] = int(self.base["entities"][ao]["id"])
        for lem, meta in self.base["entities"].items():
            if not isinstance(meta, dict) or not meta.get("box"):
                continue
            bid = int(meta["id"])
            self.boxes_by_name[lem] = bid
            kb = meta.get("key_box")
            if kb:
                self.boxes_by_name[kb] = bid
        # вариант -> канон (поехать -> ехать) из данных; не синонимы
        self.variants: Dict[str, str] = {}
        for lem, meta in self.base.get("entities", {}).items():
            for variant in meta.get("variants", []) or []:
                self.variants[variant.lower()] = lem

    def canon_of(self, lemma: str) -> str:
        """Лемма -> канон (с учётом вариантов из данных)."""
        return self.variants.get(lemma, lemma)

    def label(self, eid: int) -> str:
        """id -> лемма (для подписей; пустая строка, если нет)."""
        return self.lemma.get(eid, "")

    def is_rules_box(self, eid: int) -> bool:
        """Правила ли это? По ТИПУ карточки ящика (kind == 'rules'), а не по
        имени key_box. Данные: слово -> key_box (имя) -> boxes_by_name (id ящика)
        -> карточка -> kind. Движок не ссылается на строки-литералы ящиков.
        """
        kb = self.key_box.get(eid)
        if not kb:
            return False
        bid = self.boxes_by_name.get(kb)
        if not bid:
            return False
        for _lem, meta in self.base.get("entities", {}).items():
            if (isinstance(meta, dict) and meta.get("box")
                    and int(meta.get("id", 0)) == bid):
                return meta.get("kind") == "rules"
        return False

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
        # синонимы: имя-синоним -> каноническая лемма (данные-управляемо).
        # Теги [slang]/[[fem]] в строках данных снимаем: они для говорилки
        # (выбор по тону/роду), а не для резолва слов.
        synonyms = {}
        for lem, meta in self.base["entities"].items():
            for syn in meta.get("synonyms", []):
                synonyms[_strip_word_tags(syn).lower()] = lem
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
        # атрибуты-прилагательные: kind == "attribute" (цвета светофора)
        attribute_words = {lem: int(meta["id"]) for lem, meta in
                           self.base["entities"].items()
                           if meta.get("kind") == "attribute" and meta.get("id")}
        # Оценочные слова (тег [sem:neg]/[sem:pos] в `properties` карточки) —
        # тоже предметы-оценки в событии («сказал, что она дура»): понималка
        # кладёт их в `attribute`. Оценочность — ДАННЫЕ карточки, движок не
        # знает слов «дура»/«умница».
        for lem, meta in self.base["entities"].items():
            if not meta.get("id"):
                continue
            props = meta.get("properties") or {}
            if isinstance(props, dict) and props.get("sem:neg") is not None:
                attribute_words.setdefault(lem, int(meta["id"]))
            elif isinstance(props, dict) and props.get("sem:pos") is not None:
                attribute_words.setdefault(lem, int(meta["id"]))
        # Контекстная канонизация действия по числовому признаку аудитории.
        # Сами леммы и соответствия хранятся только в карточках сущностей.
        audience_canon = {lem: dict(meta.get("audience_canon", {}))
                          for lem, meta in self.base["entities"].items()
                          if meta.get("audience_canon")}
        # родственные действия (не синонимы): поле relate, «значение где-то рядом»
        relate = {}
        for lem, meta in self.base["entities"].items():
            for rl in meta.get("relate", []) or []:
                if isinstance(rl, dict):
                    rl = rl.get("target") or rl.get("lemma") or ""
                if rl:
                    relate.setdefault(lem, []).append(rl)
        return {"eid": eid, "key_box_words": key_box_words,
                "comm_verbs": comm_verbs, "variants": variants,
                "synonyms": synonyms, "parents": parents,
                "negation_markers": negation_markers,
                "public_keywords": public_keywords,
                "mood_words": mood_words,
                "attribute_words": attribute_words,
                "audience_canon": audience_canon,
                "relate": relate,
                "attribute_of": dict(self.attribute_of),
                "boxes_by_name": dict(self.boxes_by_name),
                "key_box": dict(self.key_box),
                "lemma": dict(self.lemma)}