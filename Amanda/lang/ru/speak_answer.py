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


def _infl(lemma: str, grams, failback: Optional[str] = None) -> str:
    """Лемма + короткие граммемы -> словоформа. При неудаче — лемма/запас.

    Перебирает все парсы pymorphy и берёт первый, который сумел образовать
    нужную форму (лемма-омоним «мочь» = глагол и сущ. «сила»; первым парсом
    может идти не тот POS)."""
    if not lemma:
        return ""
    if " " in lemma.strip():
        # многословная лемма («нарушение доверия») — склоняем по словам,
        # первое слово несёт падеж, остальные — по согласованию
        words = lemma.split()
        first = _infl(words[0], grams)
        rest = []
        for w in words[1:]:
            try:
                rest.append(_infl(w, grams))
            except Exception:
                rest.append(w)
        return " ".join([first] + rest)
    full = {_GRAM.get(g, g) for g in grams}
    for p in _M.parse(lemma):
        form = p.inflect(full)
        if form is not None:
            return form.word
    return failback if failback is not None else lemma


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


def _verb_present(lemma: str, plural: bool = False) -> str:
    """Глагол настоящего времени 3-го лица (единственное/множественное)."""
    return _infl(lemma, ["pres", "3per", "plur" if plural else "sing"])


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
    """Канон.лемма -> имя для ответа.

    СЕЙЧАС СТРОГИЙ ЭНЦИКЛОПЕДИЧЕСКИЙ РЕЖИМ: всегда возвращаем канон
    (основное значение), НЕ подставляем синоним. Раньше здесь был
    random.choice([canon]+synonyms) «для живости языка» — это правило
    убрано по решению Виктора: в энциклопедическом режиме подстановка
    синонима вместо основного значения даёт неверный ответ (напр.
    «повышение» -> «возвышение»). Правило живости можно вернуть,
    когда попросим художественные тексты."""
    if not canon:
        return canon
    # строгий режим: отдаём лемму как есть (теги [[fem]]/[[slang]] срезаем)
    return _split_tags(canon)[0]


def _noun_gent(lemma: str) -> str:
    """Существительное в родительном падеже (для 'аптеки', 'светофора')."""
    return _infl(lemma, ["gent", "sg"])


def _case_agree(adj_lemma: str, noun_case: str, noun_gender: str) -> str:
    """Согласовать прилагательное с существительным по падежу/роду (ед.ч.).
    'зелёный' + род.п. + ж.р. -> 'зелёного'; 'ночной' + предл.п. + ж.р. -> 'ночной'.
    """
    if not adj_lemma:
        return ""
    grams = {"sing"}
    if noun_case:
        grams.add(noun_case)
    if noun_gender and noun_case in ("gent", "datv", "ablt", "loct"):
        grams.add(noun_gender)
    return _infl(adj_lemma, grams, adj_lemma)


def _obj_word(lemma: str, case: str) -> str:
    """Объект в падеже управления глагола (по умолчанию винительный)."""
    if not lemma:
        return ""
    return _infl(lemma, [case, "sing"], lemma)


# Управление глаголов: объект в каком падеже. Малый словарь, расширяется
# сознательно. Это грамматика русского (переходность), а не смысл.
_VERB_OBJ_CASE = {
    "освещать": "accs", "осветить": "accs", "видеть": "accs",
    "сожрать": "accs", "есть": "accs", "ловить": "accs",
    "съесть": "accs", "сожрать": "accs",
    "приближаться": "ablt",   # приближаться К чему -> дат.? оставим accs запасом
    # отглагольные существительные-действия: объект в родительном («захват света»)
    "захват": "gent", "выделение": "gent", "поглощение": "gent",
    "поддержание": "gent", "создание": "gent", "поддержка": "gent",
}


def _obj_case_for(verb: str, entities: Optional[dict] = None) -> str:
    """Падеж объекта по глаголу; по умолчанию винительный.

    Управление читается из карточки действия (поле `object_case`),
    если учитель/словарь его дал; иначе — малый словарь ниже.
    """
    if not verb:
        return "accs"
    meta = (entities or {}).get(verb)
    if isinstance(meta, dict) and meta.get("object_case"):
        return meta["object_case"]
    # прямое действие обычно винительный; держим малый словарь переходных
    return _VERB_OBJ_CASE.get(verb, "accs")


