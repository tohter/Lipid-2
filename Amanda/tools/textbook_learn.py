#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""УЧИТЬСЯ ПО УЧЕБНИКУ: надёжный скачанный источник → база Amanda.

Учитель (`TextTeacher`) разбирает конструкции текста («X запрещает Y»,
«X — это Y»…), но юридический текст ПДД — это нумерованные пункты с
ссылками, заголовками («КРАСНЫЙ СИГНАЛ …, запрещает движение»),
вставками «в том числе …», пассивом («Запрещается выезжать…»), а
обычный справочник пишет то же самое прозой без капса и кавычек
(«Тревожность — устойчивое состояние…», «Тревожность повышает
напряжение»). Часть таких фраз рамки учителя не понимают. Здесь —
отдельный слой **чтения учебника по грамматике пункта**, без списков
предметных слов:

  1. **Определения** «Термин — определение» (в кавычках или без них) →
     карточка `термин` с `description` (цитата пункта) и `IS_A` к
     родовому понятию через синтаксис именной группы.
  2. **Нормы** — глаголы языковых классов (запрет/разрешение/обязанность/
     преимущество), участники — ИМЕННЫЕ ГРУППЫ по модели управления:
     - «X запрещает Y» → X PREVENTS Y;
     - «X разрешает Y» → X REL_CAN_DO Y (модальность must);
     - «X считается Y» → X HAS_PROPERTY Y (Y — прилагательное);
     - «X обязан/должен Y» → X REQUIRES Y (обязанность);
     - «X имеет преимущество перед Y» → X PREVENTS Y.
  3. **Прозаические связи** — обычные глаголы учебника через
     грамматические рамки языка: «повышает/снижает» → INCREASES/
     DECREASES, «вызывает/влияет» → CAUSES, «связана с/зависит от» →
     DEPENDS_ON. Участники — именные группы; согласованные признаки
     подлежащего (ADJF/PRTF) находятся морфологией, поэтому «красный
     сигнал запрещает…» и «КРАСНЫЙ СИГНАЛ запрещает…» дают одну и ту же
     роль «сигнал красный», а признак пишется в `relate` карточки
     головы (`сигнал ~ красный`) с провенансом пункта.

Каждое ребро несёт провенанс: `quote`, `source_type` из `meta.json`,
`condition` = «п.номер», `document` = slug. Источник надёжный — порог
доверия в `data/sleep_config.json` (`rules`: 0.95) пускает в граф.

Запуск:
  python tools/textbook_learn.py textbooks/pdd_2026 --out /tmp/base.json
  python tools/textbook_learn.py textbooks/pdd_2026 --out ... \\
      --text "Автомобиль подъехал к перекрёстку и остановился на красный."

РЕЛЕВАНТНОСТЬ. Если задан текст обучения (`--text`), учитель НЕ читает
учебник целиком: из текста извлекаются понятия (тем же TextTeacher),
затем отбираются только пункты, где понятие — термин определения,
подлежащее/дополнение или участник связи (норма или прозаическая связь);
плюс пункт, где два разных понятия текста стоят рядом в одной фразе.
Из найденных пунктов берутся новые понятия, и до трёх шагов
подтягиваются их определения. Заголовки пунктов («Круглые сигналы
светофора имеют следующие значения:») дают связи-контекст. Сужение идёт
по леммам, морфологии и грамматическим ролям, без списков предметных
слов и без опоры на заглавные буквы. Если текста нет — читается весь
учебник (прежний режим для справочной сборки).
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
_PLAIN_DEF_RE = re.compile(
    r"^([А-ЯЁа-яё][А-ЯЁа-яё\-\s]{0,80}?)\s+[—–-]\s+(.+)$")
# Языковая рамка перечня случаев: «…в следующих случаях:». Это грамматическая
# рамка (как «имеют следующие значения:»), а не предметное слово: субъект
# перечня берётся из темы самого пункта, а не из этих слов.
_CASE_FRAME_RE = re.compile(
    r"\bв\s+(?:следующих|указанных|перечисленных|нижеследующих|"
    r"нижеперечисленных|всех|данных|этих|таких)\s+случаях\s*:\s*$", re.I)


def _clean(s: str) -> str:
    s = (s or "").strip()
    return re.sub(r"^\d+(?:\.\d+)*(?:\(\d+\))?[.\s]+", "", s).strip()


