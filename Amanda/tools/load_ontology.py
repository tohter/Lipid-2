#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ОНТОЛОГИЯ (наследование) ИЗ WIKIDATA: P279/P171 → data/classes.json.

Видение пользователя: «онтология/наследование — из Викидаты». Движок Amanda
не знает предметных слов — иерархию классов он берёт из Wikidata, а не хранит:

  * **P279** (subclass of, «подкласс thereof») — иерархия для техники,
    транспортных средств и прочих классов (транспорт сводится к Q42889);
  * **P171** (parent taxon, «родовойtaxon») — линнеевская лестница
    биологических видов (кошка → кошачьи → … → животные).

Инструмент НЕ хардкодит предметных слов в учителе: леммы он берёт из базы
(`data/lipid_base.json`) или из seed-файла-подборки. Для каждой леммы:

  1. ищет QID через `wbsearchentities` (language=ru, лучший кандидат);
  2. поднимается вверх по родителям (P279, при его отсутствии — P171),
     собирая цепочку классов с русскими метками;
  3. пишет `data/classes.json`: {лемма: {qid, label, ancestors:[…]}}.

Сеть разрешена (Wikidata API), но леммы — это данные, а не код учителя.

Запуск:
  python tools/load_ontology.py                       # все леммы базы
  python tools/load_ontology.py --seed data/ontology_seed.txt
  python tools/load_ontology.py --prop P171            # биология
  python tools/load_ontology.py --limit 20
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_BASE = os.path.join(_ROOT, "data", "lipid_base.json")
_OUT = os.path.join(_ROOT, "data", "classes.json")
_UA = "Amanda/0.1 (load_ontology)"
_ENTITY_URL = "https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"
_SEARCH_URL = "https://www.wikidata.org/w/api.php"


def _get_entity(qid: str, retries: int = 4) -> dict:
    """EntityData JSON с ретраями на 429 (как в скриптах ветки Wikidata)."""
    url = _ENTITY_URL.format(qid=qid)
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429 and i < retries - 1:
                time.sleep(1.5 * (i + 1))
                continue
            raise
        except Exception as e:  # сеть/таймаут — тоже пробуем снова
            last = e
            if i < retries - 1:
                time.sleep(1.0 * (i + 1))
                continue
            raise
    raise last


def _label(ent: dict) -> str:
    """Русская метка, иначе английская, иначе «?»."""
    lab = ent.get("labels", {})
    for k in ("ru", "en"):
        if k in lab and isinstance(lab[k], dict):
            return lab[k].get("value", "?")
    return "?"


def _prop_ids(ent: dict, prop: str) -> list:
    """QID родителей по свойству (P279/P171). Формат current EntityData:
    datavalue.value == {"entity-type": "item", "id": "Q…"}; на всякий
    случай принимаем и строковый вариант (старый формат)."""
    out = []
    for claim in ent.get("claims", {}).get(prop, []) or []:
        mv = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
        if isinstance(mv, dict) and mv.get("id"):
            out.append(mv["id"])
        elif isinstance(mv, str):
            out.append(mv)
    return out


