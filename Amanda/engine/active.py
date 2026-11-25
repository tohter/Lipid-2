#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
АКТИВНЫЙ движок Amanda.

Главное отличие от пассивного переборщика: движок НЕ лихорадочно ищет все
слова в базе. Он АКТИВНО ВОЗБУЖДАЕТСЯ по триггерам и выстраивает ЛИНИИ.

Линия Relations: увидел >=2 одушевлённых (animated) -> «Ага! персонажи» ->
  ищет признаки общения -> запускает relations. Факторы близости:
  живут вместе (+50), весело играют (+50). Ведёт степень близости
  closeness (0..255) и ожидание/реальность.

Линия Доверие: увидел слово с key_box='доверие' (секрет) -> «Ага! триггер
  доверия» -> запускает линию доверия: направленная карточка {кто, кому,
  предмет, сила}. Глаголы с флагом private повышают, с флагом public
  обрушивают (trust XOR trust) до нуля.

База — источник ВСЕХ данных (глаголы, факторы, флаги, ключевые слова).
Движок НЕ содержит захардкоженных функций — только числовую механику.
"""
from typing import Dict, List, Optional


class ActiveState:
    """Переменные-массивы состояния мира. Меняются по тикам от событий."""

    def __init__(self):
        self.mood: Dict[int, Dict[str, int]] = {}   # eid -> {good, bad}
        self.closeness: Dict[tuple, int] = {}       # (a,b) -> 0..255
        self.trust: List[dict] = []                 # {who,whom,about,strength}
        self.relations: List[dict] = []             # {entity, closeness, expectation, reality}
        self.tick = 0

    def mood_of(self, eid: int) -> dict:
        return self.mood.setdefault(eid, {"good": 0, "bad": 0})

    def add_good(self, eid: int, amount: int):
        m = self.mood_of(eid)
        m["good"] = max(0, min(255, m["good"] + amount))

    def add_bad(self, eid: int, amount: int):
        m = self.mood_of(eid)
        m["bad"] = max(0, min(255, m["bad"] + amount))


class ActiveEngine:
    """Активная думалка по триггерам.

    Источник ВСЕГО — бинарный граф .amnda (graph.meta + graph.entities).
    Движок НЕ содержит захардкоженных функций: правила живут в базе данных
    (карточки сущностей, ящики relations/доверие, триггеры, флаги).
    Меняем поведение — правим базу, не движок."""

    def __init__(self, graph: "Graph"):
        self.graph = graph
        self.base = graph.meta                 # карточки + ящики из бинарника
        self.state = ActiveState()
        self.lines: List[str] = []             # журнал активированных линий
        self._build()

    @classmethod
    def from_binary(cls, blob: bytes) -> "ActiveEngine":
        from .graph import Graph
        g = Graph()
        g.load_binary(blob)
        return cls(g)

    @classmethod
    def from_file(cls, path: str) -> "ActiveEngine":
        from .graph import Graph
        g = Graph()
        g.load_file(path)
        return cls(g)

    # ── строим числовые индексы из карточек сущностей ─────────────────
    def _build(self):
        b = self.base
        self.eid = {}          # лемма -> id
        self.lemma = {}        # id -> лемма
        self.animated: set = set()
        self.key_box: Dict[int, str] = {}   # id слова -> "доверие"
        self.descriptions: Dict[int, str] = {}  # id -> описание
        for lem, meta in b.get("entities", {}).items():
            if not isinstance(meta, dict) or "id" not in meta:
                continue
            eid = int(meta["id"])
            self.eid[lem] = eid
            self.lemma[eid] = lem
            if meta.get("animated"):
                self.animated.add(eid)
            if meta.get("key_box"):
                self.key_box[eid] = meta["key_box"]
            if meta.get("description"):
                self.descriptions[eid] = meta["description"]

        self.triggers = {t["name"]: t for t in b.get("triggers", [])}
        boxes = b.get("boxes", {})
        rb = boxes.get("relations", {})
        self.close_factors = rb.get("closeness", {}).get("factors", {})
        self.close_init = rb.get("closeness", {}).get("initial", 0)
        exp = rb.get("expectation", {})
        self.request_actions = set(exp.get("request_actions", []))
        self.negation = set(exp.get("negation_markers", []))
        self.forbidden = set(exp.get("forbidden", []))

        tb = boxes.get("доверие", {})
        self.trust_raise = tb.get("raise", {})
        self.trust_betray = tb.get("betray", {})
        pub = b.get("publicity", {})
        self.pub_keywords = pub.get("public", {}).get("keywords", [])

        # ящик агрессии: порог злости, глаголы-агрессоры, множитель близости
        ab = boxes.get("агрессия", {})
        self.betray_anger = int(ab.get("betray_anger", 0))
        self.anger_threshold = int(ab.get("anger_threshold", 0))
        self.closeness_multiplier = bool(ab.get("closeness_multiplier", True))
        self.aggressive_actions = ab.get("aggressive_actions", {})
        # журнал причин для ответа на «почему»
        self.reasons: List[dict] = []

    def label(self, eid: int) -> str:
        return self.lemma.get(eid, f"#{eid}")

    # ── активные триггеры ───────────────────────────────────────────────
    def _on_relations(self, subj: int, obj: int, verb: int,
                     recipient: int = 0) -> bool:
        """Линия Relations: >=2 одушевлённых -> близость + настроение."""
        # второй участник: объект, а если он не анимирован — получатель
        other = obj if obj in self.animated else recipient
        if subj in self.animated and other in self.animated:
            obj = other
            vlem = self.lemma.get(verb, "")
            f = self.close_factors.get(vlem)
            if f is not None:
                pair = (min(subj, obj), max(subj, obj))
                self.state.closeness[pair] = min(
                    255, self.state.closeness.get(pair, 0) + f)
                # близость даёт хорошее настроение обоим
                self.state.add_good(subj, f)
                self.state.add_good(obj, f)
                # relations — линия с текущей степенью близости
                self.state.relations.append({
                    "entity": subj,
                    "closeness": self.state.closeness[pair],
                    "expectation": None,
                    "reality": None,
                })
                self.lines.append(f"relations: {self.label(subj)}+{self.label(obj)} "
                                  f"близость +{f} (глагол {vlem})")
                return True
        return False

    def _on_trust(self, subj: int, recipient: int, verb: int, about: int,
                  text: str) -> bool:
        """Линия Доверие: слово с key_box='доверие' + глагол private/public.

        Предательство (public) требует ТОЛЬКО анимированного предателя
        (subject); получатель для него не обязателен — жертва определяется по
        карточкам доверия (кто доверил предателю этот секрет)."""
        if subj not in self.animated:
            return False
        vlem = self.lemma.get(verb, "")
        # флаг public/private из текста (ключевые слова аудитории)
        is_public = any(k in text for k in self.pub_keywords)

        # глагол raise (private) — доверие растёт
        if vlem in self.trust_raise and not is_public:
            if recipient not in self.animated:
                return False
            spec = self.trust_raise[vlem]
            self.state.trust.append({
                "who": subj, "whom": recipient, "about": about,
                "strength": spec["step"], "flag": spec.get("flag", "private"),
            })
            self.state.add_good(subj, 50)
            self.state.add_good(recipient, 100)
            if about:
                self.lines.append(
                    f"trust: {self.label(subj)} -> {self.label(recipient)} "
                    f"доверие {spec['step']} на «{self.label(about)}»")
            else:
                self.lines.append(
                    f"trust: {self.label(subj)} -> {self.label(recipient)} "
                    f"доверие {spec['step']} на доверенное")
            return True

        # глагол betray + public — предательство: обрушиваем доверие
        # ТОГО, кто доверил секрет предателю, и злим этого владельца.
        if vlem in self.trust_betray and is_public:
            betrayer = subj                      # кто разболтал (канарейка)
            betrayed = False
            # сначала карточки с совпадающим предметом, потом любые предателя
            cards = [c for c in self.state.trust
                     if c["whom"] == betrayer and c["about"] == about]
            if not cards:
                cards = [c for c in self.state.trust if c["whom"] == betrayer]
            for card in cards:
                owner = card["who"]         # кому предали (кошка)
                old = card["strength"]
                card["strength"] = 0
                # близость усиливает обиду: предал близкий — больнее
                mult = 1.0
                if self.closeness_multiplier:
                    pair = (min(owner, betrayer), max(owner, betrayer))
                    cl = self.state.closeness.get(pair, 0)
                    mult = 1.0 + cl / 100.0
                anger = int(self.betray_anger * mult)
                applied = min(255, anger)      # применённый дельта (с клипом)
                self.state.add_bad(owner, anger)
                self.state.add_good(owner, -anger // 4)
                self.reasons.append({
                    "type": "betrayal", "who": owner, "betrayer": betrayer,
                    "about": about, "old_trust": old,
                })
                if about:
                    self.lines.append(
                        f"trust: ПРЕДАТЕЛЬСТВО {self.label(betrayer)} "
                        f"разболтал «{self.label(about)}» на публику -> "
                        f"доверие {self.label(owner)} падает до 0, "
                        f"злость +{applied}")
                else:
                    self.lines.append(
                        f"trust: ПРЕДАТЕЛЬСТВО {self.label(betrayer)} "
                        f"разболтал доверенное на публику -> "
                        f"доверие {self.label(owner)} падает до 0, "
                        f"злость +{applied}")
                betrayed = True
            if betrayed:
                return True
        return False

    def _on_aggression(self, subj: int, obj: int, verb: int) -> bool:
        """Агрессия: глагол-агрессор + злость субъекта >= порога -> сожрал."""
        vlem = self.lemma.get(verb, "")
        spec = self.aggressive_actions.get(vlem)
        if not spec:
            return False
        # требуется достаточная злость (bad-настроение) у агрессора
        m = self.state.mood_of(subj)
        if m["bad"] < int(spec.get("anger_required", 0)):
            return False
        # жертва: берём объект события (или первого анимированного соседа)
        victim = obj
        if not victim:
            for e in self.animated:
                if e != subj:
                    victim = e
                    break
        self.lines.append(
            f"aggression: {self.label(subj)} сожрала {self.label(victim)} "
            f"(злость {m['bad']} >= {spec.get('anger_required')})")
        return True

    def _on_expectation(self, subj: int, verb: int, text: str):
        """Ожидание неразглашения из просьбы «не рассказывать»."""
        vlem = self.lemma.get(verb, "")
        if vlem in self.request_actions:
            has_neg = any(n in text for n in self.negation)
            has_forb = any(f in text for f in self.forbidden)
            if has_neg and has_forb:
                for r in self.state.relations:
                    if r["entity"] == subj and r["expectation"] is None:
                        r["expectation"] = {"keep_secret": True}
                        self.lines.append(
                            f"relations: ожидание {self.label(subj)} — "
                            f"не разглашать доверенное")
                        break

    def answer_why(self, who: int, what: int) -> Optional[dict]:
        """Структурный ответ на «почему кто сожрал что» из журнала причин.

        Возвращает СТРУКТУРУ {type, who, what, about, old_trust, closeness},
        либо None — причины движок не вывел. Русский текст собирает
        lang/ru/speak_answer; в ядре русских шаблонов нет."""
        for r in self.reasons:
            if r["who"] == who and r["betrayer"] == what:
                pair = (min(r["who"], r["betrayer"]),
                        max(r["who"], r["betrayer"]))
                closeness = self.state.closeness.get(pair, 0)
                return {
                    "type": "betrayal",
                    "who": who, "what": what,
                    "about": r.get("about", 0),
                    "old_trust": r.get("old_trust", 0),
                    "closeness": closeness,
                }
        if self.state.mood_of(who)["bad"] >= self.anger_threshold:
            return {
                "type": "aggression",
                "who": who, "what": what,
                "bad": self.state.mood_of(who)["bad"],
                "anger_threshold": self.anger_threshold,
            }
        return None

    # ── перевёрб-отрицание (данные из базы: маркеры + варианты) ────────
    def _is_verb_negated(self, text: str, vlem: str, verb_word: str) -> bool:
        """Отрицание ИМЕННО этого глагола в тексте события.

        Флаг negated в понималке построчно (один на предложение), поэтому
        «поделилась ... не рассказывать» помечает отрицанием ВСЕ глаголы.
        Здесь проверяем, стоит ли маркер отрицания сразу ПЕРЕД словом
        этого глагола (verb_word — сырая форма события)."""
        import re
        words = [w for w in re.split(r"[^\wЁё]+", text.lower()) if w]
        for i in range(1, len(words)):
            if words[i - 1] in self.negation:
                # следующее слово — сам глагол (любая форма) или его лемма
                if words[i] == verb_word.lower() or words[i] == vlem:
                    return True
        return False

    # ── главный вход: активный проход по событиям ──────────────────────
    def feed(self, events: List[dict]):
        """events: [{subject:int, action:int, obj:int, text:str, negated:bool}]"""
        for ev in events:
            self.state.tick += 1
            subj, verb, obj = ev["subject"], ev["action"], ev["obj"]
            text = ev.get("text", "")
            # активный триггер relations (объект ИЛИ получатель)
            self._on_relations(subj, obj, verb,
                               ev.get("recipient", ev.get("obj", 0)))
            vlem_f = self.lemma.get(verb, "")
            verb_word = ev.get("verb_word", vlem_f)
            # отрицание ИМЕННО этого глагола: доверие/агрессию не применяем
            negated = self._is_verb_negated(text, vlem_f, verb_word)
            if negated:
                self.lines.append(
                    f"отрицание: {vlem_f} (neg) — шаги доверия/агрессии не "
                    f"применяются")
                self._on_expectation(subj, verb, text)
                continue
            # активный триггер доверия: предмет с key_box + получатель
            about = ev.get("about", 0)
            recipient = ev.get("recipient", ev.get("obj", 0))
            # линия доверия: предмет с key_box ИЛИ глагол-предатель (public)
            vlem_t = self.lemma.get(verb, "")
            is_trust_verb = (vlem_t in self.trust_raise
                             or vlem_t in self.trust_betray)
            if (about and about in self.key_box) or (
                    is_trust_verb and vlem_t in self.trust_betray):
                self._on_trust(subj, recipient, verb, about, text)
            # ожидание из просьбы
            self._on_expectation(subj, verb, text)
            # агрессия: глагол-агрессор + злость >= порога
            self._on_aggression(subj, obj, verb)

    def report(self) -> dict:
        s = self.state
        return {
            "mood": {self.label(k): v for k, v in s.mood.items()},
            "closeness": {f"{self.label(a)}~{self.label(b)}": v
                          for (a, b), v in s.closeness.items()},
            "trust": [{
                "who": self.label(c["who"]), "whom": self.label(c["whom"]),
                "about": self.label(c["about"]), "strength": c["strength"],
                "flag": c.get("flag"),
            } for c in s.trust],
            "relations": [{
                "entity": self.label(r["entity"]),
                "closeness": r["closeness"], "expectation": r["expectation"],
            } for r in s.relations],
            "lines": self.lines,
            "ticks": s.tick,
        }