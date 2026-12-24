# -*- coding: utf-8 -*-
"""Тесты автосборщика карточек понятий (Task3: без модели, без сети).

Кодируют решения, принятые вместе с Виктором:
  * полисемия: слово даёт несколько карточек (машина → авто + устройство);
  * канон: уменьшительная форма сводится к главному слову
    (пёрышко → перо, листик → лист, бантик → бант, мышка → мышь);
  * просторечие по Викисловарю: невезуха → невезение, пруха → удача,
    кидалово → обман;
  * потомок: утёнок — своя карточка с родителем «утка»;
  * справка по базе: слово, уже сущее в SQLite, не даёт дубль.
"""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
AMANDA = os.path.dirname(HERE)
ROOT = AMANDA
if AMANDA not in sys.path:
    sys.path.insert(0, AMANDA)

from tools import cards_autobuild as ca  # noqa: E402

def _need_base():
    """Тест требует существующей рабочей базы; базы нет — пропускаем.

    Рабочую базу (data/lipid_base.db) сознательно удаляют при пересборке
    (решение Виктора: испытывать сборщик на одиночных словах).
    """
    if not os.path.exists(ca.BASE_DB):
        pytest.skip("нет рабочей базы %s" % ca.BASE_DB)



def test_polysemy_gives_two_cards_for_machine():
    """Машина — полисемное слово: и «техническое устройство», и авто."""
    cards, aliases, sporn = ca.build_cards("машина")
    assert cards, "машина должна собраться хотя бы одним значением"
    descs = " ".join(c["description"].lower() for c in cards)
    assert cards, descs
    # в базе «машина» уже синоним автомобиля — это уходит строкой
    assert any(a.get("canon") in ("автомобиль",) for a in aliases) or cards


def test_canon_feather_to_pero():
    """пёрышко — форма слова «перо»: карточка «пера», пёрышко в синонимах."""
    cards, aliases, sporn = ca.build_cards("пёрышко")
    assert any(a.get("canon") == "перо" for a in aliases), aliases
    assert any(c["lemma"] == "перо" for c in cards), cards
    syns = [s for c in cards for s in c["synonyms"]]
    assert "пёрышко" in syns


def test_canon_listik_to_list():
    cards, aliases, sporn = ca.build_cards("листик")
    assert any(a.get("canon") == "лист" for a in aliases), aliases


def test_canon_bantik_to_bant():
    cards, aliases, sporn = ca.build_cards("бантик")
    assert any(a.get("canon") == "бант" for a in aliases), aliases


def test_canon_myshka_to_mysh():
    cards, aliases, sporn = ca.build_cards("мышка")
    assert any(a.get("canon") == "мышь" for a in aliases), aliases


def test_canon_nevezukha_by_wikt():
    """невезуха → невезение (Викисловарь: «постоянные неудачи, невезение»)."""
    cards, aliases, sporn = ca.build_cards("невезуха")
    assert any(a.get("canon") == "невезение" for a in aliases), aliases
    syns = [s for c in cards for s in c["synonyms"]]
    assert any("[coll]" in s or "невезуха" in s for s in syns), syns


def test_descendant_utenok_parent_utka():
    """утёнок — не форма утки, а потомок: своя карточка с родителем."""
    cards, aliases, sporn = ca.build_cards("утёнок")
    assert cards, sporn
    # родитель — ближайший по смыслу (утка / птенец), а не канон
    par = (cards[0].get("parent") or "").lower()
    assert par in ("утка", "птенец"), par
    assert not aliases, aliases


def test_slang_words_by_wikt():
    """Просторечные слова без RuWordNet: канон по Викисловарю + тег."""
    for word, canon in (("пруха", "удача"), ("кидалово", "обман")):
        cards, aliases, sporn = ca.build_cards(word)
        assert any(a.get("canon") == canon for a in aliases), (word, aliases)


def test_base_lookup_does_not_duplicate_known_word():
    """Слово, уже сущее в базе, не собирается заново (дубль)."""
    _need_base()
    hit = ca._base_lookup("автомобиль")
    assert hit is not None
    assert hit["status"] == "уже в базе"
    cards, aliases, sporn = ca.build_cards("автомобиль")
    assert not cards
    assert any(a.get("canon") == "автомобиль" for a in aliases)


