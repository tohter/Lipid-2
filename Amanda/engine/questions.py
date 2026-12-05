#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
МОДУЛЬ ВОПРОСОВ И ДУМАЛКИ (Фаза 5).

Единая функция для ответа на вопросы:
  - вопрос → тройка (отношение, направление, слот)
  - обход графа по правилам вывода из реестра
  - озвучка ответа

Вопросы классифицируются по типу:
  - DEFINITION: «что такое X?»
  - LOCATION: «где хранится X?»
  - CAUSE: «что вызывает X?»
  - EFFECT: «что вызывает Y?»
  - COMPOSITION: «из чего состоит X?»
  - DEPENDS: «от чего зависит X?»
  - ACTION: «что делает X?»
  - CAPABILITY: «может ли X делать Y?»

Никаких слов предметной области — только структура вопроса и обход графа.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Any, Set
from enum import Enum

from engine.relations import REGISTRY
from lang.ru.frames import TABLE, FrameType


class QuestionType(Enum):
    """Тип вопроса."""
    DEFINITION = "definition"       # «что такое X?»
    LOCATION = "location"            # «где хранится X?»
    CAUSE = "cause"                 # «что вызывает X?»
    EFFECT = "effect"               # «что вызывает Y?»
    COMPOSITION = "composition"     # «из чего состоит X?»
    DEPENDS = "depends"             # «от чего зависит X?»
    ACTION = "action"               # «что делает X?»
    CAPABILITY = "capability"       # «может ли X делать Y?»
    UNKNOWN = "unknown"


@dataclass
class QuestionTriple:
    """Тройка вопроса: что ищем в графе."""
    qtype: QuestionType
    rel: Optional[str]              # отношение из реестра
    direction: str                  # "out" (исходящие), "in" (входящие), "both"
    slot: str                       # какой слот ищем (subject, object, location)
    target_id: Optional[int] = None # ID целевой сущности
    target_lem: str = ""            # Лемма целевой сущности


@dataclass
class Answer:
    """Ответ на вопрос."""
    qtype: QuestionType
    answer: str
    entities: List[str]             # связанные сущности
    confidence: float = 1.0         # уверенность (1.0 = точно)
    reason: str = ""                # почему такой ответ


class QuestionClassifier:
    """Классификатор вопросов."""
    
    # Маркеры типов вопросов
    DEFINITION_MARKERS = ["что такое", "кто такой", "что это", "кто это"]
    LOCATION_MARKERS = ["где хранится", "где находится", "где есть", "где лежит"]
    CAUSE_MARKERS = ["что вызывает", "что вызывает", "кто вызывает"]
    EFFECT_MARKERS = ["что вызывает", "что усиливает", "что ослабляет"]
    COMPOSITION_MARKERS = ["из чего состоит", "из чего создан", "из чего сделан"]
    DEPENDS_MARKERS = ["от чего зависит", "что нужно для"]
    ACTION_MARKERS = ["что делает", "что может делать"]
    CAPABILITY_MARKERS = ["может ли", "умеет ли", "способен ли"]
    
    def classify(self, question: str) -> QuestionType:
        """Определить тип вопроса."""
        q = question.lower().strip()
        
        # Определение
        for marker in self.DEFINITION_MARKERS:
            if marker in q:
                return QuestionType.DEFINITION
        
        # Местоположение
        for marker in self.LOCATION_MARKERS:
            if marker in q:
                return QuestionType.LOCATION
        
        # Причина (что вызывает X)
        if q.startswith("что вызывает") or q.startswith("кто вызывает"):
            return QuestionType.CAUSE
        
        # Эффект (что вызывает Y, где Y — эффект)
        if any(m in q for m in ["что усиливает", "что ослабляет", "что увеличивает", "что уменьшает"]):
            return QuestionType.EFFECT
        
        # Состав
        for marker in self.COMPOSITION_MARKERS:
            if marker in q:
                return QuestionType.COMPOSITION
        
        # Зависимость
        for marker in self.DEPENDS_MARKERS:
            if marker in q:
                return QuestionType.DEPENDS
        
        # Действие
        for marker in self.ACTION_MARKERS:
            if marker in q:
                return QuestionType.ACTION
        
        # Способность
        for marker in self.CAPABILITY_MARKERS:
            if marker in q:
                return QuestionType.CAPABILITY
        
        return QuestionType.UNKNOWN


