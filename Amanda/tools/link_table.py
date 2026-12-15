#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ТАБЛИЦА СВЯЗЕЙ МЕЖДУ ПОНЯТИЯМИ ПРЕДЛОЖЕНИЯ (два источника, без хардкода).

Вопрос Виктора: какие связи между словами предложения
«автомобиль, перекрёсток, остановился, красный» можно вытащить
средствами RuWordNet и Википедии — и какая цепочка доведёт до «светофора»
и до «правил дорожного движения».

Здесь нет ни одного предметного слова: только механика.

  RuWordNet (граф синсетов, рёбра в ОБЕ стороны):
    IS_A / HAS_ISA, RELATED (related + related_reverse), DOMAIN
    (domains + domain_items), HAS_PART / PART_OF, CAUSES / EFFECT.
    Синсеты понятия ищутся двумя способами: по формам (get_senses,
    с орфографическим отступлением ё->е) и по ГОЛОВНОМУ слову
    заголовка синсета («РЕГУЛИРУЕМЫЙ ПЕРЕКРЕСТОК» -> перекрёсток).
    Путь ищется BFS-ом; направление каждого шага сохраняется.

  Википедия (локальный индекс `wiki_index.sqlite`):
    статьи, где ОБА слова предложения встречаются в lead или в заголовке;
    статьи-заголовки («Правый поворот на красный свет») — главный сигнал.

Печатать можно таблицей (по умолчанию) или как JSON (`--json`).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Optional, Set, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("AMANDA_OFFLINE", "1")

_WN = None
_ID2SYN: Dict[str, object] = {}
_MORPH = None

#: Рёбра синсета: (имя шага, атрибут). RELATED смотрит в обе стороны
#: (related / related_reverse), DOMAIN тоже (domains / domain_items).
_EDGES = (
    ("IS_A", "hypernyms"),
    ("HAS_ISA", "hyponyms"),
    ("RELATED", "related"),
    ("RELATED", "related_reverse"),
    ("DOMAIN", "domains"),
    ("DOMAIN_ITEM", "domain_items"),
    ("HAS_PART", "meronyms"),
    ("PART_OF", "holonyms"),
    ("CAUSES", "causes"),
    ("EFFECT", "effects"),
)


def _wn():
    global _WN
    if _WN is None:
        from ruwordnet import RuWordNet
        _WN = RuWordNet()
        for s in _WN.synsets:
            _ID2SYN[s.id] = s
    return _WN


def _bare(text: str) -> str:
    """К виду сравнения: нижний регистр, ё->е (орфография RuWordNet)."""
    return (text or "").lower().replace("ё", "е").strip()


def _norm_forms(word: str) -> Set[str]:
    """Леммы слова (pymorphy, лениво), в орфографии сравнения: ё->е."""
    global _MORPH
    if _MORPH is None:
        from pymorphy3 import MorphAnalyzer
        _MORPH = MorphAnalyzer()
    return {_bare(p.normal_form) for p in _MORPH.parse((word or "").lower())}


def _edges(syn, max_fanout: int = 0) -> List[Tuple[str, str]]:
    """Рёбра синсета. `max_fanout` — не раскрывать рёбра-веера крупнее
    (`domain_items` у домена «АВТОМОБИЛЬНЫЙ ТРАНСПОРТ» — 367 соседей):
    такой переход — обобщение «всё, что относится к домену», он не нужен
    для цепочки (а вот обратный выбор домена «→ DOMAIN» остаётся)."""
    out: List[Tuple[str, str]] = []
    for kind, attr in _EDGES:
        if kind == "DOMAIN_ITEM":
            continue  # домен-веер — не шаг цепочки
        if max_fanout:
            lst = getattr(syn, attr) or []
            if len(lst) > max_fanout:
                continue
        for r in getattr(syn, attr) or []:
            if getattr(r, "id", None) in _ID2SYN:
                out.append((kind, r.id))
    return out


_SYNSETS_CACHE: Dict[str, Dict[str, Tuple[str, object]]] = {}