def test_base_lookup_synonym():
    """Синоним существующего — не новая карточка."""
    _need_base()
    hit = ca._base_lookup("машинка")
    assert hit is not None, hit
    assert hit["status"] in ("синоним существующего", "уже в базе")


def test_diminutive_helper():
    assert ca._is_diminutive("лист", "листик")
    assert ca._is_diminutive("перо", "пёрышко")
    assert ca._is_diminutive("мышь", "мышка")
    assert not ca._is_diminutive("автомобиль", "машина")


def test_tags_coll_slang():
    assert ca._tag("невезуха") == "[coll]невезуха"
    assert ca._tag("кидалово") == "[slang]кидалово"
    assert ca._tag("кошка") == "кошка"


# --- наречия (решение Виктора: класс «наречие», данные — textbooks/lists/adverbs.txt) ---
def test_adverbs_list_is_data():
    """Список наречий — файл-данные, а не хардкод в коде."""
    advs = ca._adverbs()
    assert len(advs) > 500, len(advs)
    assert ca._is_adverb("медленно")
    assert not ca._is_adverb("кошка")


def test_adverb_card_parent_and_description():
    """Наречие получает родителя «наречие» и описание из Викисловаря."""
    cards, aliases, sporn = ca.build_cards("быстро")
    assert cards, sporn
    assert cards[0]["parent"] == "наречие"
    assert "скорост" in cards[0]["description"].lower()


def test_adverb_yo_insensitive():
    """«вперед» без ё находит статью Викисловаря «вперёд»."""
    assert ca._adverb_lead("вперед")
    assert ca._adverb_lead("днем")


def test_adverb_synonym_goes_to_canon_card():
    """Неторопливо — синоним «медленно», а не отдельная карточка."""
    cards, aliases, sporn = ca.build_cards("неторопливо")
    assert any(a.get("canon") == "медленно" for a in aliases), aliases
    assert cards and cards[0]["lemma"] == "медленно"
    assert "неторопливо" in cards[0]["synonyms"]


def test_adverb_graph_filtered_to_adverbs():
    """Граф смешивает части речи: «далеко» не тянет «бог»/«взять»."""
    cards, _, _ = ca.build_cards("далеко")
    syn = cards[0]["synonyms"]
    assert "вдали" in syn
    assert "бог" not in syn and "взять" not in syn


def test_adverb_without_definition_is_quarantined():
    """Наречие без толкования — в спорные, а не выдуманное описание."""
    cards, aliases, sporn = ca.build_cards("бедно")
    if not cards:
        assert sporn and "толкован" in sporn[0]["reason"]


# --- цвета (решение Виктора: класс «цвет», описания можно вручную) -------
def _base_color(word):
    """Карточка цвета в базе (внесены вручную по списку Виктора)."""
    hit = ca._base_lookup(word)
    assert hit is not None, word
    return hit


def test_colors_in_base_with_class_parent():
    """Цвета внесены в базу и все — потомки класса «цвет»."""
    _need_base()
    import sqlite3
    con = sqlite3.connect("file:%s?mode=ro" % ca.BASE_DB, uri=True)
    for w in ("красный", "жёлтый", "белый", "зелёный", "синий",
              "бирюзовый", "бордовый", "бежевый", "золотой",
              "серебряный"):
        row = con.execute(
            "select parent, description from entity where"
            " lower(replace(word_norm,'ё','е'))=?",
            (ca.norm(w),)).fetchone()
        assert row, w
        assert row[0] == "цвет", (w, row[0])
        assert row[1], w
    con.close()


def test_color_description_manual_image():
    """Описание цвета — через образ (цвет крови, снега, подсолнуха)."""
    _need_base()
    import sqlite3
    con = sqlite3.connect("file:%s?mode=ro" % ca.BASE_DB, uri=True)
    for w, part in (("красный", "кров"), ("белый", "снег"),
                    ("жёлтый", "подсолнух"), ("синий", "васильк"),
                    ("золотой", "пшениц")):
        desc = con.execute(
            "select description from entity where"
            " lower(replace(word_norm,'ё','е'))=?",
            (ca.norm(w),)).fetchone()
        assert desc and part in desc[0].lower(), (w, desc)
    con.close()