class GraphNavigator:
    """Навигатор по графу для ответов на вопросы."""
    
    def __init__(self, graph, ctx):
        self.graph = graph
        self.ctx = ctx
    
    def find_by_relation(self, entity_id: int, rel: str, 
                         direction: str = "out") -> List[int]:
        """Найти связанные сущности по отношению."""
        rel_id = REGISTRY.get_id(rel)
        if rel_id is None:
            return []
        
        results = []
        
        if direction in ("out", "both"):
            # Исходящие связи
            for tgt, r, _l, _w in self.graph.synapses_of(entity_id):
                if r == rel_id:
                    results.append(tgt)
        
        if direction in ("in", "both"):
            # Входящие связи — ищем кто ссылается на entity_id
            for lem, meta in self.ctx.base.get("entities", {}).items():
                if not isinstance(meta, dict):
                    continue
                eid = meta.get("id")
                if eid is None:
                    continue
                for tgt, r, _l, _w in self.graph.synapses_of(eid):
                    if r == rel_id and tgt == entity_id:
                        results.append(eid)
                        break
        
        return list(set(results))
    
    def find_agents_of_action(self, action_id: int) -> List[int]:
        """Найти агентов действия."""
        # Ищем сущности, которые могут делать это действие
        results = []
        for lem, meta in self.ctx.base.get("entities", {}).items():
            if not isinstance(meta, dict):
                continue
            eid = meta.get("id")
            if eid is None:
                continue
            
            # Проверяем can_do
            can_do = meta.get("can_do", [])
            if action_id in can_do:
                results.append(eid)
            
            # Проверяем синапсы REL_CAN_DO
            for tgt, r, _l, _w in self.graph.synapses_of(eid):
                if r == RELATIONS["CAN_DO"].id and tgt == action_id:
                    results.append(eid)
                    break
        
        return list(set(results))
    
    def find_location(self, entity_id: int) -> List[int]:
        """Найти местоположение сущности."""
        # Ищем контейнеры, которые содержат эту сущность
        results = []
        for lem, meta in self.ctx.base.get("entities", {}).items():
            if not isinstance(meta, dict):
                continue
            eid = meta.get("id")
            if eid is None:
                continue
            
            # Проверяем HAS_PART (обратное направление)
            for tgt, r, _l, _w in self.graph.synapses_of(eid):
                if r == RELATIONS["HAS_PART"].id and tgt == entity_id:
                    results.append(eid)
                    break
            
            # Проверяем LOCATED_IN
            for tgt, r, _l, _w in self.graph.synapses_of(entity_id):
                if r == RELATIONS["LOCATED_IN"].id and tgt == eid:
                    results.append(eid)
                    break
        
        return list(set(results))