def synsets_of(word: str) -> Dict[str, Tuple[str, object]]:
    """Все синсеты понятия: `{id: (как найдено, синсет)}`.

    Два законных способа без доменных списков:
      sense — словоформа/лемма есть в RuWordNet (get_senses);
      head  — слово стоит ГОЛОВОЙ в заголовке синсета
              («РЕГУЛИРУЕМЫЙ ПЕРЕКРЕСТОК» — про перекрёсток).
    """
    wn = _wn()
    cached = _SYNSETS_CACHE.get(word)
    if cached is not None:
        return cached
    out: Dict[str, Tuple[str, object]] = {}
    for w in dict.fromkeys([word, word.replace("ё", "е"), word.lower()]):
        try:
            for sd in wn.get_senses(w) or []:
                out.setdefault(sd.synset.id, ("sense", sd.synset))
        except Exception:
            pass
    stems = _norm_forms(word)
    words_of_title: Dict[str, Set[str]] = {}
    for s in wn.synsets:
        tt = s.title or ""
        wt = words_of_title.get(tt)
        if wt is None:
            wt = set(_bare(tt).split())
            words_of_title[tt] = wt
        # содержательное вхождение: все слова слова есть в заголовке синсета
        # («РЕГУЛИРУЕМЫЙ ПЕРЕКРЕСТОК» — про перекрёсток) и заголовок не
        # длиннее слова больше чем на 2 слова (иначе «дорога» — про всё)
        if stems <= wt and len(wt) - len(stems) <= 2 and s.id not in out:
            out[s.id] = ("title", s)
        else:
            head = _bare(tt).split(" ")[0].strip("(),")
            if head in stems and s.id not in out:
                out[s.id] = ("head", s)
    _SYNSETS_CACHE[word] = out
    return out


_EDGES_CACHE: Dict[str, List[Tuple[str, str]]] = {}


def _edges_of(sid: str) -> List[Tuple[str, str]]:
    """Рёбра синсета по id с кэшем (обход зовёт их многократно)."""
    out = _EDGES_CACHE.get(sid)
    if out is None:
        out = _edges(_ID2SYN[sid])
        _EDGES_CACHE[sid] = out
    return out


_INVERSE = {
    "IS_A": "HAS_ISA", "HAS_ISA": "IS_A",
    "RELATED": "RELATED", "DOMAIN": "DOMAIN_ITEM",
    "DOMAIN_ITEM": "DOMAIN", "HAS_PART": "PART_OF",
    "PART_OF": "HAS_PART", "CAUSES": "EFFECT",
    "EFFECT": "CAUSES", "SAME": "SAME",
}


def path(a: str, b: str, maxdepth: int = 4,
         max_visit: int = 60000) -> Optional[List[Tuple[str, str]]]:
    """Кратчайший путь по синсетам RuWordNet: [(шаг, заголовок)] или None.

    Поиск ВСТРЕЧНЫЙ (bidirectional BFS): граф синсетов ветвится очень
    широко, обход в одну сторону от «автомобиля» до «остановиться»
    исчерпывался за минуту и ничего не находил. Здесь каждая сторона
    растёт только на один слой; как только слои встретились в узле —
    путь склеивается из двух половин.
    `max_visit` — предохранитель: лучше НЕТ связи, чем минута счёта.
    """
    wn = _wn()
    start = set(synsets_of(a))
    goal = set(synsets_of(b))
    if not start or not goal:
        return None
    if start & goal:
        return [("SAME", wn.get_synset_by_id(next(iter(start & goal))).title)]

    # pf[node] = (parent, step_kind, title_of_node)  — от a
    # pb[node] = (parent, step_kind, title_of_node)  — от b
    pf: Dict[str, Optional[Tuple[str, str, str]]] = {s: None for s in start}
    pb: Dict[str, Optional[Tuple[str, str, str]]] = {s: None for s in goal}
    fwd = list(start)
    back = list(goal)
    depth = 0
    while fwd and back and depth < maxdepth and len(pf) + len(pb) < max_visit:
        # расширяем МЕНЬШУЮ сторону
        if len(fwd) <= len(back):
            side, here, other, is_fwd = fwd, pf, pb, True
        else:
            side, here, other, is_fwd = back, pb, pf, False
        meet = None
        nxt = []
        for cur in side:
            for kind, nid in _edges_of(cur):
                if nid in here:
                    continue
                here[nid] = (cur, kind, _ID2SYN[nid].title)
                nxt.append(nid)
                if nid in other:
                    meet = nid
                    break
            if meet:
                break
        if meet is not None:
            return _assemble(pf, pb, meet, is_fwd)
        if is_fwd:
            fwd = nxt
        else:
            back = nxt
        depth += 1
    return None


