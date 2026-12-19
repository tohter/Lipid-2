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

    def name(self, eid: int) -> str:
        return self.name_of.get(int(eid), "")

    def edges(self, eid: int, rel: str, direction: str = "out") -> List[Dict]:
        table = self.out if direction == "out" else self.inc
        return [e for e in table.get(int(eid), [])
                if e["rel"] == rel.upper()]

    def neighbours(self, eid: int, rel: str) -> List[int]:
        """Все концы рёбер данного типа в ОБЕ стороны (RELATED и т.п.)."""
        res = [e["target"] for e in self.edges(eid, rel, "out")]
        res += [e["source"] for e in self.edges(eid, rel, "inc")]
        return res

    def quote_of(self, src: int, dst: int, rel: str) -> str:
        for e in self.edges(src, rel, "out"):
            if e["target"] == int(dst):
                return e["quote"]
        return ""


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
                rank = (nomn, len(parts))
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
    verb = "растёт" if sign > 0 else "падает"
    if best.get("rel") == "CAUSES":
        # «растёт из-за спешки»: причинная рамка вместо INCREASES;
        # агент — в родительном падеже после «из-за»
        try:
            from lang.ru.speak_answer import _noun_gent
            agent_gent = _noun_gent(best["agent"])
        except Exception:
            agent_gent = best["agent"]
        ans = "%s %s из-за %s" % (surface, verb, agent_gent or best["agent"])
    else:
        ans = "%s: %s %s" % (surface, best["agent"], verb)
    if best["condition"]:
        ans += " (при условии: %s)" % best["condition"]
    return {"found": True, "answer": ans, "kind": "change",
            "sign": sign, "change_name": name,
            "chain": best, "chains": chains,
            "quotes": best["quotes"]}


def think_why(question: str, base: Dict) -> Dict:
    """Найти причину события вопроса по графу базы.

    Возвращает {"found": bool, "answer": str, "chain": [...], "quotes": [...]}.
    Ответ — из имён базы, без шаблонных доменных фраз:
      «красный светофор запрещает движение»
    """
    g = Graph(base)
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

    chains = []
    quotes = []
    for c in causes:
        c_name = g.name(c)
        # 3. Кто/что относится к признаку C: C -[RELATED]- X
        candidates = g.neighbours(c, RELATED)
        for x in candidates:
            x_name = g.name(x)
            if not x_name or x == subject:
                continue
            # 4. X запрещает/препятствует M
            for e in g.edges(x, PREVENTS, "out"):
                m = e["target"]
                m_name = g.name(m)
                chains.append({
                    "subject": subj_name, "action": act_name,
                    "attribute": c_name, "forbidder": x_name,
                    "forbidden": m_name,
                    "quotes": [q for q in (
                        g.quote_of(subject, action, CAN_DO),
                        g.quote_of(action, c, OBJECT_OF),
                        g.quote_of(x, m, PREVENTS),
                        g.quote_of(x, c, RELATED) or
                        g.quote_of(c, x, RELATED)) if q],
                })
                quotes.extend(chains[-1]["quotes"])

    if not chains:
        # Более короткий путь: сам признак запрещает (C -[PREVENTS]-> M)
        for c in causes:
            for e in g.edges(c, PREVENTS, "out"):
                chains.append({
                    "subject": subj_name, "action": act_name,
                    "attribute": g.name(c), "forbidder": g.name(c),
                    "forbidden": g.name(e["target"]),
                    "quotes": [q for q in (
                        g.quote_of(subject, action, CAN_DO),
                        g.quote_of(action, c, OBJECT_OF),
                        e["quote"]) if q]})
    if not chains:
        return {"found": False, "answer": "", "chain": [], "quotes": []}

    best = chains[0]
    return {"found": True, "answer": _phrase(best),
            "chain": best, "chains": chains, "quotes": quotes}


def _phrase(chain: Dict) -> str:
    """Собрать фразу ответа из имён базы.

    «потому что <признак> <запретчик> запрещает <запрещённое>»
    (имя признака — определение, запретчик — подлежащее).
    """
    attr = chain.get("attribute") or ""
    forbidder = chain.get("forbidder") or ""
    forbidden = chain.get("forbidden") or ""
    if attr and forbidder and attr != forbidder:
        subj = "%s %s" % (attr, forbidder)
    else:
        subj = forbidder or attr
    if not subj or not forbidden:
        return ""
    return "потому что %s запрещает %s" % (subj, forbidden)
