"""
brain/synapses.py — теневой слой СИНАПТИЧЕСКИХ дуг (подход босса).

Зачем
-----
Хозяин хочет, чтобы воздействие на объект работало как нервный синапс:
событие (сочетание слов) активирует дугу и меняет социальную переменную.
«Рассказать секрет» -> доверие ВВЕРХ (возбуждающий синапс), «разболтать
секрет» -> доверие ВНИЗ (подавляющий синапс). Секрет — посредник, от
которого зависит знак.

Решение владельца (он выбрал подход босса): синапсы живут в ОТДЕЛЬНОЙ
таблице данных data/social/synapses.csv, НЕ в карточках сущностей и НЕ в
карточках глаголов. Карточки описывают понятия, синапсы — закономерности
воздействия. Знак задаёт сам синапс, а не слово и не объект.

Ключевое свойство текущей реализации — ТЕНЕВОЙ РЕЖИМ (план босса):
новый механизм ЧИТАЕТ события и дуги, но НЕ меняет основной ответ и НЕ
меняет состояние мира. Он лишь возвращает список дельт («какие дуги
совпали и какие переменные/в какую сторону изменили бы»). Основная
соц-цепочка «почему» продолжает работать по-старому, пока не доказан
паритет на тестах. Так не ломаются запертые контракты.

Ядро (парсер, схемы, граф, core.morph) НЕ трогается. Модуль — тонкая
прослойка, читается только social_sim.py (и тестами).
"""
from __future__ import annotations

import csv
import os
from typing import Dict, List, Optional

# Путь к данным: этот модуль лежит в brain/, данные — в data/social/.
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SYNAPSES_FILE = os.path.join(_ROOT, "data", "social", "synapses.csv")
_LEX_FILE = os.path.join(_ROOT, "data", "social", "verb_classification.csv")

# Закрытый реестр переменных (босс: чтобы учитель не выдумывал переменные
# произвольно). На этой стадии минимум: trust, closeness, expectation.
# Эмоции остаются в emotions.py и в реестр синапсов НЕ входят.
VARIABLE_REGISTRY: Dict[str, Dict[str, str]] = {
    "trust": {
        "scope": "directed_pair",
        "scale": "ordinal",
        "default": "0",
        "description": "A доверяет B (направленно)",
    },
    "closeness": {
        "scope": "directed_pair",
        "scale": "ordinal",
        "default": "0",
        "description": "Степень эмоциональной связи между агентами",
    },
    "expectation": {
        "scope": "directed_pair_with_theme",
        "scale": "boolean/state",
        "default": "none",
        "description": "Ожидание одного агента к другому по теме",
    },
}


class Synapse:
    """Дуга-синапс из таблицы данных."""

    __slots__ = ("synapse_id", "domain", "trigger_class",
                 "required_conditions", "optional_conditions",
                 "effect_variable", "effect_scope", "delta", "weight",
                 "status", "source", "confidence", "note")

    def __init__(self, row: Dict[str, str]) -> None:
        self.synapse_id = (row.get("synapse_id") or "").strip()
        self.domain = (row.get("domain") or "").strip()
        self.trigger_class = (row.get("trigger_class") or "").strip()
        self.required_conditions = _parse_cond((row.get("required_conditions")
                                                or "").strip())
        self.optional_conditions = _parse_cond((row.get("optional_conditions")
                                                or "").strip())
        self.effect_variable = (row.get("effect_variable") or "").strip()
        self.effect_scope = (row.get("effect_scope") or "").strip()
        self.delta = (row.get("delta") or "").strip()
        self.weight = _to_int(row.get("weight"))
        self.status = (row.get("status") or "").strip()
        self.source = (row.get("source") or "").strip()
        self.confidence = _to_float(row.get("confidence"))
        self.note = (row.get("note") or "").strip()


def _parse_cond(cond_str: str) -> Dict[str, str]:
    """Разбирает 'k=v;k2=v2' в dict. Пустая строка -> {} (безусловный)."""
    conds: Dict[str, str] = {}
    for part in cond_str.split(";"):
        part = part.strip()
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=", 1)
            conds[k.strip()] = v.strip()
        else:
            conds[part.strip()] = "true"
    return conds


def _to_int(raw: str) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 0