def search_qid(term: str, retries: int = 4) -> str | None:
    """wbsearchentities → лучший QID для русской леммы (или None).

    С ретраями на 429 (при пакетном запуске API лимитирует частоту).
    """
    params = urllib.parse.urlencode({
        "action": "wbsearchentities", "search": term,
        "language": "ru", "type": "item", "format": "json", "limit": 5})
    url = _SEARCH_URL + "?" + params
    for i in range(retries):
        req = urllib.request.Request(url, headers={"User-Agent": _UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < retries - 1:
                time.sleep(1.5 * (i + 1))
                continue
            return None
        except Exception:
            if i < retries - 1:
                time.sleep(1.0 * (i + 1))
                continue
            return None
    else:
        return None
    hits = data.get("search", []) or []
    if not hits:
        return None
    # Лучший кандидат — первый (Wikidata ранжирует по релевантности).
    return hits[0].get("id")


def collect_hierarchy(start_qid: str, prop: str, max_depth: int = 6,
                      fallback_prop: str = "P171") -> list:
    """BFS вверх по родителю (`prop`), собирая цепочку {qid, label}.

    Если у сущности нет родителей по `prop` (например, P279), пробуем
    `fallback_prop` (P171) — это и есть «онтология из P279/P171».
    """
    def _parents(qid: str) -> list:
        ent = _get_entity(qid).get("entities", {}).get(qid, {})
        ids = _prop_ids(ent, prop)
        if not ids and fallback_prop and fallback_prop != prop:
            ids = _prop_ids(ent, fallback_prop)
        return ids

    seen = {start_qid}
    frontier = [start_qid]
    out = []
    depth = 0
    while frontier and depth < max_depth:
        nxt = []
        for qid in frontier:
            try:
                parents = _parents(qid)
            except Exception:
                parents = []
            for p in parents:
                if p in seen:
                    continue
                seen.add(p)
                try:
                    pent = _get_entity(p).get("entities", {}).get(p, {})
                    lab = _label(pent)
                except Exception:
                    lab = "?"
                out.append({"qid": p, "label": lab})
                nxt.append(p)
                time.sleep(0.15)
        frontier = nxt
        depth += 1
    return out


def map_lemma(lemma: str, prop: str, depth: int = 6) -> dict | None:
    """Лемма → {qid, label, prop, ancestors} или None (нет в Wikidata)."""
    qid = search_qid(lemma)
    if not qid:
        return None
    ent = _get_entity(qid).get("entities", {}).get(qid, {})
    if not ent:
        return None
    ancestors = collect_hierarchy(qid, prop, max_depth=depth)
    return {
        "qid": qid,
        "label": _label(ent),
        "prop": prop,
        "ancestors": ancestors,
    }


def _base_lemmas() -> list:
    """Леммы сущностей из базы (порядок как в файле), пары (ключ, термин)."""
    if not os.path.exists(_BASE):
        return []
    with open(_BASE, encoding="utf-8") as f:
        base = json.load(f)
    return [(k, k) for k, m in base.get("entities", {}).items()
            if isinstance(m, dict) and m.get("id")]


def _seed_lemmas(path: str) -> list:
    """Подборка из seed-файла: строка «лемма[ TAB поисковый термин]».

    Ключом classes.json служит ЛЕМА (левая часть, совпадает с базой), а
    поиск в Wikidata идёт по ПРАВОЙ части (натуральной фразе). Если табуляции
    нет, термин равен лемме. Строки с # — комментарии.
    """
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if "\t" in line:
                key, term = line.split("\t", 1)
                out.append((key.strip(), term.strip()))
            else:
                out.append((line.strip(), line.strip()))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Онтология из Wikidata P279/P171")
    ap.add_argument("--seed", help="файл-подборка лемм (иначе — все из базы)")
    ap.add_argument("--prop", default="P279", choices=["P279", "P171"],
                    help="свойство иерархии (по умолчанию P279)")
    ap.add_argument("--limit", type=int, default=0,
                    help="ограничить число лемм (0 — все)")
    ap.add_argument("--depth", type=int, default=6,
                    help="глубина обхода иерархии (меньше — быстрее)")
    ap.add_argument("--out", default=_OUT, help="куда писать classes.json")
    args = ap.parse_args(argv)

    lemmas = _seed_lemmas(args.seed) if args.seed else _base_lemmas()
    if args.limit:
        lemmas = lemmas[:args.limit]
    if not lemmas:
        print("нет лемм (проверьте --seed или data/lipid_base.json)")
        return 1

    print(f"Онтология: {len(lemmas)} лемм, свойство {args.prop}, глубина {args.depth}")
    classes = {}
    for i, (key, term) in enumerate(lemmas, 1):
        try:
            info = map_lemma(term, args.prop, depth=args.depth)
        except Exception as e:
            print(f"  [{i}/{len(lemmas)}] {key}: ошибка {e}")
            time.sleep(1.0)
            continue
        if info is None:
            print(f"  [{i}/{len(lemmas)}] {key}: нет в Wikidata")
            continue
        anc = ", ".join(a["label"] for a in info["ancestors"][:4])
        print(f"  [{i}/{len(lemmas)}] {key} -> {info['qid']} "
              f"({info['label']}): {anc}")
        classes[key] = info
        time.sleep(0.3)

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(classes, f, ensure_ascii=False, indent=1)
    print(f"\nЗаписано {len(classes)} классов в {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())