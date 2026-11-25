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

    def __init__(self, graph: "Graph", trace: bool = False):
        self.graph = graph
        self.base = graph.meta                 # карточки + ящики из бинарника
        self.state = ActiveState()
        self.lines: List[str] = []             # журнал активированных линий
        self.TRACE = trace                     # стендовый режим: пишем каждый шаг
        self.trace: List[str] = []             # трасса каждого шага (для отладки)
        self._build()

    # ── стендовый лог: пишет в self.trace, не меняет поведение ──────────
    def _t(self, level: str, msg: str):
        """Запись шага в трассу. level: вход/триггер/поле/условие/синапс/итог.
        Только НАБЛЮДЕНИЕ: ничего в состояние не пишет, на поведение не
        влияет. При TRACE=False — дешёвый no-op."""
        if self.TRACE:
            self.trace.append(f"[{level}] {msg}")

    @classmethod
    def from_binary(cls, blob: bytes, trace: bool = False) -> "ActiveEngine":
        from .graph import Graph
        g = Graph()
        g.load_binary(blob)
        return cls(g, trace=trace)

    @classmethod
    def from_file(cls, path: str, trace: bool = False) -> "ActiveEngine":
        from .graph import Graph
        g = Graph()
        g.load_file(path)
        return cls(g, trace=trace)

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
        # стенд: что прочитали из базы (поля карточек и ящиков)
        self._t("поле", f"animated={len(self.animated)}: "
                f"{sorted(self.lemma.get(e, e) for e in self.animated)}")
        self._t("поле", f"key_box: { {self.label(e): v for e, v in self.key_box.items()} }")
        self._t("поле", f"close_factors={self.close_factors}")
        self._t("поле", f"trust_raise={list(self.trust_raise)}")
        self._t("поле", f"trust_betray={list(self.trust_betray)}")
        self._t("поле", f"pub_keywords={self.pub_keywords}")
        self._t("поле", f"aggressive_actions={self.aggressive_actions}")
        self._t("поле", f"betray_anger={self.betray_anger} "
                f"anger_threshold={self.anger_threshold} "
                f"closeness_multiplier={self.closeness_multiplier}")

    def label(self, eid: int) -> str:
        return self.lemma.get(eid, f"#{eid}")

    # ── активные триггеры ───────────────────────────────────────────────
    def _on_relations(self, subj: int, obj: int, verb: int,
                     recipient: int = 0) -> bool:
        """Линия Relations: >=2 одушевлённых -> близость + настроение."""
        # второй участник: объект, а если он не анимирован — получатель
        other = obj if obj in self.animated else recipient
        vlem = self.lemma.get(verb, "")
        self._t("триггер", f"relations? subj={self.label(subj)} "
                f"other={self.label(other)} verb={vlem}")
        if subj in self.animated and other in self.animated:
            obj = other
            f = self.close_factors.get(vlem)
            self._t("условие", f"relations: оба анимированы ✓; "
                    f"close_factors[{vlem}]={f}")
            if f is not None:
                pair = (min(subj, obj), max(subj, obj))
                old_cl = self.state.closeness.get(pair, 0)
                self.state.closeness[pair] = min(255, old_cl + f)
                # близость даёт хорошее настроение обоим
                self.state.add_good(subj, f)
                self.state.add_good(obj, f)
                self._t("синапс", f"closeness({self.label(subj)}~{self.label(obj)})"
                        f" {old_cl} +{f} = {self.state.closeness[pair]}; "
                        f"good +={f} обоим")
                # relations — линия с текущей степенью близости
                self.state.relations.append({
                    "entity": subj,
                    "closeness": self.state.closeness[pair],
                    "expectation": None,
                    "reality": None,
                })
                self.lines.append(f"relations: {self.label(subj)}+{self.label(obj)} "
                                  f"близость +{f} (глагол {vlem})")
                self._t("итог", f"relations: сработала, близость "
                        f"{self.state.closeness[pair]}")
                return True
            else:
                self._t("споткнулся", f"relations: глагол «{vlem}» нет в "
                        f"close_factors — близость не меняется")
        else:
            self._t("споткнулся", f"relations: subj={self.label(subj)} "
                    f"anim={subj in self.animated}, other={self.label(other)} "
                    f"anim={other in self.animated} — нужны оба")
        return False

    def _on_trust(self, subj: int, recipient: int, verb: int, about: int,
                  text: str) -> bool:
        """Линия Доверие: слово с key_box='доверие' + глагол private/public.

        Предательство (public) требует ТОЛЬКО анимированного предателя
        (subject); получатель для него не обязателен — жертва определяется по
        карточкам доверия (кто доверил предателю этот секрет)."""
        if subj not in self.animated:
            self._t("споткнулся", f"trust: subj={self.label(subj)} не "
                    f"анимирован — линия доверия не идёт")
            return False
        vlem = self.lemma.get(verb, "")
        # флаг public/private из текста (ключевые слова аудитории)
        is_public = any(k in text for k in self.pub_keywords)
        self._t("триггер", f"trust? subj={self.label(subj)} "
                f"rec={self.label(recipient)} verb={vlem} "
                f"about={self.label(about)} public={is_public}")

        # глагол raise (private) — доверие растёт
        if vlem in self.trust_raise and not is_public:
            self._t("условие", f"trust: «{vlem}» в trust_raise ✓, "
                    f"не public ✓; recipient={self.label(recipient)} "
                    f"anim={recipient in self.animated}")
            if recipient not in self.animated:
                self._t("споткнулся", f"trust raise: получатель "
                        f"{self.label(recipient)} не анимирован/не задан — "
                        f"карточка не создаётся")
                return False
            spec = self.trust_raise[vlem]
            self._t("поле", f"trust: прочитан raise-спек {spec}")
            self.state.trust.append({
                "who": subj, "whom": recipient, "about": about,
                "strength": spec["step"], "flag": spec.get("flag", "private"),
            })
            self.state.add_good(subj, 50)
            self.state.add_good(recipient, 100)
            self._t("синапс", f"trust: карточка {self.label(subj)}->"
                    f"{self.label(recipient)} о {self.label(about)} "
                    f"сила={spec['step']}; good субъ +50, получ +100")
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
            self._t("условие", f"trust: «{vlem}» в trust_betray ✓, "
                    f"public ✓ -> ветка предательства")
            betrayer = subj                      # кто разболтал (канарейка)
            betrayed = False
            # сначала карточки с совпадающим предметом, потом любые предателя
            cards = [c for c in self.state.trust
                     if c["whom"] == betrayer and c["about"] == about]
            if not cards:
                cards = [c for c in self.state.trust if c["whom"] == betrayer]
            self._t("поле", f"trust: карточек предателя "
                    f"{self.label(betrayer)} найдено={len(cards)}")
            if not cards:
                self._t("споткнулся", f"trust betray: у предателя "
                        f"{self.label(betrayer)} нет карточек доверия — "
                        f"никому не предал, betrayal не срабатывает")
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
                self._t("синапс", f"trust betray: владелец {self.label(owner)} "
                        f"старая сила={old} -> 0; близость={cl if self.closeness_multiplier else 0} "
                        f"mult={mult:.2f}; злость {self.label(owner)} +{applied} "
                        f"(bad={self.state.mood_of(owner)['bad']})")
                betrayed = True
            if betrayed:
                return True
        self._t("споткнулся", f"trust: «{vlem}» не прошёл ни raise ни betray "
                f"(public={is_public}, raise={'Y' if vlem in self.trust_raise else 'N'}, "
                f"betray={'Y' if vlem in self.trust_betray else 'N'})")
        return False

    def _on_aggression(self, subj: int, obj: int, verb: int) -> bool:
        """Агрессия: глагол-агрессор + злость субъекта >= порога -> сожрал."""
        vlem = self.lemma.get(verb, "")
        spec = self.aggressive_actions.get(vlem)
        if not spec:
            self._t("споткнулся", f"aggression: глагол «{vlem}» нет в "
                    f"aggressive_actions — не агрессор")
            return False
        # требуется достаточная злость (bad-настроение) у агрессора
        m = self.state.mood_of(subj)
        self._t("триггер", f"aggression? subj={self.label(subj)} "
                f"verb={vlem} bad={m['bad']} нужно={spec.get('anger_required')}")
        if m["bad"] < int(spec.get("anger_required", 0)):
            self._t("споткнулся", f"aggression: злость {self.label(subj)} "
                    f"{m['bad']} < {spec.get('anger_required')} — агрессии нет")
            return False
        # жертва: берём объект события (или первого анимированного соседа)
        victim = obj
        if not victim:
            for e in self.animated:
                if e != subj:
                    victim = e
                    break
        self._t("итог", f"aggression: {self.label(subj)} -> "
                f"{self.label(victim)} (злость {m['bad']} >= "
                f"{spec.get('anger_required')})")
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
            self._t("триггер", f"expectation? subj={self.label(subj)} "
                    f"verb={vlem} neg={has_neg} forbidden={has_forb}")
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
            vlem_f = self.lemma.get(verb, "")
            self._t("вход", f"тик {self.state.tick}: subj={self.label(subj)}"
                    f"({subj}) verb={vlem_f}({verb}) obj={self.label(obj)}"
                    f"({obj}) rec={ev.get('recipient', 0)} "
                    f"about={ev.get('about', 0)} | {text[:50]}")
            # активный триггер relations (объект ИЛИ получатель)
            self._on_relations(subj, obj, verb,
                               ev.get("recipient", ev.get("obj", 0)))
            verb_word = ev.get("verb_word", vlem_f)
            # отрицание ИМЕННО этого глагола: доверие/агрессию не применяем
            negated = self._is_verb_negated(text, vlem_f, verb_word)
            if negated:
                self._t("условие", f"отрицание: «{vlem_f}» перевёрбно "
                        f"отрицается — доверие/агрессия пропускаются")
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
            gate = ((about and about in self.key_box)
                    or (is_trust_verb and vlem_t in self.trust_betray))
            self._t("условие", f"trust-gate: about={self.label(about)} "
                    f"in_key_box={bool(about and about in self.key_box)}, "
                    f"is_trust_verb={is_trust_verb}, betray="
                    f"{vlem_t in self.trust_betray} -> gate={gate}")
            if gate:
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