def _to_float(raw: str) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def _load_synapses() -> List[Synapse]:
    """Читает таблицу дуг. Нет файла — пустой список (теневой слой молчит)."""
    out: List[Synapse] = []
    try:
        with open(_SYNAPSES_FILE, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row.get("synapse_id"):
                    out.append(Synapse(row))
    except FileNotFoundError:
        pass
    return out


def _load_lemma_classes() -> Dict[str, List[str]]:
    """lemma -> список class_id из verb_classification.csv.

    Нужен, чтобы по лемме действия события определить триггер-класс дуги
    (trust_act/betrayal_act/aggression_act). Код не хранит перечней лемм.
    """
    out: Dict[str, List[str]] = {}
    try:
        with open(_LEX_FILE, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                lem = (row.get("lemma") or "").strip()
                cls = (row.get("class_id") or "").strip()
                if lem and cls:
                    out.setdefault(lem, []).append(cls)
    except FileNotFoundError:
        pass
    return out


_SYNAPSES = _load_synapses()
_LEMMA_CLASSES = _load_lemma_classes()


def registry_variables() -> Dict[str, Dict[str, str]]:
    """Закрытый реестр переменных (провенанс: не выдумывать новые)."""
    return {k: dict(v) for k, v in VARIABLE_REGISTRY.items()}


def all_synapses() -> List[Synapse]:
    """Все дуги из данных (для обзора и тестов)."""
    return list(_SYNAPSES)


def active_synapses() -> List[Synapse]:
    """Дуги со статусом active (только они могут активироваться)."""
    return [s for s in _SYNAPSES if s.status == "active"]


def classes_of_lemma(lemma: str) -> List[str]:
    """Классы действия леммы из данных (пусто — класса нет)."""
    return list(_LEMMA_CLASSES.get((lemma or "").strip(), []))


def _state_has(chain_state: Optional[Dict], key: str) -> bool:
    """Есть ли непустое значение в состоянии цепочки (для условий)."""
    if not chain_state:
        return False
    v = chain_state.get(key)
    if isinstance(v, (list, set, tuple)):
        return bool(v)
    return bool(v)


def evaluate_shadow(world: Dict, subject: str, action: str,
                    chain_state: Optional[Dict] = None) -> List[Dict]:
    """ТЕНЕВОЙ режим (план босса): читает, но НЕ меняет состояние.

    Сопоставляет событие (лемма действия) с дугами. Если действие события
    имеет класс, совпавший с trigger_class дуги, И выполнены required_conditions
    дуги из состояния цепочки — возвращает запись о дельте. Запись несёт
    провенанс (id дуги, source, confidence, note). Ничего в world не пишет.

    Цель — показать, ЧТО синаптическая модель предложила бы изменить, не
    трогая основной ответ соц-цепочки и не ломая запертые тесты.
    """
    from brain.verb_entails import verbs_match

    results: List[Dict] = []
    lemma = (action or "").strip().lower()
    # классы действия из данных (лемма события может отличаться от вопроса)
    classes = set(classes_of_lemma(lemma))
    # Сопоставляем дуги по классу действия события.
    for syn in active_synapses():
        if syn.trigger_class not in classes:
            continue
        # Проверяем required_conditions из состояния цепочки.
        if not _conditions_met(syn.required_conditions, chain_state, world):
            continue
        results.append({
            "synapse_id": syn.synapse_id,
            "domain": syn.domain,
            "trigger_class": syn.trigger_class,
            "event_lemma": lemma,
            "effect_variable": syn.effect_variable,
            "effect_scope": syn.effect_scope,
            "delta": syn.delta,
            "weight": syn.weight,
            "status": syn.status,
            "source": syn.source,
            "confidence": syn.confidence,
            "note": syn.note,
            "optional_met": _conditions_met(syn.optional_conditions,
                                            chain_state, world),
            "shadow": True,
        })
    return results


def _conditions_met(conditions: Dict[str, str],
                    chain_state: Optional[Dict],
                    world: Dict) -> bool:
    """Выполнены ли условия дуги из состояния цепочки социального слоя.

    Теневой слой не тащит в себя лексикон (граница), поэтому требуемые
    признаки (секрет, ожидание, публичность) социальный слой уже собрал
    в chain_state как булевы флаги: secret_hit / expectation / betray_public.
    Пустой набор условий — безусловный триггер по классу действия.
    Нет данных — условие НЕ выполнено (честный отказ, не выдумка).
    """
    if not conditions:
        return True  # безусловный триггер по классу действия
    for key, val in conditions.items():
        if key == "theme":
            if not _state_has(chain_state, "secret_hit"):
                return False
        elif key == "expectation":
            if not _state_has(chain_state, "expectation"):
                return False
        elif key == "direction":
            if val == "public" and not _state_has(chain_state, "betray_public"):
                return False
    return True