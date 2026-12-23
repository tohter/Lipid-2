#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ПЕРВЫЙ ПРОГОН ПО RWN: добыть связи для понятий текста в БАЗУ.

Зачем. Учитель (`TextTeacher`) сам находит понятия и связи ИЗ ТЕКСТА. Но
текст короткий — в нём самом нет «светофора» и нет «красный -> светофор».
Эти связи лежат в источниках смысла (RuWordNet, Википедия). Здесь —
механика их добычи: берём понятия, которые учитель уже создал, и
спрашиваем у источника, что он знает про каждое из них. Никаких предметных
слов в коде: на входе — любые понятия.

Правила, которым следует этот инструмент:
  * связь пишется ТОЛЬКО с цитатой-источником (`source`, `quote` в синапсе);
  * слабое/спорное не выдаём за сильное: у синапса есть weight и modality;
  * источник может сказать «нет связи» — тогда ничего не пишем
    (лучше пропустить, чем соврать);
  * всё пишется в staging-черновик, база меняется только слиянием.

Что добываем (все виды — из самого графа RuWordNet, без выдумки):
  1. РОДИТЕЛЬ (`IS_A`): гипероним синсета -> parent карточки + синапс IS_A.
  2. РОДСТВО (`relate`): related в обе стороны — контекстная близость
     в поле карточки `relate` с провенансом (`relate_meta`), не синапс.
  3. ДОМЕН (`DOMAIN`): синсет -> его домен (напр. автомобиль -> АВТОМОБИЛЬНЫЙ ТРАНСПОРТ)
     -> это направленный синапс DOMAIN. Общий домен двух понятий становится
     их связью `relate`.
  4. ЦЕПОЧКА ДО N ШАГОВ: путь между понятиями (link_table.path) -> `relate`
     с цитатой-путём, weight по длине.

Запуск:
  python tools/mine_links.py --text /tmp/probe_text.txt [--depth 1] [--dry]

--dry — печатать добытое, ничего не записывать.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("AMANDA_OFFLINE", "1")

from tools import link_table as lt  # noqa: E402  (он же кэширует _ID2SYN)


# ── что говорит RWN про ОДНО понятие ───────────────────────────────────

def _own_synset_ids(concept: str) -> Optional[set]:
    """id «своих» синсетов понятия (тех, что про это слово).

    У полисемного слова часть синсетов — чужие значения (у «остановки»
    это «ОСТАНОВКА СЕРДЦА», «ОСТАНОВКА КРОВОТЕЧЕНИЯ»). Связи и домены
    берём ТОЛЬКО из своих синсетов (§5: карточка на каждое значение).
    Нет автоборщика/словаря — возвращает None (не мешаем старому пути).
    """
    try:
        from tools import cards_autobuild as ca
    except Exception:  # noqa: BLE001
        return None
    try:
        syns = ca._rwn_synsets(concept)
        if not syns:
            return None
        return {s["id"] for s in ca._synset_group(concept, syns)}
    except Exception:  # noqa: BLE001
        return None


def rwn_facts(concept: str, limit_related: int = 25) -> Dict:
    """Всё, что RuWordNet прямо говорит о понятии (все синсеты слова).

    Возвращает:
      id/title синсетов;
      hypernyms — родители (все, по всем синсетам);
      related   — related в обе стороны;
      domains   — в каких доменах живёт;
      definition — первое непустое толкование;
      synonyms  — имена всех синсетов (формы, которыми понятие называли).
    """
    syns = lt.synsets_of(concept)
    out: Dict = {"concept": concept, "synsets": [], "hypernyms": [],
                 "related": [], "domains": [], "definition": "",
                 "synonyms": [], "own_synsets": []}
    own = _own_synset_ids(concept)
    out["own_synsets"] = sorted(own) if own else []
    seen_h, seen_r, seen_d = set(), set(), set()
    for sid, (how, syn) in syns.items():
        # связи и домены — только из СВОИХ синсетов (чужие значения
        # полисемного слова дают «остановка → кровотечение»)
        is_own = (own is None) or (sid in own)
        out["synsets"].append({"id": sid, "title": syn.title, "how": how,
                               "own": bool(is_own)})
        if not out["definition"] and (syn.definition or "").strip():
            out["definition"] = syn.definition.strip()
        for h in syn.hypernyms or []:
            if h.title not in seen_h:
                seen_h.add(h.title)
                out["hypernyms"].append(h.title)
        if not is_own:
            continue
        for r in list(syn.related or []) + list(syn.related_reverse or []):
            if r.title not in seen_r and len(out["related"]) < limit_related:
                seen_r.add(r.title)
                out["related"].append(r.title)
        for d in syn.domains or []:
            if d.title not in seen_d:
                seen_d.add(d.title)
                out["domains"].append(d.title)
        for s in syn.senses or []:
            name = getattr(s, "name", None)
            if name and name not in out["synonyms"]:
                out["synonyms"].append(name)
    return out


