#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lang/ru/think_why.py — «ПОЧЕМУ?»: поиск причины по графу базы.

Движок НЕ знает слов предметной области. Он знает только ТИПЫ связей
реестра (`PREVENTS`, `REL_CAN_DO`, `OBJECT_OF`, `RELATED`, `CAUSES`) и
одно общее правило рассуждения:

    «Почему S сделал A?» — потому что есть X, который ПРЕПЯТСТВУЕТ
    (PREVENTS) тому, что делают, а S при A имеет дело с признаком C,
    и C относится к X (RELATED).

Схема вывода (никаких списков слов, только рёбра графа):

    1. Событие вопроса:   S -[REL_CAN_DO]-> A      («автомобиль остановился»)
    2. Предмет при действии: A -[OBJECT_OF]-> C    («остановился на красный»)
    3. Причина запрета:   X -[PREVENTS]-> M        («светофор запрещает движение»)
    4. Связь признака с запрещающим: C -[RELATED]- X   («красный — светофор»)
    5. Что именно запрещено: M — это то же, что делает A (движение).

Каждый шаг — только по рёбрам, которые есть в базе, и с цитатой-источником
ребра, чтобы вывод был проверяем фактом.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple
import re

from lang.ru import think_words as _w

# Реестр отношений (engine/relations.py): имена, а не русские слова
PREVENTS = "PREVENTS"
CAN_DO = "REL_CAN_DO"
OBJECT_OF = "OBJECT_OF"
RELATED = "RELATED"
CAUSES = "CAUSES"
IS_A = "IS_A"


