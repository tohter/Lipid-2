#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Головной тест главного окна: форматирование отчёта (без дисплея).
Полноценный запуск Tk — под xvfb (см. `xvfb-run -a python ...`).
"""
import sys, os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "Amanda"))

import simulate
from ui import main_gui as mg


def test_fmt_report():
    """_fmt_report должен отобразить две линии на двух предложениях."""
    text = ("Кошка дружно жила с канарейкой и весело с ней играла. "
            "Кошка поделилась секретами проекта с канарейкой, "
            "просила никому не рассказывать.")
    r = simulate.run(text)
    out = mg._fmt_report(r)
    ok = True
    for marker in ("АКТИВИРОВАННЫЕ ЛИНИИ", "доверие", "relations",
                   "близость", "ожидание"):
        if marker not in out:
            print(f"  [FAIL] в отчёте нет «{marker}»")
            ok = False
    if r["closeness"].get("кошка~канарейка") != 100:
        print("  [FAIL] близость не 100:", r["closeness"])
        ok = False
    print("GUI ФОРМАТ ОТЧЁТА:", "OK ✓" if ok else "ЕСТЬ ПРОБЛЕМЫ ✗")
    return ok


if __name__ == "__main__":
    sys.exit(0 if test_fmt_report() else 1)