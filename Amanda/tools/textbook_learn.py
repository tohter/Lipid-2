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
_CAP_RE = re.compile(r"^([А-ЯЁ][А-ЯЁ\s\-]+?)\s+(СИГНАЛ|ЗНАК|РАЗМЕТКА|СВЕТОФОР|"
                     r"ПОЛОСА|ЛИНИЯ|ЗОНА|ПЕРЕХОД)\b")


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


# ── нормы ─────────────────────────────────────────────────────────────

def _capital_term(raw: str) -> Optional[Tuple[str, str]]:
    """«КРАСНЫЙ СИГНАЛ …» → (прилагательное, существительное) в леммах."""
    m = _CAP_RE.match(_clean(raw))
    if not m:
        return None
    adj = _lemma(m.group(1).strip().lower())
    noun = _lemma(m.group(2).lower())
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
            subj = _participant_left(toks, vi) or _topic_of(line)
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
            subj = _participant_left(toks, vi) or _topic_of(line)
            _genitive_links(subj)
            if "счита" in verb:
                adj = _predicative_adjective(toks, vi)
                if subj and adj:
                    add(subj, adj, "HAS_PROPERTY", raw, c["number"])
                    stats["is_a"] += 1
                    stats["norms"] += 1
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
    dstats, def_facts = _learn_definitions(writer, clauses, source_type,
                                           slug, log)
    nstats, norm_facts, relates = _learn_norms(writer, clauses, source_type,
                                               slug, log)
    # относится «признак — термин» (красный ~ сигнал) с провенансом
    for noun, items in relates.items():
        for adj, raw, number, condition in items:
            _relate(writer, noun, adj, raw, number, source_type, slug,
                    condition=condition)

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
