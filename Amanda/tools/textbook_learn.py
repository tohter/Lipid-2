#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""УЧИТЬСЯ ПО УЧЕБНИКУ: надёжный скачанный источник → база Amanda.

Учитель (`TextTeacher`) разбирает конструкции текста («X запрещает Y»,
«X — это Y»…), но юридический текст ПДД — это нумерованные пункты с
ссылками, капитальными заголовками («КРАСНЫЙ СИГНАЛ …, запрещает
движение»), вставками «в том числе …», пассивом («Запрещается выезжать…»).
Часть таких фраз рамки учителя не понимают. Здесь — отдельный слой
**нормативного чтения** по ФОРМЕ пункта, без предметных слов:

  1. **Определения** «"Термин" — определение» (кавычки + тире) →
     карточка `термин` с `description` (цитата пункта) и `IS_A` к
     родовому понятию через синтаксис именной группы.
  2. **Нормы** — глаголы языковых классов (запрет/разрешение/обязанность/
     преимущество), участники — ИМЕННЫЕ ГРУППЫ по модели управления:
     - «X запрещает Y» → X PREVENTS Y;
     - «X разрешает Y» → X REL_CAN_DO Y (модальность must);
     - «X считается Y» → X HAS_PROPERTY Y (Y — прилагательное);
     - «X обязан/должен Y» → X REQUIRES Y (обязанность);
     - «X имеет преимущество перед Y» → X PREVENTS Y.
  3. **Акцентные термины** «КРАСНЫЙ СИГНАЛ …» → карточка «сигнал» +
     relate к признаку «красный» (провенанс пункта). Связь нормы пишется
     на ТЕРМИН («красный сигнал» → «сигнал красный»), чтобы пары
     «красный сигнал» / «жёлтый сигнал» различались, а не сливались в
     один «сигнал».

Каждое ребро несёт провенанс: `quote`, `source_type` из `meta.json`,
`condition` = «п.номер», `document` = slug. Источник надёжный — порог
доверия в `data/sleep_config.json` (`rules`: 0.95) пускает в граф.

Запуск:
  python tools/textbook_learn.py textbooks/pdd_2026 --out /tmp/base.json
  python tools/textbook_learn.py textbooks/pdd_2026 --out ... \\
      --text "Автомобиль подъехал к перекрёстку и остановился на красный."

РЕЛЕВАНТНОСТЬ. Если задан текст обучения (`--text`), учитель НЕ читает
учебник целиком: из текста извлекаются понятия (тем же TextTeacher),
затем по индексу отбираются только пункты-определения этих понятий и
нормы, где понятие — участник (подлежащее), плюс заголовки пунктов
(контекст вроде «Круглые сигналы светофора имеют следующие значения:»).
Сужение области идёт по языковым признакам (определение/норма/заголовок),
без списков предметных слов. Если текста нет — читается весь учебник
(прежний режим для справочной сборки).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Dict, List, Optional, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("AMANDA_OFFLINE", "1")

from tools import textbook_index as ti  # noqa: E402

_QUOTE_RE = re.compile(r'^["«]([^"»]+)["»]\s*[—–-]\s*(.+)$')
_NORM_RE = re.compile(r"\b(запрещает|запрещается|запрещать|разрешает|"
                      r"разрешается|разрешать)\b", re.I)
_OBLIG_RE = re.compile(r"\b(обязан|обязана|обязаны|должен|должна|"
                       r"должны|следует|считается|считаются|"
                       r"имеет преимущество|имеют преимущество)\b", re.I)
#: Термин набран заглавными — признак ФОРМЫ текста, а не список слов.
_CAPS_POS = ("ADJF", "ADJS", "PRTF", "PRTS")


def _clean(s: str) -> str:
    s = (s or "").strip()
    return re.sub(r"^\d+(?:\.\d+)*(?:\(\d+\))?[.\s]+", "", s).strip()