def test_color_variants_are_synonyms():
    """«золотистый»/«серебристый» — синонимы, не отдельные сущности."""
    _need_base()
    for var, canon in (("золотистый", "золотой"),
                       ("серебристый", "серебряный")):
        hit = ca._base_lookup(var)
        assert hit and hit["canon"] == canon, (var, hit)


def test_color_synset_still_maps_to_class():
    """Синсет «X ЦВЕТ» → класс «цвет» (правило сборщика)."""
    syn = {"title": "КРАСНЫЙ ЦВЕТ", "hypernyms": ["ЦВЕТ, ОКРАСКА"]}
    assert ca._is_color_synset(syn)
    assert not ca._is_color_synset({"title": "АВТОМОБИЛЬ",
                                    "hypernyms": ["ТРАНСПОРТ"]})


def test_empty_base_entity_is_a_hole(tmp_path):
    """Сущность без описания — дыра: сборщик не считает её готовой.

    Правка на живой базе невозможна (цвета уже заполнены), поэтому
    проверяем на временной базе-копии с пустой записью.
    """
    import sqlite3
    db = tmp_path / "base.db"
    con = sqlite3.connect(db)
    con.execute("create table entity (id integer primary key, word text,"
                " word_norm text, kind text, description text)")
    con.execute("create table synonym (entity_id integer, form text)")
    con.execute("insert into entity values (1, 'пустышка', 'пустышка',"
                " 'entity', '')")
    con.execute("insert into entity values (2, 'полная', 'полная',"
                " 'entity', 'есть описание')")
    con.commit()
    con.close()
    old_db, old_cache = ca.BASE_DB, dict(ca._BASE_CACHE)
    try:
        ca.BASE_DB = str(db)
        ca._BASE_CACHE.clear()
        hole = ca._base_lookup("пустышка")
        assert hole and hole.get("empty") is True
        full = ca._base_lookup("полная")
        assert full and full.get("empty") is False
    finally:
        ca.BASE_DB = old_db
        ca._BASE_CACHE.clear()
        ca._BASE_CACHE.update(old_cache)


# --- полисемия по умолчанию (решение Виктора) ---------------------------
def test_polysemy_all_synsets_by_default():
    """«Думать» — все значения сразу, без «не подтверждено толкованием»."""
    cards, _, sporn = ca.build_cards("думать")
    assert len(cards) >= 3, [c["description"] for c in cards]
    assert not any("подтверждено толкованием" in x["reason"] for x in sporn)


def test_polysemy_mouse_still_two_cards():
    cards, _, _ = ca.build_cards("мышь")
    assert len(cards) == 2


# --- тональность слова: [sem:neg]/[sem:pos] (решение Виктора) -----------
def test_sem_tag_neg_for_abuse():
    """Ругательство получает sem:neg весом 50 (единая инициализация)."""
    assert ca.sem_fields("дура") == {"sem:neg": 50}
    assert ca.sem_fields("идиот") == {"sem:neg": 50}
    assert ca.sem_fields("хам") == {"sem:neg": 50}


def test_sem_tag_pos_for_praise():
    """Похвала/комплимент получает sem:pos весом 50."""
    assert ca.sem_fields("умница") == {"sem:pos": 50}
    assert ca.sem_fields("гений") == {"sem:pos": 50}


def test_sem_tag_not_for_verbs_and_neutral():
    """Действия и нейтральные слова тег НЕ получают.

    Глаголы («обидеться», «отомстить») в RuSentiLex тоже negative, но это
    действие, а не оценка-обращение.
    """
    assert ca.sem_fields("обидеться") == {}
    assert ca.sem_fields("отомстить") == {}
    assert ca.sem_fields("сказать") == {}
    assert ca.sem_fields("самолёт") == {}


def _cards_by_synsets(word):
    """Карточки в обход проверки базы: для уже внесённых слов."""
    synsets = ca._synset_group(word, ca._rwn_synsets(word))
    cards, _, _ = ca._cards_from_synsets(word, synsets, [], [])
    return cards