def _strip_refs(s: str) -> str:
    s = re.sub(r"\([^)]*\d+\.\d+[^)]*\)", " ", s)
    s = re.sub(r"\([^)]*ГОСТ[^)]*\)", " ", s)
    s = re.sub(r"<[^>]*>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _definition_of(line: str) -> Optional[Tuple[str, str]]:
    """Определение «термин — …» в кавычках или без них: (термин, текст).

    Кавычки — только один из способов оформления определения. Учебник может
    писать «Тревожность — устойчивое состояние…» без кавычек. Термин
    проверяется морфологически: это именная группа (существительное +
    согласованные определения), а не предложение с глаголом/предлогом.
    """
    line = _clean(line)
    m = _QUOTE_RE.match(line)
    if m:
        raw_term = m.group(1).strip()
        term = re.split(r"\s*\(", raw_term)[0].strip()
        return term, m.group(2).strip()
    m = _PLAIN_DEF_RE.match(line)
    if not m:
        return None
    term = m.group(1).strip()
    definition = re.sub(r"^это\s+", "", m.group(2).strip(), flags=re.I)
    if not term or not definition or len(term.split()) > 4:
        return None
    toks = _teacher()._tokens_with_morph(term, keep_punct=True)
    if not toks:
        return None
    if any(t.get("pos") not in ("NOUN", "ADJF", "ADJS", "PRTF", "PRTS")
           for t in toks):
        return None
    if not any(t.get("pos") == "NOUN" for t in toks):
        return None
    return term, definition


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
        parsed = _definition_of(line)
        if not parsed:
            continue
        term_name, definition = parsed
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


def _topic_parts(line: str):
    """Тема строки: (именная группа, согласованные признаки слова темы)."""
    from teachers import syntax_uvod
    toks = _teacher()._tokens_with_morph(line, keep_punct=True)
    for i, t in enumerate(toks):
        if t["pos"] == "NOUN" and t.get("case") == "nomn":
            if i > 0 and toks[i - 1]["pos"] == "PREP":
                continue
            ng = syntax_uvod.noun_group(toks, i)
            base = _group_name(toks, ng)
            if not base:
                continue
            mods = []
            for j in (ng or []):
                if j >= i:
                    break
                tk = toks[j]
                if tk.get("pos") in ("ADJF", "ADJS", "PRTF", "PRTS"):
                    lem = _lemma(tk.get("lemma") or tk.get("raw") or "")
                    if lem:
                        mods.append(lem.lower())
            return base, mods
    return None


def _case_header_subject(line: str):
    """Субъект строки-заголовка перечня случаев («…в следующих случаях:»).

    Тема всей строки («Проблесковый маячок …» → маячок + проблесковый), а
    не подлежащее клаузы нормы: она рвётся союзом «или» («…желтого ИЛИ
    оранжевого цвета…») и даёт ошибочный «цвет». None — если строка не
    заголовок перечня или темы нет.
    """
    if not _CASE_FRAME_RE.search(line):
        return None
    return _topic_parts(line)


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


def _prose_links(line: str) -> List[Tuple[str, str, str]]:
    """Смысловые связи обычной прозы: [(субъект, отношение, объект)].

    Учебник не обязан писать законами: в справочнике по психологии связи
    выражены обычными глаголами («тревожность повышает напряжение»,
    «тревожность связана с напряжением»). Берём их из грамматических рамок
    TextTeacher (таблицы языка, без списков предметных слов). Возвращаем
    леммы, уникальные по (субъект, отношение, объект).
    """
    tt = _teacher()
    out: List[Tuple[str, str, str]] = []
    seen = set()

    def add(subj, rel, obj):
        a = _norm_word(_lemma(subj or ""))
        b = _norm_word(_lemma(obj or ""))
        rel = (rel or "").strip()
        if not a or not b or a == b or not rel:
            return
        key = (a, b, rel)
        if key not in seen:
            seen.add(key)
            out.append(key)

    for subj, obj, rel, _direction in (tt._analyze_science_link(line) or []):
        add(subj, rel, obj)
    lv = tt._analyze_link_verb(line)
    if lv:
        add(lv[0], lv[2], lv[1])
    es = tt._analyze_enum_subject(line)
    if es:
        subjects, rel, obj = es
        for subj in subjects or []:
            add(subj, rel, obj)
    ib = tt._analyze_influenced_by(line)
    if ib:
        target, sources = ib
        for src in sources or []:
            add(src, "CAUSES", target)
    dp = tt._analyze_depends_on(line)
    if dp:
        target, factors = dp
        for factor in factors or []:
            add(target, "DEPENDS_ON", factor)
    pc = tt._analyze_passive_cause(line)
    if pc:
        add(pc[0], "CAUSES", pc[1])
    cs = tt._analyze_causes(line)
    if cs:
        add(cs[0], "CAUSES", cs[1])
    return out


# ── нормы ─────────────────────────────────────────────────────────────

def _participant_left_parts(toks, verb_i: int):
    """Подлежащее слева от глагола: (именная группа, согласованные признаки).

    Голова — первое существительное в именительном (без предлога) в своей
    клаузе. Согласованные прилагательные/причастия слева возвращаются
    отдельно: из «красный сигнал запрещает…» и «КРАСНЫЙ СИГНАЛ запрещает…»
    получается одна и та же группа «сигнал + красный» — без опоры на
    регистр букв.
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
    base = _group_name(toks, ng)
    if not base:
        return None
    mods = []
    for i in (ng or []):
        if i >= head:
            break
        t = toks[i]
        if t.get("pos") in ("ADJF", "ADJS", "PRTF", "PRTS"):
            lem = _lemma(t.get("lemma") or t.get("raw") or "")
            if lem:
                mods.append(lem.lower())
    return base, mods


def _subject_parts(toks, verb_i: int, line: str):
    """Подлежащее нормы с запасным вариантом через тему строки."""
    parts = _participant_left_parts(toks, verb_i)
    if parts is not None:
        return parts
    if any(t.get("pos") != "PUNCT" for t in toks[:verb_i]):
        topic = _topic_parts(line)
        if topic is not None:
            return topic
    return None, []


def _subject_full(base: str, mods: List[str]) -> Tuple[str, str]:
    """Полное имя подлежащего «голова + признаки» и строка признаков."""
    if not base:
        return "", ""
    uniq = list(dict.fromkeys(m for m in (mods or []) if m))
    mod = " ".join(uniq)
    full = ("%s %s" % (base, mod)).strip() if mod else base
    return full, mod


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
        line = _clean(_strip_refs(raw))
        if not line:
            continue
        # строка-определение («"Термин" — …» или «Термин — …») — не норма:
        # глаголы внутри определения («не считаются…») не должны создавать
        # свойства термина.
        if _definition_of(line):
            continue
        tt = _teacher()
        toks = tt._tokens_with_morph(line, keep_punct=True)

        def _genitive_links(subj_name):
            parts = (subj_name or "").split()
            if len(parts) >= 2:
                # «сигнал светофора»: голова + родительный зависимый
                relates.setdefault(parts[0], []).append(
                    (parts[1], raw, c["number"], "родительный"))

        def _subject_links(subj_base, mods):
            """Согласованные признаки подлежащего → relate голова ~ признак."""
            if not subj_base or not mods:
                return
            head_lem = _lemma((subj_base or "").split()[0])
            mod = " ".join(dict.fromkeys(m for m in mods if m))
            if head_lem and mod:
                relates.setdefault(head_lem, []).append(
                    (mod, raw, c["number"], "признак"))

        handled = False
        vi, vt = _verb_index(toks, _NORM_RE)
        if vi is not None:
            verb = vt["lemma"]
            parts = _case_header_subject(line)
            subj_base, mods = parts if parts else _subject_parts(toks, vi, line)
            _genitive_links(subj_base)
            _subject_links(subj_base, mods)
            subj, _mod = _subject_full(subj_base, mods)
            obj = _participant_right(toks, vi)
            if subj and obj:
                if "запрещ" in verb:
                    stats["prevent"] += int(add(subj, obj, "PREVENTS", raw,
                                                c["number"]))
                elif "разреш" in verb:
                    stats["allow"] += int(add(subj, obj, "REL_CAN_DO", raw,
                                              c["number"]))
                stats["norms"] += 1
                handled = True
                continue
        vi, vt = _verb_index(toks, _OBLIG_RE)
        if vi is not None:
            verb = vt["lemma"]
            parts = _case_header_subject(line)
            subj_base, mods = parts if parts else _subject_parts(toks, vi, line)
            _genitive_links(subj_base)
            _subject_links(subj_base, mods)
            subj, _mod = _subject_full(subj_base, mods)
            if "счита" in verb:
                adj = _predicative_adjective(toks, vi)
                if subj and adj:
                    add(subj, adj, "HAS_PROPERTY", raw, c["number"])
                    stats["is_a"] += 1
                    stats["norms"] += 1
                if subj:
                    head = _lemma(subj_base)
                    for dep, vlem in _condition_links(toks, vi):
                        if dep and dep != head:
                            relates.setdefault(head, []).append(
                                (dep, raw, c["number"],
                                 "свойство; " + vlem))
                handled = True
                continue
            if "преимуществ" in verb:
                obj = _prepositional_object(toks, vi, "перед")
                if subj and obj:
                    add(subj, obj, "PREVENTS", raw, c["number"],
                        condition="имеет преимущество")
                    stats["prevent"] += 1
                    stats["norms"] += 1
                handled = True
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
            handled = True
            continue

        # обычная проза учебника: «тревожность повышает напряжение»,
        # «тревожность связана с напряжением» — связь из грамматики
        if not handled:
            for subj, obj, rel in _prose_links(line):
                if add(subj, obj, rel, raw, c["number"]):
                    stats["prose"] = stats.get("prose", 0) + 1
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


def _norm_word(s: str) -> str:
    return (s or "").strip().lower().replace("ё", "е")


def _clause_lemmas(line: str) -> set:
    """Леммы содержательных слов пункта (для поиска по смыслу)."""
    return {_norm_word(x) for x in ti.lemmas(line, ti._stop_words())
            if _norm_word(x)}


def _clause_features(c: Dict) -> Dict:
    """Языковые признаки пункта: определение, норма/связь, участники, тема."""
    raw = c["text"]
    line = _clean(_strip_refs(raw))
    tt = _teacher()
    toks = tt._tokens_with_morph(line, keep_punct=True)
    info = {"id": c["id"], "clause": c, "raw": raw, "line": line,
            "def_term": "", "subject": "", "subject_base": "",
            "modifiers": [], "object": "", "links": [],
            "has_norm": False, "is_header": line.rstrip().endswith(":")}
    parsed = _definition_of(line)
    if parsed:
        # Определение — отдельный жанр пункта: внутренние глаголы описания
        # («…создает угрозу…» в определении опасности) не считаем нормой
        # или связью; в отборе оно участвует как def_term.
        info["def_term"] = _lemma(parsed[0])
        info["lemmas"] = _clause_lemmas(line)
        info["roles"] = []
        info["role_lemmas"] = set()
        return info

    vi, vt = _verb_index(toks, _NORM_RE)
    if vi is not None:
        info["has_norm"] = True
        subj_base, mods = _subject_parts(toks, vi, line)
        info["subject_base"] = _lemma(subj_base or "")
        info["modifiers"] = list(mods or [])
        full, _mod = _subject_full(subj_base, mods)
        info["subject"] = _lemma(full)
        info["object"] = _lemma(_participant_right(toks, vi) or "")
    else:
        vi, vt = _verb_index(toks, _OBLIG_RE)
        if vi is not None:
            info["has_norm"] = True
            subj_base, mods = _subject_parts(toks, vi, line)
            info["subject_base"] = _lemma(subj_base or "")
            info["modifiers"] = list(mods or [])
            full, _mod = _subject_full(subj_base, mods)
            info["subject"] = _lemma(full)
            if "счита" in vt["lemma"]:
                # свойство при субъекте + условия из придаточной части
                head = info["subject_base"]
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
        else:
            # обычная проза: «тревожность повышает напряжение» — участники
            # связи тоже роли пункта, по ним работает отбор по смыслу
            for subj, obj, rel in _prose_links(line):
                info["has_norm"] = True
                if not info["subject"]:
                    info["subject"] = _lemma(subj)
                if not info["object"]:
                    info["object"] = _lemma(obj)
                info["links"].append((_lemma(subj), _lemma(obj), rel))

    # Заголовок-перечень случаев («…в следующих случаях:»): отмечаем флаг и
    # берём субъект из темы всей строки (_case_header_subject) — клауза нормы
    # рвётся союзом «или» и даёт ошибочный «цвет».
    if _CASE_FRAME_RE.search(line):
        info["is_case_header"] = True
        parts = _case_header_subject(line)
        if parts:
            subj_base, mods = parts
            info["subject_base"] = _lemma(subj_base or "")
            info["modifiers"] = list(mods or [])
            full, _mod = _subject_full(subj_base, mods)
            info["subject"] = _lemma(full)

    lemmas = _clause_lemmas(line)
    info["lemmas"] = lemmas
    roles = []
    for key in ("subject", "object"):
        val = (info.get(key) or "").strip()
        if val:
            roles.append(val)
    for head, dep, _vlem in info.get("links") or []:
        roles.extend([head, dep])
    info["roles"] = roles
    role_words = set()
    for val in roles:
        for w in re.split(r"\s+", _norm_word(val)):
            if w:
                role_words.add(w)
    info["role_lemmas"] = role_words
    return info


def _word_matches(cw: str, lw: str) -> bool:
    cw, lw = _norm_word(cw), _norm_word(lw)
    if not cw or not lw:
        return False
    return cw == lw or _stem_related(cw, lw)


def _concept_in_set(concept: str, lemmas: set,
                    stem: bool = True) -> bool:
    """Все слова понятия нашлись в наборе лемм (однокоренные — по флагу)."""
    parts = [p for p in re.split(r"\s+", _norm_word(concept)) if p]
    if not parts or not lemmas:
        return False
    if stem:
        return all(any(_word_matches(p, l) for l in lemmas) for p in parts)
    return all(p in lemmas for p in parts)


def _term_matches(concept: str, term: str) -> bool:
    """Понятие и термин — одно имя целиком (с точностью до однокоренности).

    «остановиться» ~ «остановка» — да; «автомобиль» vs «гибридный
    автомобиль» — разные имена, широкое совпадение по слову не берём.
    """
    a, b = _norm_word(concept), _norm_word(term)
    if not a or not b:
        return False
    return a == b or _stem_related(a, b)


def _info_concepts(info: Dict) -> set:
    """Понятия, которые пункт вводит для дальнейшего поиска по смыслу."""
    out = set()

    def add(val: str):
        # храним лемму как в базе (ё не заменяем): по этим именам
        # _learn_source ищет карточки; для сравнения _norm_word нужен
        # только в отборе пунктов
        val = (val or "").strip().lower()
        if val and len(val.split()) <= 3:
            out.add(val)

    if info.get("def_term"):
        add(info["def_term"])
    if info.get("subject_base"):
        add(info["subject_base"])
    for mod in info.get("modifiers") or []:
        add(mod)
    if info.get("subject"):
        add(info["subject"])
    if info.get("object"):
        add(info["object"])
    for head, dep, _vlem in info.get("links") or []:
        add(head)
        add(dep)
    return out


def _select_relevant_clauses(textbook_dir: str, clauses: List[Dict],
                             text: str, log) -> Tuple[List[Dict], List[Dict], set]:
    """Найти в учебнике пункты, нужные для текста обучения, ПО СМЫСЛУ.

    Слова из текста (сид) сопоставляются с леммами и смысловыми ролями
    пункта — без опоры на заглавные буквы, кавычки или список предметных
    слов. Алгоритм:
      1. сид — понятия, извлечённые учителем из текста обучения;
      2. пункт попадает в выборку, если понятие текста — определение,
         подлежащее/дополнение, признак при существительном или участник
         выученной связи; а также если два разных понятия текста стоят
         рядом в одной фразе (лексическое соседство);
      3. из выбранных пунктов берутся новые понятия (напр. из условия
         «определяется сигналами светофора или регулировщика» появляются
         сигнал/светофор/регулировщик), и цикл до 3 шагов ищет их
         определения, не размывая выборку упоминаниями общих слов;
      4. к выбранному пункту добавляются заголовки того же номера
         («6.2. Круглые сигналы светофора имеют следующие значения:») —
         они дают связь «сигнал ~ светофор» без лишних норм.
    """
    seeds = _text_concepts(text)
    seeds_n = {_norm_word(s) for s in seeds}
    infos = [_clause_features(c) for c in clauses]
    selected: Dict[int, Dict] = {}
    known = set(seeds_n)
    frontier = set(seeds_n)
    depth = 0
    while frontier and depth < 3:
        expansion = depth > 0
        new_concepts = set()
        hits = 0
        for info in infos:
            if info["id"] in selected:
                continue
            dt = info.get("def_term") or ""
            def_hit = any(_term_matches(c, dt) for c in frontier) if dt else False
            if expansion:
                if not def_hit:
                    continue
            else:
                role_hit = def_hit or any(
                    _concept_in_set(c, info["role_lemmas"])
                    for c in frontier)
                # лексическое соседство: два РАЗНЫХ понятия текста дословно
                # (по леммам) в одной фразе
                lex_hits = [c for c in frontier
                            if _concept_in_set(c, info["lemmas"],
                                               stem=False)]
                if not role_hit and len(lex_hits) < 2:
                    continue
            selected[info["id"]] = info
            hits += 1
            new_concepts |= _info_concepts(info)
        new_norm = {_norm_word(c) for c in new_concepts}
        frontier = new_norm - known
        known |= new_norm
        depth += 1
        log("   отбор, шаг %d: понятий-%s %d, пунктов +%d" % (
            depth, "сид" if depth == 1 else "связка",
            len(seeds) if depth == 1 else len(new_concepts), hits))
        if hits == 0 and depth > 1:
            break

    # Перечень случаев: строки-пункты после заголовка-перечня («…в следующих
    # случаях:») подтягиваются ВМЕСТЕ с заголовком — в них нет слов вопроса
    # дословно, отдельный отбор по леммам их не найдёт. Граница перечня —
    # орфографическое правило (не синтаксис): строка-пункт начинается со
    # строчной буквы; первая строка с заглавной (например, «Включенный
    # проблесковый маячок … не дает преимущества…») заканчивает перечень.
    header_nums = {info["clause"].get("number")
                   for info in selected.values()
                   if info.get("is_case_header")}
    if header_nums:
        by_num: Dict[str, List[Dict]] = {}
        for info in infos:
            num = info["clause"].get("number")
            if num in header_nums:
                by_num.setdefault(num, []).append(info)
        pulled = 0
        for _num, group in by_num.items():
            group.sort(key=lambda x: x["clause"].get("line_no") or 0)
            for gi, info in enumerate(group):
                if not info.get("is_case_header"):
                    continue
                for nxt in group[gi + 1:]:
                    line = nxt["line"]
                    if not line or not line[0].islower():
                        break  # конец перечня: строка с заглавной буквы
                    if nxt["id"] not in selected:
                        selected[nxt["id"]] = nxt
                        pulled += 1
        if pulled:
            log("   перечень случаев: подтянуто строк-пунктов %d" % pulled)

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


def _learn_cases(writer, clauses: List[Dict], source_type: str, doc: str,
                 log) -> int:
    """Перечень случаев: заголовок «…в следующих случаях:» + строки-пункты.

    Субъект перечня — тема заголовка («Проблесковый маячок …» → «маячок»);
    строки-пункты пишутся в поле `cases` карточки субъекта с провенансом
    пункта (цитата + номер). Перечень заканчивается на первой строке с
    заглавной буквы (орфографическое правило, не синтаксис).
    """
    n = 0
    for idx, c in enumerate(clauses):
        line = _clean(_strip_refs(c["text"]))
        if not line:
            continue
        parts = _case_header_subject(line)
        if not parts:
            continue
        subj_base, mods = parts
        # имя карточки субъекта — ГОЛОВА («маячок»), а не полное имя с
        # признаками («маячок проблесковый»): вопрос спрашивает про голову,
        # признаки живут в relate карточки
        subj = _lemma(subj_base)
        if not subj:
            continue
        num = c.get("number")
        items: List[str] = []
        for cj in clauses[idx + 1:]:
            if cj.get("number") != num:
                break
            lj = _clean(_strip_refs(cj["text"]))
            if not lj or not lj[0].islower():
                break  # конец перечня: строка с заглавной буквы
            items.append(lj)
        if not items:
            continue
        canon, card = writer.find_existing(subj)
        if card is None:
            card = writer.add_entity(subj, {"kind": "entity"}, parent=None)
            canon = subj
        cases = card.setdefault("cases", [])
        seen = {str(x.get("text", "")).lower() for x in cases
                if isinstance(x, dict)}
        added = 0
        for t in items:
            if t.lower() in seen:
                continue
            cases.append({"text": t, "quote": t,
                          "condition": ("п.%s" % num) if num else ""})
            added += 1
        if added:
            writer._write_back(canon, card)
            n += added
    if n:
        log("   перечень случаев: записано случаев %d" % n)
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
        concepts |= _info_concepts(info)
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
    # перечень случаев («…в следующих случаях:» + строки-пункты) — поле
    # `cases` на карточке субъекта с провенансом каждого пункта
    n_cases = _learn_cases(writer, clauses, source_type, slug, log)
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
            "cases": n_cases, "text_stats": stats}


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
