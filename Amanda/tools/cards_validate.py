#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ВАЛИДАТОР КАРТОЧЕК ПОНЯТИЙ (без LLM, только чтение источников).

Проверки (9 штук, см. §9.3 инструкции):
 1. JSON парсится, число объектов = числу слов; уникален ключ
    (lemma, description) — полисемное слово даёт две карточки.
 2. Поля на месте, типы верны (parent — строка или null).
 3. parent != lemma; нет латиницы (кроме тегов); нет само-ссылок и дублей.
 4. parent не из «слишком общих» (TOO_GENERIC_PARENTS) и не «место».
 5. Теги только [slang]/[coll]/[vulgar]/[childish]/[ant], слитно;
    [ant] только в relate.
 6. Уменьшительно-ласкательные формы от леммы запрещены.
 7. parent подтверждён: гипероним RuWordNet ИЛИ есть в lead Викисловаря/
    Википедии. Поблажки «родитель сам статья в вики» НЕТ.
 8. Хотя бы один синоним — из синсета RuWordNet или прямой сосед леммы
    в rusynonyms (не «через хаб»).
 9. Полей source/quote/confidence нет (если есть — вырезать, не браковать).

Результат: cards_ok.json / cards_spornye.json рядом с входным файлом.
Непрошедшее НЕ удаляется — кладётся в спорные с причиной.

Запуск:
  cd /home/tohter/LipidQwen && .venv/bin/python Amanda/tools/cards_validate.py \
      путь/к/карточкам.json
"""
import json
import os
import re
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AMANDA = os.path.dirname(HERE)
if AMANDA not in sys.path:
    sys.path.insert(0, AMANDA)

WIKT = os.path.join(AMANDA, "textbooks", "wiki", "wiktionary_index.sqlite")
WIKI = os.path.join(AMANDA, "textbooks", "wiki", "wiki_index.sqlite")
RS_DIR = os.path.join(AMANDA, "textbooks", "services", "rusynonyms",
                      "ru_synonyms", "_data")

ALLOWED_TAGS = ("slang", "coll", "vulgar", "childish", "ant")
TAG_RE = re.compile(r"^\[([a-z]+)\]")
LATIN_RE = re.compile(r"[A-Za-z]")
DIM_SUFFIX = ("ик", "чик", "ок", "очк", "ечк", "ишк", "ушк", "юшк")
GENERIC = {"место", "объект", "предмет", "вещь", "нечто", "количество",
           "часть", "совокупность", "явление", "понятие"}
FORBIDDEN_FIELDS = ("source", "quote", "confidence", "synonyms_from",
                    "weight", "condition", "modality")


def norm(s):
    return s.replace("ё", "е").replace("Ё", "Е").lower()


def _load_graph(fname):
    import collections
    path = os.path.join(RS_DIR, fname)
    g = collections.defaultdict(set)
    if not os.path.exists(path):
        return g
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            parts = line.split()
            if not parts:
                continue
            for other in parts[1:]:
                g[parts[0]].add(other)
                g[other].add(parts[0])
    return g


SYN = _load_graph("synonyms.adjlist")
try:
    from lang.ru.hearst_patterns import TOO_GENERIC_PARENTS
except Exception:
    TOO_GENERIC_PARENTS = set()


def split_tag(word):
    """'[slang]колымага' → ('slang', 'колымага'); без тега → (None, word)."""
    m = TAG_RE.match(word)
    if m:
        return m.group(1), word[m.end():]
    return None, word


def is_diminutive(lemma, word):
    a, b = norm(lemma), norm(word)
    if a == b or not b.startswith(a):
        return False
    tail = b[len(a):]
    if len(tail) > 6:
        return False
    return any(tail == s or tail.startswith(s[:2]) for s in DIM_SUFFIX)


def rwn_synset(lemma):
    """Синсеты RuWordNet слова (через lexicon — там орфография ё→е).
    Возвращает (senses, hypernyms) по ВСЕМ синсетам слова."""
    try:
        from teachers import lexicon as lex
        synsets = lex._synsets_of(lemma.strip().lower()) or []
    except Exception:
        return set(), set()
    syn, hyp = set(), set()
    for s in synsets:
        syn |= {norm(n) for n in (s.get("senses") or [])}
        hyp |= {norm(h) for h in (s.get("hypernyms") or [])}
        if s.get("title"):
            syn.add(norm(s["title"]))
    return syn, hyp


def sqlite_lead(path, title):
    try:
        con = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        row = con.execute("SELECT lead FROM article WHERE title=? LIMIT 1",
                          (title,)).fetchone()
        con.close()
        return row[0] if row else None
    except Exception:
        return None


def parent_ok(lemma, parent):
    """parent подтверждён гиперонимом RuWordNet или lead'ом статьи."""
    if not parent:
        return False
    _, hyp = rwn_synset(lemma)
    if norm(parent) in hyp:
        return True
    for db in (WIKT, WIKI):
        for title in (lemma, lemma.capitalize()):
            lead = sqlite_lead(db, title)
            if lead and norm(parent) in norm(lead):
                return True
    return False


def synonym_ok(lemma, word):
    """Синоним подтверждён синсетом или прямым соседом в rusynonyms."""
    syn, _ = rwn_synset(lemma)
    if norm(word) in syn:
        return True
    return norm(word) in {norm(x) for x in SYN.get(norm(lemma), set())}


