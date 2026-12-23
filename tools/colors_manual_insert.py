"""Внести цвета в базу вручную (решение Виктора).

Класс «цвет» + сущности цветов с описаниями через образ (цвет крови, снега,
подсолнуха) + синапсы IS_A. Данные — в Amanda/data/colors_manual.json,
здесь только разовая вставка в SQLite (истина) + export_to_json.

Запуск:
  cd /home/tohter/LipidQwen && .venv/bin/python tools/colors_manual_insert.py --dry
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AMANDA = os.path.join(ROOT, "Amanda")
sys.path.insert(0, AMANDA)

BASE_DB = os.path.join(AMANDA, "data", "lipid_base.db")
COLORS_FILE = os.path.join(AMANDA, "data", "colors_manual.json")

# Описания — из задания Виктора (образами, без «цвет — это …» канцелярита)
COLORS = {
    "красный": "цвет крови, мака, спелого помидора, рубина",
    "оранжевый": "цвет апельсина, моркови, тыквы, пламени костра",
    "жёлтый": "цвет лепестков подсолнуха, лимона, яичного желтка, одуванчика",
    "зелёный": "цвет травы, листвы, изумруда, хвои",
    "голубой": "цвет ясного дневного неба, незабудки, чистого льда (в толще)",
    "синий": "цвет василька, сапфира, глубокого моря, ночного неба перед закатом",
    "фиолетовый": "цвет фиалки, сирени, баклажана, аметиста",
    "белый": "цвет снега, мела, молока, облаков в солнечный день",
    "чёрный": "цвет угля, сажи, ночи без луны, вороньего крыла",
    "серый": "цвет пепла, свинца, пасмурного неба, бетона",
    "коричневый": "цвет древесной коры, земли, шоколада, каштана",
    "розовый": "цвет фламинго, бутона розы, цветущей сакуры",
    "бирюзовый": "цвет камня бирюзы, мелководья в тропическом море",
    "бордовый": "цвет красного вина, спелой вишни, свёклы",
    "бежевый": "цвет сухого песка, неотбелённого льна, кофе с молоком",
    "золотой": "цвет золота, спелой пшеницы, мёда",
    "серебряный": "цвет серебра, ртути, отполированной стали",
}
# «золотистый»/«серебристый» — синонимы к «золотой»/«серебряный»
VARIANTS = {"золотистый": "золотой", "серебристый": "серебряный"}
CLASS_WORD = "цвет"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    from engine.store import Store
    st = Store(BASE_DB)

    # 1. Класс «цвет»
    ids = st.find(CLASS_WORD)
    cls_id = None
    for i in ids:
        c = st.get_entity(i)
        if c and c.word == CLASS_WORD and c.kind == "class":
            cls_id = i
    if cls_id is None:
        if args.dry:
            print("класс «%s» — будет создан" % CLASS_WORD)
        else:
            cls_id = st.add_entity(CLASS_WORD, {"kind": "class"})
            print("класс «%s» → id %d" % (CLASS_WORD, cls_id))
    else:
        print("класс «%s» уже есть → id %d" % (CLASS_WORD, cls_id))

    # 2. Сущности цветов
    import sqlite3
    raw = sqlite3.connect(BASE_DB)
    made, updated, linked = [], [], []
    for word, desc in COLORS.items():
        old = None
        for i in st.find(word):
            c = st.get_entity(i)
            if c and c.word == word:
                old = c
                break
        card = {}
        if old:
            row = raw.execute("select data from entity where id=?",
                              (old.id,)).fetchone()
            try:
                card = json.loads(row[0] or "{}") or {}
            except ValueError:
                card = {}
        card["kind"] = "entity"
        card["description"] = desc
        card["parent"] = CLASS_WORD
        card.setdefault("parent_confidence", 1.0)
        card["parent_source"] = "manual"
        syns = list(card.get("synonyms") or [])
        for v, canon in VARIANTS.items():
            if canon == word and v not in syns:
                syns.append(v)
        if syns:
            card["synonyms"] = syns
        if old:
            card["id"] = old.id
            if not args.dry:
                st.add_entity(word, card)
            updated.append(word)
            eid = old.id
        else:
            if not args.dry:
                eid = st.add_entity(word, card)
            else:
                eid = None
            made.append((word, eid))
        # 3. Синапс IS_A к классу «цвет» — с ПРОВЕНАНСОМ (железное правило:
        #    у каждого ребра quote/source_type/condition)
        cur = eid
        if not args.dry and cur is not None:
            prov = {"quote": desc, "source_type": "manual",
                    "condition": "список цветов (задание Виктора)",
                    "origin": "manual", "confidence": 1.0}
            have = [d for (d, _rel, _w) in st.neighbors(cur, "IS_A")]
            if cls_id not in have:
                st.link(cur, "IS_A", cls_id, weight=255, extra=prov)
                linked.append(word)
            else:
                # ребро уже есть, но могло быть без провенанса — обновим
                st.link(cur, "IS_A", cls_id, weight=255, extra=prov)

    print("создано: %d, обновлено: %d, IS_A: %d"
          % (len(made), len(updated), len(linked)))
    print("  обновлено:", ", ".join(updated))
    if not args.dry:
        data = st.export_to_json()
        base_json = os.path.join(AMANDA, "data", "lipid_base.json")
        with open(base_json, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        print("база и JSON обновлены: %d сущностей, %d синапсов"
              % (len(data.get("entities", {})),
                 len(data.get("synapses", []))))

    # 4. Синхронизировать файл данных (одна правда — база, файл для сборщика)
    data = {"_comment": "Ручные описания цветов (решение Виктора: через образ). "
                        "Правка вручную; источник истины — база."}
    data.update(COLORS)
    if not args.dry:
        with open(COLORS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print("файл:", COLORS_FILE)


if __name__ == "__main__":
    main()
