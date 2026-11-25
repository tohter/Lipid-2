#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ДУМАЛКА Amanda: состояние мира, меняющееся по тикам от событий.

Это НЕ «модуль эмоций» и НЕ «социальный симулятор» — это переменные-массивы
состояния, которые живут в ядре и меняются по событиям.

Состояние:
  mood[entity_id]       -> {good:int, bad:int}   (0..255, старт 0)
  trust[]               -> направленная карточка доверия:
                           {who, whom, about, strength}   (strength 0..255)
  relations[]           -> {entity, closeness, expectation, reality}

Движок видит события (уже в ID через кодек), знает семантические классы
(одушевлённость, глаголы общения, key-box «доверие») и по тикам обновляет
переменные. Тик = один шаг обработки события.
"""
from typing import Dict, List, Optional

from .ir import Event


# ── семантические знания думалки (приходят из данных/кодека, не захардкожены) ──
class ConceptMeta:
    """Атрибуты концептов, нужные думалке. Наполняются из JSON-базы."""
    def __init__(self):
        self.animated: set = set()          # ID одушевлённых сущностей
        self.comm_verbs: set = set()        # ID глаголов общения
        self.trust_boxes: Dict[int, str] = {}  # ID слова -> поле key-box ("доверие")
        self.labels: Dict[int, str] = {}    # ID -> лемма (для отладки/ответа)

    def add_entity(self, eid: int, lemma: str, animated: bool = False,
                   key_box: Optional[str] = None):
        self.labels[eid] = lemma
        if animated:
            self.animated.add(eid)
        if key_box:
            self.trust_boxes[eid] = key_box

    def add_comm_verb(self, eid: int, lemma: str):
        self.comm_verbs.add(eid)
        self.labels[eid] = lemma

    def label(self, eid: int) -> str:
        return self.labels.get(eid, f"#{eid}")


class MoodState:
    """Переменная настроения: {good, bad} на сущность."""
    def __init__(self):
        self.data: Dict[int, Dict[str, int]] = {}

    def ensure(self, eid: int):
        if eid not in self.data:
            self.data[eid] = {"good": 0, "bad": 0}
        return self.data[eid]

    def add_good(self, eid: int, amount: int):
        m = self.ensure(eid)
        m["good"] = max(0, min(255, m["good"] + amount))
        return m["good"]

    def add_bad(self, eid: int, amount: int):
        m = self.ensure(eid)
        m["bad"] = max(0, min(255, m["bad"] + amount))
        return m["bad"]

    def __repr__(self):
        return f"<Mood {self.data}>"


class TrustState:
    """Переменная доверия: направленные карточки {who, whom, about, strength}."""
    def __init__(self):
        self.cards: List[dict] = []

    def set(self, who: int, whom: int, about: Optional[int], strength: int):
        self.cards.append({"who": who, "whom": whom,
                           "about": about, "strength": strength})

    def __repr__(self):
        return f"<Trust {self.cards}>"


class RelationsState:
    """Переменная relations: {entity, closeness, expectation, reality}.

    closeness — степень близости (0..255). Эмоции ЗАВИСЯТ от близости:
    близкий друг обидит сильнее, чем чужой."""
    def __init__(self):
        self.items: List[dict] = []

    def __repr__(self):
        return f"<Relations {self.items}>"


class Think:
    """Думалка: ведёт состояние мира по тикам от событий."""

    def __init__(self, meta: ConceptMeta):
        self.meta = meta
        self.mood = MoodState()
        self.trust = TrustState()
        self.relations = RelationsState()
        self.tick = 0

    # ── главный вход: прогнать список событий по тикам ──────────────────
    def run(self, events: List[Event]) -> None:
        for ev in events:
            self.tick += 1
            self._apply(ev)

    # ── применение одного события ───────────────────────────────────────
    def _apply(self, ev: Event) -> None:
        subj, act, obj = ev.subject, ev.action, ev.obj

        # ── два одушевлённых живут вместе -> хорошее настроение 50 ──────
        # обнаруживаем событие «жить вместе» (глагол жить/дружить между
        # двумя одушевлёнными). В простой модели: акт с жить между animated.
        if subj in self.meta.animated and obj in self.meta.animated:
            if act in self.meta.comm_verbs or self._is_living_together(act):
                # дружно живут -> relations + хорошее настроение 50
                self.mood.add_good(subj, 50)
                self.mood.add_good(obj, 50)
                self.relations.items.append({
                    "entity": subj,
                    "closeness": 50,      # степень близости (0..255)
                    "expectation": None,
                    "reality": None,
                })

        # ── глагол общения «поделиться/рассказать» ───────────────────────
        if act in self.meta.comm_verbs and subj in self.meta.animated:
            # подобные действия повышают настроение:
            #  кошка +50 (50->100), канарейка +100 (50->150) — доверие приятнее
            self.mood.add_good(subj, 50)
            if obj and obj in self.meta.animated:
                self.mood.add_good(obj, 100)

            # ── слово с key-box «доверие» открывает карточку доверия ────
            about = self._find_trust_about(ev)
            if about is not None:
                self.trust.set(who=subj, whom=obj, about=about, strength=160)
                # поделиться секретом -> доверие 160
                self.mood.add_good(subj, 50)  # доверие тоже радует

        # ── просьба «не рассказывать» -> ожидание неразглашения ──────────
        if ev.negated and act in self.meta.comm_verbs:
            for r in self.relations.items:
                if r["entity"] == subj and r["expectation"] is None:
                    r["expectation"] = {"keep_secret": True, "about": about}

    def _is_living_together(self, act: int) -> bool:
        """Глагол совместного проживания. Идёт из данных/кодека."""
        lem = self.meta.label(act)
        return lem in ("жить", "дружить", "ужиться", "жить_вместе")

    def _find_trust_about(self, ev: Event) -> Optional[int]:
        """Предмет доверия: слово с key-box «доверие» в объекте события."""
        if ev.obj and ev.obj in self.meta.trust_boxes:
            return ev.obj
        return None

    # ── итог для отчёта ─────────────────────────────────────────────────
    def report(self) -> dict:
        return {
            "mood": self.mood.data,
            "trust": self.trust.cards,
            "relations": self.relations.items,
            "ticks": self.tick,
        }