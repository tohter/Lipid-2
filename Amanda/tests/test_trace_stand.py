#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_trace_stand.py — стендовый отладочный движок: контракты.

Проверяет:
  1. Трасса не пуста и содержит ключевые точки: вход, триггер, поле,
     условие, синапс, споткнулся, итог.
  2. TRACE=True НЕ меняет поведение движка: report и lines идентичны
     TRACE=False (стенд только наблюдает).
  3. Стенд пишет файл трассы; фильтр --only оставляет только нужные уровни.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tempfile
from engine.compiler import compile_file
from engine.active import ActiveEngine
from lang.ru.understand import understand
import simulate
import trace_stand

STORY = ('Кошка дружно жила с канарейкой. Кошка весело играла с канарейкой. '
         'Кошка поделилась с канарейкой секретом. Кошка попросила канарейку '
         'не рассказывать секрет. Канарейка рассказала секрет на всю улицу. '
         'Кошка разозлилась и съела канарейку.')


def _engine(trace):
    tmp = tempfile.mktemp(suffix=".amnda")
    try:
        compile_file(simulate.DATA, tmp)
        return ActiveEngine.from_file(tmp, trace=trace)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def test_trace_nonempty_and_markers():
    eng = _engine(trace=True)
    events = understand(STORY, simulate._ctx(eng))
    eng.feed(events)
    assert eng.trace, "трасса пуста"
    text = "\n".join(eng.trace)
    for marker in ("[вход]", "[триггер]", "[поле]", "[условие]",
                   "[синапс]", "[споткнулся]", "[итог]"):
        assert marker in text, f"нет точки {marker}"
    print("OK трасса содержит все точки:", len(eng.trace), "строк")


def test_trace_does_not_change_behavior():
    # TRACE=False
    eng_off = _engine(trace=False)
    ev_off = understand(STORY, simulate._ctx(eng_off))
    eng_off.feed(ev_off)
    # TRACE=True
    eng_on = _engine(trace=True)
    ev_on = understand(STORY, simulate._ctx(eng_on))
    eng_on.feed(ev_on)
    # поведение идентично
    assert eng_off.lines == eng_on.lines, "lines различаются!"
    ro, rn = eng_off.report(), eng_on.report()
    assert ro["mood"] == rn["mood"], "mood различается"
    assert ro["closeness"] == rn["closeness"], "closeness различается"
    assert ro["trust"] == rn["trust"], "trust различается"
    assert ro["ticks"] == rn["ticks"], "ticks различаются"
    # трасса при TRACE=False пуста
    assert eng_off.trace == [], "TRACE=False дал трассы"
    assert len(eng_on.trace) > 0, "TRACE=True не дал трассы"
    print("OK TRACE не меняет поведение; TRACE=False трасса пуста")


def test_stand_writes_file_and_filter():
    tmp = tempfile.mktemp(suffix=".txt")
    try:
        res = trace_stand.run_stand(STORY + " Почему кошка сожрала канарейку?",
                                    out_path=tmp)
        assert os.path.exists(tmp), "файл трассы не создан"
        content = open(tmp, encoding="utf-8").read()
        assert "СТЕНДОВЫЙ ДВИЖОК" in content
        assert "СИНАПС" in content.upper() or "[синапс]" in content
        assert res["trace_count"] > 0
        # фильтр: только синапс и споткнулся
        res2 = trace_stand.run_stand(STORY, only=["синапс", "споткнулся"],
                                     out_path=tmp + "2")
        for line in res2["trace"]:
            if line.startswith("["):
                lvl = line[1:line.index("]")]
                assert lvl in ("синапс", "споткнулся"), f"фильтр пропустил {lvl}"
        assert 0 < res2["trace_count"] < res["trace_count"]
        print(f"OK стенд пишет файл ({res['trace_count']} строк), "
              f"фильтр работает ({res2['trace_count']} строк)")
    finally:
        for p in (tmp, tmp + "2"):
            try:
                os.unlink(p)
            except OSError:
                pass


def main():
    test_trace_nonempty_and_markers()
    test_trace_does_not_change_behavior()
    test_stand_writes_file_and_filter()
    print("ИТОГ: ВСЁ ОК ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