class Graph:
    """Взгляд на базу как на граф: id -> имя, id -> исходящие/входящие рёбра."""

    def __init__(self, base: Dict):
        self.base = base or {}
        self.entities = self.base.get("entities") or {}
        self.name_of: Dict[int, str] = {}
        self.id_of: Dict[str, int] = {}
        for name, card in self.entities.items():
            if isinstance(card, dict) and "id" in card:
                eid = int(card["id"])
                self.name_of.setdefault(eid, name)
                self.id_of.setdefault(name, eid)
        self.out: Dict[int, List[Dict]] = {}
        self.inc: Dict[int, List[Dict]] = {}
        for syn in self.base.get("synapses") or []:
            src, dst = syn.get("source"), syn.get("target")
            rel = (syn.get("rel") or "").upper()
            if src is None or dst is None or not rel:
                continue            # ребро без концов или без типа — не ребро
            src, dst = int(src), int(dst)
            rec = {"source": src, "target": dst,
                   "rel": rel,
                   "weight": syn.get("weight", 128),
                   "quote": syn.get("quote") or "",
                   "source_type": syn.get("source_type") or "",
                   "condition": syn.get("condition") or ""}
            self.out.setdefault(src, []).append(rec)
            self.inc.setdefault(dst, []).append(rec)

        # Ассоциативное/контекстное поле карточек `relate` (с провенансом
        # в `relate_meta`) и иерархия `parent`. Синапсы остаются отдельной
        # таблицей out/inc: направленные рёбра не смешиваются с близостью.
        self.relate_adj: Dict[int, List[Dict]] = {}
        self.parent_adj: Dict[int, List[Dict]] = {}

        def _resolve(ref) -> int:
            if ref is None:
                return 0
            if isinstance(ref, int):
                return ref if ref in self.name_of else 0
            name = str(ref).strip().lower()
            if not name:
                return 0
            if name in self.id_of:
                return self.id_of[name]
            for k, v in self.id_of.items():
                if k.strip().lower() == name:
                    return v
            return 0

        for name, card in self.entities.items():
            if not isinstance(card, dict) or "id" not in card:
                continue
            eid = int(card["id"])
            meta_map = card.get("relate_meta")
            if not isinstance(meta_map, dict):
                meta_map = {}
            for item in card.get("relate") or []:
                if isinstance(item, dict):
                    tname = (item.get("target") or item.get("lemma")
                             or item.get("name") or "")
                    meta = item
                else:
                    tname = str(item)
                    meta = meta_map.get(tname) or meta_map.get(
                        str(tname).lower()) or {}
                tid = _resolve(tname)
                if not tid or tid == eid:
                    continue
                if not isinstance(meta, dict):
                    meta = {}
                rec = {"source": eid, "target": tid, "rel": "RELATE",
                       "weight": meta.get("weight", 100),
                       "quote": meta.get("quote") or "",
                       "source_type": meta.get("source_type") or "",
                       "condition": meta.get("condition") or ""}
                self.relate_adj.setdefault(eid, []).append(rec)
                rev = dict(rec)
                rev["source"], rev["target"] = tid, eid
                self.relate_adj.setdefault(tid, []).append(rev)
            par = card.get("parent")
            pid = _resolve(par)
            if pid and pid != eid:
                prec = {"source": eid, "target": pid, "rel": "PARENT",
                        "weight": 80,
                        "quote": card.get("parent_quote") or
                        "parent(%s) = %s" % (name, par),
                        "source_type": card.get("parent_source") or "card",
                        "condition": ""}
                self.parent_adj.setdefault(eid, []).append(prec)
                rev = dict(prec)
                rev["source"], rev["target"] = pid, eid
                self.parent_adj.setdefault(pid, []).append(rev)

    def name(self, eid: int) -> str:
        return self.name_of.get(int(eid), "")

    def edges(self, eid: int, rel: str, direction: str = "out") -> List[Dict]:
        table = self.out if direction == "out" else self.inc
        if rel is None:
            return list(table.get(int(eid), []))
        return [e for e in table.get(int(eid), [])
                if e["rel"] == rel.upper()]

    def neighbours(self, eid: int, rel: str) -> List[int]:
        """Все концы рёбер данного типа в ОБЕ стороны (RELATED и т.п.).

        Для RELATED дополнительно читается поле карточки `relate`: старые
        базы с синапсом RELATED и новые с `relate` понимаются одинаково.
        """
        res = [e["target"] for e in self.edges(eid, rel, "out")]
        res += [e["source"] for e in self.edges(eid, rel, "inc")]
        if (rel or "").upper() == RELATED:
            for rec in self.relate_adj.get(int(eid), []):
                res.append(rec["target"])
        seen = set()
        out = []
        for x in res:
            if x not in seen:
                seen.add(x)
                out.append(x)
        return out

    def relate_neighbours(self, eid: int) -> List[Dict]:
        """Записи relate понятия (с цитатой/источником/условием)."""
        seen = set()
        out = []
        for rec in self.relate_adj.get(int(eid), []):
            other = rec["target"]
            if other in seen:
                continue
            seen.add(other)
            out.append(rec)
        return out

    def quote_of(self, src: int, dst: int, rel: str) -> str:
        for e in self.edges(src, rel, "out"):
            if e["target"] == int(dst):
                return e["quote"]
        if (rel or "").upper() in (RELATED, "RELATE"):
            for rec in self.relate_adj.get(int(src), []):
                if rec["target"] == int(dst):
                    return rec.get("quote") or ""
            for rec in self.relate_adj.get(int(dst), []):
                if rec["target"] == int(src):
                    return rec.get("quote") or ""
        if (rel or "").upper() == "PARENT":
            for rec in self.parent_adj.get(int(src), []):
                if rec["target"] == int(dst):
                    return rec.get("quote") or ""
        return ""

    def card(self, name: str) -> Dict:
        """Карточка понятия по имени (поля данных: trend, description…)."""
        card = self.entities.get(name)
        return card if isinstance(card, dict) else {}

    def trend(self, name: str):
        """Знак изменения понятия из карточки (+1 растёт / -1 падает / None)."""
        value = self.card(name).get("trend")
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None


def _tokens(sentence: str):
    """Слова с морфологией: (слово, лемма, ПОС, падеж, id-из-базы)."""
    from pymorphy3 import MorphAnalyzer
    import re
    m = MorphAnalyzer()
    out = []
    for pos, word in enumerate(re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*",
                                           sentence.lower())):
        p = m.parse(word)[0]
        out.append({"word": word, "lemma": p.normal_form,
                    "pos": p.tag.POS, "case": p.tag.case,
                    "pos_i": pos})
    return out


_VERB_POS = {"VERB", "INFN", "PRTF", "GRND", "PRTS"}


