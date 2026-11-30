#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AMANDA-УЧИТЕЛЬ (Канал 2: Википедия).

Переделка зрелого teacher_wiki (Lipid-2) под формат базы Amanda.
Использует тот же парсер Википедии (определение, свойства, иерархия,
действия), но пишет знания в ЧЕРНОВИК Amanda через AmandaWriter, а не во
Вселенную Lipid-2. Самодостаточен: не зависит от core.* Lipid-2.

Правила (решения хозяина, см. TASK_LOG/MEMORY):
  - каждое слово — сущность, кроме предлогов;
  - поля минимальны, комплект — только по надобности;
  - учитель перед записью проверяет существующие слова и синонимы:
    если слово — синоним существующего, добавляет в synonyms, не плодит;
  - классовая иерархия: общие свойства живут у верхнего родителя,
    потомок не дублирует поля предка;
  - база = статика (правила мира), а не готовые пары сил.

Способ переиспользования: зрелый WikiTeacher из teacher_wiki импортируется
через заглушки core.* в sys.modules (только на время учителя, ядро Amanda
свои core не использует). Переопределяется метод записи write_to_world.
"""
import json
import re
import sys
import types


def _amanda_stem(word, min_root=3):
    """Грубый русский корень (фолбэк, когда pymorphy3 недоступен)."""
    w = (word or "").lower().strip()
    for end in ("ания", "ения", "ение", "ость", "ости", "овый", "ного",
                "ному", "ным", "ная", "ный", "ого", "ом", "ой", "ую",
                "ые", "ых", "ами", "ам", "ах", "ов", "ей", "ем", "ии",
                "ия", "я", "й", "ь", "а", "ы", "о", "е", "и"):
        if w.endswith(end) and len(w) - len(end) >= min_root:
            return w[:len(w) - len(end)]
    return w


def _amanda_status(message, **kw):
    print("[amanda-wiki] " + str(message), flush=True)


def _install_core_stubs():
    """Подставляет фиктивные core.* в sys.modules на время импорта учителя."""
    if "core" in sys.modules:
        return
    core = types.ModuleType("core")
    core.__path__ = []

    acts = types.ModuleType("core.actions")
    acts.ACTION_PROFILES = {
        "гореть": [255, 60, 0],
        "литься": [200, 120, 10],
        "мочить": [150, 150, 5],
        "тушить": [180, 220, 30],
        "испаряться": [40, 200, 10],
        "конденсироваться": [40, 180, 10],
        "замерзать": [10, 180, 10],
        "таять": [10, 140, 5],
    }
    lem = types.ModuleType("core.lemma")
    lem.stem = _amanda_stem
    log = types.ModuleType("core.logchannel")
    log.status = _amanda_status
    sys.modules["core"] = core
    sys.modules["core.actions"] = acts
    sys.modules["core.lemma"] = lem
    sys.modules["core.logchannel"] = log


_install_core_stubs()

from teacher_wiki import WikiTeacher as _BaseWikiTeacher

from .amanda_writer import AmandaWriter


class AmandaWikiTeacher(_BaseWikiTeacher):
    """Учитель Вики, пишущий в черновик Amanda через AmandaWriter."""

    def __init__(self, writer: AmandaWriter = None, memory_dir: str = None):
        self._writer = writer or AmandaWriter()
        self.memory_dir = None
        self.world_filepath = None

    def write_to_world(self, concept_data: dict) -> bool:
        """Записывает разобранный концепт в черновик Amanda (learned.json)."""
        if not concept_data:
            return False
        base = concept_data.get("base_entity", {})
        concept = (base.get("concept") or "").strip().lower()
        if not concept:
            return False

        description = str(base.get("definition") or "").strip()
        hierarchy = base.get("hierarchy", []) or []
        properties = base.get("properties", []) or []
        actions = base.get("actions", []) or []

        # иерархия: первый родитель (самый близкий класс), без мусора
        parent = ""
        for cat in hierarchy:
            pc = str(cat).strip().lower()
            if pc and pc != concept:
                parent = pc
                break

        # если родителя нет в базе — создаём его (одна ступень вверх)
        parent_card = self._ensure_parent(parent) if parent else None

        # поля — только по надобности (решение хозяина)
        fields = {}
        if description:
            fields["description"] = description[:220]
        if properties:
            fields["properties"] = properties
        if actions:
            can_do = []
            for a in actions:
                name = ""
                if isinstance(a, dict):
                    name = (a.get("name") or "").strip()
                else:
                    name = str(a).strip()
                if name:
                    can_do.append(name)
            if can_do:
                fields["can_do"] = can_do
        fields["kind"] = "entity"
        fields["_source"] = "wikipedia"

        card = self._writer.add_entity(concept, fields, parent=parent or None)

        # связи: concept -> родитель (IS_A) и concept -> can_do-действия
        cid = card.get("id")
        if cid and parent_card and isinstance(parent_card, dict) and "id" in parent_card:
            self._writer.add_synapse(cid, int(parent_card["id"]), "IS_A", 255)
        if cid and fields.get("can_do"):
            for verb in fields["can_do"]:
                vmeta = self._writer._entity_cache.get(verb)
                if isinstance(vmeta, dict) and "id" in vmeta:
                    self._writer.add_synapse(cid, int(vmeta["id"]), "REL_CAN_DO", 200)

        path = self._writer.save()
        self._say("записано в черновик Amanda: «" + str(concept) + "» "
                  "(свойств: " + str(len(properties)) +
                  ", действий: " + str(len(actions)) + ")")
        return True

    def _ensure_parent(self, parent: str):
        """Родитель concept: если его нет в базе — извлекаем из Вики и создаём.

        ТОЛЬКО одна ступень вверх (решение хозяина). Полное «доведение до
        корня» (кошка -> Хищник -> Млекопитающие -> ... -> Царство животных)
        — режим бесконечного обучения, на будущее.
        """
        if not parent:
            return None
        p = str(parent).strip().lower()
        # уже есть в базе/черновике
        existing = self._writer.find_existing(p)[1]
        if existing is not None and "id" in existing:
            return existing
        # родителя нет — извлекаем из Вики (полноценная сущность)
        try:
            pdata = self.fetch_concept(p)
        except Exception:
            pdata = {}
        if not pdata:
            # даже без Вики — создаём карточку-заглушку, чтобы IS_A была
            pcard = self._writer.add_entity(p, {"kind": "class",
                                               "_source": "auto"})
            self._writer.save()
            return pcard
        pbase = pdata.get("base_entity", {})
        pfields = {"kind": "class", "_source": "wikipedia"}
        pdesc = str(pbase.get("definition") or "").strip()
        if pdesc:
            pfields["description"] = pdesc[:220]
        pprops = pbase.get("properties") or []
        if pprops:
            pfields["properties"] = pprops
        # родитель родителя НЕ трогаем (одна ступень) — только сам родитель
        pcard = self._writer.add_entity(p, pfields)
        self._writer.save()
        return pcard


if __name__ == "__main__":
    concept = sys.argv[1] if len(sys.argv) > 1 else "дождь"
    wt = AmandaWikiTeacher()
    data = wt.fetch_concept(concept)
    if data:
        wt.write_to_world(data)
        print(json.dumps(data.get("base_entity", {}), ensure_ascii=False,
                         indent=2)[:800])