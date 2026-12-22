#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AMANDA-WRITER: фасад учителя над Store (SQLite).

Рабочее состояние базы живёт в SQLite. JSON здесь — только экспорт,
резервная копия и канал импорта старых черновиков.

Учителя (teacher_wiki, teacher1, train_text) не пишут напрямую в рабочую
базу — они складывают знания в ЧЕРНОВИК (staging-таблицы Store), а
`merge_learned` переносит выверенные знания в основную базу ОДНОЙ
транзакцией: либо вся партия, либо ничего.

Этот модуль берёт на себя ВСЕ правила, которые хозяин поставил учителям:
  1. ВСЕ поля необязательные, комплект — только по надобности.
  2. Проверка на синоним: если новое слово — синоним существующего
     (в `synonyms`), его НЕ создаём как новую сущность, а ДОБАВЛЯЕМ
     в поле `synonyms` существующей.
  3. Если слово уже есть как сущность — ДОПОЛНЯЕМ поля, не затираем
     известное (честное слияние, а не перезапись).
  4. Классовая иерархия: общие свойства живут у верхнего родителя.
     Свойства/родители, уже присутствующие у предка, у потомка
     НЕ дублируются.
  5. Назначаются УНИКАЛЬНЫЕ id, не конфликтующие с базой и черновиком.
  6. Каждое слово — сущность, кроме предлогов.

Формат staging-черновика в памяти повторяет топ-структуру JSON-базы:
  {
    "entities": { "лемма": { ...карточка... } },
    "synapses": [ {"source": id, "target": id, "rel": "...", "weight": ...} ]
  }