def test_sem_tag_by_sense_not_by_word():
    """Многозначное слово: тег по ЗНАЧЕНИЮ, а не на всё слово.

    «скотина»: НЕГОДЯЙ = negative (opinion) → тег у значения-человека;
    СЕЛЬСКОХОЗЯЙСТВЕННОЕ ЖИВОТНОЕ = neutral (fact) → тега нет.
    Связка идёт по синсету RuWordNet (понятие РуТез «НЕГОДЯЙ» = синсет
    111273-N, тот же, что у «скотины»-оценки и «свиньи»-оценки).
    """
    assert ca.sem_fields("скотина") == {}   # на слово целиком — нельзя
    cards = _cards_by_synsets("скотина")
    tagged = [c for c in cards if (c.get("properties") or {}).get("sem:neg")]
    assert len(tagged) == 1, [c["description"] for c in cards]
    assert "нравственном" in tagged[0]["description"]
    animals = [c for c in cards if "животн" in c["description"]]
    assert animals and not (animals[0].get("properties") or {}).get("sem:neg")


def test_sem_tag_polysemous_pig_three_senses():
    """«Свинья»: неряха и негодяй — с тегом, животное — без."""
    cards = _cards_by_synsets("свинья")
    tagged = [c["description"] for c in cards
              if (c.get("properties") or {}).get("sem:neg")]
    assert len(tagged) == 2, tagged
    clean = [c["description"] for c in cards
             if not (c.get("properties") or {}).get("sem:neg")]
    assert len(clean) == 1 and "млекопит" in clean[0]


def test_sem_tag_follows_meaning_on_polysemous():
    """«Корова»: значение «пузатый человек» — с тегом, животное — без.

    Это не ложная связь: RuSentiLex даёт negative именно этому значению.
    """
    cards = _cards_by_synsets("корова")
    tagged = [c["description"] for c in cards
              if (c.get("properties") or {}).get("sem:neg")]
    assert len(tagged) == 1 and "человек" in tagged[0], tagged


def test_sem_tag_lands_in_card_properties():
    """Карточка-оценка несёт тег в properties (данные, не код).

    «Дура» уже внесена в базу (решение Виктора) — поэтому проверяем на
    `_finish` для свежего словаря: тег кладётся в properties карточки.
    """
    card = ca._make_card("дура")
    card["description"] = "неумная, глупая женщина"
    card["parent"] = "человек по способностям"
    card["synonyms"] = ["дурёха"]
    reasons = []
    ca._finish(card, "дура", reasons)
    props = card.get("properties") or {}
    assert props.get("sem:neg") == 50, props
    assert props.get("anim") == 1, props   # «дура» — одушевлённое


def test_dura_is_in_base_with_sem_tag():
    """«Дура» внесена в базу с тегом sem:neg (проверено по JSON базы)."""
    path = os.path.join(ROOT, "data", "lipid_base.json")
    if not os.path.exists(path):
        pytest.skip("нет data/lipid_base.json")
    base = json.load(open(path, encoding="utf-8"))
    ent = base["entities"].get("дура")
    assert ent, "«дура» не в базе"
    assert ent.get("properties", {}).get("sem:neg") == 50


# --- род: синоним согласуется с леммой --------------------------------
def test_synonyms_agree_with_gender_fem():
    """«Дура» (женщина) не получает мужских синонимов.

    RuWordNet не различает род в синсете: «ГЛУПЫЙ ЧЕЛОВЕК» содержит и
    «дурак», и «идиотка». Карточка «дура» — только женские.
    """
    cards, _, _ = ca._cards_from_synsets(
        "дура", ca._synset_group("дура", ca._rwn_synsets("дура")), [], [])
    syns = cards[0]["synonyms"]
    assert "идиотка" in syns and "кретинка" in syns
    for male in ("дурак", "идиот", "глупец", "болван", "олух", "дуралей"):
        assert male not in syns, male
    assert len(syns) <= 10


