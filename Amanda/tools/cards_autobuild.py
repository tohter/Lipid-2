#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""АВТОСБОРЩИК КАРТОЧЕК ПОНЯТИЙ (только чтение источников, без сети, без LLM).

Собирает карточку по слову из локальных энциклопедических источников:
  description — толкование синсета RuWordNet, иначе lead Викисловаря;
  parent      — гипероним синсета RuWordNet (одна ступень), иначе None;
  synonyms    — senses синсета + синонимы rusynonyms (с фильтром);
  relate      — related синсета + антонимы rusynonyms (тег [ant]);
  теги        — [slang] / [childish] по словарям ниже, [ant] только в relate.

Что собрать не удалось — попадает в spornye.json с причиной (там решает модель).
В базу НИЧЕГО не пишет.

Запуск:
  cd /home/tohter/LipidQwen && .venv/bin/python Amanda/tools/cards_autobuild.py --word кошка
  .venv/bin/python Amanda/tools/cards_autobuild.py --words "кошка собака бегемот"
  .venv/bin/python Amanda/tools/cards_autobuild.py --list words.txt --out cards_ready.json
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AMANDA = os.path.dirname(HERE)
ROOT = os.path.dirname(AMANDA)
# Amanda идёт ПЕРВОЙ: в корне есть свой пакет teachers и он перекрывает
# Amanda/teachers, если поставить ROOT раньше.
if AMANDA not in sys.path:
    sys.path.insert(0, AMANDA)
if ROOT not in sys.path:
    sys.path.append(ROOT)

from teachers import lexicon as lex  # noqa: E402
from tools.facts_probe import (  # noqa: E402
    _SYN, _ANT, _sqlite_lead, WIKT, WIKI, _clean_graph)

MAX_GRAPH = 25

# --- теги -----------------------------------------------------------------
# Сленг/просторечие: ставим [slang]. Список — по источникам (Викисловарь
# даёт помету «сниж.»), здесь только то, что проверено вручную.
SLANG = {
    "тачка", "колымага", "драндулет", "велик", "мопед", "байк",
    "баранка", "сарай", "лихач", "трамка", "тормаз", "движок",
    "точило", "шайба", "рогатка", "ржавая", "ведро", "железка",
}
# Детское слово-заменитель (ребёнок зовёт предмет вместо обычного слова).
# ВНИМАНИЕ: уменьшительные формы от леммы (самолётик, тротуарчик,
# скрепочка, карандашик, автобусик, бегемотик, канареечка, тормозок,
# ножнички) сюда НЕ входят — их вообще не пишем, см. _is_diminutive().
CHILDISH = {
    "бибика", "мурлыка", "киса", "киска", "бобик", "авка", "гавка",
    "мяу", "тявка", "дядя", "тётя",
}
# Слова-«заглушки»: родитель с таким именем ничего не классифицирует.
GENERIC_PARENTS = {
    "место", "объект", "предмет", "вещь", "нечто", "количество",
    "часть", "совокупность", "явление", "понятие", "нечто такое",
}
# Уменьшительные суффиксы: лемма + суффикс = форма того же слова.
DIM_SUFFIX = ("ик", "чик", "ок", "очк", "ечк", "ишк", "ушк", "юшк")


# Слова-«мусор» в графе rusynonyms (омонимы, ругательства, латиница,
# другая часть речи) — не берём ни при каких условия́х.
GRAPH_BLACKLIST = {
    "групповуха", "мосасыкл", "сарай", "богатырь", "driver",
    "нескладуха", "несоответствие", "пастель", "секатор", "дневка",
    "трелевочник", "втыкать", "горбатиться", "крот", "железный",
    "влюбиться", "вздорить", "давалка", "выдра", "дрек", "друг",
    "животное", "жить", "захват", "борт", "оружие", "физическое",
}


TAG_RE = __import__("re").compile(r"^\[([a-z]+)\]")


def split_tag(word):
    """'[slang]колымага' → ('slang', 'колымага'); без тега → (None, word)."""
    m = TAG_RE.match(word)
    if m:
        return m.group(1), word[m.end():]
    return None, word


def norm(s):
    return s.replace("ё", "е").replace("Ё", "Е").lower()


def _is_diminutive(lemma, word):
    """word — уменьшительная форма от lemma? (самолётик от самолёт)."""
    a, b = norm(lemma), norm(word)
    if a == b:
        return False
    if not b.startswith(a):
        return False
    tail = b[len(a):]
    if len(tail) > 6:
        return False
    return any(tail == s or tail.startswith(s[:2]) for s in DIM_SUFFIX)


def _tag(word, lem):
    w = word.strip()
    n = norm(w)
    if n in {norm(x) for x in SLANG}:
        return "[slang]" + w
    if n in {norm(x) for x in CHILDISH}:
        return "[childish]" + w
    return w