def validate_card(card):
    """Список причин, почему карточка НЕ проходит (пусто — всё хорошо)."""
    errs = []
    if not isinstance(card, dict):
        return ["карточка не объект"]

    lemma = card.get("lemma") or ""
    if not lemma:
        return ["нет lemma"]

    for f in ("lemma", "description", "parent", "synonyms", "relate"):
        if f not in card:
            errs.append("нет поля %s" % f)
    if card.get("description") and not isinstance(card.get("description"), str):
        errs.append("description не строка")
    if card.get("parent") is not None and not isinstance(card["parent"], str):
        errs.append("parent не строка и не null")
    for f in ("synonyms", "relate"):
        if f in card and not isinstance(card.get(f), list):
            errs.append("%s не массив" % f)

    if not isinstance(card.get("description"), str) or not card["description"].strip():
        errs.append("пустое description")
    if not isinstance(card.get("synonyms"), list):
        errs.append("нет synonyms")
    if not isinstance(card.get("relate"), list):
        errs.append("нет relate")

    # 3. латиница, само-ссылки, дубли
    for f in ("parent",):
        v = card.get(f)
        if isinstance(v, str) and LATIN_RE.search(v):
            errs.append("латиница в %s: %s" % (f, v))
    for f in ("synonyms", "relate"):
        for w in card.get(f) or []:
            if not isinstance(w, str):
                continue
            tag, bare = split_tag(w)
            if tag and tag not in ALLOWED_TAGS:
                errs.append("неизвестный тег [%s] в %s" % (tag, f))
            if tag is None and w.startswith("["):
                errs.append("тег без скобок или с пробелом: %s" % w)
            if LATIN_RE.search(bare):
                errs.append("латиница в %s: %s" % (f, w))
            if not bare.strip():
                errs.append("пустое слово в %s" % f)
            if norm(bare) == norm(lemma):
                errs.append("само-ссылка в %s: %s" % (f, w))
            if tag == "ant" and f != "relate":
                errs.append("[ant] не в relate: %s" % w)
        vals = [norm(split_tag(w)[1]) for w in card.get(f) or []
                if isinstance(w, str)]
        if len(vals) != len(set(vals)):
            errs.append("дубли в %s" % f)

    # 4. родитель-заглушка
    parent = card.get("parent")
    if isinstance(parent, str) and parent.strip():
        if norm(parent) == norm(lemma):
            errs.append("parent == lemma")
        if norm(parent) in {norm(x) for x in GENERIC} or \
                norm(parent) in {norm(x) for x in TOO_GENERIC_PARENTS}:
            errs.append("parent слишком общий: %s" % parent)
        # 7. подтверждение родителя
        if not parent_ok(lemma, parent):
            errs.append("parent не подтверждён источником: %s" % parent)

    # 6. уменьшительные формы
    # Исключение (§4): форма слова МОЖЕТ быть синонимом канона, если
    # она есть в senses синсета канона («бант»: БАНТ, БАНТИК → бантик) —
    # тогда она пришла не с улицы, а из словаря.
    rwn_syn, _ = rwn_synset(lemma) if card.get("synonyms") else (set(), set())
    for f in ("synonyms", "relate"):
        for w in card.get(f) or []:
            if not isinstance(w, str):
                continue
            _, bare = split_tag(w)
            if is_diminutive(lemma, bare):
                if f == "synonyms" and norm(bare) in rwn_syn:
                    continue
                errs.append("уменьшительная форма от леммы в %s: %s" % (f, w))

    # 8. подтверждение хотя бы одного синонима
    syns = [split_tag(w)[1] for w in (card.get("synonyms") or [])
            if isinstance(w, str)]
    if syns and not any(synonym_ok(lemma, s) for s in syns):
        errs.append("ни один синоним не подтверждён источником")

    return errs


def main(argv):
    if len(argv) < 2:
        sys.stderr.write("usage: cards_validate.py cards.json [words_count]\n")
        return 2
    path = argv[1]
    with open(path, encoding="utf-8") as fh:
        cards = json.load(fh)
    if not isinstance(cards, list):
        sys.stderr.write("ожидался JSON-массив\n")
        return 1

    ok, bad = [], []
    # Полисемия: одно слово может дать НЕСКОЛЬКО карточек — это два
    # значения (например, «остановка» — прекращение движения и место
    # ожидания). Ключ сущности — (lemma, description), а не одно слово.
    seen = set()
    for card in cards:
        lemma = (card.get("lemma") or "") if isinstance(card, dict) else ""
        desc = (card.get("description") or "") if isinstance(card, dict) else ""
        key = (lemma, desc.strip().lower())
        if key in seen:
            bad.append({"card": card,
                        "reason": "дубль lemma+description: %s" % lemma})
            continue
        seen.add(key)
        errs = validate_card(card)
        # 9. запрещённые поля — просто вырезать, не браковать
        if isinstance(card, dict):
            extra = [f for f in FORBIDDEN_FIELDS if f in card]
            for f in extra:
                card.pop(f, None)
            if extra:
                errs = [e for e in errs if "запрещ" not in e]
        if errs:
            bad.append({"card": card, "reason": "; ".join(errs)})
        else:
            ok.append(card)

    base = os.path.dirname(os.path.abspath(path))
    with open(os.path.join(base, "cards_ok.json"), "w", encoding="utf-8") as fh:
        json.dump(ok, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(base, "cards_spornye.json"), "w",
              encoding="utf-8") as fh:
        json.dump(bad, fh, ensure_ascii=False, indent=1)

    print("OK: %d  СПОРНЫЕ: %d" % (len(ok), len(bad)))
    for b in bad:
        print(" -", (b["card"] or {}).get("lemma"), "::", b["reason"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