def _refusal(struct: Optional[dict], verb_lem: str, status: str) -> str:
    """Честный отказ: движок вернул ключ-причину, говорилка называет её
    человеческим текстом (это объяснение ПРИЧИНЫ отказа, а не выдуманный
    факт сюжета). Ложная связь хуже отсутствующей — не угадываем."""
    s = (struct or {}).get("reason") or ""
    if s == "no_question":
        return "Нет вопроса."
    if s == "no_participants":
        return "В вопросе не нашлось двух участников из истории."
    if s == "no_relation":
        return "В базе не нашлось связи, объясняющей это."
    if s == "no_cases":
        return "В базе нет данных о случаях для этого понятия."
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
        ate = _verb_past(verb_lem or "действовать", g)
        who_n = who
        what_a = _noun_acc(what) if what else ""
        act = f"{who_n} {ate} {what_a}".strip()
        base = (f"Не могу объяснить, почему {act}: "
                if act else "Не могу объяснить: ")
        return base + "в рассказе этого события не было."
    return ("Не могу объяснить причину: история рассказана, но я не вывел "
            "причинно-следственной связи.")
def speak_answer(struct: Optional[dict], verb_lem: str,
                 status: str = "explained",
                 entities: Optional[dict] = None) -> str:
    """ГОВОРИЛКА: движок вывел struct (данные из базы и думалки), говорилка
    оформляет их в русскую речь. Без придуманных связок («на всю улицу»,
    «доверенный секрет», «сигнал светофора») — только то, что в данных.

    Грамматику (склонение падежей, согласование глагола по роду, прилагательные)
    говорилка ЗНАЕТ — она русский слой. Смысл ролей (кто субъект, что объект)
    приходит в struct из движка.
    """
    if status in ("no_reason", "no_event"):
        return _refusal(struct, verb_lem, status)

    if not struct:
        return "Движок не вывел ответа."

    who = struct.get("who", "") or ""
    what = struct.get("what", "") or ""
    verb = struct.get("verb") or verb_lem or ""
    who_sel = _pick_name(who, entities)
    g = _name_gender(who_sel, who, entities)

    # ── КОМПЛЕКСНЫЙ: факты thought в русскую речь ──
    if struct.get("type") == "composite":
        # глагол из данных согласуем по роду субъекта; объект склоняем.
        ate = _verb_past(verb, g)
        what_a = _obj_word(what, _obj_case_for(verb, entities)) if what else ""
        open_ = f"{who_sel} {ate}".strip()
        if what_a:
            open_ += f" {what_a}"
        # факты называем данными (без придуманных глаголов-связок), но
        # склоняем падежи: «знание: кошка про канарейку — секрет».
        nominal_causes = []
        cause_parts = []
        side_parts = []
        for f in struct.get("facts") or []:
            role = f.get("role", "")
            kind = f.get("kind")
            fwho = f.get("who", "") or ""
            if kind == "concept":
                concept = f.get("concept", "") or ""
                preposition = f.get("cause_preposition", "") or "из-за"
                case = f.get("cause_case", "") or "gent"
                if concept:
                    nominal_causes.append(
                        f"{preposition} {_obj_word(concept, case)}".strip())
            elif kind == "knowledge":
                # Действие-источник и владелец предмета приходят из движка.
                factor = f.get("actor", "") or ""
                faction = f.get("action", "") or ""
                fabout = f.get("about", "") or ""
                fowner = f.get("owner", "") or ""
                if factor and faction:
                    actor_sel = (who_sel if factor == who
                                 else _pick_name(factor, entities))
                    fg = _name_gender(actor_sel, factor, entities)
                    fv = _verb_past(faction, fg)
                    object_word = _obj_word(fabout, _obj_case_for(faction, entities))
                    owner_sel = (who_sel if fowner == who
                                 else _pick_name(fowner, entities))
                    owner_word = (_noun_gent(owner_sel) if fowner and fabout
                                  else "")
                    clause = " ".join(
                        part for part in (actor_sel, fv, object_word, owner_word)
                        if part)
                else:
                    fwhat = f.get("what", "") or ""
                    fwhat_a = _obj_word(fwhat, "accs") if fwhat else ""
                    tail = f" — {fabout}" if fabout else ""
                    clause = f"знание: {fwho} про {fwhat_a}{tail}"
                if role == "причина":
                    cause_parts.append(clause)
                else:
                    side_parts.append(clause)
            elif kind == "emotion":
                femo = f.get("emotion", "") or ""
                fbad = f.get("bad")
                clause = (f"у {_noun_gent(fwho)} {femo}" if fwho else femo)
                clause += f" (сила {fbad})" if fbad else ""
                side_parts.append(clause)
            elif kind == "emotion_change":
                # причина-эмоция: кто/что подняло шкалу -> эмоция -> действие
                factor = f.get("actor", "") or ""
                faction = f.get("actor_action", "") or ""
                fabout = f.get("said_about", "") or ""
                if factor and faction:
                    actor_sel = (who_sel if factor == who
                                 else _pick_name(factor, entities))
                    fg = _name_gender(actor_sel, factor, entities)
                    fv = _verb_past(faction, fg)
                    # сказанное — СОДЕРЖАНИЕ (attribute), не объект управления.
                    # Связка придаточного («что») — из карточки действия
                    # (content_joiner); нет — просто ставим содержание.
                    joiner = ""
                    fmeta = (entities or {}).get(faction)
                    if isinstance(fmeta, dict):
                        joiner = fmeta.get("content_joiner", "") or ""
                    about_word = (f"{joiner} {fabout}" if fabout and joiner
                                  else (fabout if fabout else ""))
                    clause = " ".join(
                        part for part in (actor_sel, fv)
                        if part) + about_word
                    if role == "причина":
                        cause_parts.append(clause)
                    else:
                        side_parts.append(clause)
                else:
                    side_parts.append(
                        f"{fwho}: {f.get('variable', '')} "
                        f"{f.get('from', 0)}->{f.get('to', 0)}")
            elif kind == "can_do":
                fact = f.get("action", "") or ""
                fvia = f.get("via", "") or ""
                could = _verb_past("мочь", g)
                tail = f" (как {fvia})" if fvia else ""
                side_parts.append(f"{fwho} {could} {fact}{tail}")
            else:
                side_parts.append(f"{kind}: {f}")
        # главная причина -> «потому что ...», остальное через запятую
        if not nominal_causes and not cause_parts and not side_parts:
            return f"{open_}: движок вывел связку, но она пуста."
        result = open_
        if nominal_causes:
            result += " " + ", ".join(nominal_causes)
        if cause_parts:
            result += ", потому что " + " и ".join(cause_parts)
        if side_parts:
            result += " (" + ", ".join(side_parts) + ")"
        return result + "."

    # ── ПОЧЕМУ по графу (think_why): готовая фраза из имён базы ──
    if struct.get("type") == "why":
        text = (struct.get("text") or "").strip()
        if text:
            return text[0].upper() + text[1:] + (
                "" if text.endswith((".", "!", "?")) else ".")
        return "Движок не вывел ответа."

    # ── ПРАВИЛО ящика (rules) ──
    if struct.get("type") == "rules":
        about = struct.get("about", "") or ""
        attr = struct.get("attribute", "") or ""
        rule_text = ""
        if entities:
            for meta in entities.values():
                if isinstance(meta, dict) and meta.get("kind") == "rules":
                    rule_text = (meta.get("rules") or {}).get(attr, "")
                    break
        ate = _verb_past(verb, g)
        # носитель + атрибут в родительном: «красного светофора»
        if about:
            about_g = _noun_gent(about)
            attr_g = _case_agree(attr, "gent", _gender_of(about)) if attr else ""
            holder = f"{attr_g} {about_g}".strip()
        else:
            holder = attr
        bit = f"{who_sel} {ate}".strip()
        if holder:
            bit += f" {holder}"
        if rule_text:
            bit += f" [{rule_text}]"
        return bit if bit.strip() else "Движок не вывел ответа."

    # ── ОПРЕДЕЛЕНИЕ: «что такое X?» — вернуть description из базы ──
    if struct.get("type") == "definition":
        about = struct.get("about", "") or ""
        # у description в базе уже может стоять точка — не дублируем
        if about.endswith(("." , "…", "!")):
            return f"{who_sel} — это {about}"
        return f"{who_sel} — это {about}."

    # ── КОЛИЧЕСТВО/ВРЕМЯ: «на какое время …?» — конкретный фрагмент
    #    определения («остановка — на время до 5 минут.») ──
    if struct.get("type") == "property":
        about = struct.get("about", "") or ""
        if about.endswith((".", "…", "!")):
            return f"{who_sel} — {about}"
        return f"{who_sel} — {about}."

    # ── ПЕРЕЧЕНЬ СЛУЧАЕВ: «в каких случаях …?» — список из поля cases
    #    карточки субъекта (учитель собрал его из учебника: цитаты-пункты).
    #    Говорилка только оформляет данные в речь, смысл — из базы. ──
    if struct.get("type") == "cases":
        cases = struct.get("cases") or []
        items = []
        for c in cases:
            if isinstance(c, dict):
                t = (c.get("text") or "").strip()
            else:
                t = str(c or "").strip()
            # пункты учебника идут со своей конечной пунктуацией («…;»,
            # «….») — снимаем её, разделитель уже проставит говорилка
            t = t.rstrip(" ,;:").strip()
            if t:
                items.append(t)
        if not items:
            return _refusal(struct, verb_lem, "no_event")
        # глагол вопроса («используются», «проявляется») согласуем с
        # субъектом: русский слой знает грамматику, смысл — из данных
        verb = struct.get("verb") or verb_lem or ""
        if verb:
            act = _verb_present(verb)
            head = f"{who_sel} {act} в следующих случаях: "
        else:
            head = f"{who_sel}: в следующих случаях: "
        if len(items) == 1:
            return head + items[0] + "."
        return head + "; ".join(items) + "."

    # ── ЗНАЧЕНИЕ: «что означает X?» — цитата правила из источника ──
    if struct.get("type") == "meaning":
        text = (struct.get("text") or "").strip()
        if text:
            return text[0].upper() + text[1:] + (
                "" if text.endswith((".", "!", "?")) else ".")
        return "Движок не вывел ответа."

    # ── КОНВЕРГЕНЦИЯ: «что такое X?» без description — понятие, к
    #    которому сходится больше всего рёберных дуг (видение
    #    пользователя). Имя конвергентного понятия содержит X; вычтем
    #    само X — остаток и есть ответ: «красный» -> «сигнал
    #    красный» -> «красный — это сигнал». ──
    if struct.get("type") == "convergence":
        concept = (struct.get("concept") or "").strip()
        # Вычесть из имени понятия само определяемое слово (who_sel),
        # если оно в нём есть; иначе оставить имя понятия целиком.
        remainder = concept
        if who_sel:
            cw = who_sel.lower().split()
            kw = concept.lower().split()
            out = []
            ci = 0
            for w in kw:
                if ci < len(cw) and w == cw[ci]:
                    ci += 1
                    continue
                out.append(w)
            if ci == len(cw) and out:
                remainder = " ".join(out)
        if remainder.endswith((".", "…", "!")):
            return f"{who_sel} — это {remainder}"
        return f"{who_sel} — это {remainder}."

    # ── IS_A-проверка: «X — это Y?» ──
    if struct.get("type") == "is_a":
        what2 = struct.get("what", "") or ""
        if struct.get("yes"):
            return f"да, {who_sel} — это {what2}."
        return f"нет, {who_sel} — это не {what2}."

    # ── СПОСОБНОСТЬ: «может ли X делать Y?» ──
    if struct.get("type") == "capability":
        v = struct.get("verb", "") or ""
        o = struct.get("what", "") or ""
        # модальность ребра: must — «умеет/может» (способность),
        # may — «склонен/любит/привык» (тенденция, а не факт)
        mod = struct.get("modality") or "must"
        if mod == "may":
            if struct.get("yes"):
                if o:
                    return f"скорее да: {who_sel} может {v} {_obj_word(o, _obj_case_for(v, entities))}."
                return f"скорее да: {who_sel} может {v}."
            if o:
                return f"скорее нет: {who_sel} не может {v} {_obj_word(o, _obj_case_for(v, entities))}."
            return f"скорее нет: {who_sel} не может {v}."
        if struct.get("yes"):
            if o:
                return f"да, {who_sel} может {v} {_obj_word(o, _obj_case_for(v, entities))}."
            return f"да, {who_sel} может {v}."
        if o:
            return f"нет, {who_sel} не может {v} {_obj_word(o, _obj_case_for(v, entities))}."
        return f"нет, {who_sel} не может {v}."

    # ── ЭНЦИКЛОПЕДИЧЕСКИЙ (справочная база, без сюжета) ──
    if struct.get("type") == "encyclopedic":
        sub = struct.get("sub", "")
        items = struct.get("list") or []
        # модальность ребра: must/ may / probably_not / not -> оговорка в ответе
        mod = struct.get("modality") or "must"
        hedge = {"must": "", "may": "может ",
                 "probably_not": "обычно не ", "not": "не "}.get(mod, "")
        # (а) «что делает X?» — перечисляем действия и их объекты
        if sub == "does":
            parts = []
            for it in items:
                a = (it.get("action") or "").strip()
                objs = it.get("objects") or []
                if a and objs:
                    parts.append(f"{a} {', '.join(objs)}")
                elif a:
                    parts.append(a)
            if parts:
                return f"{who_sel} умеет: {", ".join(parts)}."
            return f"{who_sel}: данных о действиях нет."
        # (б) «что/кто + глагол + объект?» — называем агента
        if sub == "agent":
            wl = _pick_name(items[0], entities) if items else ""
            if wl:
                return f"{hedge}{wl}." if hedge else f"{wl}."
            return "Данных нет."
        # (в) «из чего создаётся Y?» — перечисляем ингредиенты
        if sub == "from_what":
            if items:
                gen = [
                    _obj_word(i, "gent") or i for i in items if i
                ]
                return f"{who_sel} создаётся из {", ".join(gen)}."
            return f"{who_sel}: данных о составе нет."
        # (в2) «что необходимо/нужно для X?» — что нужно X (REQUIRES X).
        # Глагол «требовать» управляет родительным падежом (требует чего?).
        if sub == "requires":
            if items:
                gen = [
                    _obj_word(i, "gent") or i for i in items if i
                ]
                return f"{who_sel} требует {", ".join(gen)}."
            return f"{who_sel}: данных о необходимости нет."
        # (г) «где хранится X?» — называем место-контейнер (предложный падеж)
        if sub == "where":
            if items:
                place = _obj_word(items[0], "loct") \
                    or (_pick_name(items[0], entities) or (items[0] or ""))
                return f"в {place}."
            return f"{who_sel}: данных о месте нет."
        # (г2) «от чего зависит X?» — факторы, от которых зависит X
        if sub == "depends":
            if items:
                gen = [_obj_word(i, "gent") or i for i in items if i]
                return f"{who_sel} зависит от {", ".join(gen)}."
            return f"{who_sel}: данных о зависимостях нет."
        # (д) «что растёт/падает?» — понятия с этим знаком в карточке trend
        if sub == "trend":
            if items:
                v = _verb_present(struct.get("verb") or "изменяться")
                names = [_pick_name(i, entities) for i in items if i]
                return f"по карточкам {v}: {", ".join(names)}."
            return "Данных об изменении понятий нет."
        return f"{who_sel}."

    # ── ИЗМЕНЕНИЕ ИЗ СОБЫТИЙ РАССКАЗА: «X падает, потому что A снижает X» ──
    if struct.get("type") == "change_event":
        qverb = struct.get("question_verb", "") or ""
        agent = struct.get("agent", "") or ""
        agent_word = struct.get("agent_word", "") or agent
        mod = struct.get("modality") or "must"
        hedge = {"must": "", "may": "может ",
                 "probably_not": "обычно не ", "not": "не "}.get(mod, "")
        if mod == "must":
            head = f"{who_sel} {_verb_past(qverb, g)}".strip()
        else:
            head = f"{who_sel} {hedge}{qverb}".strip()
        agent_sel = _pick_name(agent, entities) or agent_word
        ag = _name_gender(agent_sel, agent, entities)
        cause = f"{agent_sel} {_verb_past(verb, ag)}".strip()
        if what:
            cause += f" {_obj_word(what, _obj_case_for(verb, entities))}"
        prefix = "" if mod == "must" else "возможно, "
        text = f"{head}, потому что {prefix}{cause}."
        return text[0].upper() + text[1:]

    # ── ТРЕНД ПОНЯТИЯ из карточки: «что происходит с X?» ──
    if struct.get("type") == "trend":
        v = _verb_present(struct.get("verb") or "изменяться")
        return f"{who_sel} {v}."

    # ── ПРОВЕРКА ТРЕНДА: «X растёт?» → да/нет по карточке ──
    if struct.get("type") == "trend_check":
        v = _verb_present(struct.get("verb") or "изменяться")
        if struct.get("yes"):
            return f"да, {who_sel} {v}."
        return f"нет, {who_sel} не {v}."

    # ── общий случай: who verb what ──
    ate = _verb_past(verb, g)
    what_a = _obj_word(what, _obj_case_for(verb, entities)) if what else ""
    return f"{who_sel} {ate} {what_a}".strip()