# ── что говорит RWN про ПАРУ понятий ───────────────────────────────────

def rwn_pair(a: str, b: str, depth: int = 2) -> Optional[Dict]:
    """Кратчайший путь между понятиями по синсетам RuWordNet (≤depth шагов).

    Возвращает {steps:[{step,title}], length, quote} или None.
    """
    p = lt.path(a, b, maxdepth=depth)
    if not p:
        return None
    return {"steps": [{"step": k, "title": t} for k, t in p],
            "length": len(p),
            "quote": " ─ ".join("%s[%s]" % (t, k) for k, t in p)}


# ── запись добытого ────────────────────────────────────────────────────

def _rel_weight(length: int) -> int:
    """Чем длиннее путь, тем слабее связь (255 — прямой сосед)."""
    return max(40, 255 - 60 * max(0, length - 1))


def _single_word(term: str) -> bool:
    """Одно слово (без пробелов и запятых) — только такие соседи
    становятся отдельными карточками: фраза-заголовок синсета ("ПАРКОВКА
    АВТОТРАНСПОРТА") — это описание смысла, а не новое слово базы."""
    t = (term or "").strip()
    return bool(t) and not any(ch in t for ch in " ,;:()")


# Порог полисемии для ДОМЕНОВ: синсетов у слова много -> его домены
# относятся к РАЗНЫМ значениям («станция» — 30 синсетов: вокзал,
# космическая станция, электрическая станция, биологическая станция...).
# Сваливать 15 доменов в одну карточку — значит портить базу.
# Ложная связь хуже отсутствующей.
MAX_SYNSETS_FOR_DOMAINS = 8
# Сколько СВОИХ значений терпит слово, чтобы его связи ещё что-то значили.
# Проверено на данных: «сторона» (5 своих: мнение, ориентирование,
# направление…) — солянка; «станция» (3 своих) и «остановка» (2) — связи
# осмысленные и пишутся.
MAX_OWN_SYNSETS = 4


def _too_polysemous(concept: str) -> bool:
    """Слишком много СВОИХ значений у слова — связи ничего не говорят.

    Счём только «свои» синсеты (см. _own_synset_ids): у полисемного слова
    чужие значения («остановка» — кровотечения) уже отсечены. Но если
    своих значений всё равно много (больше MAX_OWN_SYNSETS) — связи и
    домены — сборная солянка, не пишем.
    """
    try:
        own = _own_synset_ids(concept)
        if own is not None:
            return len(own) > MAX_OWN_SYNSETS
        return len(lt.synsets_of(concept)) > MAX_SYNSETS_FOR_DOMAINS
    except Exception:  # noqa: BLE001 - нет словаря — не мешаем
        return False


def _id_of(writer, lemma: str) -> int:
    """id сущности в черновике/базе по лемме (0 — нет)."""
    if writer is None:
        return 0
    meta = writer._entity_cache.get(lemma)
    if isinstance(meta, dict) and meta.get("id"):
        return int(meta["id"])
    canon, ex = writer.find_existing(lemma)
    if isinstance(ex, dict) and ex.get("id"):
        return int(ex["id"])
    return 0


def _syn(writer, a: str, b: str, rel: str, weight: int,
         quote: str = "", source: str = "rwn") -> bool:
    """Записать направленный синапс a -[rel]-> b с цитатой-источником."""
    if writer is None:
        return False
    sa, sb = _id_of(writer, a), _id_of(writer, b)
    if not sa or not sb or sa == sb:
        return False
    writer.add_synapse(sa, sb, rel, weight)
    # цитата — на ребро в черновике (проверяемость: любой вывод — фактом).
    # Источник инструмента (rwn) сильнее случайного состояния учителя
    # (cur_sentence/cur_source_type от прошлого текста), поэтому явно
    # переписываем провенанс, а не только заполняем пустое.
    for s in writer.draft.get("synapses", []):
        if (int(s.get("source")) == sa and int(s.get("target")) == sb
                and s.get("rel") == rel):
            if quote:
                s["quote"] = quote[:240]
            if source:
                s["source_type"] = source
            s.setdefault("condition", "")
            s.setdefault("origin", "rwn")
            break
    return True


