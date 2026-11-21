"""Контракт теневого слоя СИНАПТИЧЕСКИХ дуг (подход босса, решение владельца).

Секрет как посредник: «рассказать/доверить секрет» -> доверие ВВЕРХ
(возбуждающий синапс), «разболтать/раскрыть секрет» -> доверие ВНИЗ
(подавляющий синапс). Дуги живут в ОТДЕЛЬНОЙ таблице данных
data/social/synapses.csv, НЕ в карточках сущностей и НЕ в карточках глаголов.
Знак задаёт сам синапс, а не слово и не объект.

Ключевое свойство — ТЕНЕВОЙ режим (план босса): слой ЧИТАЕТ события и дуги,
но НЕ меняет состояние мира и НЕ меняет основной ответ соц-цепочки. Он лишь
возвращает запись shadow=True с дельтами. Это защищает запертые тесты «почему».

Ядро (парсер, схемы, граф, core.morph) не трогается. Данные — источник, код —
только тонкая прослойка. Нет данных о дуге/классе — честный отказ (нет выдумки).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brain import synapses


def _chain(expect=True, public=True, secret=True):
    """Состояние цепочки, которое социальный слой собрал бы для рассказа."""
    return {
        "secret_hit": secret,
        "expectation": expect,
        "betray_public": public,
    }


class TestSynapseRegistry(unittest.TestCase):
    # ── данные, не код ──────────────────────────────────────────
    def test_variable_registry_is_closed(self):
        """Реестр переменных закрыт: доверие, близость, ожидание. Эмоции —
        в emotions.py, в синапсы не входят."""
        registry = synapses.registry_variables()
        self.assertIn("trust", registry)
        self.assertIn("closeness", registry)
        self.assertIn("expectation", registry)
        self.assertNotIn("anger", registry)
        self.assertNotIn("fear", registry)

    def test_synapses_from_data(self):
        """Дуги читаются из отдельной таблицы данных, не из карточек."""
        all_s = synapses.all_synapses()
        ids = [s.synapse_id for s in all_s]
        self.assertIn("social.trust_up.confide_own_secret", ids)
        self.assertIn("social.trust_down.disclose_other_secret", ids)

    def test_active_only_trigger(self):
        """Срабатывают только активные дуги."""
        self.assertTrue(all(s.status == "active"
                            for s in synapses.active_synapses()))

    # ── классы действия из лексикона ────────────────────────────
    def test_lemma_classes_from_data(self):
        """Классы действия лемм читаются из данных (trust_act/betrayal_act)."""
        self.assertIn("trust_act", synapses.classes_of_lemma("доверить"))
        self.assertIn("betrayal_act", synapses.classes_of_lemma("разболтать"))
        self.assertIn("aggression_act", synapses.classes_of_lemma("съесть"))


class TestSynapseShadow(unittest.TestCase):
    # ── знак задаёт синапс, не слово ────────────────────────────
    def test_trust_up_scope_and_delta(self):
        """Возбуждающая дуга: доверить секрет -> доверие агента к получателю
        ВВЕРХ (+1)."""
        res = synapses.evaluate_shadow({}, "кошка", "доверить",
                                       _chain(expect=False))
        self.assertEqual(len(res), 1)
        r = res[0]
        self.assertEqual(r["effect_variable"], "trust")
        self.assertEqual(r["effect_scope"], "agent_to_recipient")
        self.assertEqual(r["delta"], "+1")
        self.assertTrue(r["shadow"])

    def test_trust_down_scope_and_delta(self):
        """Подавляющая дуга: разболтать секрет -> доверие ВЛАДЕЛЬЦА к агенту
        ВНИЗ (-2)."""
        res = synapses.evaluate_shadow({}, "канарейка", "разболтать", _chain())
        self.assertEqual(len(res), 1)
        r = res[0]
        self.assertEqual(r["effect_variable"], "trust")
        self.assertEqual(r["effect_scope"], "owner_to_agent")
        self.assertEqual(r["delta"], "-2")
        self.assertTrue(r["shadow"])

    def test_aggression_is_not_trust_synapse(self):
        """Финальное агрессивное действие (съесть) НЕ активирует дугу доверия:
        это следствие разглашения, а не сам акт."""
        res = synapses.evaluate_shadow({}, "кошка", "съесть", _chain())
        self.assertEqual(res, [])

    # ── теневой режим ничего не меняет ──────────────────────────
    def test_shadow_does_not_mutate_world(self):
        """Теневой режим НЕ пишет в мир: world остаётся без изменений."""
        world = {"events": []}
        before = repr(world)
        synapses.evaluate_shadow(world, "кошка", "разболтать", _chain())
        self.assertEqual(repr(world), before)

    # ── честность: пустые/неизвестные данные ────────────────────
    def test_unknown_lemma_no_synapse(self):
        """Лемма без класса в данных — нет дуги (нет выдумки)."""
        res = synapses.evaluate_shadow({}, "кошка", "несуществующий", _chain())
        self.assertEqual(res, [])


if __name__ == "__main__":
    unittest.main()