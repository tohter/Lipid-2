#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_trace_stand.py — стендовый ЖУРНАЛ работы современного движка.

Проверяет (без вопроса, чистая симуляция рассказа):
  1. Журнал не пуст и содержит пошаговую МАТЕМАТИКУ сработавших синапсов:
     близость «жила» set 50, «играла» incr 50, «поделилась» incr 50;
     доверие «поделилась» incr 160, «разболтала» decr 255.
  2. В файле есть разделы: ЖУРНАЛ, ПЕРЕМЕННЫЕ ПЕРСОНАЖЕЙ, ЗНАНИЯ,
     ОЖИДАНИЯ, ЯЩИКИ, ДИНАМИЧЕСКИЕ СВЯЗИ.
  3. Итоговые переменные: кошка good=60, bad=230 (агрессия); знание о
     предательстве + ожидание неразглашения.
  4. --emit-json пишет числовой thought движка.
"""
import os
import sys
import json
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import trace_stand

STORY = ('Кошка дружно жила с канарейкой и весело с ней играла. '
         'Кошка поделилась секретом с канарейкой, просила никому не '
         'рассказывать. Однажды кошка увидела, как канарейка разболтала '
         'её секрет на всю улицу. Кошка разозлилась и сожрала канарейку.')


class TestTraceStand(unittest.TestCase):
    def test_journal_shows_math(self):
        """Пошаговая математика синапсов видна в журнале."""
        res = trace_stand.run_stand(STORY, out_path=tempfile.mktemp(suffix=".txt"))
        matched = res["thought"].get("matched_synapses", [])
        # близость: «жила» set 50, «играла» incr 50, «поделилась» incr 50
        closes = [m for m in matched if m["box_id"] == 9001]
        self.assertEqual(closes[0]["command"], "set")
        self.assertEqual(closes[0]["weight"], 50)
        self.assertEqual(closes[0]["after"], 50)
        self.assertEqual([m["command"] for m in closes],
                         ["set", "incr", "incr"])
        self.assertEqual([m["after"] for m in closes], [50, 100, 150])
        # доверие: «поделилась» incr 160, «разболтала» decr 255
        trust = [m for m in matched if m["box_id"] == 9005]
        self.assertEqual(trust[0]["command"], "incr")
        self.assertEqual(trust[0]["weight"], 160)
        self.assertEqual(trust[-1]["command"], "decr")
        self.assertEqual(trust[-1]["weight"], 255)
        self.assertEqual(trust[-1]["after"], 0)
        # итог близости 150
        bs = next(s for s in res["thought"]["box_states"]
                  if s["box_id"] == 9001)
        self.assertEqual(bs["value"], 150)
        self.assertEqual(bs["scope"], {"owner": 1001, "other": 1002})
        # перспектива авто-определена из рассказа
        self.assertEqual((res["focus"], res["target"]), (1001, 1002))

    def test_file_has_all_sections(self):
        tmp = tempfile.mktemp(suffix=".txt")
        trace_stand.run_stand(STORY, out_path=tmp)
        with open(tmp, encoding="utf-8") as f:
            content = f.read()
        for marker in ("ЖУРНАЛ", "ПЕРЕМЕННЫЕ ПЕРСОНАЖЕЙ", "ЗНАНИЯ",
                       "ОЖИДАНИЯ", "ЯЩИКИ", "ДИНАМИЧЕСКИЕ СВЯЗИ",
                       "ШАГ #0", "ШАГ #6"):
            self.assertIn(marker, content, f"нет раздела {marker}")
        # в файле есть и заготовки-команды и итог
        self.assertIn("близость(9001): set 50", content)
        self.assertIn("близость(9001): incr 50", content)
        self.assertIn("доверие(9005): incr 160", content)
        self.assertIn("доверие(9005): decr 255", content)

    def test_final_variables_knowledge_expectation(self):
        """Итоговые переменные: кошка bad=230 агрессия, знание предательства,
        ожидание неразглашения."""
        res = trace_stand.run_stand(STORY, out_path=tempfile.mktemp(suffix=".txt"))
        th = res["thought"]
        cat = next(e for e in th["emotions"] if e["entity"] == 1001)
        self.assertEqual((cat["good"], cat["bad"]), (60, 230))
        # знание предательства
        self.assertIn(9501, [k["content"] for k in th["knowledge"][1001]])
        # ожидание неразглашения у кошки по секрету
        self.assertEqual(th["expectations"], {(1001, 4201): True})

    def test_emit_json(self):
        tmp = tempfile.mktemp(suffix=".txt")
        res = trace_stand.run_stand(STORY, out_path=tmp, emit_json=True)
        self.assertTrue(res["out_json"])
        with open(res["out_json"], encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn("journal", data)
        self.assertIn("knowledge", data)
        self.assertIn("expectations", data)
        self.assertIn("emotions", data)
        self.assertIn("box_states", data)
        self.assertIn("matched_synapses", data)
        self.assertIn("dynamic_synapses", data)
        os.unlink(res["out_json"])


if __name__ == "__main__":
    unittest.main()