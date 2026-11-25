#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
КОДЕК: мост между ЯЗЫКОВЫМ слоем (lang/) и ЯДРОМ (engine/ir).

Задача: превратить слово (лемму) в ID сущности и обратно.
Ядро НЕ знает слов — только числа. Кодек — единственное место, где
слово живёт и превращается в ID на границе.

Кодек опирается на string-pool бинарника .amnda (через Graph), но
может также работать с явным словарём «лемма -> ID», который задаётся
в экспериментальной JSON-базе.

Языковая думалка (lang/ru/parser.py) отдаёт РОЛЕВОЙ КАРКАС со словами
(предлоги/местоимения). Кодек превращает леммы каркаса в ID -> Event.
"""
from typing import Dict, Optional

from engine.ir import Event, REL, LAYER


class Codec:
    """Слово <-> ID. Наполняется из JSON-базы или из string-pool графа."""

    def __init__(self):
        self.lemma_to_id: Dict[str, int] = {}
        self.id_to_lemma: Dict[int, str] = {}

    # ── наполнение ──────────────────────────────────────────────────────
    def add(self, lemma: str, eid: int):
        self.lemma_to_id[lemma.strip().lower()] = int(eid)
        self.id_to_lemma.setdefault(int(eid), lemma)

    def load_from_json(self, data: Dict):
        """Лемма -> ID из блока entities экспериментальной JSON-базы."""
        ents = data.get("entities", {})
        if isinstance(ents, dict):
            for lem, meta in ents.items():
                if isinstance(meta, dict) and "id" in meta:
                    self.add(lem, meta["id"])

    def load_from_graph_pool(self, graph, ordered_lemmas):
        """ID -> лемма из string-pool бинарника (если порядок известен)."""
        pass  # реализация зависит от того, как pool связывается с ID

    # ── преобразования ──────────────────────────────────────────────────
    def id_of(self, lemma: str) -> Optional[int]:
        return self.lemma_to_id.get(lemma.strip().lower())

    def lemma_of(self, eid: int) -> Optional[str]:
        return self.id_to_lemma.get(int(eid))

    def lemma(self, token_id: int) -> str:
        """Безопасная лемма для отладки/говорилки; ID, если нет слова."""
        return self.id_to_lemma.get(int(token_id), f"#{token_id}")

    # ── текст каркаса -> события ядра ───────────────────────────────────
    def events_from_frames(self, frames) -> list:
        """
        Превращает список ролевых каркасов (от lang/ru/parser) в события ядра.
        Каждый каркас: {predicate, subject?, object?, cause?, place?, ...}.
        Слова -> ID через кодек; если слово неизвестно, событие пропускается
        (ложная связь хуже отсутствующей).
        """
        events = []
        for fr in frames:
            subj = self.id_of(fr.get("subject", ""))
            pred = self.id_of(fr.get("predicate", ""))
            if subj is None or pred is None:
                continue  # незнакомые слова — не строим ложное событие
            obj_meta = fr.get("object")
            obj = None
            if isinstance(obj_meta, dict):
                obj = self.id_of(obj_meta.get("lemma", ""))
            elif isinstance(obj_meta, str):
                obj = self.id_of(obj_meta)
            ev = Event(subject=subj, action=pred,
                       obj=obj or 0, negated=False,
                       evidence_ru=str(fr))
            events.append(ev)
        return events

    def __repr__(self):
        return f"<Codec {len(self.lemma_to_id)} words>"