#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lang/ru/speak_answer.py — ГОВОРИЛКА Amanda (русский слой).

Превращает структурный ответ движка в ГРАММАТИЧЕСКИ корректное русское
предложение. Принцип — как в материнском проекте: движок НЕ пишет по-русски,
он отдаёт семантическую структуру; язык живёт ТОЛЬКО здесь (lang/ru/).

Движок (engine/active.py) — чисто числа. Русский текст на выходе строит эта
говорилка: инлектит леммы через pymorphy3, согласует глагол прошедшего
времени с родом субъекта («кошка СЪЕЛА», «канарейка РАЗБОЛТАЛА»).

Вход:  speak_answer(struct, verb_lem, status) — структура причины + глагол
       вопроса/события + статус честного ответа.
Выход: человеческое русское предложение-объяснение.
"""
from typing import Optional
import re
import random

from pymorphy3 import MorphAnalyzer

_M = MorphAnalyzer()

# короткое -> полное (для inflect, как в старой говорилке)
_GRAM = {
    "nom": "nomn", "acc": "accs", "dat": "datv", "gen": "gent",
    "ins": "ablt", "loc": "loct",
    "sg": "sing", "pl": "plur",
    "m": "masc", "f": "femn", "n": "neut",
    "past": "past", "3per": "3per", "pres": "pres", "inf": "INFN",
}


def _infl(lemma: str, grams) -> str:
    """Лемма + короткие граммемы -> словоформа."""
    if not lemma:
        return ""
    full = {_GRAM.get(g, g) for g in grams}
    p = _M.parse(lemma)[0]
    form = p.inflect(full)
    return form.word if form is not None else lemma


def _gender_of(lemma: str) -> Optional[str]:
    """Род существительного: masc/femn/neut/None."""
    if not lemma:
        return None
    p = _M.parse(lemma)[0]
    return p.tag.gender


def _name_gender(name: str, canon: str, entities: Optional[dict]) -> str:
    """Род выбранного имени ОТ САМОГО ИМЕНИ (а не от канона). Тег рода
    [[fem]] в строке синонима (для неологизмов, которых pymorphy не знает)
    — приоритет; иначе pymorphy. Обычные слова род не тегируют."""
    if name and canon:
        # род может быть в теге выбранного синонима
        raw = None
        meta = (entities or {}).get(canon) or {}
        for s in (meta.get("synonyms") or []):
            sname, stags = _split_tags(s)
            if sname == name:
                raw = s
                break
        if raw is None and name == canon:
            raw = canon
        if raw is not None:
            _n, tags = _split_tags(raw)
            if tags.get("gender"):
                return {"fem": "femn", "masc": "masc",
                        "neut": "neut"}.get(tags["gender"], tags["gender"])
    return _gender_of(name)


def _verb_past(lemma: str, gender) -> str:
    """Глагол прошедшего времени, согласованный с родом субъекта."""
    grams = ["past", "sg"]
    if gender:
        grams.append(gender)
    return _infl(lemma, grams)


def _noun_acc(lemma: str) -> str:
    """Существительное в винительном падеже."""
    return _infl(lemma, ["acc", "sg"])


_TAG_RE = re.compile(r"\[\[[^]]+]]|\[[^]]+]")


def _split_tags(word: str):
    """Разбить синоним на (чистое_имя, теги). Теги — квадратные скобки:
    [slang] категория, [[fem]] род (для неологизмов). Строка данных может
    нести и то и другое: 'Бибика[childish][[fem]]' -> ('Бибика',
    {'cat':'childish','gender':'fem'})."""
    name = _TAG_RE.sub("", word)
    tags = _TAG_RE.findall(word)
    cat = None
    gender = None
    for t in tags:
        if t.startswith("[["):          # двойная скобка -> род
            gender = t[2:-2]
        else:                            # одинарная -> категория
            cat = t[1:-1]
    return name.strip(), {"cat": cat, "gender": gender}


def _pick_name(canon: str, entities: Optional[dict]) -> str:
    """Канон.лемма -> случайное имя для ответа: сам канон или один из его
    синонимов (данные-управляемо, язык живёт здесь). Если у сущности нет
    синонимов — возвращаем канон. Род/падеж потом инлектятся от выбранного
    имени, но согласование глагола ведётся от канона (см. speak_answer)."""
    if not canon or not entities:
        return canon
    meta = entities.get(canon) or {}
    pool = [canon] + list(meta.get("synonyms", []) or [])
    raw = random.choice(pool)
    return _split_tags(raw)[0]  # чистое имя без тегов


def _refusal(struct: Optional[dict], verb_lem: str, status: str) -> str:
    """Честный отказ по причине (reason из struct). Все строки — здесь,
    в lang/ru; движок вернул только ключ-причину. БЕЗ «предала»/«разболтала»
    — по требованию контракта H1/H2/H3/H4.
    """
    s = (struct or {}).get("reason") or ""
    if s == "no_question":
        return "Нет вопроса."
    if s == "no_participants":
        return "В вопросе не нашлось двух участников из истории."
    if s == "no_anaphora":
        return ("Не могу определить, к кому относится местоимение «он/она/оно»: "
                "в истории несколько подходящих участников (или ни одного). "
                "Уточните имя.")
    if s == "no_verb":
        return "Не нашёл действия-глагола в вопросе."
    if s == "no_event":
        who = (struct or {}).get("who", "") or ""
        what = (struct or {}).get("what", "") or ""
        g = _gender_of(who)
        ate = _verb_past(verb_lem or "сожрать", g)
        who_n = _infl(who, ["nom"]) if who else ""
        what_a = _noun_acc(what) if what else ""
        act = f"{who_n} {ate} {what_a}".strip()
        base = (f"Не могу объяснить, почему {who_n} {ate} {what_a}: "
                if act else "Не могу объяснить: ")
        return base + "в рассказе этого события не было."
    return ("Не могу объяснить причину: история рассказана, но я не вывел "
            "нарушенного доверия, которое привело бы к этому действию.")


def speak_answer(struct: Optional[dict], verb_lem: str,
                 status: str = "explained",
                 entities: Optional[dict] = None) -> str:
    """Собрать объяснение «почему who VERB what» человеческим текстом.

    struct   — структура из engine.answer_why:
               {type:'betrayal', who, what, about, old_trust, closeness}
               либо {type:'aggression', bad, anger_threshold}, либо None.
    verb_lem — глагол из вопроса/события (например «сожрать»), НЕ зашит.
    status   — 'explained' | 'no_reason' | 'no_event'.
    entities — карточки сущностей (для рандомного выбора синонима).
    """
    if status in ("no_reason", "no_event"):
        return _refusal(struct, verb_lem, status)
    who = (struct or {}).get("who", "") or ""
    what = (struct or {}).get("what", "") or ""
    # имена ответа: рандомно из [канон] + синонимы. Род глагола согласуется
    # с выбранным именем; если у синонима нет рода (общий род, «мурлыка») —
    # с каноном (кошка femn -> сожрала).
    who_sel = _pick_name(who, entities)
    g = _name_gender(who_sel, who, entities)  # род ОТ выбранного имени
    ate = _verb_past(verb_lem or "сожрать", g)  # сожрал / сожрала
    who_n = who_sel  # форма уже в им. падеже; неологизм «бибика» pymorphy
    # склоняет в мужской «бибик» — не переинфлектируем повторно.
    what_disp = _pick_name(what, entities)
    what_a = _noun_acc(what_disp)     # канарейка -> канарейку

    if (struct or {}).get("type") == "betrayal":
        bg = _gender_of(what)         # род предателя (канарейка -> femn)
        blabbed = _verb_past("разболтать", bg)  # разболтал / разболтала
        secret = "секрет"
        trust_fall = (" Доверие рухнуло: было %d, стало 0."
                      % struct.get("old_trust", 0)) \
            if struct.get("old_trust") else ""
        close_note = (" Обида близкого оказалась слишком сильной."
                      if struct.get("closeness") else "")
        return ("%s %s %s, потому что %s %s на всю улицу "
                "доверенный ей %s.%s%s"
                % (who_n, ate, what_a, what_disp, blabbed, secret,
                   trust_fall, close_note))

    # КОМПЛЕКСНЫЙ: цепочка выведенных фактов в порядке журнала.
    if (struct or {}).get("type") == "composite":
        facts = struct.get("facts") or []
        parts = []
        for f in facts:
            kind = f.get("kind")
            if kind == "knowledge":
                # предательство: партнёр разгласил доверенный секрет
                bg = _gender_of(what)
                blabbed = _verb_past("разболтать", bg)
                parts.append("%s %s на всю улицу доверенный ей секрет"
                             % (what_disp, blabbed))
            elif kind == "emotion":
                # эмоция, рождённая из числа bad (тип из карточки)
                emo = f.get("emotion") or ""
                parts.append("%s разозлилась (%s)" % (who_n, emo))
            elif kind == "can_do":
                # способность через класс-владельца из графа
                via_disp = _pick_name(f.get("via") or "", entities)
                action = f.get("action") or verb_lem or ""
                parts.append("как %s, %s смогла %s"
                             % (via_disp, who_n, action))
        if not parts:
            return ("%s %s %s: движок вывел связку, но она пуста."
                    % (who_n, ate, what_a))
        return ("%s %s %s, потому что %s."
                % (who_n, ate, what_a, "; ".join(parts)))

    # ПРАВИЛО ящика (без relations): действие на ключевое слово с атрибутом.
    # Текст правила — из карточки ящика kind=='rules' в данных (не хардкод).
    if (struct or {}).get("type") == "rules":
        about = struct.get("about") or ""
        attr = struct.get("attribute") or ""
        rule_text = ""
        if entities:
            for meta in entities.values():
                if isinstance(meta, dict) and meta.get("kind") == "rules":
                    rule_text = (meta.get("rules") or {}).get(attr, "")
                    if not about:
                        # разговорная форма без слова-ключа: носитель атрибута
                        # (светофор) берём из attribute_of ящика — данные.
                        about = meta.get("attribute_of") or ""
                    break
        main = ("%s %s, потому что горел %s сигнал %s."
                % (who_n, ate, attr, _infl(about, ["gent", "sg"])))
        if rule_text:
            return ("%s (%s)" % (main, rule_text))
        return main

    # агрессия без явного предательства
    return ("%s %s %s: у неё накопилась сильная злость."
            % (who_n, ate, what_a))