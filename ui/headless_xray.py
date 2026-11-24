"""
ui/headless_xray.py — собрать настоящее окно, загрузить соц. рассказ кошки и
канарейки, задать вопрос и сохранить ВЫВОД КНОПКИ X-RAY в файл, без человека.

Повторяет последний эксперимент (Boxes + эмоции по тикам и ответ why) сквозь
настоящее GUI-окно, ровно как оно отвечало бы на экране: загрузка рассказа ->
вопрос «Почему кошка сожрала канарейку?» -> кнопка X-Ray показывает всю цепочку
рассуждений.

Запуск:  xvfb-run -a .venv/bin/python ui/headless_xray.py [ФАЙЛ_ВЫВОДА]
Выход 0 = всё хорошо. Вывод кнопки X-RAY пишется в файл (по умолчанию
XRAY_OUTPUT.txt в корне проекта) и дублируется в stdout.
"""
import os
import sys
import time

os.environ.setdefault("LIPID2_STATUS", "0")
# БЫСТРЫЙ режим: не поднимать настоящий SDR-кодировщик ради строки в шапке.
# Рассказ отвечает САМ из своего файла, ядро (SDR/Учитель) ему не нужно —
# поэтому вопрос кнопки X-RAY не требует sentence-transformers.
os.environ.setdefault("LIPID_HEADLESS_FAST", "1")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tkinter as tk                                      # noqa: E402

import ui.app_gui as gui_mod                               # noqa: E402
from ui.app_gui import Lipid2GUI                            # noqa: E402
from ui.headless import FakeBrain                           # noqa: E402

# Ручка подписи в шапке (как в ui/headless.py): FAST заменяет только её.
if os.environ.get("LIPID_HEADLESS_FAST") == "1":
    gui_mod.encoder_info = lambda: ("fake", True, "cfg-test")


def _pump(root, n):
    for _ in range(n):
        try:
            root.update()
        except tk.TclError:
            return
        time.sleep(0.02)


def collect_xray(output_path: str) -> str:
    """Загрузить окно, рассказать историю, получить текст кнопки X-RAY."""
    root = tk.Tk()
    app = Lipid2GUI(root, brain=FakeBrain())
    _pump(root, 10)

    # ── вкладка «Симулятор рассказа» ─────────────────────────
    app._show_tab("story")
    _pump(root, 6)

    stories = app.stories
    if not stories:
        msg = "на диске не найдено ни одного рассказа — кнопка X-RAY бесполезна"
        with open(output_path, "w", encoding="utf-8") as fh:
            fh.write(msg + "\n")
        return msg

    # Целевой рассказ — тот, чьи схемы умеют why_acted (кошка/канарейка).
    idx = next((i for i, s in enumerate(stories) if "why_acted" in s.handlers), 0)
    src = stories[idx]
    app.story_combo.current(idx)
    app.do_load_story()
    for _ in range(120):
        _pump(root, 4)
        if app.story_loaded:
            break
    if not app.story_loaded:
        msg = "рассказ не загрузился: " + app.story_state.cget("text")
        with open(output_path, "w", encoding="utf-8") as fh:
            fh.write(msg + "\n")
        return msg

    # ── вопрос ──────────────────────────────────────────────
    question = "Почему кошка сожрала канарейку?"
    app.story_entry.delete("1.0", "end")
    app.story_entry.insert("1.0", question)
    app.do_ask_story()
    # Ждать, пока в чат придёт ответ И кнопка X-Ray наполнится текстом.
    for _ in range(160):
        _pump(root, 3)
        if app.story_xray_text:
            break
    if not app.story_xray_text:
        chat = app.story_chat.get("1.0", "end")
        msg = ("ответа симулятора/рентгена не получено через окно.\n"
               "Чат:\n" + chat)
        with open(output_path, "w", encoding="utf-8") as fh:
            fh.write(msg + "\n")
        return msg

    xray = app.do_show_story_xray()
    header = (
        "═══════════════════════════════════════════════════════════\n"
        "  X-RAY — ВЫВОД КНОПКИ (headless, настоящее GUI-окно)\n"
        "  рассказ: " + src.title + "\n"
        "  вопрос: " + question + "\n"
        "═══════════════════════════════════════════════════════════\n"
    )
    body = header + xray + "\n"
    with open(output_path, "w", encoding="utf-8") as fh:
        fh.write(body)
    return body


def main(argv):
    out = argv[1] if len(argv) > 1 else os.path.join(ROOT, "XRAY_OUTPUT.txt")
    try:
        body = collect_xray(out)
    except Exception as exc:
        import traceback
        body = ("исключение: %s: %s\n" % (type(exc).__name__, exc)
                + traceback.format_exc())
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(body + "\n")
        print(body)
        return 1
    print(body)
    print("\n── Вывод кнопки X-RAY сохранён в:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))