def _clean_word(w, lem):
    """Отсеять слова, которые не должны попасть в synonyms/relate."""
    w = w.strip().lower()
    if len(w) < 2 or "?" in w or w.startswith("-"):
        return None
    if w == lem.lower():
        return None
    if norm(w) == norm(lem):
        return None
    if not all("а" <= c <= "я" or c == "ё" or c in "- " for c in w):
        return None  # латиница / цифры — нельзя (§6.7)
    if _is_diminutive(lem, w):
        return None  # уменьшительная форма — не синоним (§2.1)
    return w


def _rwn_synset(word):
    """Синсет RuWordNet через lexicon (там орфография ё→е и кэш).
    Если синсетов несколько — берём тот, где лемма есть в senses И их
    номер однозначен; иначе None (слово полисемное — решит модель)."""
    try:
        synsets = lex._synsets_of(word.strip().lower())
    except Exception:
        synsets = None
    if not synsets:
        return None
    if len(synsets) > 1:
        # Полисемное слово: пусть значение выберет pick_synset (он сверяет
        # синсеты с толкованием Викисловаря). Если его выбор не считается
        # надёжным — оставляем модель.
        try:
            picked = lex.pick_synset(word.strip().lower(), use_wikt=True)
        except Exception:
            picked = None
        if not picked:
            return None
        # надёжен только выбор, где лемма — главное слово синсета,
        # а не соседний член синонимического ряда («кошачьи» для «кошки»)
        picked_n = norm(picked.get("title", "").split(",")[0])
        if norm(word) not in {norm(n) for n in picked.get("senses", [])}:
            return None
        synsets = [picked]
    s = synsets[0]
    try:
        wid = s["id"].rsplit("-", 1)[0]
        import ruwordnet
        rwn = ruwordnet.RuWordNet()
        syn = rwn.get_synset_by_id(s["id"])
        related = [r.title.strip() for r in (syn.related or [])] if syn else []
        antonyms = [a.title.strip() for a in (syn.antonyms or [])] if syn else []
    except Exception:
        related, antonyms = [], []
    return {
        "id": s.get("id", ""),
        "definition": (s.get("definition") or "").strip(),
        "senses": list(s.get("senses") or []),
        "hypernyms": list(s.get("hypernyms") or []),
        "related": related,
        "antonyms": antonyms,
    }


def _agrees(synset_definition, lead):
    """Совпадает ли толкование синсета с lead статьи по смыслу?"""
    if not synset_definition or not lead:
        return False
    import re
    wa = {w for w in re.findall(r"[\w\u0400-\u04ff]+", norm(synset_definition))
          if len(w) >= 5}
    wb = {w for w in re.findall(r"[\w\u0400-\u04ff]+", norm(lead))
          if len(w) >= 5}
    if not wa or not wb:
        return False
    if len(wa & wb) >= 2:
        return True
    # однокоренные: "электрическая" ~ "электрический", "безрельсовая" ~
    # "безрельсовый" — сравниваем по сухой основе (без 2 букв окончания)
    sa = {w[:max(4, len(w) - 3)] for w in wa}
    sb = {w[:max(4, len(w) - 3)] for w in wb}
    return len(sa & sb) >= 1