class Thinker:
    """Думалка — отвечает на вопросы через обход графа."""
    
    def __init__(self, graph, ctx):
        self.graph = graph
        self.ctx = ctx
        self.classifier = QuestionClassifier()
        self.navigator = GraphNavigator(graph, ctx)
    
    def answer(self, question: str) -> Answer:
        """Ответить на вопрос."""
        qtype = self.classifier.classify(question)
        
        if qtype == QuestionType.UNKNOWN:
            return Answer(
                qtype=QuestionType.UNKNOWN,
                answer="Не знаю",
                entities=[],
                confidence=0.0,
                reason="Не удалось определить тип вопроса"
            )
        
        # Извлекаем целевую сущность из вопроса
        target_id, target_lem = self._extract_target(question)
        
        if target_id is None:
            return Answer(
                qtype=qtype,
                answer="Не знаю",
                entities=[],
                confidence=0.0,
                reason="Не найдена целевая сущность"
            )
        
        # Отвечаем в зависимости от типа вопроса
        if qtype == QuestionType.DEFINITION:
            return self._answer_definition(target_id, target_lem)
        
        if qtype == QuestionType.LOCATION:
            return self._answer_location(target_id, target_lem)
        
        if qtype == QuestionType.CAUSE:
            return self._answer_cause(target_id, target_lem)
        
        if qtype == QuestionType.EFFECT:
            return self._answer_effect(target_id, target_lem)
        
        if qtype == QuestionType.COMPOSITION:
            return self._answer_composition(target_id, target_lem)
        
        if qtype == QuestionType.DEPENDS:
            return self._answer_depends(target_id, target_lem)
        
        if qtype == QuestionType.ACTION:
            return self._answer_action(target_id, target_lem)
        
        if qtype == QuestionType.CAPABILITY:
            return self._answer_capability(target_id, target_lem)
        
        return Answer(
            qtype=qtype,
            answer="Не знаю",
            entities=[],
            confidence=0.0,
            reason="Неизвестный тип вопроса"
        )
    
    def _extract_target(self, question: str) -> Tuple[Optional[int], str]:
        """Извлечь целевую сущность из вопроса."""
        # Используем контекст для поиска сущностей
        q_lower = question.lower()
        
        # Ищем сущности в тексте вопроса
        for lem, meta in self.ctx.base.get("entities", {}).items():
            if not isinstance(meta, dict):
                continue
            eid = meta.get("id")
            if eid is None:
                continue
            
            # Проверяем, есть ли лемма или синонимы в вопросе
            if lem in q_lower:
                return eid, lem
            
            for syn in meta.get("synonyms", []):
                if syn.lower() in q_lower:
                    return eid, lem
        
        return None, ""
    
    def _answer_definition(self, target_id: int, target_lem: str) -> Answer:
        """Ответить на вопрос «что такое X?»."""
        meta = self._get_entity_meta(target_id)
        if not meta:
            return Answer(
                qtype=QuestionType.DEFINITION,
                answer="Не знаю",
                entities=[],
                confidence=0.0
            )
        
        desc = meta.get("description", "")
        if desc:
            return Answer(
                qtype=QuestionType.DEFINITION,
                answer=desc,
                entities=[target_lem],
                confidence=1.0
            )
        
        # Пробуем через IS_A
        parents = self.navigator.find_by_relation(target_id, "IS_A", "out")
        if parents:
            parent_lem = self.ctx.label(parents[0])
            return Answer(
                qtype=QuestionType.DEFINITION,
                answer=f"{target_lem} — это {parent_lem}",
                entities=[target_lem, parent_lem],
                confidence=0.8
            )
        
        return Answer(
            qtype=QuestionType.DEFINITION,
            answer="Не знаю",
            entities=[],
            confidence=0.0
        )
    
    def _answer_location(self, target_id: int, target_lem: str) -> Answer:
        """Ответить на вопрос «где хранится X?»."""
        locations = self.navigator.find_location(target_id)
        if locations:
            loc_lems = [self.ctx.label(lid) for lid in locations]
            return Answer(
                qtype=QuestionType.LOCATION,
                answer=f"{target_lem} хранится в {', '.join(loc_lems)}",
                entities=[target_lem] + loc_lems,
                confidence=1.0
            )
        
        return Answer(
            qtype=QuestionType.LOCATION,
            answer="Не знаю",
            entities=[],
            confidence=0.0
        )
    
    def _answer_cause(self, target_id: int, target_lem: str) -> Answer:
        """Ответить на вопрос «что вызывает X?»."""
        causes = self.navigator.find_by_relation(target_id, "CAUSES", "in")
        if causes:
            cause_lems = [self.ctx.label(cid) for cid in causes]
            return Answer(
                qtype=QuestionType.CAUSE,
                answer=f"{', '.join(cause_lems)} вызывает {target_lem}",
                entities=cause_lems + [target_lem],
                confidence=1.0
            )
        
        return Answer(
            qtype=QuestionType.CAUSE,
            answer="Не знаю",
            entities=[],
            confidence=0.0
        )
    
    def _answer_effect(self, target_id: int, target_lem: str) -> Answer:
        """Ответить на вопрос «что вызывает/усиливает X?»."""
        # Ищем источники по разным отношениям
        sources = []
        for rel in ["CAUSES", "INCREASES", "DECREASES"]:
            found = self.navigator.find_by_relation(target_id, rel, "in")
            sources.extend(found)
        
        if sources:
            source_lems = [self.ctx.label(sid) for sid in set(sources)]
            return Answer(
                qtype=QuestionType.EFFECT,
                answer=f"{', '.join(source_lems)} влияет на {target_lem}",
                entities=source_lems + [target_lem],
                confidence=1.0
            )
        
        return Answer(
            qtype=QuestionType.EFFECT,
            answer="Не знаю",
            entities=[],
            confidence=0.0
        )
    
    def _answer_composition(self, target_id: int, target_lem: str) -> Answer:
        """Ответить на вопрос «из чего состоит X?»."""
        parts = self.navigator.find_by_relation(target_id, "HAS_PART", "out")
        if parts:
            part_lems = [self.ctx.label(pid) for pid in parts]
            return Answer(
                qtype=QuestionType.COMPOSITION,
                answer=f"{target_lem} состоит из {', '.join(part_lems)}",
                entities=[target_lem] + part_lems,
                confidence=1.0
            )
        
        # Пробуем REQUIRES
        requires = self.navigator.find_by_relation(target_id, "REQUIRES", "out")
        if requires:
            req_lems = [self.ctx.label(rid) for rid in requires]
            return Answer(
                qtype=QuestionType.COMPOSITION,
                answer=f"{target_lem} требует {', '.join(req_lems)}",
                entities=[target_lem] + req_lems,
                confidence=0.8
            )
        
        return Answer(
            qtype=QuestionType.COMPOSITION,
            answer="Не знаю",
            entities=[],
            confidence=0.0
        )
    
    def _answer_depends(self, target_id: int, target_lem: str) -> Answer:
        """Ответить на вопрос «от чего зависит X?»."""
        depends = self.navigator.find_by_relation(target_id, "DEPENDS_ON", "out")
        if depends:
            dep_lems = [self.ctx.label(did) for did in depends]
            return Answer(
                qtype=QuestionType.DEPENDS,
                answer=f"{target_lem} зависит от {', '.join(dep_lems)}",
                entities=[target_lem] + dep_lems,
                confidence=1.0
            )
        
        return Answer(
            qtype=QuestionType.DEPENDS,
            answer="Не знаю",
            entities=[],
            confidence=0.0
        )
    
    def _answer_action(self, target_id: int, target_lem: str) -> Answer:
        """Ответить на вопрос «что делает X?»."""
        # Ищем действия, которые может делать X
        actions = []
        meta = self._get_entity_meta(target_id)
        if meta:
            can_do = meta.get("can_do", [])
            actions = can_do
        
        if actions:
            action_lems = [self.ctx.label(aid) for aid in actions]
            return Answer(
                qtype=QuestionType.ACTION,
                answer=f"{target_lem} может: {', '.join(action_lems)}",
                entities=[target_lem] + action_lems,
                confidence=1.0
            )
        
        return Answer(
            qtype=QuestionType.ACTION,
            answer="Не знаю",
            entities=[],
            confidence=0.0
        )
    
    def _answer_capability(self, target_id: int, target_lem: str) -> Answer:
        """Ответить на вопрос «может ли X делать Y?»."""
        # Для этого вопроса нужен второй аргумент
        # Пока возвращаем «не знаю»
        return Answer(
            qtype=QuestionType.CAPABILITY,
            answer="Не знаю",
            entities=[],
            confidence=0.0
        )
    
    def _get_entity_meta(self, entity_id: int) -> Optional[Dict]:
        """Получить метаданные сущности."""
        for lem, meta in self.ctx.base.get("entities", {}).items():
            if isinstance(meta, dict) and meta.get("id") == entity_id:
                return meta
        return None


# Глобальная думалка (инициализируется при первом использовании)
_THINKER: Optional[Thinker] = None


def get_thinker(graph, ctx) -> Thinker:
    """Получить думалку."""
    global _THINKER
    if _THINKER is None:
        _THINKER = Thinker(graph, ctx)
    return _THINKER


def answer_question(question: str, graph, ctx) -> Answer:
    """Ответить на вопрос."""
    thinker = get_thinker(graph, ctx)
    return thinker.answer(question)
