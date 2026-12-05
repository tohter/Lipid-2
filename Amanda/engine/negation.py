#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
МОДУЛЬ ОТРИЦАНИЯ (Фаза 8).

Флаг полярности синапса и разбор отрицаний:
  - «не» — отрицание действия/связки
  - «без» — отсутствие
  - «никогда» — отрицание времени
  - «никто» — отрицание агента

Полярность синапса:
  - +1 (положительная) — обычная связь
  - -1 (отрицательная) — отрицание связи

Никаких слов предметной области — только грамматические категории.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Set
from enum import Enum, IntEnum


class Polarity(IntEnum):
    """Полярность связи."""
    NEGATIVE = -1   # отрицание
    NEUTRAL = 0     # нейтрально (не используется)
    POSITIVE = 1    # утверждение


class NegationType(Enum):
    """Тип отрицания."""
    NONE = "none"           # нет отрицания
    NOT = "not"             # «не»
    WITHOUT = "without"     # «без»
    NEVER = "never"         # «никогда»
    NOBODY = "nobody"       # «никто»
    NOTHING = "nothing"     # «ничто»
    NOWHERE = "nowhere"     # «нигде»


@dataclass
class NegationContext:
    """Контекст отрицания в предложении."""
    type: NegationType
    polarity: Polarity
    scope: List[str]         # слова в области отрицания
    position: int            # позиция отрицания в предложении


@dataclass
class SynapsePolarity:
    """Синапс с полярностью."""
    src: int
    dst: int
    rel: str
    polarity: Polarity
    weight: int = 100


class NegationDetector:
    """Детектор отрицаний в тексте."""
    
    # Отрицательные частицы и слова
    NEGATION_PARTICLES = {"не", "ни", "без", "нет", "никогда", "никто", "ничто", "нигде"}
    
    # Усилители отрицания
    NEGATION_AMPLIFIERS = {"вовсе", "отнюдь", "далеко", "нисколько", "ничуть"}
    
    # Ограничители отрицания
    NEGATION_LIMITERS = {"только", "лишь", "исключительно", "единственно"}
    
    def __init__(self):
        self._negation_words: Set[str] = set()
        self._register_defaults()
    
    def _register_defaults(self):
        """Зарегистрировать отрицания по умолчанию."""
        # Это грамматические категории, а не слова предметной области
        pass
    
    def detect(self, tokens: List[str]) -> Optional[NegationContext]:
        """Обнаружить отрицание в списке токенов."""
        for i, token in enumerate(tokens):
            token_lower = token.lower().strip()
            
            if token_lower in self.NEGATION_PARTICLES:
                # Определяем тип отрицания
                neg_type = self._classify_negation(token_lower)
                
                # Определяем область отрицания (до следующего глагола или точки)
                scope = self._extract_scope(tokens, i)
                
                return NegationContext(
                    type=neg_type,
                    polarity=Polarity.NEGATIVE,
                    scope=scope,
                    position=i
                )
        
        return None
    
    def _classify_negation(self, word: str) -> NegationType:
        """Классифицировать тип отрицания."""
        if word == "не":
            return NegationType.NOT
        elif word == "без":
            return NegationType.WITHOUT
        elif word == "никогда":
            return NegationType.NEVER
        elif word == "никто":
            return NegationType.NOBODY
        elif word == "ничто":
            return NegationType.NOTHING
        elif word == "нигде":
            return NegationType.NOWHERE
        else:
            return NegationType.NOT
    
    def _extract_scope(self, tokens: List[str], neg_pos: int) -> List[str]:
        """Извлечь область отрицания (слова после отрицания до границы)."""
        scope = []
        
        for i in range(neg_pos + 1, len(tokens)):
            token = tokens[i].lower()
            
            # Границы области отрицания
            if token in {".", "!", "?", ",", ";"}:
                break
            
            scope.append(token)
            
            # Ограничиваем длину области
            if len(scope) >= 10:
                break
        
        return scope


class PolarityStore:
    """Хранилище синапсов с полярностью."""
    
    def __init__(self):
        self._synapses: Dict[Tuple[int, int, str], SynapsePolarity] = {}
    
    def add(self, src: int, dst: int, rel: str, 
            polarity: Polarity = Polarity.POSITIVE, weight: int = 100):
        """Добавить синапс с полярностью."""
        key = (src, dst, rel)
        self._synapses[key] = SynapsePolarity(
            src=src, dst=dst, rel=rel,
            polarity=polarity, weight=weight
        )
    
    def get(self, src: int, dst: int, rel: str) -> Optional[SynapsePolarity]:
        """Получить синапс."""
        return self._synapses.get((src, dst, rel))
    
    def find_by_polarity(self, entity_id: int, rel: str,
                         polarity: Polarity) -> List[Tuple[int, int]]:
        """Найти связи с заданной полярностью."""
        results = []
        
        for (src, dst, r), syn in self._synapses.items():
            if r == rel and syn.polarity == polarity:
                if src == entity_id or dst == entity_id:
                    results.append((src, dst))
        
        return results
    
    def negate(self, src: int, dst: int, rel: str):
        """Инвертировать полярность синапса."""
        key = (src, dst, rel)
        if key in self._synapses:
            syn = self._synapses[key]
            syn.polarity = Polarity(-syn.polarity)
    
    def all_synapses(self) -> List[SynapsePolarity]:
        """Все синапсы."""
        return list(self._synapses.values())


class NegationResolver:
    """Разрешатель отрицаний для вопросов."""
    
    def __init__(self, detector: NegationDetector = None):
        self.detector = detector or NegationDetector()
    
    def resolve_question(self, question: str) -> Tuple[bool, List[str]]:
        """Определить, есть ли отрицание в вопросе.
        
        Возвращает (has_negation, negation_scope).
        """
        tokens = question.split()
        neg_ctx = self.detector.detect(tokens)
        
        if neg_ctx:
            return True, neg_ctx.scope
        
        return False, []
    
    def apply_negation(self, answer: str, has_negation: bool) -> str:
        """Применить отрицание к ответу."""
        if not has_negation:
            return answer
        
        # Простое отрицание: добавляем «не» в начало
        if answer.startswith(("Это", "Он", "Она", "Оно", "Они")):
            return "Не " + answer.lower()
        
        return answer


# Глобальные экземпляры
_DETECTOR: Optional[NegationDetector] = None
_RESOLVER: Optional[NegationResolver] = None
_POLARITY_STORE: Optional[PolarityStore] = None


def get_detector() -> NegationDetector:
    """Получить детектор отрицаний."""
    global _DETECTOR
    if _DETECTOR is None:
        _DETECTOR = NegationDetector()
    return _DETECTOR


def get_resolver() -> NegationResolver:
    """Получить разрешатель отрицаний."""
    global _RESOLVER
    if _RESOLVER is None:
        _RESOLVER = NegationResolver()
    return _RESOLVER


def get_polarity_store() -> PolarityStore:
    """Получить хранилище полярности."""
    global _POLARITY_STORE
    if _POLARITY_STORE is None:
        _POLARITY_STORE = PolarityStore()
    return _POLARITY_STORE


def has_negation(text: str) -> bool:
    """Проверить, есть ли отрицание в тексте."""
    resolver = get_resolver()
    has_neg, _ = resolver.resolve_question(text)
    return has_neg


def detect_negation(text: str) -> Optional[NegationContext]:
    """Обнаружить отрицание в тексте."""
    detector = get_detector()
    tokens = text.split()
    return detector.detect(tokens)