def _assemble(pf, pb, meet: str, meet_from_fwd: bool):
    """Склеить путь a → meet (по pf) и meet → b (по pb, читая шаг назад)."""
    left: List[Tuple[str, str]] = []
    cur = meet
    while pf.get(cur):
        par, kind, title = pf[cur]
        left.append((kind, title))
        cur = par
    left.reverse()
    right: List[Tuple[str, str]] = []
    cur = meet
    while pb.get(cur):
        par, kind, title = pb[cur]
        # pb-шаг хранит «из par к цели»; читаем его в обратную сторону,
        # поэтому заголовок — родителя par (куда мы идём), шаг обратный
        right.append((_INVERSE.get(kind, kind), _ID2SYN[par].title))
        cur = par
    if not meet_from_fwd:
        pass
    return left + right


def direct(a: str, b: str) -> List[Tuple[str, str, str]]:
    """Прямые рёбра RuWordNet между любыми синсетами a и b (в одну сторону)."""
    sa, sb = synsets_of(a), synsets_of(b)
    titles = {sid: s.title for sid, (_, s) in sb.items()}
    out: List[Tuple[str, str, str]] = []
    for sid, (_, syn) in sa.items():
        for kind, nid in _edges(syn):
            if nid in sb:
                out.append((kind, syn.title, titles[nid]))
    return out


def neighbours(a: str) -> List[Tuple[str, str, str]]:
    """Всё, что RuWordNet прямо связывает с понятием a: (шаг, откуда, куда)."""
    out: List[Tuple[str, str, str]] = []
    for sid, (_, syn) in synsets_of(a).items():
        for kind, nid in _edges(syn):
            out.append((kind, syn.title, _ID2SYN[nid].title))
    return out


def via_domain(a: str, b: str) -> Optional[str]:
    """Общий домен RuWordNet: «оба в одном домене» — готовая связь-соседство."""
    sa, sb = synsets_of(a), synsets_of(b)
    for sid, (_, syn) in sa.items():
        for d in syn.domains or []:
            for sid2, (_, syn2) in sb.items():
                if any(x.id == d.id for x in syn2.domains or []):
                    return d.title
    return None


def wiki_pairs(words: List[str], limit: int = 5,
               min_hit: int = 1) -> List[Dict]:
    """Статьи локального индекса, где есть ОБА слова (в lead или заголовке).

    `min_hit` — сколько слов должны попасть В ЗАГОЛОВОК. При `min_hit=1`
    остаются статьи, чей заголовок сам содержит одно из слов («Правый
    поворот на красный свет»); статьи, где слова просто рядом в lead, —
    шум («Убийство Тупака Шакура»: там и такт и улица).
    """
    from tools import wiki_search as wsearch
    out = []
    for i, a in enumerate(words):
        for b in words[i + 1:]:
            try:
                rows = wsearch.search([a, b], limit=limit * 4)
            except Exception:
                rows = []
            for r in rows:
                if r["in_title"] < min_hit:
                    continue
                out.append({"a": a, "b": b, "title": r["title"],
                            "in_title": r["in_title"], "weight": r["weight"]})
            if len(out) > 200:
                break
    return out