def build_card(word):
    """Карточка + причина, если спорная. Возвращает (card, reason|None)."""
    lem = word.strip().lower()
    card = {
        "lemma": lem,
        "description": "",
        "parent": None,
        "synonyms": [],
        "relate": [],
    }
    reasons = []

    synset = _rwn_synset(lem)
    if synset is None:
        reasons.append("полисемное или нет в RuWordNet: реши сама")
        # всё по слову неоднозначно — отдаём пустую заготовку,
        # чтобы модель/человек заполнили сами, а не мусор от графа

    if synset is None:
        return card, "; ".join(reasons)

    # Проверка: синсет совпадает с толкованием Викисловаря/Википедии.
    # Если нет — скорее всего выбрано НЕ то значение слова (остановка
    # бывает и «прекратить действие»). Такое собирать нельзя — модель.
    lead_check = (_sqlite_lead(WIKT, lem)
                  or _sqlite_lead(WIKI, lem.capitalize())
                  or _sqlite_lead(WIKI, lem) or "")
    if synset["definition"] and lead_check and \
            not _agrees(synset["definition"], lead_check):
        reasons.append("значение не подтверждено толкованием: реши сама")
        return card, "; ".join(reasons)

    if synset:
        card["description"] = synset["definition"]
        if synset["hypernyms"]:
            card["parent"] = synset["hypernyms"][0].lower()
        for s in synset["senses"]:
            cw = _clean_word(s, lem)
            if cw and cw not in card["synonyms"]:
                card["synonyms"].append(_tag(cw, lem))
        for r in synset["related"]:
            first = r.split(",")[0].split("(")[0].strip()
            cw = _clean_word(first, lem)
            if cw and cw not in card["relate"]:
                card["relate"].append(_tag(cw, lem))

    # description: если у синсета пусто — lead Викисловаря, потом Википедии
    if not card["description"]:
        w = _sqlite_lead(WIKT, lem)
        if not w:
            w = _sqlite_lead(WIKI, lem.capitalize()) or _sqlite_lead(WIKI, lem)
        if w:
            card["description"] = w
        else:
            reasons.append("нет толкования")

    # parent: если RuWordNet молчит — из lead Викисловаря «из семейства ...»
    if not card["parent"]:
        w = _sqlite_lead(WIKT, lem) or ""
        for marker in ("из семейства", "семейства"):
            if marker in w:
                tail = w.split(marker, 1)[1].strip().strip(".,;:")
                tail = tail.split(" ")[0].strip(".,;:")
                if tail and not _is_diminutive(lem, tail):
                    card["parent"] = tail.lower()
                    break
    if not card["parent"]:
        reasons.append("нет родителя")
    elif norm(card["parent"]) in {norm(x) for x in GENERIC_PARENTS}:
        reasons.append("родитель-заглушка: %s" % card["parent"])

    # синонимы из графа rusynonyms — прямые соседи леммы.
    # 1) всегда берём то, что совпало с синсетом, или пометное (сленг/детское);
    # 2) если синсет одноле́ммный (синонимов нет) — берём и соседей,
    #    но только отфильтрованных: без латиницы, без уменьшительных,
    #    без чёрного списка.
    graph = _SYN.get(norm(lem)) or set()
    known = {norm(split_tag(x)[1]) for x in card["synonyms"]}
    need_fill = not card["synonyms"]
    for g in _clean_graph(graph, MAX_GRAPH):
        cw = _clean_word(g, lem)
        if not cw or norm(cw) in known or len(card["synonyms"]) >= 12:
            continue
        if norm(cw) in {norm(x) for x in GRAPH_BLACKLIST}:
            continue
        tagged = norm(cw) in {norm(x) for x in SLANG} or \
            norm(cw) in {norm(x) for x in CHILDISH}
        if tagged or need_fill:
            card["synonyms"].append(_tag(cw, lem))
            known.add(norm(cw))
            if need_fill and len(card["synonyms"]) >= 4:
                break

    # антонимы — только из antonyms.adjlist, только в relate, с тегом [ant]
    ants = _clean_graph(_ANT.get(norm(lem)) or set(), 10)
    have = {norm(x) for x in card["relate"]}
    for a in ants:
        cw = _clean_word(a, lem)
        if not cw:
            continue
        tagged = "[ant]" + cw
        if tagged in card["relate"]:
            continue
        if norm(cw) in have:
            # то же слово уже есть в relate без тега — пометить, а не дублить
            card["relate"] = [tagged if norm(x) == norm(cw) else x
                              for x in card["relate"]]
            continue
        card["relate"].append(tagged)

    if not card["synonyms"]:
        reasons.append("нет синонимов")
    if len(card["relate"]) > 8:
        card["relate"] = card["relate"][:8]

    return card, ("; ".join(reasons) if reasons else None)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--word")
    ap.add_argument("--words")
    ap.add_argument("--list", help="файл со словами (по одному в строке)")
    ap.add_argument("--out", default=os.path.join(HERE, "..", "New Task",
                                                 "Task3", "cards_ready.json"))
    args = ap.parse_args(argv[1:])

    words = []
    if args.word:
        words = [args.word]
    elif args.words:
        words = args.words.split()
    elif args.list:
        with open(args.list, encoding="utf-8") as fh:
            words = [w.strip() for w in fh if w.strip()]

    if not words:
        sys.stderr.write("usage: cards_autobuild.py --word X | --words 'a b c' "
                         "| --list file.txt\n")
        return 2

    ready, sporn = [], []
    for w in words:
        card, reason = build_card(w)
        if reason:
            sporn.append({"card": card, "reason": reason})
        else:
            ready.append(card)

    out = os.path.abspath(args.out)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(ready + [s["card"] for s in sporn], fh,
                  ensure_ascii=False, indent=1)
    sporn_path = os.path.join(os.path.dirname(out), "spornye.json")
    with open(sporn_path, "w", encoding="utf-8") as fh:
        json.dump(sporn, fh, ensure_ascii=False, indent=1)

    print("готово: %d  спорных: %d" % (len(ready), len(sporn)))
    for s in sporn:
        print(" -", s["card"]["lemma"], "::", s["reason"])
    print("файлы:", out, sporn_path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
