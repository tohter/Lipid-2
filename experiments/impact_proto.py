# -*- coding: utf-8 -*-
"""
experiments/impact_proto.py — ПРОТОТИП-2 «сила воздействия» ПО ПЛАНУ ЖОЗЕФИНЫ.

Идея: доказать УНИВЕРСАЛЬНОСТЬ механики на двух РАЗНЫХ типах воздействия,
не трогая ядро (core/) и не меняя brain/emotions.py.

ЧЕТЫРЕ НЕЗАВИСИМЫЕ ВЕЛИЧИНЫ (разделение Жозефины):
  capacity        — максимальная сила, на которую субъект способен (потенциал).
  intensity       — текущая сила (следит за стимулом с attack/decay, НЕ интегрирует).
  resistance      — сопротивление объекта КОНКРЕТНОМУ воздействию.
  effect_progress — накопленный эффект на объекте (ослабление/повреждение).

ДВА ТИПА ВОЗДЕЙСТВИЯ, РАЗНЫЕ МЕХАНИКИ (но ОДИН движок, выбор из ДАННЫХ):
  type=process  «тушить/сжечь» — противодействие процессу: effect_progress растёт
                 каждый тик, пока intensity >= resistance; гистерезис держит
                 состояние ВКЛ/ВЫКЛ (пожар не вспыхивает при кратком спаде).
  type=event    «удар/разрубить» — событие: за каждый удар, чья intensity >=
                 resistance, накапливается повреждение (удар может быть с
                 разным числом раз). Без гистерезиса (одноразовое событие).

АРХИТЕКТУРНЫЙ ТЕСТ ЖОЗЕФИНЫ: добавление НОВОГО типа воздействия/глагола НЕ
должно требовать изменения кода движка — только новой записи в СПЕЦИФИКАЦИИ
(данные). Здесь спецификация — обычный dict внизу файла; в ядре она была бы
таблицей/JSON. Код движка не знает ни «дождя», ни «меча», ни «пожара».
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List


# ── кинетика силы: intensity СЛЕДИТ за стимулом с инерцией (не интегратор) ──
class Intensity:
    """Текущая сила (интенсивность) субъекта. Следит за целью (стимулом):
    attack — скорость роста за тик, decay — скорость спада за тик.
    Если бы это был интегратор, слабый дождь накопил бы силу до потолка
    и потушил сильный пожар — прототип-1 это поймал."""
    def __init__(self, attack: float = 40, decay: float = 8, ceiling: float = 255):
        self.attack = attack
        self.decay = decay
        self.ceiling = ceiling
        self.value = 0.0
        self.target = 0.0

    def stimulus(self, amount: float) -> None:
        """Задать текущую интенсивность стимула как ЦЕЛЬ силы."""
        self.target = max(0.0, float(amount))

    def tick(self) -> float:
        if self.value < self.target:
            self.value = min(self.target, self.value + self.attack)
        elif self.value > self.target:
            self.value = max(self.target, self.value - self.decay)
        return self.value


# ── гистерезисная дверь (для type=process) ─────────────────────────────────
class HysteresisTrigger:
    """Порог-дверь с памятью: ВКЛ при value>=hi, ВЫКЛ при value<=lo (lo<hi)."""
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


# ── ОДИН универсальный движок: читает спецификацию, не знает сущностей ─────
@dataclass
class ImpactVerdict:
    """Структурный результат (по образцу босса). Код объяснения, не фраза."""
    status: str = ""            # success | failure | unknown | not_applicable
    reason_code: str = ""       # force_ge_resistance | force_lt_resistance |
                                # missing_force | missing_resistance | ...
    action: str = ""
    subject: str = ""
    object: str = ""
    intensity: float = 0.0
    capacity: float = 0.0
    resistance: float = 0.0
    effect: float = 0.0
    trace: List[str] = field(default_factory=list)


class ImpactEngine:
    """Универсальный механизм. НЕ знает ни имён сущностей, ни глаголов —
    вся предметная спецификация приходит из ДАННЫХ (dict-спецификация)."""
    def __init__(self, spec: Dict):
        # spec['params'] — параметры сущностей по ролям:
        #   {'subject': {'capacity':...}, 'object': {'resistance':...}}
        # spec['dynamics'] — {'type':'process'|'event', 'hi':..., 'lo':...}
        self.params = spec.get("params", {})
        self.dyn = spec.get("dynamics", {})

    def _capacity(self) -> float:
        return float(self.params.get("subject", {}).get("capacity", 0.0))

    def _resistance(self) -> float:
        return float(self.params.get("object", {}).get("resistance", 0.0))

    def evaluate(self, action: str, subject: str, obj: str,
                 stimulus_profile: List[float],
                 damage_per_tick: float = 1.0) -> ImpactVerdict:
        """Прогнать один акт воздействия по профилю стимула во времени.
        Вернуть вердикт (как хочет босс: structural + explanation_code)."""
        cap = self._capacity()
        res = self._resistance()
        v = ImpactVerdict(action=action, subject=subject, object=obj,
                          capacity=cap, resistance=res)
        if cap <= 0:
            v.status, v.reason_code = "unknown", "missing_force"
            v.trace.append("нет capacity субъекта -> unknown (не выдумываем)")
            return v
        if res <= 0:
            v.status, v.reason_code = "unknown", "missing_resistance"
            v.trace.append("нет resistance объекта -> unknown")
            return v

        inten = Intensity(attack=self.dyn.get("attack", 40),
                          decay=self.dyn.get("decay", 8),
                          ceiling=self.dyn.get("ceiling", 255))
        mode = self.dyn.get("type", "process")

        effect = 0.0
        trigger = None
        if mode == "process":
            # гистерезис: ВКЛ при intensity>=hi, ВЫКЛ при intensity<=lo
            hi = self.dyn.get("hi", res)
            lo = self.dyn.get("lo", max(0.0, res - 40))
            trigger = HysteresisTrigger(hi, lo)
        # event-режим: порог срабатывания = resistance (без гистерезиса)

        on_count = 0
        max_inten = 0.0
        hysteresis_hit = False
        for tick, stim in enumerate(stimulus_profile):
            inten.stimulus(min(stim, cap))      # сила не выше потенциала субъекта
            cur = inten.tick()
            max_inten = max(max_inten, cur)
            if mode == "process":
                active = trigger.feed(cur)
                if active:
                    effect += damage_per_tick
                    on_count += 1
            else:  # event: удар срабатывает, если сила дошла до сопротивления
                if cur >= res:
                    effect += damage_per_tick
                    on_count += 1
            # гистерезис проявился: было ВКЛ при спаде ниже hi, но выше lo
            if trigger is not None and trigger.active and cur < hi and cur > lo:
                hysteresis_hit = True

        v.intensity = round(max_inten, 1)
        v.effect = round(effect, 1)
        if mode == "process":
            # процесс «тушит» успешен, если сопротивление преодолено
            ok = max_inten >= res
            v.status = "success" if ok else "failure"
            v.reason_code = ("force_ge_resistance" if ok
                             else "force_lt_resistance")
            if hysteresis_hit:
                v.trace.append("гистерезис держал ВКЛ при спаде между hi и lo")
        else:
            # удар успешен, если нанёс хотя бы один удар
            ok = on_count > 0
            v.status = "success" if ok else "failure"
            v.reason_code = ("force_ge_resistance" if ok
                             else "force_lt_resistance")
        v.trace.append(f"capacity={cap} resistance={res} "
                       f"пик intensity={v.intensity} effect={v.effect} "
                       f"срабатываний={on_count}")
        return v


# ── СПЕЦИФИКАЦИИ В ДАННЫХ (единственное место, где «живут» глаголы и сущности) ──
# Тут мог бы быть JSON мира. Движок ImpactEngine не заглядывает внутрь них.
SPECS: Dict[str, Dict] = {
    "гасить": {
        "params": {
            "subject": {"capacity": 120},     # сильный дождь
            "object": {"resistance": 60},     # слабый пожар
        },
        "dynamics": {"type": "process", "hi": 60, "lo": 20, "attack": 20, "decay": 4},
    },
    "гасить_слабый": {
        "params": {
            "subject": {"capacity": 50},      # слабый дождь
            "object": {"resistance": 100},    # сильный пожар
        },
        "dynamics": {"type": "process", "hi": 100, "lo": 60, "attack": 20, "decay": 4},
    },
    "разрубить": {
        "params": {
            "subject": {"capacity": 90},      # сильный меч
            "object": {"resistance": 70},     # толстый щит
        },
        "dynamics": {"type": "event", "attack": 30, "decay": 10},
    },
    "разрубить_слабый": {
        "params": {
            "subject": {"capacity": 40},      # слабый меч
            "object": {"resistance": 70},     # толстый щит
        },
        "dynamics": {"type": "event", "attack": 30, "decay": 10},
    },
}


def profile(peak: float, n: int, half: int) -> List[float]:
    """Профиль стимула: растёт до пика на первой половине, потом 0."""
    out = []
    for t in range(n):
        out.append(peak * (t + 1) / half if t < half else 0.0)
    return out


def wobble(level: float, amp: float, n: int) -> List[float]:
    """Дребезгающий стимул: держится около level, колеблясь на +-amp.
    Именно такой сигнал и должен сглаживать гистерезис: без него состояние
    дёргалось бы ВКЛ/ВЫКЛ на каждой качке вокруг порога."""
    out = []
    for t in range(n):
        # синусоидальная качка вокруг уровня, НИКОГДА не уходящая в ноль
        swing = int(round(level + amp * (1 if t % 12 < 3 else -1)))
        out.append(max(0, swing))
    return out


def run(spec_name: str, action: str, subject: str, obj: str,
        peak: float, n: int = 80, damage: float = 1.0) -> None:
    spec = SPECS[spec_name]
    eng = ImpactEngine(spec)
    ver = eng.evaluate(action, subject, obj, profile(peak, n, n // 2),
                       damage_per_tick=damage)
    print(f"  {action:>10} [{subject}->{obj}] "
          f"{ver.status:>6} ({ver.reason_code}) "
          f"пик={ver.intensity} эфф={ver.effect} | {'; '.join(ver.trace)}")


def run_wobble(spec_name: str, action: str, subject: str, obj: str,
               level: float, amp: float, n: int = 48) -> None:
    """Главная демонстрация ЗАМЫСЛА ХОЗЯИНА: дребезжащий стимул около порога.
    Гистерезис держит состояние ВКЛ, хотя сигнал колеблется между hi и lo
    и без гистерезиса дёргал бы флажок туда-сюда. Смотрим, сколько раз
    состояние переключилось (должно быть ОДИН раз: вкл) и не мигнуло."""
    spec = SPECS[spec_name]
    eng = ImpactEngine(spec)
    hi = spec["dynamics"]["hi"]
    lo = spec["dynamics"]["lo"]
    # поточечный прогон: двигаем intensity и считаем переключения флажка
    inten = Intensity(attack=spec["dynamics"].get("attack", 40),
                      decay=spec["dynamics"].get("decay", 8))
    cap = spec["params"]["subject"]["capacity"]
    trig = HysteresisTrigger(hi, lo)
    flips = 0
    prev = None
    held_band = 0
    for stim in wobble(level, amp, n):
        inten.stimulus(min(stim, cap))
        cur = inten.tick()
        st = trig.feed(cur)
        if prev is not None and st != prev:
            flips += 1
        prev = st
        if st and lo < cur < hi:          # держим ВКЛ в зазоре между порогами
            held_band += 1
    print(f"  гистерезис [{subject}->{obj}] hi={hi} lo={lo} "
          f"уровень={level} амплитуда={amp}: "
          f"переключений флажка={flips} (держан ВКЛ в зазоре={held_band} тиков)")
    # смысл: если бы гистерезиса не было (обычный порог hi), флажок мигал бы
    # при каждом спаде ниже hi; с гистерезисом он ВКЛ один раз и держится
    note = ("СОСТОЯНИЕ ДЕРЖИТСЯ: качка около порога не дёргает флажок"
            if flips <= 1 else "флажок замигал — гистерезис не сработал")
    print(f"    -> {note}")


def run_server(n: int = 60) -> None:
    """Третий тип применения: ОДНОАГЕНТНЫЙ само-контроль (как эмоция bad
    в brain/emotions.py). Рассказ хозяина: у сервера вырубился вентилятор,
    процессор принудительно ушёл в защиту от перегрева, а потом включился
    САМ, когда температура понизилась.

    Температура растёт (вентилятор мёртв) -> при перегрев_вкл (hi) процессор
    включает защиту. Защита ДЕРЖИТСЯ, пока температура не упадёт до
    перегрев_выкл (lo < hi) — это гистерезис: процессор не дрожит между
    «защита» и «норма». Когда температура понизилась до lo, процессор САМ
    выходит из защиты."""
    hi = 90   # перегрев: включить защиту при 90° и выше
    lo = 55   # отпустить защиту при 55° и ниже (гистерезис)
    trig = HysteresisTrigger(hi, lo)
    state = "норма"
    temp = 40
    events = []
    print(f"  сервер [процессор] термо-защита: вкл>={hi}°, выкл<={lo}° (гистерезис)")
    for t in range(n):
        if t < 25:
            temp = min(95, temp + 3)     # вентилятор вырублен: греется
        else:
            temp = max(40, temp - 3)     # остывает (защита сбросила частоту)
        active = trig.feed(temp)
        if active and state == "норма":
            state = "ЗАЩИТА"
            events.append((t, "включил защиту", temp))
        elif not active and state == "ЗАЩИТА":
            state = "норма"
            events.append((t, "вышел из защиты сам", temp))
        if t % 6 == 0 or t == n - 1:
            mark = "[ЗАЩИТА]" if active else "  норма "
            print(f"  t={t:>2}  t°={temp:>3}  {mark}")
    print(f"  --> событий: {'; '.join(f't={e[0]} {e[1]} ({e[2]}°)' for e in events)}")


def main() -> None:
    print("===== ТИП 1: тушение (процесс, гистерезис) =====")
    run("гасить", "гасить", "дождь", "пожар", peak=120)      # сильный дождь
    run("гасить_слабый", "гасить", "дождь", "пожар", peak=50)  # слабый дождь

    print("\n===== ТИП 2: удар (событие, накопление повреждения) =====")
    run("разрубить", "разрубить", "меч", "щит", peak=90)        # сильный меч
    run("разрубить_слабый", "разрубить", "меч", "щит", peak=40)  # слабый меч

    print("\n===== ГИСТЕРЕЗИС: дребезг около порога (замысел хозяина) =====")
    # сигнал колеблется 100 <-> 50: то ВЫШЕ hi=60 (вкл), то ПАДАЕТ в зазор
    # (50-60, ниже hi, но ВЫШЕ lo=20). Без гистерезиса флажок мигал бы на
    # каждом спаде ниже 60. С гистерезисом он вкл ОДИН раз и держится.
    run_wobble("гасить", "гасить", "дождь", "пожар", level=75, amp=25)

    print("\n===== ТИП 3: само-защита (одноагентный гистерезис, рассказ хозяина) =====")
    run_server()


if __name__ == "__main__":
    main()