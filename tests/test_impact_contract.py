"""Контракты слоя «СИЛЫ ВОЗДЕЙСТВИЯ» (brain/impact.py).

Экспертная инструкция (решение владельца + советчиков вслепую):
  * отдельный изолированный слой, НЕ трогает brain/emotions.py и core/schemes.py;
  * код — только универсальная механика, ВСЯ предметность в ДАННЫХ (impact-секция
    мира: scales/entities/rules). Код не знает ни «дождя», ни «меча», ни «сервера»,
    не хранит русских глаголов и не выдумывает чисел;
  * отказ честный: нет правила -> not_applicable; нет силы/порога -> unknown;
    успех не назначается без источника данных;
  * архитектурный тест Жозефины: добавление нового типа воздействия/глагола НЕ
    требует правки кода движка — только новой записи в данных;
  * главный тест «поведение в данных»: изменение данных меняет ответ без правки кода.

СЦЕНАРИИ (рассказы владельца):
  * дождь/пожар: сильный дождь тушит слабый пожар; слабый дождь не может.
  * меч/щит (второй тип): сильный меч рубит щит, накапливая повреждение.
  * сервер: вырубился вентилятор, процессор принудительно ушёл в защиту от
    перегрева, а потом включился сам, когда температура понизилась (гистерезис).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brain.impact import ImpactEngine, HysteresisTrigger


# ── ДАННЫЕ: тестовая impact-спецификация (аналог секции мира) ───────────────
def impact_world(**over):
    """Мир с impact-спецификацией. Всё предметное — здесь, код движка пуст."""
    base = {
        "impact": {
            "scales": {
                "сила": {"слабый": 1, "средний": 2, "сильный": 3},
            },
            "entities": {
                "дождь": {"force": {"label": "сильный", "source": "exp"}},
                "пожар": {"resistance": {"label": "слабый", "source": "exp"}},
                "меч": {"force": {"label": "сильный", "source": "exp"}},
                "щит": {"resistance": {"label": "средний", "source": "exp"}},
            },
            "rules": [
                {"action": "гасить", "subject_class": "дождь",
                 "object_class": "пожар", "type": "process",
                 "hi": 2, "lo": 1, "attack": 20, "decay": 4},
                {"action": "разрубить", "subject_class": "меч",
                 "object_class": "щит", "type": "event",
                 "attack": 30, "decay": 10},
            ],
        }
    }
    # если задан один из ключей верхнего уровня, кладём внутрь impact
    for k, v in over.items():
        base["impact"][k] = v
    return base


class ImpactVerdictContract(unittest.TestCase):
    """Статусы/коды вердикта по разным полнотам данных."""

    def test_success_silny_dozhd_tushit_slaby_pozhar(self):
        eng = ImpactEngine(impact_world())
        ver = eng.evaluate("гасить", "дождь", "пожар")
        self.assertEqual(ver.status, "success")
        self.assertEqual(ver.reason_code, "force_ge_resistance")
        self.assertGreaterEqual(ver.intensity, ver.resistance)

    def test_failure_slaby_dozhd_vs_silny_pozhar(self):
        # данные: слабый дождь (1) против сильного пожара (3)
        w = impact_world(entities={
            "дождь": {"force": {"label": "слабый", "source": "exp"}},
            "пожар": {"resistance": {"label": "сильный", "source": "exp"}},
        })
        eng = ImpactEngine(w)
        ver = eng.evaluate("гасить", "дождь", "пожар")
        self.assertEqual(ver.status, "failure")
        self.assertEqual(ver.reason_code, "force_lt_resistance")
        self.assertLess(ver.intensity, ver.resistance)

    def test_event_silny_mech_rubit_schit(self):
        eng = ImpactEngine(impact_world())
        ver = eng.evaluate("разрубить", "меч", "щит")
        self.assertEqual(ver.status, "success")
        self.assertEqual(ver.reason_code, "force_ge_resistance")
        self.assertGreater(ver.effect, 0)   # накопилось повреждение

    def test_event_slaby_mech_failure(self):
        w = impact_world(entities={
            "меч": {"force": {"label": "слабый", "source": "exp"}},
            "щит": {"resistance": {"label": "средний", "source": "exp"}},
        })
        eng = ImpactEngine(w)
        ver = eng.evaluate("разрубить", "меч", "щит")
        self.assertEqual(ver.status, "failure")
        self.assertEqual(ver.reason_code, "force_lt_resistance")
        self.assertEqual(ver.effect, 0)

    def test_no_rule_not_applicable(self):
        eng = ImpactEngine(impact_world())
        ver = eng.evaluate("толкнуть", "дождь", "пожар")  # нет такого правила
        self.assertEqual(ver.status, "not_applicable")
        self.assertEqual(ver.reason_code, "no_impact_spec")

    def test_missing_force_unknown(self):
        w = impact_world(entities={
            "дождь": {},                                  # нет force
            "пожар": {"resistance": {"label": "слабый", "source": "exp"}},
        })
        eng = ImpactEngine(w)
        ver = eng.evaluate("гасить", "дождь", "пожар")
        self.assertEqual(ver.status, "unknown")
        self.assertEqual(ver.reason_code, "missing_force")

    def test_missing_resistance_unknown(self):
        w = impact_world(entities={
            "дождь": {"force": {"label": "сильный", "source": "exp"}},
            "пожар": {},                                  # нет resistance
        })
        eng = ImpactEngine(w)
        ver = eng.evaluate("гасить", "дождь", "пожар")
        self.assertEqual(ver.status, "unknown")
        self.assertEqual(ver.reason_code, "missing_resistance")

    def test_ordinal_rank_from_data(self):
        # «сильный» должен разрешиться в 3 ТОЛЬКО по шкале из данных,
        # а не зашитыми числами в коде. Изменим шкалу — изменится и ответ.
        eng = ImpactEngine(impact_world())
        ver = eng.evaluate("гасить", "дождь", "пожар")
        self.assertEqual(ver.capacity, 3.0)      # сильный=3
        self.assertEqual(ver.resistance, 1.0)    # слабый=1

    def test_behavior_in_data_no_code_change(self):
        # ГЛАВНЫЙ тест босса: поменяли данные (слабый дождь) — ответ изменился
        # БЕЗ правки кода движка.
        w = impact_world(entities={
            "дождь": {"force": {"label": "слабый", "source": "exp"}},
            "пожар": {"resistance": {"label": "сильный", "source": "exp"}},
        })
        eng = ImpactEngine(w)
        ver = eng.evaluate("гасить", "дождь", "пожар")
        self.assertEqual(ver.status, "failure")
        # тот же движок, другая шкала -> код не меняли, поведение из данных


class HysteresisContract(unittest.TestCase):
    """Гистерезис: память состояния против дребезга (замысел владельца)."""

    def test_turns_on_at_hi_holds_until_lo(self):
        trig = HysteresisTrigger(hi=90, lo=55)
        curve = [40, 70, 91, 95, 95, 80, 60, 54, 40]  # греется, потом остывает
        active = [trig.feed(t) for t in curve]
        self.assertEqual(active, [False, False, True, True, True,
                                  True, True, False, False])
        # 91 -> ВКЛ; держится при 80 и 60 (между lo и hi); 54 -> ВЫКЛ

    def test_wobble_does_not_flap(self):
        # дребезг вокруг порога: без гистерезиса флажок мигал бы на каждом
        # спаде ниже hi; с гистерезисом он вкл один раз и держится.
        trig = HysteresisTrigger(hi=60, lo=20)
        states = []
        # качаемся 60 <-> 50, никогда не уходя ниже lo
        for v in [50, 70, 50, 70, 50, 70, 50, 50, 50]:
            states.append(trig.feed(v))
        self.assertEqual(states, [False, True, True, True, True,
                                  True, True, True, True])
        self.assertLessEqual(sum(1 for i in range(1, len(states))
                                 if states[i] != states[i-1]), 1)

    def test_server_thermal_protection(self):
        """Рассказ владельца: вентилятор вырубился, процессор ушёл в защиту,
        потом включился САМ, когда температура понизилась."""
        trig = HysteresisTrigger(hi=90, lo=55)
        temp = 40
        state = "норма"
        events = []
        for t in range(60):
            temp = min(95, temp + 3) if t < 25 else max(40, temp - 3)
            active = trig.feed(temp)
            if active and state == "норма":
                state = "ЗАЩИТА"
                events.append(("on", temp))
            elif not active and state == "ЗАЩИТА":
                state = "норма"
                events.append(("off", temp))
        self.assertEqual(events[0][0], "on")
        self.assertEqual(events[-1][0], "off")
        # включился при перегреве (>=90), сам вышел при падении температуры (<=55)
        self.assertGreaterEqual(events[0][1], 90)
        self.assertLessEqual(events[-1][1], 55)
        # защита НЕ выключалась при падении с 95 до ~55 (гистерезис)
        self.assertEqual(len(events), 2)


if __name__ == "__main__":
    unittest.main()