На диск он попадает в таблицы `draft_entity` / `draft_synapse` и, как
экспорт, в `learned.json` для совместимости со старыми инструментами.
"""
import json
import os
from typing import Dict, List, Optional, Tuple

from engine.store import (
    Store, open_store_for_base, save_json_file, sync_json,
)
from engine import router as route_module
def _sentence_hash(text: str) -> str:
    """SHA-1 нормализованного предложения (регистр, пробелы, ё)."""
    import hashlib
    import re
    norm = (text or "").lower().replace("ё", "е")
    norm = re.sub(r"\s+", " ", norm).strip()
    return hashlib.sha1(norm.encode("utf-8")).hexdigest() if norm else ""


from lang.ru import frames_policy
from lang.ru import negation
from engine import trust as trust_module

# Способ вывода по имени рамки (pattern) -> «origin» для доверия.
#   rwn_sense_name — связь из имени смысла RuWordNet (эвристика знака):
#                    сомнительно, идёт в карантин;
#   всё остальное — языковая рамка/цитата из текста.
def _origin_of_pattern(pattern: str) -> str:
    p = (pattern or "").strip().lower()
    if "rwn" in p or "sense" in p:
        return "rwn_sense"
    if p in ("synonym", "hypernym", "relation"):
        return "relation"
    if p in ("", "synapse"):
        return "frame"
    return "frame"


# Корни путей относительно этого файла: teachers/../data/
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE_PATH = os.path.join(_ROOT, "data", "lipid_base.json")
DRAFT_PATH = os.path.join(_ROOT, "data", "learned.json")

# Виды сущностей Amanda (необязательное поле; добавляется по надобности).
# class — таксономический вид (родитель), entity — предмет/явление, action —
# глагол, attribute — признак/прилагательное, adverb — наречие, emotion/knowledge/
# rules — ящики с synapses. Поле kind НЕ обязательно: наречию хватает
# description + synonyms + relate.
KINDS = {"entity", "class", "action", "attribute", "adverb",
         "emotion", "knowledge", "rules", "box"}

# Поля сущности, которые Amanda умеет понимать (всё необязательное).
# Поля ящика (initial/minimum/maximum/…) читает BoxHandler — значит они
# часть словаря карточки, а не мусор.
KNOWN_FIELDS = {"id", "kind", "description", "synonyms", "parent", "can_do",
                "properties", "relate", "relate_meta", "attribute_of",
                "variants", "animated",
                "key_box", "synapses", "box", "scope_fields", "scope_bindings",
                "result_relation", "parent_confidence", "parent_source",
                "parent_quote",
                "initial", "minimum", "maximum", "activation_flags",
                "scope_inherit_about", "source_field", "target_field",
                "about_field", "semantic", "audience_canon", "bare_public",
                "rules", "watches", "roles", "observer_semantic", "on_command",
                "concepts", "expectation", "emotion", "variables", "scales",
                "manifestation_rel", "trend", "confidence", "origin",
                "evidence", "cases"}


def _load_json(path: str) -> Dict:
    """Прочитать JSON (импорт старого черновика/базы)."""
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _save_json(path: str, data: Dict) -> None:
    """Записать JSON (экспорт/бэкап)."""
    save_json_file(path, data)


def _strip_tags(word: str) -> str:
    """Снять теги [slang]/[[fem]] со строки синонима для сравнения."""
    import re
    return re.sub(r"\[\[[^]]+]]|\[[^]]+]", "", str(word)).strip().lower()


class AmandaWriter:
    """Записывает знания в staging Store по правилам Аманды."""

    # Начало диапазона новых ID. Не магическое число, а политика нумерации:
    # новая сущность получает первый СВОБОДНЫЙ id начиная отсюда (см.
    # _compute_next_id/_alloc_id — сдвиг вперёд по used). Само число — не
    # хардкод предметки, а стартовая точка счётчика.
    _ID_START = 6110

    def __init__(self, base_path: str = BASE_PATH, draft_path: str = DRAFT_PATH,
                 store: Optional[Store] = None, db_path: Optional[str] = None):
        self.base_path = base_path
        self.draft_path = draft_path
        self.store = store or open_store_for_base(base_path, db_path=db_path)
        self.base = self.store.export_to_json()
        if "entities" not in self.base:
            self.base["entities"] = {}
        if "synapses" not in self.base:
            self.base["synapses"] = []

        self._draft_id = os.path.abspath(draft_path)
        self.draft = self.store.load_draft(self._draft_id)
        legacy = None
        if not self.draft.get("entities") and not self.draft.get("synapses"):
            # Старый черновик JSON читаем как канал импорта: переносим в
            # staging, чтобы дальше работать только через Store.
            legacy = _load_json(draft_path)
            if isinstance(legacy, dict) and (
                    legacy.get("entities") or legacy.get("synapses")):
                self.draft = {
                    "entities": dict(legacy.get("entities") or {}),
                    "synapses": list(legacy.get("synapses") or []),
                    "quarantine": list(legacy.get("quarantine") or []),
                }
                self.store.save_draft(self._draft_id, self.draft)
        # КАРАНТИН черновика живёт в JSON-экспорте (staging-таблицы Store
        # хранят только сущности и связи). Без этого merge_learned терял
        # сомнительные связи, накопленные батчем. Читаем, если в Store его нет.
        if not self.draft.get("quarantine"):
            if legacy is None:
                legacy = _load_json(draft_path)
            if isinstance(legacy, dict) and legacy.get("quarantine"):
                self.draft["quarantine"] = list(legacy.get("quarantine") or [])
        if "entities" not in self.draft:
            self.draft["entities"] = {}
        if "synapses" not in self.draft:
            self.draft["synapses"] = []
        if "quarantine" not in self.draft:
            self.draft["quarantine"] = []

        self._rebuild_cache()

    # ── внутреннее: идентификаторы и словник ──

    def _rebuild_cache(self):
        """Собрать кэш «лемма -> карточка» из базы и staging-черновика."""
        self._entity_cache = dict(self.base.get("entities", {}))
        for lem, meta in self.draft["entities"].items():
            self._entity_cache.setdefault(lem, meta)
        self._used = self._compute_used_ids()
        self._next_id = self._compute_next_id(self._used)

    def _compute_used_ids(self) -> set:
        used = set()
        for meta in self._entity_cache.values():
            if isinstance(meta, dict) and "id" in meta:
                used.add(int(meta["id"]))
        for syn in self.base.get("synapses", []) + self.draft.get("synapses", []):
            used.add(int(syn.get("source")))
            used.add(int(syn.get("target")))
        return used

    def _compute_next_id(self, used: set = None) -> int:
        used = used if used is not None else self._compute_used_ids()
        nid = self._ID_START
        while nid in used:
            nid += 1
        return nid

    def _alloc_id(self) -> int:
        nid = self._next_id
        while nid in self._used:
            nid += 1
        self._next_id = nid + 1
        self._used.add(nid)
        return nid

    def all_words(self) -> Dict[str, int]:
        """Лемма -> id (база + черновик), для проверки на синонимы."""
        out = {}
        for lem, meta in self._entity_cache.items():
            if isinstance(meta, dict) and "id" in meta:
                out[lem] = int(meta["id"])
        return out

    def id_to_lemmas(self) -> Dict[int, str]:
        """id -> лемма (стабильный ключ) из ТОЙ ЖЕ базы/черновика.

        Смысл — стабильный ключ сущности (лемма карточки), а не сессионный
        числовой id. Карточка однозначна на лемму, поэтому лемма и есть
        ключ смысла. Строится из `_entity_cache` этой базы+черновика, т.е.
        из того же пространства, где выдан id.
        """
        out = {}
        for lem, meta in self._entity_cache.items():
            if isinstance(meta, dict) and "id" in meta:
                out.setdefault(int(meta["id"]), lem)
        return out

    def all_synonyms(self) -> Dict[str, str]:
        """синоним (без тегов) -> каноническая лемма."""
        out = {}
        for lem, meta in self._entity_cache.items():
            if not isinstance(meta, dict):
                continue
            for syn in meta.get("synonyms", []) or []:
                out[_strip_tags(syn)] = lem
        return out

    def find_existing(self, word: str) -> Tuple[str, Optional[Dict]]:
        """
        Находит существующую сущность, соответствующую слову.

        Приоритет: точная лемма -> синоним. Возвращает (лемма, карточка) или
        (word, None), если слова в базе нет.
        """
        w = word.strip().lower()
        words = self.all_words()
        if w in words:
            return w, self._entity_cache[w]
        syns = self.all_synonyms()
        if w in syns:
            canon = syns[w]
            return canon, self._entity_cache[canon]
        return w, None

    # ── публичный интерфейс записи ──

    def add_entity(self, lemma: str, fields: Dict,
                   parent: Optional[str] = None) -> Dict:
        """
        Добавляет/дополняет сущность в staging-черновик по правилам Аманды.

        - Если lemma — уже существующее слово/синоним: ДОПОЛНЯЕМ поля,
          НЕ создаём дубль.
        - Если слово — синоним существующего: добавляем в synonyms.
        - Классовая иерархия: поля, уже имеющиеся у предка, у потомка
          не дублируем (про дельту позаботится режим сна).
        - Возвращает результирующую карточку (как она лежит в черновике).
        """
        w = lemma.strip().lower()
        if not w:
            raise ValueError("пустая лемма")

        canon, existing = self.find_existing(w)

        if existing is not None and canon != w:
            # Слово — синоним существующего. ДОБАВЛЯЕМ в synonyms, не плодим.
            syns = existing.setdefault("synonyms", [])
            if w not in [_strip_tags(s) for s in syns]:
                syns.append(w)
            self._write_back(canon, existing)
            return existing

        if existing is None:
            # Новое слово, но среди его синонимов уже есть слово из базы ->
            # это не новая сущность, а ещё одно имя существующей. Не плодим
            # дубль: добавляем новое слово в synonyms существующей карточки.
            for cand in fields.get("synonyms") or []:
                cand_clean = _strip_tags(cand).strip().lower()
                if not cand_clean or cand_clean == w:
                    continue
                ccanon, cexist = self.find_existing(cand_clean)
                if cexist is not None:
                    syns = cexist.setdefault("synonyms", [])
                    if w not in [_strip_tags(s) for s in syns]:
                        syns.append(w)
                    self._write_back(ccanon, cexist)
                    return cexist

        if existing is not None:
            # Слово уже есть — ДОПОЛНЯЕМ, не затираем.
            merged = self._merge_fields(existing, fields, w)
            self._write_back(canon, merged)
            return merged

        # Новое слово — создаём сущность.
        card = dict(fields)
        card.setdefault("id", self._alloc_id())
        if parent:
            card["parent"] = parent
        # чистка неизвестных полей (гигиена: не тащим мусор из LLM)
        card = {k: v for k, v in card.items() if k in KNOWN_FIELDS or k.startswith("_")}
        self._entity_cache[w] = card
        self.draft["entities"][w] = card
        return card

    def add_synapse(self, source: int, target: int, rel: str,
                    weight: int = 255, modality: str = "must",
                    condition: str = "") -> None:
        """Добавляет связь в staging-черновик (IS_A, REL_CAN_DO, CAUSES...). Дедуп.

        modality — степень уверенности ребра: must/may/probably_not/not
        (см. engine/relations.py). must НЕ пишется в базу (00 = по умолчанию),
        чтобы не раздувать файл: отсутствие поля = must.

        Если вызывающий не передал modality явно, берётся текущая
        модальность учителя (cur_modality) — одна точка правды для всех
        мест, где пишутся связи.

        Фаза 3 задания 3: каждая связь ДОПОЛНИТЕЛЬНО уходит в карантин
        (`candidate_edge`) через маршрутизатор. На этом этапе запись в базу
        остаётся прежней (иначе изменился бы золотой снимок); карантин —
        параллельный приёмник, движок его не читает.
        """
        if modality == "must" and getattr(self, "cur_modality", None):
            modality = self.cur_modality
        # Стабильный ключ вместо сессионного id: берём лемму сущности из ТОЙ ЖЕ
        # базы/черновика, где выдан id. Иначе в карантин попадёт числовой id,
        # который после слияния документов разрешится в ЧУЖОЕ слово.
        id2lem = self.id_to_lemmas()
        self.cur_child_word = id2lem.get(int(source), str(source))
        self.cur_parent_word = id2lem.get(int(target), str(target))
        self._mirror_edge(source, target, rel, weight, modality)
        for s in self.draft["synapses"]:
            if (int(s.get("source")) == int(source)
                    and int(s.get("target")) == int(target)
                    and s.get("rel") == rel):
                # дедуп: если уже есть, но старая модальность слабее — повышаем
                old = s.get("modality") or "must"
                if old != modality and modality == "must":
                    s.pop("modality", None)
                return  # уже есть
        syn = {"source": source, "target": target, "rel": rel, "weight": weight}
        if modality and modality != "must":
            syn["modality"] = modality
        # ПРОИСХОЖДЕНИЕ: предложение-источник едет с ребром (каждый вывод
        # проверяем цитатой, иначе ребро нельзя отличить от догадки).
        quote = (getattr(self, "cur_sentence", "") or "").strip()
        if quote:
            syn["quote"] = quote[:400]
        src_type = getattr(self, "cur_source_type", None)
        if src_type:
            syn["source_type"] = src_type
        if condition:
            syn["condition"] = condition[:200]
        # ДОВЕРИЕ (ночь §22): сильная рамка (есть цитата из текста) — в граф,
        # но из недоверенного источника (проза) с пометкой modality=may;
        # слабый вывод (имя смысла RuWordNet, эвристика знака) — в карантин,
        # там его проверит сон. Доверие = источник × способ вывода.
        origin = (getattr(self, "cur_origin", None)
                  or _origin_of_pattern(getattr(self, "cur_pattern", "")))
        weak_origin = origin in ("rwn_sense", "homonym")
        if src_type or origin:
            conf = trust_module.edge_confidence(src_type or "textbook", origin)
            syn["confidence"] = conf
            syn["origin"] = origin
            if weak_origin or not trust_module.is_reliable(conf):
                if weak_origin or not quote:
                    # нет ни цитаты, ни сильного вывода — только карантин
                    trust_module.quarantine_add(
                        self.draft,
                        {**{k: syn.get(k) for k in (
                            "source", "target", "rel", "quote",
                            "source_type", "condition", "confidence",
                            "origin") if syn.get(k) is not None},
                         "evidence": 1, "checks": [],
                         "sentence_hash": _sentence_hash(quote or ""),
                         "document": getattr(self, "cur_document", "") or ""})
                    return
                # рамка с цитатой, но источник недоверенный (проза):
                # знание идёт в граф как «возможно» (may), пока сон не
                # подтвердит его и не поднимет до must
                if syn.get("modality") in (None, "must"):
                    syn["modality"] = "may"
        self.draft["synapses"].append(syn)

    def add_relate(self, source, target, weight: int = 120,
                   quote: str = "", source_type: str = "",
                   condition: str = "", origin: str = "") -> bool:
        """Записать ассоциативную/контекстную связь в поле карточки `relate`.

        В отличие от направленного синапса (`PREVENTS`, `CAUSES`…), `relate`
        — ненаправленная близость: контекст, соседство, антоним, ассоциация.
        Список `relate` хранит леммы (обратная совместимость), а провенанс
        каждого ребра лежит рядом в `relate_meta[цель]`:
        `{quote, source_type, condition, weight, origin}`. Так каждое ребро
        проверяемо фактом, как и синапс.

        source/target — id или лемма/синоним существующей сущности.
        """
        def _canon(ref):
            if isinstance(ref, int):
                return self.id_to_lemmas().get(ref, "")
            lemma = str(ref or "").strip().lower()
            if not lemma:
                return ""
            canon, ex = self.find_existing(lemma)
            if ex is None:
                if lemma in self._entity_cache:
                    return lemma
                return ""
            return canon

        a, b = _canon(source), _canon(target)
        if not a or not b or a == b:
            return False
        card = self._entity_cache.get(a)
        if not isinstance(card, dict):
            return False
        target_card = self._entity_cache.get(b)
        if not isinstance(target_card, dict):
            return False
        rel_list = card.setdefault("relate", [])
        if not isinstance(rel_list, list):
            rel_list = []
            card["relate"] = rel_list
        if b not in rel_list:
            rel_list.append(b)
        q = (quote if quote is not None else "") or getattr(
            self, "cur_sentence", "") or ""
        st = (source_type or getattr(self, "cur_source_type", "")
              or "text")
        meta_map = card.setdefault("relate_meta", {})
        if not isinstance(meta_map, dict):
            meta_map = {}
            card["relate_meta"] = meta_map
        rec = meta_map.get(b)
        if not isinstance(rec, dict):
            rec = {}
        rec["quote"] = (rec.get("quote") or str(q))[:400]
        rec["source_type"] = rec.get("source_type") or str(st)
        rec["condition"] = (rec.get("condition") or str(condition))[:200]
        rec.setdefault("weight", int(weight))
        if origin and not rec.get("origin"):
            rec["origin"] = str(origin)
        meta_map[b] = rec
        self._write_back(a, card)
        return True

    def _mirror_edge(self, source: int, target: int, rel: str,
                     weight: int, modality: str) -> None:
        """Отправить связь в карантин по ярлыкам текущей клаузы.

        Ошибки глушим: карантин вспомогателен и не должен ломать обучение.
        """
        labels = getattr(self, "cur_labels", None) or {}
        try:
            store = self.store
            # Решение Виктора (фаза 4.7): рамка, чья точность ниже порога на
            # размеченных выборках, не пишет НИЧЕГО — ни в базу, ни в карантин,
            # пока её не исправят. Политика лежит в данных (frames_policy.json),
            # код лишь спрашивает.
            if not frames_policy.is_enabled(getattr(self, "cur_pattern",
                                                   "synapse")):
                return
            names = {
                "child": getattr(self, "cur_child_word", "") or str(source),
                "parent": getattr(self, "cur_parent_word", "") or str(target),
            }
            route_module.apply(
                store, names["child"], rel, names["parent"],
                labels=labels,
                source_type=getattr(self, "cur_source_type", "textbook"),
                pattern=getattr(self, "cur_pattern", "synapse"),
                confidence=float(getattr(self, "cur_confidence", 0.5)),
                document=getattr(self, "cur_document", ""),
                sentence=getattr(self, "cur_sentence", ""),
                # Хэш предложения: по нему проверяется независимость
                # свидетельств (копия в другой статье — не второй документ).
                sentence_hash=_sentence_hash(getattr(self, "cur_sentence",
                                                    "") or ""),
                # Отрицание в клаузе: «не», «без», «ни», «никогда»,
                # «отсутствует» → полярность −1 (lang/ru/negation.py).
                polarity=negation.polarity(getattr(self, "cur_sentence",
                                                  "") or ""),
                modality=modality)
        except Exception:  # noqa: BLE001 - карантин не должен ронять обучение
            pass

    def save(self) -> str:
        """Сохраняет staging в SQLite и экспортирует его в JSON. Возвращает путь."""
        self.store.save_draft(self._draft_id, self.draft)
        _save_json(self.draft_path, self.draft)
        return self.draft_path

    def clear(self) -> None:
        """Очистить staging и JSON-экспорт черновика после слияния."""
        self.store.clear_draft(self._draft_id)
        self.draft = {"entities": {}, "synapses": [], "quarantine": []}
        _save_json(self.draft_path, self.draft)
        self._rebuild_cache()

    # ── внутреннее: слияние ──

    def _ancestors(self, lemma: str, seen: Optional[set] = None) -> set:
        """Множество лемм-предков (parent-цепочка вверх)."""
        seen = seen or set()
        if lemma in seen:
            return seen
        seen.add(lemma)
        meta = self._entity_cache.get(lemma)
        if isinstance(meta, dict):
            p = meta.get("parent")
            if p:
                self._ancestors(str(p).lower(), seen)
        return seen

    def _parent_has_field(self, lemma: str, field: str, value) -> bool:
        """Есть ли у какого-то предка lemma такое значение поля (для дедупликации)."""
        v = str(value).lower()
        for anc in self._ancestors(lemma):
            if anc == lemma:
                continue
            ameta = self._entity_cache.get(anc)
            if not isinstance(ameta, dict):
                continue
            for item in ameta.get(field, []) or []:
                if str(item).lower() == v:
                    return True
        return False

    def _merge_fields(self, existing: Dict, new: Dict, lemma: str) -> Dict:
        """Честное слияние: дополняем, не затираем. Свойства предка не дублируем."""
        for k, v in new.items():
            if k in ("id", "_source"):
                continue
            # уточнение вида: понятие было entity — учитель узнал, что это
            # ящик (box). Это уточнение в сторону более точного знания.
            if k == "kind" and v == "box" and new.get("box"):
                existing[k] = v
                continue
            if isinstance(v, list):
                cur = existing.setdefault(k, [])
                for item in v:
                    it = str(item).lower()
                    if any(str(x).lower() == it for x in cur):
                        continue
                    # не дублируем то, что уже есть у предка
                    if k in ("properties", "can_do", "relate", "parent") and \
                       self._parent_has_field(lemma, k, item):
                        continue
                    cur.append(item)
            elif isinstance(v, dict):
                cur = existing.setdefault(k, {})
                if not isinstance(cur, dict):
                    existing[k] = dict(v)
                    continue
                for dk, dv in v.items():
                    if (isinstance(dv, dict) and isinstance(cur.get(dk), dict)):
                        sub = cur[dk]
                        for sk, sv in dv.items():
                            if not sub.get(sk):
                                sub[sk] = sv
                    elif dk not in cur or not cur[dk]:
                        cur[dk] = dv
            else:
                # не затираем известное значимое значение
                if k not in existing or not existing[k]:
                    existing[k] = v
        return existing

    def _write_back(self, lemma: str, card: Dict) -> None:
        """Обновляет карточку в черновике (и кэше)."""
        self._entity_cache[lemma] = card
        self.draft["entities"][lemma] = card


# ── Обработчик черновика: слияние staging -> рабочая база ──

def merge_learned(base_path: str = BASE_PATH, draft_path: str = DRAFT_PATH,
                  dry_run: bool = False, store: Optional[Store] = None,
                  db_path: Optional[str] = None,
                  promote: bool = False) -> Dict:
    """
    Переносит знания из staging-черновика в основную базу одной транзакцией.

    Правила:
    - Сущность есть в базе -> дополняем поля (не затираем).
    - Сущности нет -> добавляем.
    - Связи (synapses): добавляем те, где источник/цель есть в базе.
    - id в черновике уже уникальны (их назначил AmandaWriter); конфликт
      невозможен, но на всякий случай проверяем.
    - JSON-файл базы после успешного слияния — экспорт/бэкап, не источник.
    - ``promote=True`` после слияния поднимает подтверждённых кандидатов
      (фаза 5). По умолчанию выключено, чтобы прежние прогоны не меняли
      ответы; включается явно (см. teachers/parent_promote.py).

    Возвращает статистику слияния.
    """
    store = store or open_store_for_base(base_path, db_path=db_path)
    base = store.export_to_json()
    stats = {"added": 0, "merged": 0, "synapses_added": 0,
             "synapses_skipped": 0}

    if "entities" not in base:
        base["entities"] = {}
    if "synapses" not in base:
        base["synapses"] = []

    writer = AmandaWriter(base_path=base_path, draft_path=draft_path,
                          store=store)
    draft = writer.draft

    base_ids = {int(m["id"]) for m in base["entities"].values()
                if isinstance(m, dict) and "id" in m}
    for syn in base.get("synapses", []):
        base_ids.add(int(syn.get("source")))
        base_ids.add(int(syn.get("target")))

    for lemma, meta in (draft.get("entities", {}) or {}).items():
        if not isinstance(meta, dict):
            continue
        # id не должен конфликтовать с существующей базой
        eid = meta.get("id")
        if eid and int(eid) in base_ids and lemma not in base.get("entities", {}):
            # пересчитываем id
            new_meta = dict(meta)
            new_meta["id"] = writer._alloc_id()
            meta = new_meta
        if lemma in base.get("entities", {}):
            base["entities"][lemma] = writer._merge_fields(
                base["entities"][lemma], meta, lemma)
            stats["merged"] += 1
        else:
            clean = {k: v for k, v in meta.items() if k in KNOWN_FIELDS}
            base["entities"][lemma] = clean
            stats["added"] += 1
            if "id" in clean:
                base_ids.add(int(clean["id"]))

    # связи
    base_rel = {(int(s.get("source")), int(s.get("target")), s.get("rel"))
                for s in base.get("synapses", [])}
    for syn in draft.get("synapses", []):
        src, tgt = int(syn.get("source")), int(syn.get("target"))
        rel = syn.get("rel")
        if src in base_ids and tgt in base_ids and (src, tgt, rel) not in base_rel:
            new_syn = {
                "source": src, "target": tgt, "rel": rel,
                "weight": syn.get("weight", 255)}
            # модальность переносим только если она не must (must — по умолчанию)
            mod = syn.get("modality")
            if mod and mod != "must":
                new_syn["modality"] = mod
            # ПРОИСХОЖДЕНИЕ ребра (цитата-источник) — не теряем при слиянии:
            # любой вывод должен быть проверяем фактом (источник/цитата).
            for prov in ("quote", "source_type", "condition",
                         "confidence", "origin"):
                if syn.get(prov) is not None:
                    new_syn[prov] = syn[prov]
            base["synapses"].append(new_syn)
            stats["synapses_added"] += 1
        else:
            # ребро уже есть: усиливаем модальность, если новое увереннее
            # (may -> must повышает доверие; must никогда не понижается)
            if (src, tgt, rel) in base_rel:
                for s in base["synapses"]:
                    if (int(s.get("source")) == src
                            and int(s.get("target")) == tgt
                            and s.get("rel") == rel):
                        old = s.get("modality") or "must"
                        new = syn.get("modality") or "must"
                        if old != new and new == "must":
                            s.pop("modality", None)
                            stats["modality_promoted"] = stats.get("modality_promoted", 0) + 1
                        # цитату-источник дописываем, если её не было
                        for prov in ("quote", "source_type", "condition",
                                     "confidence", "origin"):
                            if syn.get(prov) is not None and s.get(prov) is None:
                                s[prov] = syn[prov]
                        break
            stats["synapses_skipped"] += 1

    # КАРАНТИН: сомнительные связи живут отдельно от графа и ждут сна
    # (там их подтверждает/опровергает проверка). Движок карантин не читает.
    draft_q = draft.get("quarantine") or []
    if draft_q:
        trust_module.ensure_quarantine(base)
        added = 0
        for item in draft_q:
            if trust_module.quarantine_add(base, dict(item)):
                added += 1
        stats["quarantine_added"] = stats.get("quarantine_added", 0) + added

    if not dry_run:
        # Одна транзакция: либо вся партия знаний, либо ничего.
        store.replace_all(base)
        # JSON — экспорт/бэкап после успешного коммита.
        sync_json(base_path, store)
        # staging очищаем только после успешного слияния и экспорта.
        writer.clear()
        if promote:
            from .parent_promote import promote_candidates
            stats["promotion"] = promote_candidates(
                store=store, base_path=base_path)
    return stats


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "merge":
        st = merge_learned()
        print("merge:", st)
    else:
        print("amanda_writer: используй `merge` для слияния черновика в базу")
