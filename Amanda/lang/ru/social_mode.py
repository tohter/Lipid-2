# -*- coding: utf-8 -*-
"""РЕЖИМ СИМУЛЯЦИИ: социальный симулятор или энциклопедия.

Правило (решение Виктора, §30): социальный симулятор (ящики доверия,
эмоции, знание/ожидания) привлекается к думалке/понималке ТОЛЬКО если в
тексте есть два и более РАЗНЫХ одушевлённых предмета, общающихся между
собой. Иначе — энциклопедический режим: связи и правила читаются из
базы, но социальные ящики не запускаются и вопрос не требует «двух
участников».

Признаки общения — языковые, не предметные слова:
  * событие, где субъект и реципиент (или адресат/объект) — разные
    одушевлённые (адресат/партнёр по конструкции «с кем», датив, речь);
  * глагол общения из семантики базы (`ctx.comm_verbs`) или из общей
    лексики речи/общения (`COMMUNICATION_VERBS`);
  * вопрос с двумя одушевлёнными и глаголом между ними (это отдельно
    считает `BoxHandler.analyze_question`).
"""
from __future__ import annotations

#: Общеязыковые глаголы речи/общения (не предметные слова).
COMMUNICATION_VERBS = frozenset({
    "говорить", "сказать", "рассказать", "рассказывать", "спросить",
    "спрашивать", "ответить", "отвечать", "попросить", "просить",
    "поделиться", "делиться", "сообщить", "сообщать", "объявить",
    "объявлять", "шепнуть", "шептать", "крикнуть", "кричать",
    "промолвить", "молвить", "повторить", "повторять", "позвать",
    "звать", "писать", "написать", "передать", "передавать",
    "обещать", "пообещать", "предложить", "предлагать", "советовать",
    "посоветовать", "уговорить", "уговаривать", "признаться",
    "признаваться", "жаловаться", "пожаловаться", "хвастаться",
    "похвастаться", "обмануть", "обманывать", "солгать", "лгать",
    "благодарить", "поблагодарить", "поздравить", "поздравлять",
    "обсудить", "обсуждать", "спорить", "поспорить", "согласиться",
    "соглашаться", "возразить", "возражать", "предупредить",
    "предупреждать", "напомнить", "напоминать", "объяснить",
    "объяснять", "уточнить", "уточнять", "заметить", "замечать",
})


def _animated(ctx) -> set:
    if ctx is None:
        return set()
    anim = getattr(ctx, "animated", None)
    if anim is not None:
        return {int(x) for x in anim}
    if isinstance(ctx, dict):
        return {int(x) for x in (ctx.get("animated") or ())}
    return set()


def _label(ctx, eid: int) -> str:
    if not eid:
        return ""
    if ctx is not None and hasattr(ctx, "label"):
        try:
            return (ctx.label(int(eid)) or "").lower()
        except Exception:
            return ""
    if isinstance(ctx, dict):
        return str((ctx.get("lemma") or {}).get(int(eid), "")
                   or (ctx.get("lemma") or {}).get(str(eid), "")).lower()
    return ""


def _comm_verbs(ctx) -> set:
    if ctx is None:
        return set()
    if isinstance(ctx, dict):
        return {str(x).lower() for x in (ctx.get("comm_verbs") or ())}
    try:
        return {str(x).lower() for x in
                (ctx.ctx().get("comm_verbs") or ())}
    except Exception:
        return set()


def _is_comm(ev: dict, ctx, comm_verbs: set) -> bool:
    lemma = _label(ctx, int(ev.get("action") or 0))
    word = str(ev.get("verb_word") or "").lower()
    for cand in (lemma, word):
        if cand and (cand in comm_verbs or cand in COMMUNICATION_VERBS):
            return True
    return False


def classify(events, ctx, qtext: str = "") -> dict:
    """Определить режим по событиям: social или encyclopedia.

    Возвращает {"mode", "pair": (focus, target), "evidence"}.
    `pair` — первая пара разных одушевлённых, между которыми есть
    взаимодействие/общение (для focus/target авто-вопроса).
    """
    anim = _animated(ctx)
    comm_verbs = _comm_verbs(ctx)
    evidence = []
    pair = None
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        s = int(ev.get("subject") or 0)
        r = int(ev.get("recipient") or 0)
        o = int(ev.get("obj") or 0)
        aud = int(ev.get("audience_id") or 0)
        if s not in anim:
            continue
        # Реципиент-одушевлённый (адресат/партнёр «с кем») — уже признак
        # общения/взаимодействия (CatCanary: «жила с канарейкой»).
        if r in anim and r != s:
            evidence.append({"event": ev.get("action", 0), "kind": "recipient"})
            if pair is None:
                pair = (s, r)
            continue
        # Прямая речь с одушевлённым адресатом (audience_id).
        if aud in anim and aud != s:
            evidence.append({"event": ev.get("action", 0), "kind": "audience"})
            if pair is None:
                pair = (s, aud)
            continue
        # Объект-одушевлённый — общение только при речевом глаголе.
        if o in anim and o != s and _is_comm(ev, ctx, comm_verbs):
            evidence.append({"event": ev.get("action", 0), "kind": "speech_obj"})
            if pair is None:
                pair = (s, o)
    return {"mode": "social" if pair else "encyclopedia",
            "pair": pair, "evidence": evidence}


def mode_of(events, ctx, qtext: str = "") -> str:
    return classify(events, ctx, qtext).get("mode", "encyclopedia")

__all__ = ["COMMUNICATION_VERBS", "classify", "mode_of"]