def _find_ask(question: str, g: Graph) -> Optional[Dict]:
    """Разобрать вопрос «почему...?» в событие (субъект, действие).

    Правила только грамматические, без списков слов:
      • вопрос — последнее предложение с глаголом и «почему» (знак ВОПРОСА);
      • действие — глагол этого предложения;
      • субъект — имя в именительном падеже из базы; если такого нет
        (местоимение «он») — берём субъект ПРЕДЫДУЩЕГО события текста
        («Автомобиль подъехал ... и остановился» -> автомобиль).
    """
    sentences = [s.strip() for s in re.split(r"[.!?…]+", question or "")
                 if s.strip()]
    if not sentences:
        return None
    q_sent, prev_sents = sentences[-1], sentences[:-1]

    def verb_of(sent):
        for t in _tokens(sent):
            if t["pos"] in _VERB_POS:
                return t
        return None

    def subject_of(sent, verb):
        best = None
        for t in _tokens(sent):
            if t["pos"] in _VERB_POS or t["pos"] == "NPRO":
                continue
            if t["case"] != "nomn":
                continue
            eid = g.id_of.get(t["lemma"])
            if not eid:
                continue
            if best is None or abs(t["pos_i"] - verb["pos_i"]) < \
                    abs(best["pos_i"] - verb["pos_i"]):
                best = t
        return best

    v = verb_of(q_sent)
    if v is None:
        return None
    action = g.id_of.get(v["lemma"])
    if not action:
        # глагол может быть в базе только как имя действия — ищем программно
        for name, eid in g.id_of.items():
            if name.split()[0] == v["lemma"]:
                action = eid
                break
    if not action:
        return None
    subj_tok = subject_of(q_sent, v)
    if subj_tok is not None:
        return {"subject": g.id_of[subj_tok["lemma"]],
                "action": action}
    # местоимение / пропущенный субъект -> субъект прошлого события
    for sent in reversed(prev_sents):
        pv = verb_of(sent)
        if pv is None:
            continue
        ps = subject_of(sent, pv)
        if ps is not None:
            return {"subject": g.id_of[ps["lemma"]], "action": action}
    return {"subject": 0, "action": action}


def _resolve_pronoun(question: str, g: Graph,
                     ask: Optional[Dict]) -> Optional[Dict]:
    """Субъект вопроса, если он не найден, — из предыдущего события."""
    if not ask:
        return None
    return ask


def _event_actions(g: Graph, subject: int) -> List[Tuple[int, str]]:
    """Действия субъекта: рёбра REL_CAN_DO из карточки субъекта."""
    return [(e["target"], e["quote"]) for e in g.edges(subject, CAN_DO, "out")]


