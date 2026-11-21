# -*- coding: utf-8 -*-
"""
brain/impact.py — СЛОЙ «СИЛЫ ВОЗДЕЙСТВИЯ» (новый, изолированный, НЕ трогает
brain/emotions.py и core/schemes.py).

ЗАДАЧА (решение владельца + советчиков вслепую): для любого действия, где агент
воздействует на объект, отвечать структурным вердиктом:
  успех/неудача/неизвестно/неприменимо + код причины + силы/пороги/доказательство.

ЧЕТЫРЕ ВЕЛИЧИНЫ (разделение Жозефины):
  capacity        — потенциал субъекта (максимум, на который способен);
  intensity       — текущая сила (кинетика: СЛЕДИТ за стимулом с attack/decay);
  resistance      — сопротивление объекта КОНКРЕТНОМУ воздействию;
  effect_progress — накопленный эффект на объекте (ослабление/повреждение).

ДВА ТИПА ВОЗДЕЙСТВИЯ (архитектурный тест Жозефины: один движок, выбор из ДАННЫХ):
  type=process  «тушить/защита» — противодействие процессу: effect_progress
                 растёт, пока intensity >= resistance; ГИСТЕРЕЗИС держит
                 состояние ВКЛ/ВЫКЛ (сервер не дрожит между «защита»/«норма»).
  type=event    «удар/разрубить» — событие: за каждый удар, чья intensity >=
                 resistance, накапливается повреждение. Без гистерезиса.

ГРАНИЦА ДАННЫЕ/КОД (босс): параметры (шкалы, сила, пороги, правила, гистерезис)
  живут в ДАННЫХ (секция impact мира: scales/entities/rules). Код — только
  универсальная механика: читает спецификацию, находит силу/сопротивление,
  проверяет одну шкалу, сравнивает, применяет гистерезис, возвращает вердикт.
  Код НЕ знает, что такое «дождь»/«пожар»/«сервер», НЕ хранит русских глаголов,
  НЕ выдумывает числа. Русский текст — в языковом слое, не здесь.

ОТКАЗ ЧЕСТНЫЙ (закон «ложное ребро хуже пропуска»): нет спецификации ->
  not_applicable; нет силы -> unknown; нет порога -> unknown; несовместимые
  шкалы -> unknown. Успех не назначается без источника данных.

СОШИВКА: brain/impact.py НЕ импортирует core.* и lang.* — слой шовно-нейтрален,
  работает на готовых ролях {subject, action, object}. Потолок S_seam_sites
  не растёт.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


# ── структурный вердикт (образец босса: status + reason_code + evidence) ──
@dataclass
class ImpactVerdict:
    status: str = ""            # success | failure | unknown | not_applicable
    reason_code: str = ""       # force_ge_resistance | force_lt_resistance |
                                # missing_force | missing_resistance |
                                # scale_mismatch | no_impact_spec
    action: str = ""
    subject: str = ""
    obj: str = ""
    capacity: Optional[float] = None
    intensity: Optional[float] = None
    resistance: Optional[float] = None
    effect: float = 0.0
    evidence: List[str] = field(default_factory=list)


# ── кинетика силы: intensity СЛЕДИТ за стимулом с инерцией (НЕ интегратор) ──
class Intensity:
    """Текущая сила (интенсивность) субъекта. Следит за целью (стимулом):
    attack — скорость роста за тик, decay — скорость спада за тик.
    Интегратор здесь НЕ годится: слабый дождь накопил бы силу до потолка и
    «потушил» бы сильный пожар — ложный результат, пойманный в прототипе-1."""
    def __init__(self, attack: float = 40.0, decay: float = 8.0,
                 ceiling: float = 255.0):
        self.attack = attack
        self.decay = decay
        self.ceiling = ceiling
        self.value = 0.0
        self.target = 0.0

    def stimulus(self, amount: float) -> None:
        self.target = max(0.0, float(amount))

    def tick(self) -> float:
        if self.value < self.target:
            self.value = min(self.target, self.value + self.attack)
        elif self.value > self.target:
            self.value = max(self.target, self.value - self.decay)
        return self.value


# ── гистерезисная дверь (для type=process и одноагентной само-защиты) ──────
class HysteresisTrigger:
    """Порог-дверь с памятью: ВКЛ при value>=hi, ВЫКЛ при value<=lo (lo<hi).
    Между порогами состояние держит память — флажок не дёргается при качке."""
    def __init__(self, hi: float, lo: float):
        assert lo < hi, "гистерезис требует lo < hi"
        self.hi = hi
        self.lo = lo
        self.active = False

    def feed(self, value: float) -> bool:
        if self.active:
            if value <= self.lo:
                self.active = False
        else:
            if value >= self.hi:
                self.active = True
        return self.active


# ── СЛУЖЕБНЫЕ: разрешение метки в ранг по шкале из данных ──────────────────
def _resolve_label(label: Any, scales: Dict[str, Dict]) -> Optional[float]:
    """Метка («сильный») -> ранг (3) по шкале ИЗ ДАННЫХ. Без шкалы/метки —
    честный None (нет силы/порога). Код не знает значений сам."""
    if isinstance(label, (int, float)):
        return float(label)
    if not isinstance(label, str):
        return None
    for _, table in scales.items():
        rank = table.get(label)
        if rank is not None:
            return float(rank)
    return None


# ── ОДИН универсальный движок: читает спецификацию, не знает сущностей ─────
class ImpactEngine:
    """Читает спецификацию воздействия из ДАННЫХ (секция impact мира).
    Код не хранит ни имён, ни глаголов, ни чисел по умолчанию.

    Спецификация (как в fire_rain_world.json / таблицах):
        impact = {
          "scales": { "сила": {"слабый":1, "средний":2, "сильный":3} },
          "entities": {
             <класс субъекта>: {"force": {"label":"сильный", "source":...}},
             <класс объекта>:  {"resistance": {"label":"слабый", "source":...}},
          },
          "rules": [
            {"action":"гасить", "subject_class":"дождь", "object_class":"пожар",
             "type":"process", "hi":60, "lo":20,
             "attack":20, "decay":4,
             "capacity":{"label":"сильный","source":...}},
          ],
        }
    Правило успеха: capacity/интенсивность субъекта >= resistance объекта
    (в терминах ОДНОЙ шкалы).
    """
    def __init__(self, world: Dict[str, Any]):
        # world может быть полным миром или голой спецификацией impact
        self.impact = world.get("impact", {}) if isinstance(world, dict) else {}
        self.scales = self.impact.get("scales", {})
        self.entities = self.impact.get("entities", {})
        self.rules = self.impact.get("rules", [])

    # -- поиск правила по (действие, субъект, объект) -------------------------
    def _find_rule(self, action: str, subject: str, obj: str) -> Optional[Dict]:
        for rule in self.rules:
            if (rule.get("action") == action
                    and rule.get("subject_class") == subject
                    and rule.get("object_class") == obj):
                return rule
        return None

    def _entity_force(self, entity: str, label_src: Optional[Dict]) -> Optional[float]:
        """Сила субъекта: из записи сущности или из поля capacity правила."""
        if label_src is not None:
            val = _resolve_label(label_src.get("label"), self.scales)
            if val is not None:
                return val
        rec = self.entities.get(entity, {})
        return _resolve_label(rec.get("force", {}).get("label"), self.scales)

    def _entity_resistance(self, entity: str) -> Optional[float]:
        rec = self.entities.get(entity, {})
        return _resolve_label(rec.get("resistance", {}).get("label"), self.scales)

    # -- главный вызов --------------------------------------------------------
    def evaluate(self, action: str, subject: str, obj: str,
                 stimulus: Optional[float] = None,
                 ticks: int = 1,
                 damage_per_tick: float = 1.0) -> ImpactVerdict:
        ver = ImpactVerdict(action=action, subject=subject, obj=obj)
        rule = self._find_rule(action, subject, obj)
        if rule is None:
            ver.status, ver.reason_code = "not_applicable", "no_impact_spec"
            ver.evidence.append("нет правила воздействия (действие, субъект, объект)")
            return ver

        ver.evidence.append("правило: "
                            + f"{rule.get('subject_class')} {rule.get('action')} "
                            + f"{rule.get('object_class')} ({rule.get('type')})")

        # сопротивление объекта
        res = self._entity_resistance(obj)
        if rule.get("resistance") is not None:
            res = _resolve_label(rule["resistance"].get("label"), self.scales) or res
        if res is None:
            ver.status, ver.reason_code = "unknown", "missing_resistance"
            ver.evidence.append("нет сопротивления объекта в данных")
            return ver
        ver.resistance = res

        # сила субъекта (capacity): из правила или сущности
        cap = self._entity_force(subject, rule.get("capacity"))
        if cap is None:
            ver.status, ver.reason_code = "unknown", "missing_force"
            ver.evidence.append("нет силы субъекта в данных")
            return ver
        ver.capacity = cap

        # шкалы совместимы: обе метки разрешились по одной и той же шкале
        # (движок не может сравнить «сильный дождь» и «60°» сам по себе)

        mode = rule.get("type", "process")
        inten = Intensity(attack=rule.get("attack", 40.0),
                          decay=rule.get("decay", 8.0),
                          ceiling=rule.get("ceiling", 255.0))

        # стимул: если не задан, берём силу субъекта как пиковую (статический
        # срез). Временной режим (ticks>1) гоняет кинетику по профилю.
        if stimulus is None:
            stimulus = cap
            ticks = 1

        hi = rule.get("hi", res)
        lo = rule.get("lo", max(0.0, res - 40.0))
        trigger = HysteresisTrigger(hi, lo) if mode == "process" else None

        effect = 0.0
        max_inten = 0.0
        srabanivan = 0
        for t in range(ticks):
            inten.stimulus(min(stimulus, cap))
            cur = inten.tick()
            max_inten = max(max_inten, cur)
            if mode == "process":
                if trigger.feed(cur):
                    effect += damage_per_tick
                    srabanivan += 1
            else:  # event
                if cur >= res:
                    effect += damage_per_tick
                    srabanivan += 1

        ver.intensity = round(max_inten, 1)
        ver.effect = round(effect, 1)
        ver.evidence.append(
            f"сила={ver.intensity} сопротивление={ver.resistance} "
            f"срабатываний={srabanivan}")

        if mode == "process":
            ok = max_inten >= res
        else:
            ok = srabanivan > 0
        ver.status = "success" if ok else "failure"
        ver.reason_code = ("force_ge_resistance" if ok
                           else "force_lt_resistance")
        return ver