def _strip_refs(s: str) -> str:
    s = re.sub(r"\([^)]*\d+\.\d+[^)]*\)", " ", s)
    s = re.sub(r"\([^)]*ГОСТ[^)]*\)", " ", s)
    s = re.sub(r"<[^>]*>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _lemma(name: str) -> str:
    """Лемма имени. У прилагательных с причастным разбором («регулируемый»
    pymorphy отдаёт PRTF→регулировать) берём ADJF-лемму, если она есть:
    это ПРИЗНАК, а не действие."""
    raw = (name or "").strip()
    if not raw:
        return ""
    if " " in raw:
        from teachers.train_text import _lemma as lem
        return lem(raw)
    try:
        from pymorphy3 import MorphAnalyzer
        parses = MorphAnalyzer().parse(raw.lower())
        if parses and str(parses[0].tag.POS) == "PRTF":
            for p in parses:
                if str(p.tag.POS) == "ADJF":
                    return p.normal_form.lower()
    except Exception:  # noqa: BLE001
        pass
    from teachers.train_text import _lemma as lem
    return lem(raw)


def _make_teacher():
    """Учитель с пустым временным черновиком (только для морфологии)."""
    import tempfile
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher
    d = tempfile.mkdtemp(prefix="tbook_")
    bp = os.path.join(d, "b.json")
    dp = os.path.join(d, "d.json")
    open(bp, "w").write('{"entities":{},"synapses":[]}')
    open(dp, "w").write('{"entities":{},"synapses":[]}')
    return TextTeacher(writer=AmandaWriter(base_path=bp, draft_path=dp))


_TEACHER = None


def _teacher():
    global _TEACHER
    if _TEACHER is None:
        _TEACHER = _make_teacher()
    return _TEACHER


def _group_name(tokens, indices) -> str:
    from teachers.train_text import _group_name as gn
    return gn(tokens, indices)


def _clear_draft(writer) -> None:
    """Очистить staging после чтения одного пункта.

    `add_synapse` дедуплицирует по (источник, цель, тип) и НЕ хранит
    вторую цитату того же ребра. Мы хотим видеть КАЖДЫЙ пункт отдельно
    (видно и тест, и проверку): берём только связи, добавленные на этом
    пункте, сохраняем их в список `facts` базы и чистим draft.
    """
    writer.draft["synapses"] = []
    writer.draft["quarantine"] = []


def _fact(writer, subj: str, obj: str, rel: str, quote: str, number: str,
          source_type: str, doc: str, condition: str = "",
          modality: str = "must") -> Optional[Dict]:
    """Записать одно ребро и вернуть его запись (с провенансом пункта)."""
    subj, obj = _lemma(subj), _lemma(obj)
    if not subj or not obj or subj == obj:
        return None
    _clear_draft(writer)
    writer.cur_pattern = "frame"
    writer.cur_source_type = source_type
    writer.cur_sentence = quote[:400]
    writer.cur_document = doc
    writer.cur_modality = modality
    writer.cur_labels = {"kind": "generic", "polarity": 1}
    writer.add_entity(subj, {"kind": "entity"}, parent=None)
    writer.add_entity(obj, {"kind": "entity"}, parent=None)
    a, b = writer._entity_cache[subj]["id"], writer._entity_cache[obj]["id"]
    cond = ("п.%s" % number) if number else ""
    if condition:
        cond = (cond + "; " + condition) if cond else condition
    writer.add_synapse(a, b, rel, 230, modality=modality, condition=cond)
    draft_syn = writer.draft.get("synapses") or []
    if not draft_syn:
        return None
    s = dict(draft_syn[0])
    s["source"] = int(s.get("source", a))
    s["target"] = int(s.get("target", b))
    s["rel"] = rel
    s["quote"] = quote[:400]
    s["source_type"] = source_type
    s["document"] = doc
    s["origin"] = "textbook"
    s["condition"] = cond
    return s


def _relate(writer, a: str, b: str, quote: str, number: str,
            source_type: str, doc: str, condition: str = "") -> bool:
    a, b = _lemma(a), _lemma(b)
    if not a or not b or a == b:
        return False
    writer.add_entity(a, {"kind": "entity"}, parent=None)
    writer.add_entity(b, {"kind": "entity"}, parent=None)
    ia = writer._entity_cache[a]["id"]
    ib = writer._entity_cache[b]["id"]
    cond = ("п.%s" % number) if number else ""
    if condition:
        cond = (cond + "; " + condition) if cond else condition
    return bool(writer.add_relate(ia, ib, weight=160, quote=quote[:400],
                                  source_type=source_type, condition=cond,
                                  origin="textbook"))


# ── определения ───────────────────────────────────────────────────────

def _learn_definitions(writer, clauses, source_type: str, doc: str,
                       log) -> Tuple[Dict, List[Dict]]:
    stats = {"definitions": 0}
    facts: List[Dict] = []
    for c in clauses:
        line = c["text"]
        m = _QUOTE_RE.match(line)
        if not m:
            continue
        term_raw = m.group(1).strip()
        definition = m.group(2).strip()
        term_name = re.split(r"\s*\(", term_raw)[0].strip()
        term = _lemma(term_name)
        if not term or len(term) > 60:
            continue
        existing = writer._entity_cache.get(term)
        if isinstance(existing, dict) and existing.get("description"):
            continue
        fields = {
            "kind": "entity", "description": definition[:400],
            "description_quote": line[:400],
            "description_source": source_type,
            "description_document": doc,
            "description_condition": "п.%s" % c["number"],
        }
        writer.add_entity(term, fields, parent=None)
        stats["definitions"] += 1
        head = _definition_subject(definition)
        if head and head != term:
            f = _fact(writer, term, head, "IS_A", line, c["number"],
                      source_type, doc)
            if f:
                facts.append(f)
    if stats["definitions"]:
        log("   определения: %d" % stats["definitions"])
    return stats, facts


def _definition_subject(definition: str) -> str:
    """Родовое понятие определения: ГОЛОВА первой именной группы после тире.

    Берём первую часть определения (до запятой/скобки/точки) и ищем в ней
    существительное-голову по синтаксису (`head_index` + `noun_group`):
    - «место пересечения…» → «место пересечения» (голова + родительный);
    - «механическое транспортное средство…» → «транспортный средство»;
    - «обустроенная или приспособленная … полоса земли…» → «полоса земля»
      (причастия слева — определения, голова — существительное);
    - «конструктивно отделенный … элемент дороги…» → «элемент дорога».
    Возвращает "" если головы нет.
    """
    from teachers import syntax_uvod
    tt = _teacher()
    first = re.split(r"[,;(]", definition, maxsplit=1)[0].strip()
    if not first:
        return ""
    toks = tt._tokens_with_morph(first, keep_punct=True)
    # если в первой части головы нет (всё причастия/союзы), добираем дальше
    # по определению до первого существительного-головы
    head = tt.head_index(toks)
    if head < 0:
        tokens_all = tt._tokens_with_morph(definition, keep_punct=True)
        head = tt.head_index(tokens_all)
        if head < 0:
            return ""
        toks = tokens_all
    ng = syntax_uvod.noun_group(toks, head)
    name = _group_name(toks, ng)
    if not name:
        return _lemma(toks[head].get("lemma") or toks[head].get("raw"))
    # согласованные определения слева — часть родового понятия
    # («транспортное средство», «полоса земли»), но не причастия-обороты
    # («обустроенная … полоса» — берём только согласованное с головой
    # прилагательное вплотную к ней, причастие отбрасываем).
    head_tok = toks[head]
    head_pos = ng.index(head) if head in ng else 0
    left = []
    for i in ng[:head_pos]:
        t = toks[i]
        if t.get("pos") in ("ADJF", "ADJS"):
            left.append(_lemma(t.get("lemma") or t.get("raw")))
    if left:
        name = " ".join(left + [name])
    return name


# ── участники нормы ───────────────────────────────────────────────────

def _participant_left(toks, verb_i: int) -> Optional[str]:
    """Именная группа-подлежащее слева от глагола (в своей клаузе).

    Голова — ПЕРВОЕ существительное в именительном (без предлога) с начала
    клаузы; его именная группа тянется вправо до глагола («Сочетание
    красного и желтого сигналов» → «сочетание сигнал»; «водитель
    безрельсового транспортного средства» → «водитель средство»).
    """
    from teachers import syntax_uvod
    if verb_i is None or verb_i == 0:
        return None
    start, _ = syntax_uvod.clause_bounds(toks, verb_i)
    head = None
    for k in range(start, verb_i):
        t = toks[k]
        if t["pos"] in ("NOUN", "Name") and t.get("case") == "nomn" and not (
                k > 0 and toks[k - 1]["pos"] == "PREP"):
            head = k
            break
    if head is None:
        for k in range(start, verb_i):
            t = toks[k]
            if t["pos"] in ("NOUN", "Name") and not (
                    k > 0 and toks[k - 1]["pos"] == "PREP"):
                head = k
                break
    if head is None:
        return None
    ng = syntax_uvod.noun_group(toks, head, stop=verb_i)
    return _group_name(toks, ng)


def _participant_right(toks, verb_i: int) -> Optional[str]:
    """Именная группа-объект справа от глагола (вин. или род.)."""
    from teachers import syntax_uvod
    _, stop = syntax_uvod.clause_bounds(toks, verb_i)
    obj_i = syntax_uvod.object_of(toks, verb_i, "accs")
    if obj_i is None:
        obj_i = syntax_uvod.object_of(toks, verb_i, "gent")
    if obj_i is None or obj_i >= len(toks):
        return None
    ng = syntax_uvod.noun_group(toks, obj_i, stop=stop)
    return _group_name(toks, ng)


def _topic_of(line: str) -> Optional[str]:
    """Тема пункта: первое существительное в именительном (без предлога)."""
    tt = _teacher()
    toks = tt._tokens_with_morph(line, keep_punct=True)
    for i, t in enumerate(toks):
        if t["pos"] == "NOUN" and t.get("case") == "nomn":
            if i > 0 and toks[i - 1]["pos"] == "PREP":
                continue
            from teachers import syntax_uvod
            ng = syntax_uvod.noun_group(toks, i)
            return _group_name(toks, ng)
    return None


def _verb_index(toks, pattern: re.Pattern):
    for i, t in enumerate(toks):
        if t["pos"] in ("VERB", "INFN", "PRTS", "PRTF", "ADJS") and pattern.search(
                t["raw"]):
            return i, t
    return None, None


def _predicative_adjective(toks, verb_i: int) -> Optional[str]:
    """Именная часть после «считается»: прилагательное/причастие БЛИЖЕ ВСЕГО
    к глаголу, но в той же клаузе и не в придаточном-обороте.

    «Перекресток, где … определяется …, считается регулируемым» →
    «регулируемым» (а не «прилегать» из определения «Перекресток» —
    причастный оборот «ограниченное …» стоит в другом предложении).
    """
    from teachers import syntax_uvod
    _, stop = syntax_uvod.clause_bounds(toks, verb_i)
    for t in toks[verb_i + 1:stop]:
        if t["pos"] == "PUNCT":
            continue
        if t["pos"] in ("ADJF", "ADJS", "PRTF", "PRTS"):
            # у формы может быть и «причастное», и «прилагательное» чтение
            # («регулируемым»: PRTF→регулировать, ADJF→регулируемый) —
            # именной части нужна лемма-прилагательное, если она есть
            raw = (t.get("raw") or "").lower()
            try:
                from pymorphy3 import MorphAnalyzer
                parses = MorphAnalyzer().parse(raw)
            except Exception:  # noqa: BLE001
                parses = []
            for p in parses:
                if str(p.tag.POS) == "ADJF":
                    return p.normal_form.lower()
            return _lemma(t["raw"])
    return None


def _prepositional_object(toks, verb_i: int, prep: str) -> Optional[str]:
    from teachers import syntax_uvod
    for i in range(verb_i + 1, len(toks) - 1):
        if toks[i]["pos"] == "PREP" and toks[i]["lemma"] == prep:
            for j in range(i + 1, len(toks)):
                if toks[j]["pos"] == "NOUN":
                    ng = syntax_uvod.noun_group(toks, j)
                    return _group_name(toks, ng)
    return None


def _next_infinitive(toks, verb_i: int) -> Optional[int]:
    for i in range(verb_i + 1, len(toks)):
        if toks[i]["pos"] == "INFN":
            return i
    return None


def _condition_links(toks, main_vi: int) -> List[Tuple[str, str]]:
    """Связки-условия при сказуемом «считается X»: (имя, глагол).

    В придаточной части перед сказуемым-свойством (например, «Перекресток,
    где … ОПРЕДЕЛЯЕТСЯ сигналами светофора или регулировщика, СЧИТАЕТСЯ
    регулируемым») берём существительные ПОСЛЕ зависимого глагола до
    ближайшей пунктуации. Это синтаксическая позиция дополнения/орудия
    («чем определяется X»), а не список предметных слов. Возвращает пары
    (лемма-дополнение, лемма-глагол).
    """
    start = 0
    for j in range(main_vi - 1, -1, -1):
        t = toks[j]
        if (t.get("pos") == "PUNCT"
                and (t.get("raw") or "") in ".!?;"):
            start = j + 1
            break
    out: List[Tuple[str, str]] = []
    seen = set()
    for i in range(start, main_vi):
        t = toks[i]
        if t.get("pos") != "VERB":
            continue
        vlemma = (t.get("lemma") or "").lower()
        if not vlemma or "счита" in vlemma:
            continue
        j = i + 1
        while j < len(toks):
            nxt = toks[j]
            if nxt.get("pos") == "PUNCT":
                break
            if nxt.get("pos") == "NOUN":
                lem = (nxt.get("lemma") or nxt.get("raw") or "").lower()
                if lem and lem not in seen:
                    seen.add(lem)
                    out.append((lem, vlemma))
            j += 1
    return out


# ── нормы ─────────────────────────────────────────────────────────────

def _capital_term(raw: str) -> Optional[Tuple[str, str]]:
    """Термин из заглавных слов → (признаки, существительное) в леммах.

    Первая серия слов ЗАГЛАВНЫМИ должна быть именной группой: одно или
    несколько согласованных определений (ADJF/PRTF) + существительное-голова.
    Список предметных слов не используется — только форма записи и разбор
    морфологии. «КРАСНЫЙ СИГНАЛ, …» подходит, «РУКА ПОДНЯТА ВВЕРХ:»
    (последнее слово не существительное) — нет.
    """
    line = _clean(raw)
    if not line:
        return None
    toks = _teacher()._tokens_with_morph(line, keep_punct=True)
    run = []
    for t in toks:
        if t.get("pos") == "PUNCT":
            break
        r = t.get("raw") or ""
        if not (r and r.isupper() and any(ch.isalpha() for ch in r)):
            break
        run.append(t)
    if len(run) < 2 or run[-1].get("pos") != "NOUN":
        return None
    if not all(t.get("pos") in _CAPS_POS for t in run[:-1]):
        return None
    adj = _lemma(" ".join((t.get("raw") or "").lower() for t in run[:-1]))
    noun = _lemma((run[-1].get("raw") or "").lower())
    if not adj or not noun:
        return None
    return adj, noun


def _learn_norms(writer, clauses, source_type: str, doc: str,
                 log) -> Tuple[Dict, List[Dict], Dict[str, List[str]]]:
    stats = {"norms": 0, "prevent": 0, "allow": 0, "obligation": 0,
             "is_a": 0}
    facts: List[Dict] = []
    relates: Dict[str, List[Tuple[str, str, str, str]]] = {}

    def add(subj, obj, rel, raw, number, condition=""):
        f = _fact(writer, subj, obj, rel, raw, number, source_type, doc,
                  condition=condition)
        if f:
            facts.append(f)
        return f is not None

    for c in clauses:
        raw = c["text"]
        line = _strip_refs(raw)
        if not line:
            continue
        # строка-определение («"Термин" — …») — не норма: глаголы внутри
        # определения («не считаются…») не должны создавать свойства термина.
        if _QUOTE_RE.match(line):
            continue
        cap = _capital_term(raw)
        tt = _teacher()
        toks = tt._tokens_with_morph(line, keep_punct=True)

        def _genitive_links(subj_name):
            parts = (subj_name or "").split()
            if len(parts) >= 2:
                # «сигнал светофора»: голова + родительный зависимый
                relates.setdefault(parts[0], []).append(
                    (parts[1], raw, c["number"], "родительный"))

        vi, vt = _verb_index(toks, _NORM_RE)
        if vi is not None:
            verb = vt["lemma"]
            subj = _participant_left(toks, vi)
            if subj is None and any(t.get("pos") != "PUNCT"
                                    for t in toks[:vi]):
                subj = _topic_of(line)
            _genitive_links(subj)
            if cap:
                # «КРАСНЫЙ СИГНАЛ … запрещает» — термин с признаком
                adj, noun = cap
                subj = "%s %s" % (noun, adj)
                relates.setdefault(noun, []).append(
                    (adj, raw, c["number"], "признак"))
            obj = _participant_right(toks, vi)
            if subj and obj:
                if "запрещ" in verb:
                    stats["prevent"] += int(add(subj, obj, "PREVENTS", raw,
                                                c["number"]))
                elif "разреш" in verb:
                    stats["allow"] += int(add(subj, obj, "REL_CAN_DO", raw,
                                              c["number"]))
                stats["norms"] += 1
                continue
        vi, vt = _verb_index(toks, _OBLIG_RE)
        if vi is not None:
            verb = vt["lemma"]
            subj = _participant_left(toks, vi)
            if subj is None and any(t.get("pos") != "PUNCT"
                                    for t in toks[:vi]):
                subj = _topic_of(line)
            _genitive_links(subj)
            if "счита" in verb:
                adj = _predicative_adjective(toks, vi)
                if subj and adj:
                    add(subj, adj, "HAS_PROPERTY", raw, c["number"])
                    stats["is_a"] += 1
                    stats["norms"] += 1
                if subj:
                    head = _lemma(subj)
                    for dep, vlem in _condition_links(toks, vi):
                        if dep and dep != head:
                            relates.setdefault(head, []).append(
                                (dep, raw, c["number"],
                                 "свойство; " + vlem))
                continue
            if "преимуществ" in verb:
                obj = _prepositional_object(toks, vi, "перед")
                if subj and obj:
                    add(subj, obj, "PREVENTS", raw, c["number"],
                        condition="имеет преимущество")
                    stats["prevent"] += 1
                    stats["norms"] += 1
                continue
            inf_i = _next_infinitive(toks, vi)
            obj = None
            if inf_i is not None:
                obj = _participant_right(toks, inf_i)
            obj = obj or _participant_right(toks, vi)
            if subj and obj:
                add(subj, obj, "REQUIRES", raw, c["number"],
                    condition="обязанность")
                stats["obligation"] += 1
                stats["norms"] += 1

    if stats["norms"]:
        log("   нормы: %d (запрет %d, разрешение %d, обязанность %d, "
            "свойство %d)" % (stats["norms"], stats["prevent"],
                              stats["allow"], stats["obligation"],
                              stats["is_a"]))
    return stats, facts, relates


# ── релевантность: что из учебника нужно тексту обучения ────────────

def _stem_related(a: str, b: str) -> bool:
    """Однокоренные ли слова (для связи текста с термином учебника).

    Чисто поверхностная морфология: общий префикс не короче 5 букв и не
    меньше 60% длины более короткого слова. «остановиться» ~ «остановка»,
    но «автомобиль» не тянет «гибридный автомобиль» (сравниваются целые
    имена, а не отдельные слова в многословном термине).
    """
    a = (a or "").lower().replace("ё", "е")
    b = (b or "").lower().replace("ё", "е")
    if not a or not b or a == b:
        return False
    short = min(len(a), len(b))
    if short < 5:
        return False
    n = 0
    for ca, cb in zip(a, b):
        if ca != cb:
            break
        n += 1
    return n >= 5 and n >= 0.6 * short


def _text_concepts(text: str) -> set:
    """Понятия, извлечённые учителем из текста обучения (сид отбора).

    Прогоняем TextTeacher на временном черновике: его карточки и есть
    то, что учитель понял из рассказа (слова-сущности и действия), без
    списков предметных слов. Если учитель ничего не извлёк — берём
    леммы текста как запасной сид.
    """
    if not (text or "").strip():
        return set()
    try:
        import contextlib
        import io
        probe = _make_teacher()
        with contextlib.redirect_stdout(io.StringIO()):
            probe.train(text)
        concepts = set((probe.writer.draft.get("entities") or {}).keys())
    except Exception:  # noqa: BLE001 - отбор не должен ронять обучение
        concepts = set()
    if not concepts:
        concepts = set(ti.lemmas(text, ti._stop_words()))
    return concepts


def _clause_features(c: Dict) -> Dict:
    """Языковые признаки пункта: определение, норма, участники, заголовок."""
    raw = c["text"]
    line = _strip_refs(raw)
    tt = _teacher()
    toks = tt._tokens_with_morph(line, keep_punct=True)
    info = {"id": c["id"], "clause": c, "raw": raw, "line": line,
            "def_term": "", "cap": None,
            "subject": "", "object": "", "links": [],
            "has_norm": False, "is_header": line.rstrip().endswith(":")}
    m = _QUOTE_RE.match(line)
    if m:
        term_name = re.split(r"\s*\(", m.group(1).strip())[0].strip()
        info["def_term"] = _lemma(term_name)
    cap = _capital_term(raw)
    if cap:
        info["cap"] = cap

    vi, vt = _verb_index(toks, _NORM_RE)
    if vi is not None:
        info["has_norm"] = True
        subj = _participant_left(toks, vi)
        if subj is None and any(t.get("pos") != "PUNCT" for t in toks[:vi]):
            subj = _topic_of(line)
        info["subject"] = _lemma(subj or "")
        info["object"] = _lemma(_participant_right(toks, vi) or "")
    else:
        vi, vt = _verb_index(toks, _OBLIG_RE)
        if vi is not None:
            info["has_norm"] = True
            subj = _participant_left(toks, vi)
            if subj is None and any(t.get("pos") != "PUNCT"
                                    for t in toks[:vi]):
                subj = _topic_of(line)
            info["subject"] = _lemma(subj or "")
            if "счита" in vt["lemma"]:
                # свойство при субъекте + условия из придаточной части
                head = info["subject"]
                for dep, vlem in _condition_links(toks, vi):
                    if head and dep and dep != head:
                        info["links"].append((head, dep, vlem))
            elif "преимуществ" in vt["lemma"]:
                info["object"] = _lemma(
                    _prepositional_object(toks, vi, "перед") or "")
            else:
                inf_i = _next_infinitive(toks, vi)
                obj = (_participant_right(toks, inf_i)
                       if inf_i is not None else None)
                obj = obj or _participant_right(toks, vi)
                info["object"] = _lemma(obj or "")
    return info


def _feature_hit(concept: str, info: Dict, expansion: bool) -> str:
    """Как понятие задевает пункт.

    Для сида текста: определение (точно или однокоренное), признак
    капс-термина («КРАСНЫЙ СИГНАЛ»), подлежащее/дополнение нормы.
    Для связанного понятия (expansion): только определение или
    отличительный признак капс-термина — чтобы общий термин «сигнал»
    не вытащил нормы про все цвета и про железнодорожный переезд.
    """
    cn = (concept or "").strip().lower()
    if not cn:
        return ""
    dt = info.get("def_term") or ""
    if dt and (dt == cn or _stem_related(dt, cn)):
        return "definition"
    cap = info.get("cap")
    if cap:
        adj, noun = cap
        if adj == cn:
            return "capital-feature"
        if not expansion and noun == cn:
            return "capital-noun"
    if expansion:
        # Связанное понятие ищет только своё определение или отличительный
        # признак капс-термина: общий термин «сигнал» иначе вытянул бы
        # нормы про все цвета и про железнодорожный переезд.
        return ""
    if (info.get("subject") or "") == cn:
        return "subject"
    if (info.get("subject") or "") and (info.get("object") or "") == cn:
        return "object"
    return ""


def _info_concepts(info: Dict) -> set:
    """Новые понятия, которые пункт вводит для дальнейшего поиска."""
    out = set()
    if info.get("def_term"):
        out.add(info["def_term"])
    cap = info.get("cap")
    if cap:
        adj, noun = cap
        if adj:
            out.add(adj)
        if noun:
            out.add(noun)
    for key in ("subject", "object"):
        val = (info.get(key) or "").strip()
        if val and len(val.split()) <= 3:
            out.add(val)
    for head, dep, _vlem in info.get("links") or []:
        for val in (head, dep):
            val = (val or "").strip()
            if val and len(val.split()) <= 3:
                out.add(val)
    return out


def _select_relevant_clauses(textbook_dir: str, clauses: List[Dict],
                             text: str, log) -> Tuple[List[Dict], List[Dict], set]:
    """Отобрать пункты учебника, нужные для текста обучения.

    Возвращает (пункты для обучения, заголовки-контекст, сид-понятия).
    Алгоритм:
      1. сид — понятия, извлечённые учителем из текста;
      2. пункт попадает в выборку, если сид — его определение, признак
         капс-термина или участник нормы (подлежащее/дополнение);
      3. из выбранных пунктов берутся новые понятия (напр. «красный» →
         «сигнал» из «КРАСНЫЙ СИГНАЛ»), и цикл повторяется (до 3 шагов);
      4. к выбранному пункту добавляются заголовки того же номера
         («6.2. Круглые сигналы светофора имеют следующие значения:») —
         они дают связь «сигнал ~ светофор» без лишних норм.
    """
    seeds = _text_concepts(text)
    infos = [_clause_features(c) for c in clauses]
    selected: Dict[int, Dict] = {}
    known = set(seeds)
    frontier = set(seeds)
    depth = 0
    while frontier and depth < 3:
        expansion = depth > 0
        new_concepts = set()
        hits = 0
        for info in infos:
            if info["id"] in selected:
                continue
            for concept in frontier:
                hit = _feature_hit(concept, info, expansion=expansion)
                if not hit:
                    continue
                selected[info["id"]] = info
                hits += 1
                new_concepts |= _info_concepts(info)
                break
        frontier = new_concepts - known
        known |= new_concepts
        depth += 1
        log("   отбор, шаг %d: понятий-%s %d, пунктов +%d" % (
            depth, "сид" if depth == 1 else "связка",
            len(seeds) if depth == 1 else len(new_concepts), hits))
        if hits == 0 and depth > 1:
            break

    # заголовки-контекст: строки того же номера, кончающиеся двоеточием,
    # не являющиеся определением или нормой (например, шапка п.6.2)
    numbers = {info["clause"].get("number") for info in selected.values()}
    context: List[Dict] = []
    for info in infos:
        if info["id"] in selected:
            continue
        if not info.get("is_header"):
            continue
        if info["clause"].get("number") not in numbers:
            continue
        if info.get("def_term") or info.get("has_norm"):
            continue
        if info["line"].rstrip().endswith(":"):
            context.append(info)
    chosen = sorted(selected.values(),
                    key=lambda x: (x["clause"].get("number") or "",
                                   x["clause"].get("line_no") or 0))
    log("   релевантно: пунктов %d (+контекст %d) из %d" % (
        len(chosen), len(context), len(clauses)))
    return [x["clause"] for x in chosen], context, seeds


def _learn_context(writer, context_infos: List[Dict], source_type: str,
                   doc: str) -> int:
    """Выучить связи из заголовков-контекста (без норм и определений).

    «6.2. Круглые сигналы светофора имеют следующие значения:» →
    карточки «сигнал», «светофор» и relate «сигнал ~ светофор»
    с провенансом пункта.
    """
    n = 0
    for info in context_infos:
        line = info["line"]
        raw = info["raw"]
        topic = _topic_of(line) or ""
        parts = topic.split()
        if len(parts) < 2:
            # без родительного зависимого заголовок не даёт новой связи
            # (шапка «…основные понятия и термины:» — не про новый термин)
            continue
        head = _lemma(parts[0])
        if not head:
            continue
        writer.add_entity(head, {"kind": "entity"}, parent=None)
        for dep_raw in parts[1:]:
            dep = _lemma(dep_raw)
            if not dep or dep == head:
                continue
            writer.add_entity(dep, {"kind": "entity"}, parent=None)
            if _relate(writer, head, dep, raw,
                       info["clause"].get("number", ""), source_type, doc,
                       condition="родительный"):
                n += 1
    return n


def _learn_source(writer, meta: Dict, selected_infos: List[Dict],
                  source_type: str, doc: str) -> int:
    """Карточка источника (название учебника) и её связь с выученным.

    Название берётся из `meta.json` («Правила дорожного движения…»),
    без списков слов: леммы названия — имя карточки, описание — title.
    Связываем источник с теми понятиями, которые из него выучены
    (определения и субъекты/объекты отобранных норм), чтобы в базе было
    видно, откуда взялась связка со светофором/перекрёстком.
    """
    title = (meta.get("title") or "").strip()
    if not title:
        return 0
    lems = ti.lemmas(title, ti._stop_words())
    if not lems:
        return 0
    # имя карточки — название источника как есть (в нижнем регистре):
    # «правила дорожного движения российской федерации»; аббревиатура из
    # первых букв значимых слов («пддрф») — синоним, без списков слов.
    name = " ".join(title.lower().split())
    acronym = "".join(w[0] for w in title.split()
                      if w and w[0].isalpha()).lower()
    syns = [title.lower()]
    if acronym and acronym != title.lower():
        syns.append(acronym)
    writer.add_entity(name, {
        "kind": "entity", "description": title,
        "synonyms": syns,
        "description_quote": title,
        "description_source": source_type,
        "description_condition": "meta.title",
    }, parent=None)
    sid = writer._entity_cache[name]["id"]
    concepts = set()
    for info in selected_infos:
        if info.get("def_term"):
            concepts.add(info["def_term"])
        cap = info.get("cap")
        if cap and cap[1]:
            concepts.add(cap[1])
        for key in ("subject", "object"):
            val = (info.get(key) or "").strip()
            if val and len(val.split()) <= 2:
                concepts.add(val)
    n = 0
    for concept in sorted(concepts):
        canon, card = writer.find_existing(concept)
        if card is None:
            continue
        cid = int(card.get("id") or 0)
        if not cid or cid == sid:
            continue
        if writer.add_relate(sid, cid, weight=160, quote=title,
                             source_type=source_type, condition="источник",
                             origin="textbook"):
            n += 1
    return n


# ── сборка ────────────────────────────────────────────────────────────

def _merge_facts(data: Dict, facts: List[Dict]) -> int:
    """Влить факты в базу: дедуп по (source, target, rel), первая цитата
    остаётся основной, остальные — в `documents`/`quotes` связи."""
    syns = data.setdefault("synapses", [])
    by_key = {(int(s.get("source", 0)), int(s.get("target", 0)),
               s.get("rel")): s for s in syns}
    added = 0
    for f in facts:
        key = (int(f["source"]), int(f["target"]), f["rel"])
        old = by_key.get(key)
        if old is None:
            syns.append(dict(f))
            by_key[key] = syns[-1]
            added += 1
        else:
            cites = old.setdefault("citations", [])
            cites.append({"quote": f.get("quote", ""),
                          "condition": f.get("condition", ""),
                          "document": f.get("document", "")})
    return added


def learn(textbook_dir: str, out_path: str, text: str = "",
          log=print) -> Dict:
    """Собрать базу: учебник (определения+нормы) + необязательный текст."""
    from teachers.amanda_writer import AmandaWriter, merge_learned
    from teachers.train_text import TextTeacher
    from engine.store import open_store_for_base

    meta = json.load(open(os.path.join(textbook_dir, "meta.json"),
                          encoding="utf-8"))
    slug = meta.get("slug") or os.path.basename(textbook_dir)
    source_type = meta.get("source_type") or "rules"
    draft_path = out_path + ".draft"
    for p in (out_path, draft_path):
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"entities": {}, "synapses": []}, f,
                      ensure_ascii=False)
    store = open_store_for_base(out_path)
    writer = AmandaWriter(base_path=out_path, draft_path=draft_path,
                          store=store)
    teacher = TextTeacher(writer=writer)

    clauses = ti.clauses_for_doc(textbook_dir)
    if not clauses:
        ti.build_index(textbook_dir)
        clauses = ti.clauses_for_doc(textbook_dir)
    log("учебник %s: единиц %d (тип %s)" % (slug, len(clauses), source_type))
    context_infos: List[Dict] = []
    if text:
        clauses, context_infos, seeds = _select_relevant_clauses(
            textbook_dir, clauses, text, log)
        log("   сид из текста: %s" % ", ".join(sorted(seeds)))
    dstats, def_facts = _learn_definitions(writer, clauses, source_type,
                                           slug, log)
    nstats, norm_facts, relates = _learn_norms(writer, clauses, source_type,
                                               slug, log)
    # относится «признак — термин» (красный ~ сигнал) с провенансом
    for noun, items in relates.items():
        for adj, raw, number, condition in items:
            _relate(writer, noun, adj, raw, number, source_type, slug,
                    condition=condition)
    if context_infos:
        n_ctx = _learn_context(writer, context_infos, source_type, slug)
        log("   из заголовков-контекста связей: %d" % n_ctx)
    if text:
        n_src = _learn_source(writer, meta, [_clause_features(c)
                                             for c in clauses],
                              source_type, slug)
        log("   источник «%s»: связей с понятиями %d" % (
            meta.get("title", ""), n_src))

    if text:
        stats = teacher.train(text) or {}
        log("текст: сущностей %d, синапсов %d" % (
            len(writer.draft.get("entities", {})),
            len(writer.draft.get("synapses", []))))
    else:
        stats = {}

    writer.save()
    merge_learned(base_path=out_path, draft_path=draft_path, store=store)
    data = store.export_to_json()
    n_added = _merge_facts(data, def_facts + norm_facts)
    # термины-признаки (красный сигнал) — отдельные карточки-атрибуты
    # (только для «признак», не для родительного/родительного зависимого)
    for noun, items in relates.items():
        for adj, _raw, _number, cond in items:
            if cond != "признак":
                continue
            card = data["entities"].setdefault(adj, {
                "id": writer._entity_cache.get(adj, {}).get("id") or 0,
                "kind": "attribute"})
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    log("итог: сущностей %d, синапсов %d (+%d из учебника), карантин %d" % (
        len(data.get("entities", {})), len(data.get("synapses", [])),
        n_added, len(data.get("quarantine", []))))
    return {"entities": len(data.get("entities", {})),
            "synapses": len(data.get("synapses", [])),
            "added": n_added, "definitions": dstats, "norms": nstats,
            "text_stats": stats}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="учить базу по учебнику")
    ap.add_argument("textbook", help="каталог textbooks/<slug>")
    ap.add_argument("--out", required=True, help="куда писать JSON базы")
    ap.add_argument("--text", default="", help="текст задачи (необязательно)")
    args = ap.parse_args(argv)
    res = learn(args.textbook, args.out, text=args.text)
    print(json.dumps({k: v for k, v in res.items() if k != "text_stats"},
                     ensure_ascii=False)[:1200])
    return 0


if __name__ == "__main__":
    sys.exit(main())