def _why_change(question: str, g: Graph) -> Optional[Dict]:
    """«Почему <величина> растёт/падает?» — по ребрам INCREASES/DECREASES.

    Глагол изменения (расти/падать/...) — из языкового ресурса
    lang.ru.frames.CHANGE_VERBS. Подлежащее вопроса — понятие, величина.
    Ответ: кто/что у величины в причине — ребро `agent INCREASES/DECREASES
    величина` (и условие из ребра, если оно записано).
    """
    from lang.ru.frames import change_sign
    sentences = [s.strip() for s in re.split(r"[.!?…]+", question or "")
                 if s.strip()]
    if not sentences:
        return None
    q_sent = sentences[-1]
    toks = _tokens(q_sent)
    verb = None
    for t in toks:
        if t["pos"] in _VERB_POS and change_sign(t["lemma"]) is not None:
            verb = t
            break
    if verb is None:
        return None
    sign = change_sign(verb["lemma"])
    # Глагол изменения пере ходный («близость УСИЛИВАЕТ тревожность») — это
    # вопрос о СВЯЗИ двух понятий, а не о величине. Признак: имя ПЕРЕД
    # глаголом и имя ПОСЛЕ него, оба из базы. («Растёт растерянность» —
    # имя одно, это вопрос о величине.)
    before = [t for t in toks
              if t["pos"] == "NOUN" and t["pos_i"] < verb["pos_i"]
              and t["case"] in ("nomn", "accs", "gent")]
    after = [t for t in toks
             if t["pos"] == "NOUN" and t["pos_i"] > verb["pos_i"]
             and t["case"] in ("nomn", "accs", "gent")]
    if (before and after and g.id_of.get(before[0]["lemma"])
            and g.id_of.get(after[0]["lemma"])):
        return None
    # величина — именная группа ПЕРЕД глаголом изменения: голова в
    # именительном + зависимые (родительный: «количество ошибок»,
    # «точность движений»)
    # слова величины: обычно ПЕРЕД глаголом («количество ошибок растёт»),
    # но бывает и после («при спешке растёт трата материала») — берём оба
    # крыла; понятие всё равно ищется по наборам лемм
    words = []
    seen_verb = False
    for t in toks:
        if t is verb:
            seen_verb = True
            continue
        if t["pos"] in _VERB_POS:
            continue
        if t["case"] in ("nomn", "gent", "datv", "ablt", "loct", "accs"):
            # падеж после глагола не отбрасываем: «растёт растерянность»
            # морфология читает как винительный (формы совпадают)
            words.append(t)
    cand = None
    cand_rank = None
    # имя величины: сравнение по леммам (в базе имя может быть «точность
    # движение», а в вопросе «точность движений» — тот же набор лемм).
    # ГЛАВНОЕ: величина — та, что стоит в именительном падеже («трата»,
    # «количество ошибок»), а не обстоятельство («при спешке»).
    for name, eid in g.id_of.items():
        parts = name.split()
        if not parts or len(parts) > len(words):
            continue
        for i in range(len(words) - len(parts) + 1):
            if all(parts[j] == words[i + j]["lemma"]
                   for j in range(len(parts))):
                nomn = 1 if words[i]["case"] == "nomn" else 0
                # trend из карточки понятия: при равных кандидатах (та же
                # длина имени, тот же падеж) выбираем понятие, чей ЗАПИСАННЫЙ
                # знак изменения совпадает с вопросом.
                trend_match = 1 if g.trend(name) == sign else 0
                rank = (nomn, len(parts), trend_match)
                if cand is None or rank > cand_rank:
                    # поверхность величины — ТОЛЬКО её слова из вопроса
                    surf = " ".join(w["word"]
                                    for w in words[i:i + len(parts)])
                    cand = ((name, eid), surf)
                    cand_rank = rank
                break
    if cand is None:
        # одно слово-подлежащее
        for t in words:
            eid = g.id_of.get(t["lemma"])
            if eid:
                cand = ((t["lemma"], eid), t["word"])
                break
    if cand is None:
        return None
    (name, eid), surface = cand
    rel = "INCREASES" if sign > 0 else "DECREASES"
    chains = []
    for e in g.edges(eid, rel, "inc"):
        agent = g.name(e["source"])
        if not agent:
            continue
        chains.append({
            "subject": name, "action": verb["lemma"],
            "attribute": "", "forbidder": agent, "forbidden": name,
            "agent": agent, "condition": e.get("condition") or "",
            "quotes": [q for q in (e["quote"],) if q],
        })
    if not chains:
        # «Почему при спешке растёт трата материала?» — в базе может быть не
        # «спешка INCREASES трата», а «спешка CAUSES трата» (оборот
        # «оборачивается чем»). Берём причинную связь как ответ.
        for e in g.edges(eid, "CAUSES", "inc"):
            agent = g.name(e["source"])
            if not agent:
                continue
            chains.append({
                "subject": name, "action": verb["lemma"],
                "attribute": "", "forbidder": agent, "forbidden": name,
                "agent": agent, "condition": e.get("condition") or "",
                "quotes": [q for q in (e["quote"],) if q],
                "rel": "CAUSES",
            })
    if not chains:
        return None
    # знание учителя (с цитатой) важнее вывода из имён смыслов без цитаты
    chains.sort(key=lambda c: (0 if c["quotes"] else 1, c["condition"] == ""))
    best = chains[0]
    verb = _w.CHANGE_VERB_RISE if sign > 0 else _w.CHANGE_VERB_FALL
    if best.get("rel") == "CAUSES":
        # «растёт из-за спешки»: причинная рамка вместо INCREASES;
        # агент — в родительном падеже после «из-за»
        try:
            from lang.ru.speak_answer import _noun_gent
            agent_gent = _noun_gent(best["agent"])
        except Exception:
            agent_gent = best["agent"]
        ans = _w.ANSWER_CAUSE_CHANGE_FMT % (surface, verb, agent_gent or best["agent"])
    else:
        ans = _w.ANSWER_CAUSE_AGENT_FMT % (surface, best["agent"], verb)
    if best["condition"]:
        ans += _w.CONDITION_SUFFIX_FMT % best["condition"]
    return {"found": True, "answer": ans, "kind": "change",
            "sign": sign, "change_name": name,
            "chain": best, "chains": chains,
            "quotes": best["quotes"]}


#: Оценочные слова вопроса («почему <A> плохо/хорошо?»). Это грамматика
#: оценки, не предметные слова: по ним выбирается знак последствия.
_EVAL_BAD = _w.EVAL_BAD
_EVAL_GOOD = _w.EVAL_GOOD