def api_quotes(words: List[str], limit: int = 4) -> List[Dict]:
    """Спросить Википедию API: какие статьи связывают эти слова, и ЦИТАТА.

    Предложения ищутся сначала по ВСЕМ словам, затем по ПАРАМ: в одном
    предложении нередко стоят два слова из трёх («проехал перекрёсток на
    запрещённый сигнал светофора» — без слова «автомобиль»). Пара — тоже
    факт и цитата. Сеть — только если снят AMANDA_OFFLINE.
    """
    from tools import wiki_api
    if wiki_api.offline():
        return []
    query = " ".join(words)
    out = []
    for hit in wiki_api.search(query, limit=limit):
        sents = wiki_api.sentences(hit["title"], words)
        pairs = []
        if len(words) > 2:
            for i, a in enumerate(words):
                for b in words[i + 1:]:
                    if wiki_api.sentences(hit["title"], [a, b]):
                        pairs.append([a, b])
        out.append({"title": hit["title"], "query": query,
                    "snippet": hit["snippet"], "sentences": sents,
                    "pairs": pairs})
    return out


def _fmt_path(p: Optional[List[Tuple[str, str]]]) -> str:
    if not p:
        return "—"
    return " ─ ".join("%s[%s]" % (t, k) if t else k for k, t in p)


def table(words: List[str], depth: int = 4, min_hit: int = 1,
          use_api: bool = False) -> Dict:
    """Полная таблица: прямые связи, пути, общий домен, статьи Вики."""
    pairs = []
    for i, a in enumerate(words):
        for b in words[i + 1:]:
            d = direct(a, b)
            p = path(a, b, maxdepth=depth)
            pairs.append({
                "a": a, "b": b,
                "direct": [{"step": k, "from": f, "to": t} for k, f, t in d],
                "path": ([{"step": k, "title": t} for k, t in p]
                         if p else None),
                "domain": via_domain(a, b),
            })
    res = {
        "words": words,
        "pairs": pairs,
        "wiki": wiki_pairs(words, min_hit=min_hit),
    }
    if use_api:
        res["api"] = api_quotes(words)
    return res


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="связи между словами (RWN + Вики)")
    ap.add_argument("words", nargs="*", default=None)
    ap.add_argument("--depth", type=int, default=4)
    ap.add_argument("--min-hit", type=int, default=1,
                    help="сколько слов должны попасть в заголовок статьи")
    ap.add_argument("--api", action="store_true",
                    help="спросить Википедию API (нужна сеть)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--neighbours", action="store_true",
                    help="показать все прямые соседи каждого слова")
    args = ap.parse_args(argv)

    words = args.words or ["автомобиль", "перекрёсток", "остановиться",
                           "красный"]
    if args.neighbours:
        for w in words:
            print("== %s" % w)
            for kind, src, dst in neighbours(w):
                print("   %-11s %s -> %s" % (kind, src, dst))
        return 0

    res = table(words, depth=args.depth, min_hit=args.min_hit,
                use_api=args.api)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    print("ПОНЯТИЯ:", ", ".join(words))
    print()
    print("== RuWordNet: прямые связи ==")
    for p in res["pairs"]:
        for d in p["direct"]:
            print("  %s -[%s]-> %s" % (d["from"], d["step"], d["to"]))
    print()
    print("== RuWordNet: кратчайший путь (<=%d шагов) ==" % args.depth)
    for p in res["pairs"]:
        print("  %s → %s : %s" % (p["a"], p["b"],
                                  _fmt_path([(x["step"], x["title"])
                                             for x in p["path"]]
                                            if p["path"] else None)))
    print()
    print("== RuWordNet: общий домен ==")
    for p in res["pairs"]:
        if p["domain"]:
            print("  %s ~ %s : оба в домене «%s»" % (
                p["a"], p["b"], p["domain"]))
    print()
    print("== Википедия: статьи, где есть оба слова ==")
    seen = set()
    for w in res["wiki"]:
        key = (w["a"], w["b"], w["title"])
        if key in seen:
            continue
        seen.add(key)
        mark = "*" if w["in_title"] else " "
        print("  %s %s + %s → «%s» (в заголовке: %d, вес %.2f)" % (
            mark, w["a"], w["b"], w["title"], w["in_title"], w["weight"]))
    if res.get("api"):
        print()
        print("== Википедия API: цитаты ==")
        for a in res["api"]:
            print("  «%s»" % a["title"])
            for s in (a["sentences"] or [])[:3]:
                print("     *", s[:240])
    return 0


if __name__ == "__main__":
    sys.exit(main())
