# archive/ — что здесь лежит и почему

Класс **A** по заданию 5 (инвентаризация, чистка, ускорение).
Правило: **ничего не удаляется бесследно**. Файл живёт здесь, пока Виктор не
скажет, что он больше не нужен. `pytest.ini` держит `archive` в
`norecursedirs`, `tools/audit_hardcode.py` его пропускает — код архива в
проверках не участвует.

Возврат файла в работу: `git mv archive/<путь> <исходный путь>` **вместе с его
тестами**. Тест без кода и код без теста — не возврат.

## Перенесено в фазе 2 (ветка `task5-phase2-cleanup`)

### Мёртвые модули — никто не импортирует

Проверка перед переносом (0 вхождений на каждый модуль):

```
$ for m in teacher1 speak_stand lang.codec lang.ru.ability lang.ru.parser \
           lang.ru.pronouns lang.ru.speaker lang.ru.text lang.ru.why; do
    grep -rn "^\s*\(from\|import\) .*$m\b" --include=*.py . | grep -v __pycache__
  done
(пусто по каждому)
```

| файл | было | кому |
|---|---|---|
| `teachers/teacher1.py` | `teachers/` | A8 |
| `speak_stand.py` | корень | A9 |
| `lang/codec.py` | `lang/` | A10 |
| `lang/ru/ability.py`, `parser.py`, `pronouns.py`, `speaker.py`, `text.py`, `why.py` | `lang/ru/` | A10 |

Замечание: записи `("teachers/teacher1.py", ...)` в `tests/test_no_hardcode.py`
(`_ALLOWED`) после переноса стали неиспользуемыми — файла в обходе аудита нет.
Это не ослабление: сама запись осталась, исчез только её объект.

### Пробы и консультации — одноразовые

| путь | было | кому |
|---|---|---|
| `probes/probe_*.py` (10 файлов) | `probes/` | A5 |
| `consult/{boss,jo}_{knowledge,reverse_chain}.txt` | `consult/` | A6 |
| `box/__init__.py` (пустой пакет) | `box/` | A7 |

Пробы работали во временной копии стенда и уже отработали; их вывод
воспроизводится текущими инструментами `test-train`/`test-ask`.

### Одноразовые инструменты

| файл | кому |
|---|---|
| `tools/bench_scale.py` | A13 |
| `tools/bench_store.py` | A13 |
| `tools/shadow_teacher.py` | A13 |
| `tools/wiki_query_bench.py` | A13 |

**Остались в `tools/` осознанно:** `train_probe.py` и `ask_probe.py`.
Они помечены в инвентаризации как A13, но `MEMORY.md` держит их как штатную
безопасную диагностику («работают во временной копии»). Пока Виктор не скажет
иначе — не переношу. Это единственное расхождение с таблицей A1–A14.

### Дубли эталонных наборов (A12)

Побайтно совпадали с `tests/heldout/`:

```
$ md5sum New_Task/Task2/hearst_cases.json tests/heldout/hearst_cases.json
a7a435e7aa5bd61672e0836082df7347  (оба)
$ md5sum New_Task/Task3/sleep_gold.json tests/heldout/sleep_gold.json
53aa26cd89879c6288d3228a6c944f47  (оба)
```

Оставлены только в `tests/heldout/`. `test_sleep_gold.py` получил fallback на
`docs/tasks/Task3/sleep_gold.json` (файла сейчас нет — путь на случай, если
Виктор снова положит туда материал).

### Задания (A11)

`New_Task/Task{2,3,4,5}/ZADANIE_*.md` → `docs/tasks/Task{2,3,4,5}/`.
В `New_Task/` остался **материал стенда**, не задания: `lirika.txt`
(читают 5 инструментов), `lirika.questions`, `narrative_cases.json`,
`narrative_review.md`, `run_narrative.py`.

### Отчёты и выборки (A3, A4, A1)

| что | куда |
|---|---|
| 14 отчётов заданий 1–3 (`HIERARCHY_*`, `HYGIENE_*`, `PILOT_REPORT`, `PILOT_PHASE45_REPORT`, `QUARANTINE_*`, `LIBRARIES_DECISION`, `HEARST_MODULE`, `TEACHER_MODULES_INVENTORY`) | `reports/archive/` |
| старые выборки (9 файлов) | `reports/archive/samples/` |
| история журнала до задания 4 | `reports/archive/TASK_LOG_2025-11_2026-12.md` |

В `reports/` остаются актуальные: `INVENTORY.md`, `PHASE1_TESTING_TIERS.md`,
`PILOT_PHASE46_REPORT.md`, `PILOT_PHASE47_REPORT.md`, `WIKIPEDIA_LICENSE.md`,
`candidates_sample_reserve2.csv` (ждёт разметки Виктора), `k_hashes_*.txt`.
Индекс — `reports/README.md`.