def _subject_object_nouns(toks):
    """Головы именных групп субъекта и объекта вокруг первого глагола.

    «Нарушение доверия усиливает тревожность»: подлежащее — «нарушение»
    (не родительный «доверия»), дополнение — «тревожность» после глагола.
    Возвращает (subject_lemma, object_lemma, verb_token).
    """
    verb = None
    for t in toks:
        if t["pos"] in _VERB_POS:
            verb = t
            break
    if verb is None:
        return None, None, None
    before, after = [], []
    for t in toks:
        if t["pos"] != "NOUN" or t["case"] not in ("nomn", "accs", "gent"):
            continue
        if t["pos_i"] < verb["pos_i"]:
            before.append(t)
        elif t["pos_i"] > verb["pos_i"]:
            after.append(t)
    subj = None
    for t in before:
        # родительный при именной группе — зависимое, а не голова
        if t["case"] == "gent":
            continue
        subj = t["lemma"]
        break
    if subj is None and before:
        subj = before[0]["lemma"]
    obj = after[0]["lemma"] if after else None
    return subj, obj, verb


def _why_eval(question: str, g: Graph) -> Optional[Dict]:
    """«Почему <действие> плохо/хорошо?» — по последствию из ребра.

    «Почему потерять доверие плохо?»: в базе есть «потерять DECREASES
    доверие» — действие уменьшает доверие, это и есть его последствие.
    Для «хорошо» — ребро INCREASES. Нет ребра — честно молчим.
    """
    sentences = [s.strip() for s in re.split(r"[.!?…]+", question or "")
                 if s.strip()]
    if not sentences or _w.WHY_WORD not in sentences[-1].lower():
        return None
    toks = _tokens(sentences[-1])
    eval_tok = None
    for t in toks:
        if t["lemma"] in _EVAL_BAD or t["lemma"] in _EVAL_GOOD:
            eval_tok = t
            break
    if eval_tok is None:
        return None
    bad = eval_tok["lemma"] in _EVAL_BAD
    verbs = [t for t in toks if t["pos"] in _VERB_POS]
    if not verbs:
        return None
    verb = verbs[0]
    action_id = g.id_of.get(verb["lemma"])
    if not action_id:
        return None
    obj_tok = next((t for t in toks
                    if t["pos"] == "NOUN" and t["pos_i"] > verb["pos_i"]
                    and t["case"] in ("nomn", "accs", "gent")), None)
    obj_id = g.id_of.get(obj_tok["lemma"]) if obj_tok else 0
    rel = "DECREASES" if bad else "INCREASES"
    edge = None
    for e in g.edges(action_id, rel, "out"):
        if obj_id and e["target"] == obj_id:
            edge = e
            break
    if edge is None:
        return None
    obj_name = g.name(edge["target"])
    if not obj_name:
        return None
    pred = _w.PRED_DECREASE if rel == "DECREASES" else _w.PRED_INCREASE
    obj_word = _accusative(obj_name, "CAUSES")
    answer = _w.ANSWER_CAUSE_LINK_FMT % (verb["lemma"], pred, obj_word)
    quote = edge.get("quote") or ""
    return {"found": True, "answer": answer,
            "chain": {"subject": verb["lemma"], "action": pred,
                      "rel": rel, "target": obj_name},
            "quotes": [quote] if quote else []}