def _relate(writer, a: str, b: str, weight: int, quote: str = "",
            source: str = "rwn", condition: str = "") -> bool:
    """Записать ассоциативную связь a ~ b в поле карточки `relate`.

    Провенанс (quote/source_type/condition) кладётся рядом в `relate_meta`;
    направленного ребра-синапса с именем RELATED больше не плодим.
    """
    if writer is None:
        return False
    sa, sb = _id_of(writer, a), _id_of(writer, b)
    if not sa or not sb or sa == sb:
        return False
    ok = writer.add_relate(sa, sb, weight=weight, quote=quote,
                           source_type=source, condition=condition,
                           origin="rwn")
    return bool(ok)


def mine(concepts: List[str], writer=None, depth: int = 2,
         dry: bool = False, max_related: int = 12,
         use_autobuild: bool = True) -> Dict:
    """Добыть связи для concepts и записать их в writer (если он дан).

    Карточки понятий собирает ОДИН сборщик — tools/cards_autobuild
    (единый путь для учителя и для Task3): описание из RuWordNet →
    Викисловаря → Википедии, канон-синонимы, теги стиля, полисемия
    (по карточке на значение). Спорные карточки возвращаются в
    результате 'spornye' — их кладут в карантин (tools/cards_quarantine).
    """
    stats = {"concepts": len(concepts), "parents": 0, "related": 0,
             "domains": 0, "paths": 0, "synonyms": 0, "shared_domain": 0,
             "cards": 0, "aliases": 0, "spornye": 0}
    facts = {c: rwn_facts(c) for c in concepts}
    spornye: List[Dict] = []

    # 0. КАРТОЧКИ — через общий автосборщик (если он доступен)
    if use_autobuild:
        try:
            from tools import cards_autobuild as ca
        except Exception:
            ca = None
        if ca is not None:
            for c in concepts:
                try:
                    cards, aliases, sp = ca.build_cards(c)
                except Exception:
                    continue
                spornye.extend(sp)
                stats["spornye"] += len(sp)
                for a in aliases:
                    stats["aliases"] += 1
                    if a.get("action") == "синоним" and writer is not None \
                            and not dry:
                        # слово — форма существующего (канон): оно уже
                        # в синонимах карточки канона (cards_autobuild
                        # их прописал), в writer достаточно пометить
                        pass
                for card in cards:
                    fields = {"kind": "entity"}
                    if card.get("description"):
                        fields["description"] = card["description"]
                    if card.get("synonyms"):
                        fields["synonyms"] = card["synonyms"]
                    if card.get("relate"):
                        fields["relate"] = card["relate"]
                    par = card.get("parent")
                    if par:
                        fields["parent_source"] = "autobuild"
                        fields["parent_quote"] = "autobuild: %s -> %s" % \
                            (card.get("lemma"), par)
                    if not dry and writer is not None:
                        writer.add_entity(card.get("lemma"), fields,
                                          parent=par)
                        stats["cards"] += 1
                        if par:
                            if not ca._base_lookup(par):
                                writer.add_entity(par, {"kind": "class"})
                            if _syn(writer, card.get("lemma"), par, "IS_A", 255,
                                    quote="autobuild: %s -> %s"
                                    % (card.get("lemma"), par)):
                                stats["parents"] += 1

    def _add(lemma, fields, parent=None):
        if dry or writer is None:
            return None
        return writer.add_entity(lemma, fields, parent=parent)

    # 1. Карточки: description / synonyms / гипероним-родитель
    for c, f in facts.items():
        if use_autobuild:
            # карточка уже сделана автосборщиком выше — второй раз
            # не пишем (иначе пустые описания и лишние родители)
            continue
        fields = {"kind": "entity"}
        if f["definition"]:
            fields["description"] = f["definition"][:220]
        syn = [s for s in f["synonyms"]
               if s.lower() != c.lower() and len(s) <= 40]
        if syn:
            fields["synonyms"] = syn[:8]
            stats["synonyms"] += 1
        parent = f["hypernyms"][0] if f["hypernyms"] else ""
        if parent:
            fields["parent_source"] = "rwn"
            fields["parent_quote"] = "hypernym: %s -> %s" % (c, parent)
        _add(c, fields, parent=parent or None)
        if parent:
            stats["parents"] += 1
            if not dry:
                _add(parent, {"kind": "class"})
                if _syn(writer, c, parent, "IS_A", 255,
                        quote="hypernym: %s -> %s" % (c, parent)):
                    pass

    # 2. RELATED: соседи синсетов. Карточкой становится только ОДНО слово
    #    ("светофор", "водить"), а не фраза-заголовок синсета.
    #    У полисемного слова соседи — из РАЗНЫХ значений («станция» ->
    #    и бензин, и биология): такую связь не отличить от верной,
    #    поэтому не пишем вовсе (ложная связь хуже отсутствующей).
    for c, f in facts.items():
        if _too_polysemous(c):
            stats["related_skipped"] = \
                stats.get("related_skipped", 0) + 1
            continue
        for r in f["related"][:max_related]:
            rl = r.lower()
            if not _single_word(rl):
                continue
            if not dry and writer is not None and not _id_of(writer, rl):
                _add(rl, {"kind": "entity"})
            if _relate(writer, c, rl, 150,
                       quote="related(%s) = %s" % (c, r),
                       source="rwn", condition="rwn:related"):
                stats["related"] += 1
                stats["relate"] = stats.get("relate", 0) + 1

    # 3. DOMAIN: понятие -> его домен (общий класс-место, где оно живёт)
    #    Но если слово слишком полисемично, домены — сборная солянка из
    #    разных значений («станция» -> и биология, и космонавтика): не пишем.
    for c, f in facts.items():
        if _too_polysemous(c):
            stats["domains_skipped"] = \
                stats.get("domains_skipped", 0) + 1
            continue
        for d in f["domains"]:
            dl = d.lower()
            if not dry and writer is not None and not _id_of(writer, dl):
                _add(dl, {"kind": "class"})
            if _syn(writer, c, dl, "DOMAIN", 200,
                    quote="domain(%s) = %s" % (c, d)):
                stats["domains"] += 1

    # 4. Путь между парой понятий (кратчайший по синсетам) -> RELATED
    for i, a in enumerate(concepts):
        for b in concepts[i + 1:]:
            if a == b:
                continue
            p = rwn_pair(a, b, depth=depth)
            if p:
                stats["paths"] += 1
                if _relate(writer, a, b, _rel_weight(p["length"]),
                           quote=p["quote"], source="rwn_path",
                           condition="path:%d" % p["length"]):
                    stats["relate"] = stats.get("relate", 0) + 1

    # 5. ОБЩИЙ ДОМЕН двух понятий — тоже связь (соседство по месту)
    for i, a in enumerate(concepts):
        for b in concepts[i + 1:]:
            dom = lt.via_domain(a, b)
            if dom:
                stats["shared_domain"] += 1
                if _relate(writer, a, b, 120,
                           quote="общий домен: %s" % dom, source="rwn_domain",
                           condition="shared_domain"):
                    stats["relate"] = stats.get("relate", 0) + 1
    return {"stats": stats, "facts": facts, "spornye": spornye}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="RWN: добыть связи для понятий")
    ap.add_argument("concepts", nargs="*", default=None,
                    help="понятия (по умолчанию — из --text)")
    ap.add_argument("--text", default=None, help="файл с текстом")
    ap.add_argument("--depth", type=int, default=2)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    concepts = list(args.concepts or [])
    if not concepts and args.text:
        text = open(args.text, encoding="utf-8").read()
        from teachers.train_text import TextTeacher
        tt = TextTeacher.__new__(TextTeacher)
        concepts = tt._extract_concepts(text)
    if not concepts:
        print("нет понятий", file=sys.stderr)
        return 2

    res = mine(concepts, dry=True, depth=args.depth)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    for c, f in res["facts"].items():
        print("==", c)
        if f["definition"]:
            print("   опр.:", f["definition"][:150])
        if f["hypernyms"]:
            print("   родитель:", f["hypernyms"][:3])
        if f["domains"]:
            print("   домен:", f["domains"][:3])
        if f["related"]:
            print("   related:", f["related"][:8])
        if f["synonyms"]:
            print("   синонимы:", f["synonyms"][:6])
    print("\nИТОГО:", json.dumps(res["stats"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
