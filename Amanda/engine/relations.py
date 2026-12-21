#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
РЕЕСТР ОТНОШЕНИЙ (Relations Registry)

Централизованный реестр всех типов отношений в Amanda.
Каждое отношение имеет:
  - числовой ID (для ядра)
  - имя (для логов и отладки)
  - обратное отношение (для двунаправленного поиска)
  - транзитивность (можно ли следовать цепочкам)
  - знак влияния (+1, -1, 0) для INCREASES/DECREASES

Никаких слов предметной области — только отношения и правила.
"""
from dataclasses import dataclass
from typing import Dict, Optional, Set, List, Tuple


@dataclass(frozen=True)
class Relation:
    """Описание отношения в реестре."""
    id: int
    name: str
    inverse: Optional[str] = None      # имя обратного отношения
    transitive: bool = False            # транзитивно ли (A->B->C => A->C)
    sign: int = 0                      # знак влияния: +1, -1, 0
    description: str = ""               # для документации


class RelationsRegistry:
    """Реестр отношений. Единственный источник правды о типах связей."""
    
    def __init__(self):
        self._by_id: Dict[int, Relation] = {}
        self._by_name: Dict[str, Relation] = {}
        self._aliases: Dict[str, str] = {}
        self._register_defaults()

    def add_alias(self, alias: str, name: str) -> None:
        """Дать отношению второе имя (алиас), не создавая нового ID.

        Нужно, например, для `CAN_DO` → `REL_CAN_DO`: эталоны и внешние
        словари называют одно и то же отношение по-разному.
        """
        if name not in self._by_name:
            raise ValueError(f"Нет отношения {name!r} для алиаса {alias!r}")
        self._aliases[alias] = name
    
    def _register_defaults(self):
        """Зарегистрировать отношения по умолчанию (из ir.py + новые)."""
        # Базовые отношения (числовые ID совпадают с ir.py)
        self._add(Relation(0x01, "IS_A", inverse="IS_A_INVERSE", 
                           transitive=True, sign=0,
                           description="иерархия: X ЯВЛЯЕТСЯ Y"))
        self._add(Relation(0x02, "CAUSES", inverse="CAUSED_BY",
                           transitive=False, sign=+1,
                           description="каузальность: X ВЫЗЫВАЕТ Y"))
        self._add(Relation(0x03, "PREVENTS", inverse="PREVENTED_BY",
                           transitive=False, sign=-1,
                           description="предотвращение: X ПРЕДОТВРАЩАЕТ Y"))
        self._add(Relation(0x04, "TRANSFORMS_TO", inverse="TRANSFORMED_FROM",
                           transitive=True, sign=0,
                           description="превращение: X ПРЕВРАЩАЕТСЯ В Y"))
        self._add(Relation(0x05, "INCREASES", inverse="INCREASED_BY",
                           transitive=False, sign=+1,
                           description="увеличение: X УВЕЛИЧИВАЕТ Y"))
        self._add(Relation(0x06, "DECREASES", inverse="DECREASED_BY",
                           transitive=False, sign=-1,
                           description="уменьшение: X УМЕНЬШАЕТ Y"))
        self._add(Relation(0x07, "REQUIRES", inverse="REQUIRED_BY",
                           transitive=False, sign=0,
                           description="требование: X ТРЕБУЕТ Y"))
        self._add(Relation(0x08, "ACTIVATES", inverse="ACTIVATED_BY",
                           transitive=False, sign=0,
                           description="активация: X АКТИВИРУЕТ Y"))
        
        # Эмоции и социальные отношения
        self._add(Relation(0x10, "REL_CLOSENESS", inverse="REL_CLOSENESS_INV",
                           transitive=False, sign=+1,
                           description="близость"))
        self._add(Relation(0x11, "REL_DOMINANCE", inverse="REL_DOMINANCE_INV",
                           transitive=False, sign=0,
                           description="доминантность"))
        self._add(Relation(0x12, "REL_TRUST", inverse="REL_TRUST_INV",
                           transitive=False, sign=+1,
                           description="доверие"))
        self._add(Relation(0x13, "REL_BETRAYAL", inverse="REL_BETRAYAL_INV",
                           transitive=False, sign=-1,
                           description="предательство"))
        self._add(Relation(0x14, "REL_FEAR", inverse="REL_FEAR_INV",
                           transitive=False, sign=-1,
                           description="страх"))
        self._add(Relation(0x15, "REL_AGGRESSION", inverse="REL_AGGRESSION_INV",
                           transitive=False, sign=-1,
                           description="агрессия"))
        self._add(Relation(0x16, "REL_LOVE", inverse="REL_LOVE_INV",
                           transitive=False, sign=+1,
                           description="любовь"))
        self._add(Relation(0x17, "REL_HUNGER", inverse="REL_HUNGER_INV",
                           transitive=False, sign=0,
                           description="голод"))
        self._add(Relation(0x18, "REL_CAN_DO", inverse="REL_CAN_DO_INV",
                           transitive=False, sign=0,
                           description="способность"))
        
        # НОВЫЕ отношения (Фаза 2 задания)
        self._add(Relation(0x20, "HAS_PART", inverse="PART_OF",
                           transitive=False, sign=0,
                           description="целое-часть: X ИМЕЕТ ЧАСТЬ Y"))
        self._add(Relation(0x21, "MADE_FROM", inverse="MADE_INTO",
                           transitive=False, sign=0,
                           description="материал: X СДЕЛАН ИЗ Y"))
        self._add(Relation(0x22, "LOCATED_IN", inverse="CONTAINS",
                           transitive=False, sign=0,
                           description="локация: X НАХОДИТСЯ В Y"))
        self._add(Relation(0x23, "DEPENDS_ON", inverse="DEPENDS_ON_INV",
                           transitive=False, sign=0,
                           description="зависимость: X ЗАВИСИТ ОТ Y"))
        self._add(Relation(0x24, "HAS_PROPERTY", inverse="PROPERTY_OF",
                           transitive=False, sign=0,
                           description="свойство: X ИМЕЕТ СВОЙСТВО Y"))
        self._add(Relation(0x25, "SYNONYM", inverse="SYNONYM_INV",
                           transitive=True, sign=0,
                           description="синоним: X = Y (то же понятие)"))
        self._add(Relation(0x26, "RELATED", inverse="RELATED_INV",
                           transitive=False, sign=0,
                           description="соседство: X СВЯЗАН С Y (участие, обстановка)"))
        # Рёбра, которые учитель уже писал, а реестр не знал (§27 п.3):
        # думалка читала их строками; теперь единый реестр.
        self._add(Relation(0x27, "OBJECT_OF", inverse="OBJECT_OF_INV",
                           transitive=False, sign=0,
                           description="действие -> его объект: остановиться OBJECT_OF красный"))
        self._add(Relation(0x28, "MENTIONS", inverse="MENTIONED_BY",
                           transitive=False, sign=0,
                           description="источник упоминает понятие (Википедия/словарь)"))
        self._add(Relation(0x29, "DOMAIN", inverse="DOMAIN_OF",
                           transitive=False, sign=0,
                           description="понятие -> предметная область (RuWordNet domain)"))

        # Алиасы: короткие имена внешних эталонов на те же отношения.
        self.add_alias("CAN_DO", "REL_CAN_DO")
    
    def _add(self, rel: Relation):
        """Добавить отношение в реестр."""
        if rel.id in self._by_id:
            raise ValueError(f"ID {rel.id:#x} уже занят: {self._by_id[rel.id].name}")
        if rel.name in self._by_name:
            raise ValueError(f"Имя {rel.name!r} уже занято")
        self._by_id[rel.id] = rel
        self._by_name[rel.name] = rel
    
    def get_by_id(self, rel_id: int) -> Optional[Relation]:
        """Получить отношение по числовому ID."""
        return self._by_id.get(rel_id)
    
    def get_by_name(self, name: str) -> Optional[Relation]:
        """Получить отношение по имени (с учётом алиасов)."""
        rel = self._by_name.get(name)
        if rel is None and name in self._aliases:
            rel = self._by_name.get(self._aliases[name])
        return rel
    
    def get_id(self, name: str) -> Optional[int]:
        """Получить числовой ID по имени (с учётом алиасов)."""
        rel = self.get_by_name(name)
        return rel.id if rel else None
    
    def get_name(self, rel_id: int) -> Optional[str]:
        """Получить имя по числовому ID."""
        rel = self._by_id.get(rel_id)
        return rel.name if rel else None
    
    def all_relations(self) -> List[Relation]:
        """Все зарегистрированные отношения."""
        return list(self._by_id.values())
    
    def all_names(self) -> List[str]:
        """Все имена отношений."""
        return list(self._by_name.keys())
    
    def all_ids(self) -> List[int]:
        """Все числовые ID отношений."""
        return list(self._by_id.keys())
    
    def inverse_of(self, name: str) -> Optional[str]:
        """Имя обратного отношения."""
        rel = self._by_name.get(name)
        return rel.inverse if rel else None
    
    def is_transitive(self, name: str) -> bool:
        """Транзитивно ли отношение."""
        rel = self._by_name.get(name)
        return rel.transitive if rel else False
    
    def sign_of(self, name: str) -> int:
        """Знак влияния отношения (+1, -1, 0)."""
        rel = self._by_name.get(name)
        return rel.sign if rel else 0


# Глобальный экземпляр реестра
REGISTRY = RelationsRegistry()


# ── Правила вывода над отношениями ──────────────────────────────────────

def multiply_signs(sign1: int, sign2: int) -> int:
    """Перемножить знаки двух отношений (для цепочек влияния).
    
    Правила:
      + * + = +  (увеличение после увеличения = увеличение)
      + * - = -  (увеличение после уменьшения = уменьшение)
      - * - = +  (уменьшение после уменьшения = увеличение)
      0 * X = 0  (нейтральное отношение гасит цепочку)
    """
    if sign1 == 0 or sign2 == 0:
        return 0
    return sign1 * sign2


def can_traverse(rel_name: str, registry: RelationsRegistry = REGISTRY) -> bool:
    """Можно ли следовать через это отношение в цепочках."""
    return registry.is_transitive(rel_name)


def get_inverse_name(rel_name: str, registry: RelationsRegistry = REGISTRY) -> Optional[str]:
    """Имя обратного отношения."""
    return registry.inverse_of(rel_name)


def get_sign(rel_name: str, registry: RelationsRegistry = REGISTRY) -> int:
    """Знак влияния отношения."""
    return registry.sign_of(rel_name)


# ── Экспорт для совместимости с ir.py ─────────────────────────────────

def get_rel_dict() -> Dict[str, int]:
    """Словарь имя -> ID для всех отношений (как REL в ir.py)."""
    return {rel.name: rel.id for rel in REGISTRY.all_relations()}


def get_rel_by_code() -> Dict[int, str]:
    """Словарь ID -> имя для всех отношений (как REL_BY_CODE в ir.py)."""
    return {rel.id: rel.name for rel in REGISTRY.all_relations()}


# ── МОДАЛЬНОСТЬ РЕБРА (два бита) ────────────────────────────────────────
# Модальность — НЕ тип отношения, а свойство ребра. Поэтому она
# ортогональна реестру выше и НЕ увеличивает число отношений.
#
# Раскладка:
#   биты  значение        смысл
#   00    must            утверждено (ЗНАЧЕНИЕ ПО УМОЛЧАНИЮ — 0)
#   01    may             возможно («может», «иногда», «бывает»)
#   10    probably_not     обычно не («обычно не», «редко»)
#   11    not             отрицано («никогда не»)
#
# Биты 00 = 0 означает: отсутствие поля модальности читается как must.
# Старые базы и все существующие рёбра совместимы без миграции.
MOD_MUST = 0b00
MOD_MAY = 0b01
MOD_PROBABLY_NOT = 0b10
MOD_NOT = 0b11

MODALITY_BITS = {
    "must": MOD_MUST,
    "may": MOD_MAY,
    "probably_not": MOD_PROBABLY_NOT,
    "not": MOD_NOT,
}
MODALITY_NAMES = {v: k for k, v in MODALITY_BITS.items()}

MODALITY_MASK = 0b11


def modality_code(name: str) -> int:
    """Имя модальности -> два бита. Пустое/неизвестное -> must (0)."""
    return MODALITY_BITS.get((name or "").strip(), MOD_MUST)


def modality_name(code: int) -> str:
    """Два бита -> имя модальности."""
    return MODALITY_NAMES.get(int(code) & MODALITY_MASK, "must")


def is_asserted(name_or_code) -> bool:
    """Утверждено ли ребро безусловно (must)."""
    if isinstance(name_or_code, str):
        return modality_code(name_or_code) == MOD_MUST
    return (int(name_or_code) & MODALITY_MASK) == MOD_MUST


def is_negative(name_or_code) -> bool:
    """Отрицательное ли ребро (not или probably_not)."""
    if isinstance(name_or_code, str):
        return modality_code(name_or_code) & 0b10 != 0
    return (int(name_or_code) & 0b10) != 0


def is_possible(name_or_code) -> bool:
    """Ребро допускает существование (must или may), т.е. не отрицание."""
    return not is_negative(name_or_code)


def hedge_word(name_or_code) -> str:
    """Русское слово-оговорка для озвучки ответа (пусто для must).

    Принимает имя модальности или её два бита.
    """
    if isinstance(name_or_code, str):
        name = name_or_code.strip() or "must"
        if name not in MODALITY_BITS:
            name = "must"
    else:
        name = modality_name(int(name_or_code))
    return {
        "must": "",
        "may": "может",
        "probably_not": "обычно не",
        "not": "не",
    }[name]