def _why_link(question: str, g: Graph) -> Optional[Dict]:
    """«Почему A <глагол> B?» — ответ по ребру A —REL→ B из базы.

    Вопрос вида «Почему сокрытие усиливает тревожность?» не про сюжетное
    событие, а про СВЯЗЬ двух понятий. Ответ — само ребро с его уликой
    (цитата из текста), а не выдуманная причина.

    Глагол вопроса — знак/направление: усиливает/увеличивает → INCREASES,
    снижает/уменьшает → DECREASES, запускает/вызывает → CAUSES,
    требует → REQUIRES, зависит от → DEPENDS_ON.
    """
    from lang.ru import frames as _fr
    sentences = [s.strip() for s in re.split(r"[.!?…]+", question or "")
                 if s.strip()]
    if not sentences or _w.WHY_WORD not in sentences[-1].lower():
        return None
    q_sent = sentences[-1]
    toks = _tokens(q_sent)
    verb = None
    for t in toks:
        if t["pos"] in _VERB_POS:
            verb = t
            break
    if verb is None:
        return None
    subj_name, obj_name, verb_tok = _subject_object_nouns(toks)
    if verb_tok is not None:
        verb = verb_tok
    # Прилагательное-определение перед субъектом — часть ИМЕНИ признака
    # («красный сигнал» → «сигнал красный», так его хранит база). Если такое
    # имя есть в графе, берём его, а не голый субъект: иначе вопрос про
    # красный сигнал ответил бы связью общего «сигнала».
    if verb_tok is not None and subj_name:
        vpos = verb_tok.get("pos_i", 0)
        adjs = [_t["lemma"] for _t in toks
                if _t["pos"] in ("ADJF", "ADJS", "PRTF", "PRTS")
                and _t["pos_i"] < vpos and _t.get("case") in ("nomn", "accs", None)]
        for adj in adjs:
            cand = "%s %s" % (subj_name, adj)
            if cand in g.id_of:
                subj_name = cand
                break
        if subj_name != _subject_object_nouns(toks)[0]:
            pass
    rel = _rel_of_verb(verb["lemma"], _fr)
    if rel is None:
        # Глагол вопроса не называет реляцию прямо (например,
        # «провоцировать»). Может быть, он — СРЕДНЕЕ ЗВЕНО цепочки:
        # «близость —REL_CAN_DO→ провоцировать —OBJECT_OF→ симптом».
        if subj_name and obj_name:
            return _why_chain(g, subj_name, verb["lemma"], obj_name, "",
                              verb.get("word", ""))
        return None
    # для вопроса о связи нужны обе головы: субъект и объект вокруг глагола
    if not subj_name or not obj_name:
        return None
    src = g.id_of.get(subj_name)
    dst = g.id_of.get(obj_name)
    if not src or not dst:
        # имя в базе может быть многословным («плотность столкновение»),
        # а в вопросе — набор его лемм («плотность столкновению»).
        def _match(lemmas):
            best = None
            for nm, eid in g.id_of.items():
                parts = nm.split()
                if not parts:
                    continue
                if all(p in lemmas for p in parts):
                    if best is None or len(parts) > len(best[0].split()):
                        best = (nm, eid)
            return best
        lemmas = [t["lemma"] for t in toks if t["pos"] == "NOUN"]
        if not src:
            m = _match(lemmas)
            if m:
                subj_name, src = m
        if not dst:
            rest = [x for x in lemmas if x != subj_name.split()[0]]
            m = _match(rest) or _match(lemmas)
            if m and m[1] != src:
                obj_name, dst = m
    if not src or not dst:
        return None
    found = None
    for e in g.edges(src, rel, "out"):
        if e["target"] != dst:
            continue
        found = e
        break
    if found is None:
        # Однословные совпадения могут быть слепками: в базе связь от
        # МНОГОСЛОВНОГО имени («плотность столкновение» → «кластеризация»).
        # Ищем пару, у которой все леммы имени есть в вопросе.
        lemmas = [t["lemma"] for t in toks if t["pos"] == "NOUN"]
        for nm, sid in sorted(g.id_of.items(), key=lambda kv: -len(kv[0])):
            parts = nm.split()
            if len(parts) < 2 or not all(p in lemmas for p in parts):
                continue
            for e in g.edges(sid, rel, "out"):
                tname = g.name(e["target"])
                if tname and all(p in lemmas for p in tname.split()):
                    found, src, dst = e, sid, e["target"]
                    subj_name, obj_name = nm, tname
                    break
            if found is not None:
                break
    if found is None:
        # ЦЕПОЧКА ИЗ ДВУХ РЁБЕР: «близость —REL_CAN_DO→ провоцировать»
        # + «провоцировать —OBJECT_OF→ симптом» — вопрос «почему близость
        # провоцирует симптом?» отвечает по двум звеньям.
     return _why_chain(g, subj_name, verb["lemma"], obj_name, rel,
                      verb.get("word", ""))
    quote = found.get("quote") or ""
    obj_word = _accusative(obj_name, rel, verb.get("lemma", ""))
    answer = _w.ANSWER_CAUSE_LINK_FMT % (subj_name, verb["word"].lower(),
                                        obj_word)
    chain = {"subject": subj_name, "action": verb["lemma"],
             "rel": rel, "target": obj_name}
    if rel == "PREVENTS":
        # имя «сигнал красный» (признак в постпозиции) — в ответе
        # естественный порядок «красный сигнал»
        parts = subj_name.split()
        if len(parts) == 2 and obj_name:
            answer = _w.ANSWER_PREVENTS_FMT % (
                "%s %s" % (parts[1], parts[0]), obj_name)
            chain.update({"forbidder": parts[0], "attribute": parts[1],
                          "forbidden": obj_name})
    return {"found": True, "answer": answer, "chain": chain,
            "quotes": [quote] if quote else []}
    return None


