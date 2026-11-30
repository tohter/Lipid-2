#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""СВЕТОФОР и ПРАВИЛА: сценарий без relations.

Автомобиль подъехал к перекрёстку и остановился на красный сигнал
светофора. Почему он остановился?

Проверяем: (1) анафору «он» -> автомобиль (движок связывает героя через
focus), (2) движок работает без relations (нет пары анимированный+анимированный),
(3) ящик правил (keybox на светофоре) активируется и читает атрибут-цвет,
(4) атрибут «красный» ловится понималкой, (5) ответ объясняет причину из
данных ящика правил, а не хардкода.
"""
import random
import unittest

import simulate

STORY = ("Автомобиль подъехал к перекрёстку и остановился на красный сигнал "
         "светофора.")


class TestTrafficLightRules(unittest.TestCase):
    def _ask(self, question):
        random.seed(7)
        return simulate.ask(STORY + " " + question)

    def test_anaphora_on_resolves_to_avtomobil(self):
        """«он» в вопросе связывается с автомобилем (focus = 6101)."""
        r = self._ask("Почему он остановился?")
        self.assertEqual(r["answer_status"], "explained")
        self.assertEqual(r["thought"]["focus_id"], 6101)
        # ответ объясняет про красный сигнал светофора, а не про злость
        self.assertIn("красный", r["answer"])
        self.assertIn("светофор", r["answer"])
        self.assertIn("ехать нельзя", r["answer"])

    def test_rules_flag_not_relations(self):
        """Нет пары анимированный+анимированный -> флаг rules, не relations."""
        r = self._ask("Почему он остановился?")
        self.assertNotIn("relations", r["thought"]["flags"])
        self.assertIn("rules", r["thought"]["flags"])

    def test_attribute_red_captured_in_event(self):
        """«красный» ловится как атрибут события (id 6103)."""
        r = self._ask("Почему он остановился?")
        stop = [ev for ev in r["events"]
                if ev["action"] and ev.get("attribute")]
        self.assertTrue(stop, "нет события с атрибутом")
        self.assertTrue(any(ev["attribute"] == 6103 for ev in stop))

    def test_rules_box_reads_rule_from_data(self):
        """Ответ использует текст правила из ящика (данные), не хардкод."""
        r = self._ask("Почему он остановился?")
        self.assertIn("на красный сигнал ехать нельзя", r["answer"])

    def test_relate_data_present(self):
        """«приближаться» связано с подъехать/подойти/встать (не синоним)."""
        _, handler, _g = simulate._build_engine()
        relate = handler.entities.get("приближаться", {}).get("relate", [])
        self.assertEqual(sorted(relate),
                         sorted(["подъехать", "подойти", "встать"]))

    def test_car_synonyms_in_data(self):
        """Синонимы автомобиля в базе — с тегами категории/рода."""
        _, handler, _g = simulate._build_engine()
        syn = handler.entities.get("автомобиль", {}).get("synonyms", [])
        self.assertEqual(sorted(syn), sorted(
            ["машина", "колымага[slang]", "Шайтан-арба[slang][[fem]]",
             "бибика[childish][[fem]]"]))
        # говорилка снимает теги и читает род из [[...]]
        from lang.ru.speak_answer import _split_tags
        self.assertEqual(_split_tags("бибика[childish][[fem]]")[0], "бибика")
        self.assertEqual(_split_tags("бибика[childish][[fem]]")[1],
                         {"cat": "childish", "gender": "fem"})

    def test_actuation_of_rules_box_via_keybox(self):
        """Ящик правил (9600) активировался и сработал на «красный»."""
        r = self._ask("Почему он остановился?")
        matched = r["thought"].get("matched_synapses", [])
        box_rule = [m for m in matched if m.get("box_id") == 9600]
        self.assertTrue(box_rule, "правила не сработали")
        self.assertEqual(box_rule[0]["after"], 1)

    def test_anaphora_explicit_resolution(self):
        """Местоимение «он» резолвится явно через resolve_anaphora (языковой
        слой), а не через фолбэк по первому анимированному субъекту."""
        from lang.ru.understand import resolve_anaphora
        ctx, _handler, _g = simulate._build_engine()
        ev = [{"subject": 6101, "action": 3161, "about": 6102,
               "recipient": 0, "obj": 0}]
        aid, ok = resolve_anaphora("Почему он остановился?", ev,
                                   ctx.animated, ctx.label)
        self.assertTrue(ok)
        self.assertEqual(aid, 6101)

    def test_anaphora_ambiguous_is_honest_refusal(self):
        """Два участника одного действия одного рода -> «он» неоднозначен,
        честный отказ, без угадывания («ложная связь хуже отсутствующей»)."""
        story = ("Барсук остановился. Ёж остановился. Почему он остановился?")
        random.seed(3)
        r = simulate.ask(story)
        self.assertEqual(r["answer_status"], "no_event")
        self.assertEqual(r["thought"]["focus_id"], 0)
        self.assertIn("он/она/оно", r["answer"])

    def test_anaphora_car_resolves_focus(self):
        """Анафора «он» -> автомобиль (6101), flags rules, объяснение причины."""
        random.seed(7)
        r = self._ask("Почему он остановился?")
        self.assertEqual(r["thought"]["focus_id"], 6101)
        self.assertIn("rules", r["thought"]["flags"])
        self.assertIn("красный", r["answer"])

    def test_relate_resolves_near_action(self):
        """resolve_action_relate: глагол из relate списка -> действие-владелец;
        прямое действие возвращается как есть; неизвестное -> None."""
        from lang.ru.understand import resolve_action_relate
        ctx, _h, _g = simulate._build_engine()
        relate = ctx.ctx()["relate"]
        # прямое действие -> само себя
        self.assertEqual(resolve_action_relate("подъехать", relate, ctx.eid),
                         "подъехать")
        # глагол, который есть ТОЛЬКО в relate списке действия (не прямое действие)
        # -> действие-владелец. Добавляем искусственный relate-таргет для проверки.
        fake_relate = dict(relate)
        fake_relate["ехать"] = ["подъехать", "прибыть_на_место"]
        r = resolve_action_relate("прибыть_на_место", fake_relate, ctx.eid)
        self.assertEqual(r, "ехать")
        # незнакомый глагол -> None (честно)
        self.assertIsNone(resolve_action_relate("телепортироваться", relate,
                                                ctx.eid))

    def test_relate_known_in_ctx(self):
        """relate виден в языковом слое (данные), движок не расходует."""
        ctx, _h, _g = simulate._build_engine()
        relate = ctx.ctx()["relate"]
        self.assertEqual(sorted(relate.get("приближаться", [])),
                         sorted(["подъехать", "подойти", "встать"]))
    def test_deep_search_whats_going_on_without_lightword(self):
        """Глубокий поиск: разговорная форма БЕЗ слова «светофор».
        «остановился на красный» — две цепочки (субъект->parent->transport->
        relate->rules И атрибут->attribute_of->светофор->key_box->rules)
        встречаются на одном ящике; ответ сам вычисляет «сигнал светофора»."""
        random.seed(1)
        story = ("Автомобиль подъехал к перекрёстку и остановился на красный.")
        r = simulate.ask(story + " Почему он остановился?")
        self.assertEqual(r["answer_status"], "explained")
        self.assertIn("светофор", r["answer"])   # коряво, но данные из базы
        self.assertIn("красный", r["answer"])

    def test_deep_search_parent_and_relate_in_data(self):
        """Для глубокого поиска: автомобиль parent -> транспортное средство,
        транспортное средство relate -> ПДД, красный relate -> ПДД
        (красный — просто цвет, связь с правилами отдельным знанием, а не
        жёстким attribute_of на светофор)."""
        ctx, handler, _g = simulate._build_engine()
        ents = handler.entities
        self.assertEqual(ents["автомобиль"].get("parent"), "транспортное средство")
        self.assertEqual(ents["транспортное средство"].get("relate"), ["ПДД"])
        # связь «красный» с правилами — через relate, а не attribute_of:
        # знание должно быть обычным смыслом слова, а не прибитым к светофору.
        self.assertIn("ПДД", ents["красный"].get("relate", []))
        self.assertEqual(ents["светофор"].get("key_box"), "ПДД")

    def test_whats_going_on_chain_meeting(self):
        """whats_going_on: две цепочки встречаются на ящике правил (9600)."""
        from lang.ru.understand import whats_going_on
        ctx, _h, _g = simulate._build_engine()
        box_id = whats_going_on(6101, 6103, ctx)
        self.assertEqual(box_id, 9600)
        # без подтверждения атрибута -> None (честно)
        self.assertIsNone(whats_going_on(6101, 0, ctx))


if __name__ == "__main__":
    unittest.main()