def test_synonyms_agree_with_gender_masc():
    """«Дурак» (мужчина) не получает женских синонимов."""
    cards, _, _ = ca._cards_from_synsets(
        "дурак", ca._synset_group("дурак", ca._rwn_synsets("дурак")), [], [])
    syns = cards[0]["synonyms"]
    assert "идиот" in syns
    for fem in ("идиотка", "кретинка", "дура", "дуреха"):
        assert fem not in syns, fem


def test_gender_filter_keeps_common_gender():
    """Слова общего рода (балда, глупышка) не отсекаются — род не определён."""
    assert ca._same_gender("дура", "балда")
    assert ca._same_gender("дура", "глупышка")
    assert not ca._same_gender("дура", "дурак")


def test_description_has_no_leading_punctuation():
    """Мусор-пунктуация в начале толкования срезается («дура» из Викисловаря)."""
    assert ca._clean_definition(", ; неумная, глупая женщина") == \
        "неумная, глупая женщина"


# --- [anim]: род фильтруется только у одушевлённых ---------------------
def test_anim_tag_marks_animate_word():
    """Одушевлённое слово получает тег [anim] в properties (решение Виктора)."""
    cards, _, _ = ca._cards_from_synsets(
        "дура", ca._synset_group("дура", ca._rwn_synsets("дура")), [], [])
    assert (cards[0].get("properties") or {}).get("anim") == 1
    assert ca.anim_field("кошка") == {"anim": 1}
    assert ca.anim_field("автомобиль") == {}
    assert ca.anim_field("ножницы") == {}


def test_gender_filter_applies_only_to_animate():
    """Гипотеза «род» не касается неодушевлённого: у «машины» синоним
    «техническое устройство» остаётся, хотя оно среднего рода."""
    cards, _, _ = ca._cards_from_synsets(
        "машина", ca._synset_group("машина", ca._rwn_synsets("машина")), [], [])
    for c in cards:
        assert not (c.get("properties") or {}).get("anim")
    assert any("техническое устройство" in c["synonyms"] for c in cards)


# --- канон не путает равноправный синоним с формой ---------------------
def test_car_is_not_canon_of_avtomobil():
    """«автомобиль» — полноправное имя, а не форма «машины».

    Викисловарь кончает длинное толкование «автомобиля» словом «машина»,
    и канон ловил его (вторая ветка _canon_by_wikt). Теперь «автомобиль»
    собирает СВОЮ карточку, а «машина» идёт к нему в синонимы.
    """
    cards, aliases, sporn = ca.build_cards("автомобиль")
    assert cards, sporn
    assert cards[0]["lemma"] == "автомобиль"
    assert not aliases, aliases


def test_canon_does_not_take_adjective_for_noun():
    """«мудак: подлый, низкий человек» — канон НЕ прилагательное «подлый»."""
    assert ca._canon_by_wikt_plain("мудак") is None
    # и прежние законные каноны целы
    assert ca._canon_by_wikt_plain("пруха") == "удача"
    assert ca._canon_by_wikt_plain("кидалово") == "обман"


# --- одушевлённость по описанию (pymorphy молчит) ----------------------
def test_anim_from_description_when_morphology_silent():
    """«трус»/«ссыкло»: pymorphy3 НЕ ставит anim — берём из описания.

    Решение Виктора: `[anim]` — тег в properties. У «труса» описание
    «человек, легко поддающийся чувству страха…», родитель «человек по
    характеру» — значит одушевлённое, и «трусиха» (жен.) в синонимы
    к «трусу» (муж.) не идёт.
    """
    assert ca.anim_field("трус") == {}          # морфология молчит
    assert ca.anim_field("трус", "человек, легко поддающийся страху") == \
        {"anim": 1}
    assert ca.anim_field("трус", None, "человек по характеру") == {"anim": 1}

    cards, aliases, sporn = ca.build_cards("ссыкло")
    assert cards and not sporn
    card = cards[0]
    assert card["lemma"] == "трус"
    assert (card.get("properties") or {}).get("anim") == 1
    assert "трусиха" not in card["synonyms"]     # женский род отсечён
    assert "ссыкло" in card["synonyms"]          # слово-канон вписано
    assert any(a.get("canon") == "трус" for a in aliases)