def _accusative(name: str, rel: str, verb: str = "") -> str:
    """Падеж объекта под глагол ответа.

    INCREASES/CAUSES/REQUIRES → винительный («стратегия» → «стратегию»);
    DEPENDS_ON → «от» + родительный («способность» → «способности»).
    Только когда форма меняется: иначе оставляем как есть.
    """
    try:
        from teachers.lexicon import _ensure_morph
        m = _ensure_morph()
        p = m.parse(name)[0]
    except Exception:
        return name
    if rel in ("INCREASES", "CAUSES", "REQUIRES"):
        try:
            inf = p.inflect({"accs"})
            if inf is not None:
                return inf.word
        except Exception:
            pass
        return name
    if rel == "DEPENDS_ON":
        try:
            inf = p.inflect({"gent"})
            if inf is not None:
                return _w.DEPENDS_PREP + inf.word
        except Exception:
            pass
    return name


def _why_chain(g: Graph, subj_name: str, verb_lemma: str,
               obj_name: str, rel: str, verb_word: str = "") -> Optional[Dict]:
    """Цепочка из ДВУХ рёбер: A —rel1→ действие —rel2→ B.

    «Близость провоцирует симптом»: в базе есть «близость —REL_CAN_DO→
    провоцировать» и «провоцировать —OBJECT_OF→ симптом».
    Среднее звено — глагол вопроса.
    """
    src = g.id_of.get(subj_name)
    dst = g.id_of.get(obj_name)
    if not src or not dst:
        return None
    mid = None
    first = None
    for e in g.edges(src, None, "out"):
        mname = g.name(e["target"])
        if mname and mname.split()[0] == verb_lemma:
            mid = e["target"]
            first = e
            break
    if mid is None:
        return None
    second = None
    for e in g.edges(mid, None, "out"):
        if e["target"] == dst:
            second = e
            break
    if second is None:
        return None
    quotes = [q for q in (first.get("quote"), second.get("quote")) if q]
    form = (verb_word or verb_lemma).lower()
    # объект цепочки — как в вопросе; если в вопрос пришёл инфинитив,
    # всё равно смотрим винительный для перехода действия на объект
    obj_word = _accusative(obj_name, "CAUSES")
    answer = _w.ANSWER_CAUSE_LINK_FMT % (subj_name, form, obj_word)
    return {"found": True, "answer": answer,
            "chain": {"subject": subj_name, "action": verb_lemma,
                      "rel": rel, "target": obj_name,
                      "via": [first["rel"], second["rel"]]},
            "quotes": quotes}


def _is_link_question(question: str, g: Graph) -> bool:
    """Спрашивает ли вопрос «Почему A <глагол-связка> B?» (два имени базы)."""
    from lang.ru import frames as _fr
    sentences = [s.strip() for s in re.split(r"[.!?…]+", question or "")
                 if s.strip()]
    if not sentences or _w.WHY_WORD not in sentences[-1].lower():
        return False
    toks = _tokens(sentences[-1])
    verbs = [t for t in toks if t["pos"] in _VERB_POS]
    if not verbs or _rel_of_verb(verbs[0]["lemma"], _fr) is None:
        return False
    subj_name, obj_name, _vt = _subject_object_nouns(toks)
    if not subj_name or not obj_name:
        return False
    if subj_name not in g.id_of or obj_name not in g.id_of:
        return False
    # Два имени из базы и переходный глагол — это вопрос о связи даже
    # для глагола изменения («усиливает тревожность» = A → B, а не «A растёт»).
    from lang.ru.frames import change_sign
    if change_sign(verbs[0]["lemma"]) is not None:
        # если есть ТАКОЕ ребро A→B — это связь; иначе это вопрос о величине
        src = g.id_of[subj_name]
        dst = g.id_of[obj_name]
        rel = _rel_of_verb(verbs[0]["lemma"], _fr)
        return any(e["target"] == dst for e in g.edges(src, rel, "out"))
    return True


def _rel_of_verb(lemma: str, frames):
    """Реляция ребра по глаголу вопроса (только язык, не догадка)."""
    rel = frames.link_type(lemma) if frames.is_link_verb(lemma) else None
    if rel:
        return rel
    from lang.ru.frames import change_sign
    sign = change_sign(lemma)
    if sign is not None:
        return "INCREASES" if sign > 0 else "DECREASES"
    return None


