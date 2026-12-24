"""Внести в базу слова с тегами тональности [sem:neg]/[sem:pos] (решение Виктора).

Что делает:
  1. Берёт список слов (--words / --list).
  2. Каждое слово спрашивает у `sem_probe.sentiment_of` (RuSentiLex 2017)
     и у `cards_autobuild` (карточка: описание/родитель/синонимы).
  3. Тег `sem:neg`/`sem:pos` весом 50 пишется ТОЛЬКО туда, где слово —
     ОЦЕНКА ЧЕЛОВЕКА (сущ./прил. + источник opinion), и только если
     оценка однозначна (иначе «ложная связь хуже пропущенной»).
  4. Сущность добавляется в SQLite (истина) + export_to_json.

Запуск:
  cd /home/tohter/LipidQwen && .venv/bin/python tools/sem_tags_insert.py --words "дура умница" --dry
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AMANDA = os.path.join(ROOT, "Amanda")
if AMANDA not in sys.path:
    sys.path.insert(0, AMANDA)

BASE_DB = os.path.join(AMANDA, "data", "lipid_base.db")
BASE_JSON = os.path.join(AMANDA, "data", "lipid_base.json")

#: Родитель, которого нет в RuWordNet для оценочных слов-людей (класс).
EVAL_PARENT_NEW = "человек по способностям"


def _norm_desc(s):
    """Описание для сравнения: нижний регистр, ё→е, без пунктуации."""
    s = (s or "").lower().replace("ё", "е")
    return " ".join(re.findall(r"[а-яa-z0-9]+", s))


def _find_same(st, word, description):
    """Найти УЖЕ существующую карточку того же значения (без дубля)."""
    want = _norm_desc(description)
    if not want:
        return None
    for i in st.find(word):
        c = st.get_entity(i)
        if c and c.word == word and _norm_desc(c.description) == want:
            return i
    return None


def sem_collect(word):
    """Собрать карточки слова ВСЕГДА (даже если оно уже в базе).

    `build_cards` для уже внесённых слов отдаёт только alias («уже в базе»)
    — нам же нужно добрать пропущенные ЗНАЧЕНИЯ (напр. «свинья»-негодяй).
    Поэтому идём в синсеты RuWordNet напрямую.
    """
    from tools import cards_autobuild as ca
    cards, aliases, sporn = ca.build_cards(word)
    if not cards:
        synsets = ca._synset_group(word, ca._rwn_synsets(word))
        if synsets:
            cards, aliases, sporn = ca._cards_from_synsets(
                word, synsets, aliases, sporn)
    sem = ca.sem_fields(word)
    return cards, aliases, sporn, sem


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--words", help="слова через пробел")
    ap.add_argument("--list", help="файл со словами")
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    if args.words:
        words = args.words.split()
    elif args.list:
        with open(args.list, encoding="utf-8") as fh:
            words = [w.strip() for w in fh if w.strip()]
    else:
        ap.error("нужно --words или --list")
        return 2

    from engine.store import Store
    st = Store(BASE_DB)

    def ensure_class(word):
        """Класс-родитель есть? нет — создать (kind=class, провенанс)."""
        for i in st.find(word):
            c = st.get_entity(i)
            if c and c.word == word:
                return i
        if args.dry:
            print("класс «%s» — будет создан" % word)
            return None
        cid = st.add_entity(word, {"kind": "class"})
        print("класс «%s» → id %d" % (word, cid))
        return cid

    made, tagged, skipped = [], [], []
    for word in words:
        cards, aliases, sporn, sem = sem_collect(word)
        # Оценка по ЗНАЧЕНИЯМ: тег получают только карточки, чьё значение =
        # «негодяй/грязнуля» и т.п. Но вносим ВСЕ значения слова — полисемия
        # по умолчанию (решение Виктора).
        if not any((c.get("properties") or {}) for c in cards) and not sem:
            skipped.append((word, "нет оценки-обращения (не ругательство/"
                                  "не похвала, или значение не совпало)"))
            continue
        # слово уже в базе — карточки нет (build_cards вернёт alias):
        # берём существующую запись и доливаем провенанс/тег
        if not cards:
            old = None
            for i in st.find(word):
                c = st.get_entity(i)
                if c and c.word == word:
                    old = i
                    break
            if old is None:
                skipped.append((word, "нет карточки по слову"))
                continue
            import sqlite3
            row = sqlite3.connect(BASE_DB).execute(
                "select data from entity where id=?", (old,)).fetchone()
            base_card = json.loads(row[0] or "{}") if row else {}
            base_card["id"] = old
            cards = [base_card]
        for card in cards:
            card_sem = dict(card.get("properties") or {}) or dict(sem)
            payload = {"kind": card.get("kind") or "entity",
                       "description": card.get("description") or "",
                       "synonyms": list(card.get("synonyms") or []),
                       "relate": list(card.get("relate") or []),
                       "properties": card_sem}
            if card_sem:
                tagged.append((card.get("description") or word, card_sem,
                               "карточка", card.get("id")))
            # ПРОВЕНАНС relate: железное правило — у каждой связи quote/
            # source_type/condition. Антонимы [ant] пришли из графа rusynonyms.
            if payload["relate"]:
                payload["relate_meta"] = {
                    t: {"quote": "антоним из графа rusynonyms (" + t +
                                 ") к «" + word + "»",
                        "source_type": "rusynonyms_graph",
                        "condition": "антонимия по графу rusynonyms",
                        "origin": "cards_autobuild", "confidence": 0.7}
                    for t in payload["relate"]}
            if card.get("parent"):
                payload["parent"] = card["parent"]
            if card.get("animated"):
                payload["animated"] = True
            old_id = _find_same(st, word, payload["description"])
            if old_id:
                if not args.dry:
                    payload["id"] = old_id
                    st.add_entity(word, payload)
                continue
            if args.dry:
                made.append((word, None))
                print("  будет создано: %s | %s" % (word, payload["description"][:50]))
                continue
            eid = st.add_entity(word, payload)
            # синапс IS_A к родителю-классу — с ПРОВЕНАНСОМ
            if payload.get("parent"):
                pid = ensure_class(payload["parent"])
                if pid:
                    prov = {"quote": payload.get("description") or "",
                            "source_type": "rwn",
                            "condition": "гипероним синсета RuWordNet",
                            "origin": "cards_autobuild",
                            "confidence": 0.85}
                    st.link(eid, "IS_A", pid, weight=255, extra=prov)
            made.append((word, eid))

    print("создано: %d, с тегом: %d, пропущено: %d"
          % (len(made), len(tagged), len(skipped)))
    for w, sem, what, eid in tagged:
        print("  %-14s %s  (%s, id %s)" % (w[:40], sem, what, eid))
    for w, why in skipped:
        print("  пропуск %-12s %s" % (w, why))

    if not args.dry:
        data = st.export_to_json()
        with open(BASE_JSON, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        print("база и JSON обновлены: %d сущностей, %d синапсов"
              % (len(data.get("entities", {})),
                 len(data.get("synapses", []))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
