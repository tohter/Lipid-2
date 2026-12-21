"""ЦЕПОЧКА ИСТОЧНИКОВ: один -> другой -> сверка с третьим.

Задача хозяина (21.12.2026): источники должны работать вместе, а не
наперегонки. Сначала пробуем один (самый дешёвый/локальный); если он
промолчал — следующий; если один дал ответ, а другой его оспорил —
спрашиваем третьего, но **противоречие не замалчиваем**.

Здесь нет предметных слов и нет самих источников — только механика
упорядоченного опроса. Источник — словарь:

    {"name": "rwn",
     "supports": ("sign", "fact"),   # необязательно: что умеет
     "check": callable(task) -> raw}

`raw` — словарь (или bool) с полями:
    status: "yes" | "unknown" | "conflict"   (по умолчанию по ok)
    kind:   "sign" | "object" | "fact" | "relation" | "quote" | None
    quote:  цитата-свидетельство (для kind="quote" обязательна)
    why:    короткая причина/отказ (self_source, offline, conflict, …)

Правила разбора:
  * `unknown` (молчание, нет слова, нет сети) — переходим к следующему;
  * `yes` с `kind != "quote"` — сильное подтверждение; без `corroborate`
    цепочка останавливается;
  * `yes` с `kind == "quote"` — слабое: «фраза есть, но не знак»; идём
    дальше — вдруг следующий источник даст знак/факт или подтвердит;
  * `conflict` — явное противоречие (например, знак наоборот); его не
    скрываем: цепочка спрашивает ещё один источник для сверки, но итог
    `confirmed=False`, пока противоречие стоит (`ложная связь хуже
    пропущенной`);
  * `self_source` — источник не может подтверждать порождённое им ребро
    (задача может назвать `self_source` именем источника);
  * `corroborate=True` — даже сильный ответ сверяем со следующим
    независимым источником; молчание его не отменяет, противоречие
    отменяет; подтвердивший сильный голос — в `verified_by` (цитата,
    доказывающая лишь «фраза есть», знаком не считается).

Результат (`probe`/`run_chain`):
    status      confirmed | weak | conflict | unknown
    confirmed   True только для сильного `yes` без противоречий
    found       был ли вообще положительный голос (хотя бы quote)
    kind/source/quote — лучшее свидетельство
    verified_by/ corroborated — кто ещё подтвердил сильным голосом
    conflict/conflicts — было ли противоречие и какие источники
    votes       {имя: status}
    tried       [нормализованные ответы по порядку]
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Iterable, List, Optional

_STRONG_RANK = {
    "sign": 4,
    "object": 3,
    "fact": 2,
    "relation": 2,
    "quote": 1,
    None: 0,
}


def _status_of(raw: Any) -> str:
    if isinstance(raw, bool):
        return "yes" if raw else "unknown"
    if not isinstance(raw, dict):
        return "unknown"
    status = raw.get("status")
    if status in ("yes", "unknown", "conflict", "self_source"):
        return str(status)
    if raw.get("conflict"):
        return "conflict"
    if raw.get("ok"):
        return "yes"
    why = str(raw.get("why") or "").lower()
    if why == "conflict":
        return "conflict"
    if why == "self_source":
        return "self_source"
    return "unknown"


def normalize_result(source: str, raw: Any) -> Dict:
    """Привести ответ источника к одному виду (не мутируя исходный)."""
    if isinstance(raw, bool):
        raw = {"ok": raw}
    if not isinstance(raw, dict):
        raw = {"why": str(raw)}
    status = _status_of(raw)
    kind = raw.get("kind")
    if status != "yes":
        # у отрицательного/молчаливого ответа нет вида свидетельства
        if status == "conflict":
            kind = raw.get("kind")
        else:
            kind = None
    quote = str(raw.get("quote") or "")
    return {
        "source": str(raw.get("source") or source),
        "status": status,
        "kind": kind,
        "quote": quote,
        "why": str(raw.get("why") or ""),
        "sign": raw.get("sign"),
        "hits": raw.get("hits"),
        "raw": raw,
    }


def run_chain(task: Dict, sources: Iterable[Dict],
              corroborate: bool = False) -> Dict:
    """Опросить источники по порядку с fallback и сверкой.

    `task` — {"a","b","rel", ...}; `sources` — [{"name","check",...}].
    Подробности правил — в docstring модуля.
    """
    task = dict(task or {})
    rel = str(task.get("rel") or "").upper()
    raw_self = task.get("self_source")
    if isinstance(raw_self, (list, tuple, set)):
        self_names = {str(x) for x in raw_self if x}
    else:
        self_names = {str(raw_self)} if raw_self else set()
    tried: List[Dict] = []
    votes: Dict[str, str] = {}
    conflicts: List[str] = []
    positive: Optional[Dict] = None
    positive_name: Optional[str] = None
    yes_sources: List[str] = []
    strong_sources: List[str] = []
    saw_conflict = False

    for spec in sources or ():
        if callable(spec):
            spec = {"name": getattr(spec, "__name__", "source"),
                    "check": spec}
        name = str(spec.get("name") or "source")
        supports = spec.get("supports")
        if supports and rel and rel not in set(supports):
            continue
        if name in self_names:
            res = normalize_result(name, {"status": "self_source",
                                          "why": "self_source"})
            tried.append(res)
            votes[name] = "self_source"
            continue
        check: Optional[Callable] = spec.get("check")
        if check is None:
            continue
        try:
            raw = check(task)
        except Exception as exc:  # noqa: BLE001 - сбой источника = молчание
            raw = {"ok": False, "why": "error: %s" % exc}
        res = normalize_result(name, raw)
        tried.append(res)
        votes[name] = res["status"]

        if res["status"] == "yes":
            yes_sources.append(name)
            if res.get("kind") != "quote":
                strong_sources.append(name)
            if positive is None:
                positive, positive_name = res, name
            elif (_STRONG_RANK.get(res.get("kind"), 0)
                  > _STRONG_RANK.get(positive.get("kind"), 0)):
                positive, positive_name = res, name
            strong = positive.get("kind") != "quote"
            if strong and not corroborate:
                break
            if corroborate and len(strong_sources) >= 2:
                break
            # quote (слабое) или нужна сверка — идём дальше
            continue

        if res["status"] == "conflict":
            saw_conflict = True
            conflicts.append(name)
            # третий источник для сверки: не останавливаемся на первом
            # противоречии, но и не даём ему подтвердить ребро
            if not corroborate:
                continue
            continue

        # unknown / self_source / ошибка — просто переходим к следующему

    # Противоречие сильнее любого положительного голоса.
    found = positive is not None
    strong_ok = bool(positive and positive.get("kind") != "quote")
    confirmed = bool(strong_ok and not saw_conflict)
    verified_by = None
    for name in yes_sources:
        if name != positive_name and name in strong_sources:
            verified_by = name
            break
    if saw_conflict:
        status = "conflict"
    elif confirmed:
        status = "confirmed"
    elif found:
        status = "weak"
    else:
        status = "unknown"
    return {
        "task": task,
        "a": task.get("a"),
        "b": task.get("b"),
        "rel": rel or None,
        "status": status,
        "confirmed": confirmed,
        "found": found,
        "kind": positive.get("kind") if positive else None,
        "source": positive.get("source") if positive else None,
        "quote": (positive.get("quote") or "") if positive else "",
        "verified_by": verified_by,
        "corroborated": bool(verified_by),
        "conflict": saw_conflict,
        "conflicts": conflicts,
        "votes": votes,
        "tried": tried,
    }