def think_why(question: str, base: Dict) -> Dict:
    """Найти причину события вопроса по графу базы.

    Возвращает {"found": bool, "answer": str, "chain": [...], "quotes": [...]}.
    Ответ — из имён базы, без шаблонных доменных фраз:
      «красный светофор запрещает движение»
    """
    g = Graph(base)
    # Сначала точная связь вопроса («Почему A усиливает B?») — она не даёт
    # перетолковывать вопрос в «почему величина растёт».
    lk = _why_link(question, g)
    if lk:
        return lk
    ev = _why_eval(question, g)
    if ev:
        return ev
    if _is_link_question(question, g):
        # Вопрос спрашивает про СВЯЗЬ двух понятий — если такой связи нет,
        # ответ — «не знаю», а не перетолковка в «почему величина растёт».
        return {"found": False, "answer": "", "chain": [], "quotes": []}
    ch = _why_change(question, g)
    if ch:
        return ch
    ask = _resolve_pronoun(question, g, _find_ask(question, g))
    if not ask:
        return {"found": False, "answer": "", "chain": [], "quotes": []}
    subject, action = ask["subject"], ask["action"]
    subj_name, act_name = g.name(subject), g.name(action)
    if not act_name:
        return {"found": False, "answer": "", "chain": [], "quotes": []}

    # 1. Предмет при действии: A -[OBJECT_OF]-> C («остановился на красный»)
    causes: List[int] = [e["target"] for e in g.edges(action, OBJECT_OF, "out")]
    # 2. Подлежащее действия (S CAN_DO A) уже известно; если нет — берём
    #    любое ребро, ведущее к действию, кроме OBJECT_OF.
    if not g.edges(subject, CAN_DO, "out"):
        pass

    from lang.ru.context_engine import find_forbidders, context_path_names

    chains = []
    quotes = []
    for c in causes:
        c_name = g.name(c)
        # 3-4. Контекстный поиск запретчика: сначала синапсы (RELATED и
        # т.п.), затем relate, затем parent; ближние раньше дальних.
        # C -[...]-> X -[PREVENTS]-> M
        seen_chain = set()
        for cand in find_forbidders(g, c, subject_id=subject, max_depth=3):
            x = cand["forbidder"]
            x_name = g.name(x)
            if not x_name:
                continue
            e = cand["edge"]
            m = e["target"]
            m_name = g.name(m)
            key_chain = (x, m)
            if key_chain in seen_chain:
                continue
            seen_chain.add(key_chain)
            path = cand["path"]
            qs = [q for q in (
                g.quote_of(subject, action, CAN_DO),
                g.quote_of(action, c, OBJECT_OF)) if q]
            qs += [q for q in (p.get("quote") for p in path) if q]
            if e.get("quote"):
                qs.append(e["quote"])
            # уникальные цитаты сохраняют порядок шагов
            uniq = list(dict.fromkeys(qs))
            chains.append({
                "subject": subj_name, "action": act_name,
                "attribute": c_name, "forbidder": x_name,
                "forbidden": m_name,
                "distance": cand["depth"],
                "cost": cand["cost"],
                "context": context_path_names(g, path),
                "via": [p.get("rel", "") for p in path],
                "quotes": uniq,
            })
            quotes.extend(uniq)

    if not chains:
        return {"found": False, "answer": "", "chain": [], "quotes": []}

    # Цитата-факт важнее пути без улики; при прочих равных — короче/сильнее.
    chains.sort(key=lambda c: (0 if c.get("quotes") else 1,
                               c.get("distance", 0),
                               c.get("cost", 0)))
    best = chains[0]
    return {"found": True, "answer": _phrase(best),
            "chain": best, "chains": chains,
            "quotes": list(dict.fromkeys(quotes))}


def _phrase(chain: Dict) -> str:
    """Собрать фразу ответа из имён базы.

    «потому что <признак> <запретчик> запрещает <запрещённое>»
    (имя признака — определение, запретчик — подлежащее).
    """
    attr = chain.get("attribute") or ""
    forbidder = chain.get("forbidder") or ""
    forbidden = chain.get("forbidden") or ""
    if attr and forbidder and attr != forbidder:
        parts = forbidder.split()
        if attr in parts and len(parts) >= 2:
            # «сигнал красный» → «красный сигнал» (естественный порядок)
            rest = [p for p in parts if p != attr]
            subj = "%s %s" % (attr, " ".join(rest))
        else:
            subj = "%s %s" % (attr, forbidder)
    else:
        subj = forbidder or attr
    if not subj or not forbidden:
        return ""
    return _w.ANSWER_PREVENTS_FMT % (subj, forbidden)
