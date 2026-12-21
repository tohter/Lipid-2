#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IR (Промежуточное Представление) ядра Amanda.
Ядро оперирует ТОЛЬКО числами. Никаких строк, никаких эмбеддингов, никакого SDR.

Сущность — целочисленный ID (uint32).
Связь (синапс) — числовой тип + вес + слой.
Язык — только на краях через кодек (lang/). Здесь его нет.

Типы отношений наследуют идею Lip1 (json_to_graph.py), но расширены
под эмоции/доверие/предательство КАК ТИПЫ СИНАПСОВ (а не отдельные модули).
"""

# ── Числовые опкоды отношений (синапсов) ──────────────────────────────
REL = {
    "IS_A":          0x01,   # «кошка ЯВЛЯЕТСЯ животным» (иерархия)
    "CAUSES":        0x02,   # «действие ВЫЗЫВАЕТ следствие»
    "PREVENTS":      0x03,   # «действие ПРЕДОТВРАЩАЕТ»
    "TRANSFORMS_TO": 0x04,
    "INCREASES":     0x05,   # «увеличивает регистр» (гнев, доверие)
    "DECREASES":     0x06,   # «уменьшает регистр»
    "REQUIRES":      0x07,
    "ACTIVATES":     0x08,   # активирует регистр/ящик из базы

    # Эмоции и социальные отношения — КАК ТИПЫ СИНАПСОВ.
    # Не «модуль эмоций», а числовые связи между сущностями.
    "REL_CLOSENESS": 0x10,   # близость (дружить, ужиться)
    "REL_DOMINANCE": 0x11,   # доминантность (сильнее, старше)
    "REL_TRUST":     0x12,   # доверие (поделился тайной -> доверие)
    "REL_BETRAYAL":  0x13,   # предательство (раскрыл тайну -> предательство)
    "REL_FEAR":      0x14,   # страх
    "REL_AGGRESSION":0x15,   # агрессия / ярость
    "REL_LOVE":      0x16,   # любовь / симпатия
    "REL_HUNGER":    0x17,   # голод / потребность
    "REL_CAN_DO":    0x18,   # способность/умение (Хищник умеет сожрать)

    # Структурные/пространственные отношения (0x20+). Содержимое -> место.
    "HAS_PART":      0x20,   # X ИМЕЕТ ЧАСТЬ Y (целое-часть)
    "MADE_FROM":     0x21,   # X СДЕЛАН ИЗ Y
    "LOCATED_IN":    0x22,   # содержимое расположено в месте (inverse CONTAINS)
    "DEPENDS_ON":    0x23,   # X ЗАВИСИТ ОТ Y
    "HAS_PROPERTY":  0x24,   # X ИМЕЕТ СВОЙСТВО Y
    "SYNONYM":       0x25,   # X = Y (то же понятие)
    "RELATED":       0x26,   # X СВЯЗАН С Y (участие, обстановка)
    "OBJECT_OF":     0x27,   # действие -> объект (учитель/думалка)
    "MENTIONS":      0x28,   # источник упоминает понятие (Вики/словарь)
    "DOMAIN":        0x29,   # понятие -> предметная область (RuWordNet)
}

# Знаковый бит «из рассказа»: если он стоит в коде отношения синапса,
# синапс родился ДИНАМИЧЕСКИ в симуляторе из событий рассказа, а не из базы.
# Рассказ имеет приоритет над базой (ромашка может разговаривать в рассказе).
STORY_MARK = 0x8000

# Обратный поиск: числовой код -> имя (для отладки и говорилки).
REL_BY_CODE = {v: k for k, v in REL.items()}

# ── Слои (слой_байт в синапсе) ────────────────────────────────────────
LAYER = {"KINETIC": 0, "METABOLIC": 1, "SEMIOTIC": 2}
LAYER_BY_CODE = {v: k for k, v in LAYER.items()}

# ── Магический заголовок бинарного файла Amanda ───────────────────────
MAGIC = b"AMDA"


class Entity:
    """Сущность ядра: только ID и набор синапсов (числовых связей)."""
    __slots__ = ("id", "synapses")

    def __init__(self, eid: int):
        self.id = int(eid)
        self.synapses = []   # [(target_id:int, rel_code:int, layer:int, weight:int)]

    def add_synapse(self, target: int, rel: str, layer: str = "KINETIC",
                    weight: int = 100):
        """Добавить синапс по имени отношения (переводится в числовой код)."""
        if rel not in REL:
            raise KeyError(f"неизвестный тип отношения: {rel!r}")
        self.synapses.append((int(target), REL[rel], LAYER[layer], int(weight) & 0xFF))

    def __repr__(self):
        syn = ",".join(
            f"{tgt}:{REL_BY_CODE.get(rel, hex(rel))}:{w}"
            for tgt, rel, layer, w in self.synapses
        )
        return f"<Entity#{self.id} [{syn}]>"


class Event:
    """
    Событие извне (из текста через кодек). Уже в числовом виде:
    субъект-ID, действие-ID, объект-ID (0 = нет), флаг отрицания.
    """
    __slots__ = ("subject", "action", "obj", "negated", "layer", "evidence_ru")

    def __init__(self, subject: int, action: int, obj: int = 0,
                 negated: bool = False, layer: str = "KINETIC", evidence_ru: str = ""):
        self.subject = int(subject)
        self.action = int(action)
        self.obj = int(obj)
        self.negated = bool(negated)
        self.layer = layer
        self.evidence_ru = evidence_ru   # только для отладки/ответа, не для логики

    def __repr__(self):
        neg = "¬" if self.negated else ""
        return f"<Event {self.subject} -{neg}{self.action}-> {self.obj}>"