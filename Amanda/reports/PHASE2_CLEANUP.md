# Задание 5, фаза 2 — чистка проекта

Ветка `task5-phase2-cleanup`.

**Решение Виктора (уточнение к заданию):** мёртвое **удаляется**, а не
складывается в архив. Архив «на всякий случай» — это та же свалка, только
переименованная. Чистимся по-настоящему: `reports/` и `New_Task/` держим
только под текущую задачу.

## Критерии выхода

| критерий | было | стало |
|---|---|---|
| размер без `.git`/`Wiki`/баз | 30 МБ | **4,5 МБ** |
| файлов под git | 231 | **209** |
| `tests/golden/before.json` | `fa670887…` | не изменился |
| полный прогон | 603 passed / 6 skipped / 7 deselected | **то же** |
| хэши K | 39 файлов | **33 файла, все совпали** (6 мёртвых `lang/ru/*` удалены) |
| хардкод | 16 | **12** |

```
$ ../.venv/bin/python tools/check_k.py --check tests/heldout/K_HASHES.txt
класс K: все 33 файлов совпали побайтно
$ ../.venv/bin/python tools/check_imports.py
все обязательные импорты разрешаются: OK
$ ../.venv/bin/python tools/audit_hardcode.py
ИТОГО находок: 12
$ ../.venv/bin/python tools/run_tests.py --tier full
603 passed, 6 skipped, 7 deselected in 138.80s
```

## Что удалено

### Мёртвые модули (проверено: 0 импортов, 0 строковых обращений)

`lang/codec.py`, `lang/ru/{ability,parser,pronouns,speaker,text,why}.py` —
45 КБ. Проверка перед удалением:

```
$ for m in codec ability parser pronouns speaker text why; do
    grep -rnE "(from|import)[ ]+.*\b$m\b" --include=*.py . \
      | grep -v __pycache__ | grep -v "^./lang/"
  done
(пусто по каждому)
```

Это и было противоречие фазы 1: таблица A10 велила их унести, а манифест K
держал на них хэши. В прошлый заход я откатил перенос, чтобы не подгонять
манифест. Теперь удалены, `K_HASHES.txt` пересобран штатным
`check_k.py --save` → 33 хэша.

### Записи-призраки в реестре хардкода

Три записи `_ALLOWED` в `tests/test_no_hardcode.py` указывали на
`teachers/teacher1.py`, которого нет. Удалены вместе с докстрингом про него.
Живых находок это не трогает: 12 остались прежними, все из живых файлов.

### Устаревшие отчёты и задания

- 14 отчётов заданий 1–3 (`HIERARCHY_*`, `HYGIENE_*`, `PILOT_REPORT`,
  `QUARANTINE_*`, `LIBRARIES_DECISION`, `HEARST_MODULE`,
  `TEACHER_MODULES_INVENTORY`) — 240 КБ;
- `INVENTORY.md` (фаза 0 отработала), `PILOT_PHASE46/47_REPORT.md` (задание 4
  закрыто), `k_hashes_before/after.txt` (разовая сверка);
- 9 старых выборок `candidates_sample_*`, `parents_sample.md`;
- `docs/tasks/Task{2,3,4}/` — задания закрыты; `docs/history/` — история
  заданий 3–4 больше не нужна;
- `reports/archive/TASK_LOG_2025-11_2026-12.md` — история журнала до задания 4.

В `reports/` остались 4 файла, в `docs/tasks/` — только `Task5/`.

### Одноразовые пробы и инструменты

`probes/` (10 файлов), `consult/` (4), `box/`, `speak_stand.py`,
`teachers/teacher1.py`, `tools/{bench_scale,bench_store,shadow_teacher,
wiki_query_bench,ask_probe,train_probe}.py`, `New_Task/` narратив
(`narrative_*`, `run_narrative.py`, `lirika.questions`).

`tools/train_probe.py` и `ask_probe.py` тоже удалены: держались только на
строке в памяти, живых импортов нет.

### Дубли эталонных наборов

`New_Task/Task2/hearst_cases.json`, `New_Task/Task3/sleep_gold.json` —
md5 совпадали с `tests/heldout/` побайтно. Оставлены в `tests/heldout/`;
`test_sleep_gold.py` получил fallback на `docs/tasks/Task3/sleep_gold.json`
(путь на случай, если материал вернут).

### Генерируемое (класс G)

`data/corpus/` 12 МБ, `data/pilot*.sqlite` 29 МБ,
`data/pilot*_done.jsonl` 11 МБ, 130 `.pyc`, `.pytest_cache`,
`data/traces/trace_20261201_104932.txt`. Команды воспроизведения:
`tools/wiki_corpus.py`, `tools/run_pilot.py --reset`. `.gitignore`
дополнен `.pytest_cache/`.

### Архивная обвязка

Вместе с удалением `archive/` убрано из кода: `_ARCHIVE` в
`tools/audit_hardcode.py`, `archive`/`tests/archive` из `norecursedirs`
(`pytest.ini`) и из обхода `tools/affected_tests.py`. Мёртвый код об архиве —
тоже мусор.

## Что осталось осознанно

- `New_Task/lirika.txt` — читают 5 инструментов (`profile_teacher.py:122`,
  `check_candidate_integrity.py:57`, `run_sleep_corpus.py:79`,
  `hygiene_indicators.py:66`, `run_parents_gold.py:41`). Это не задание,
  а рабочий материал стенда.
- `reports/candidates_sample_reserve2.csv` — ждёт разметки Виктора.
- `reports/WIKIPEDIA_LICENSE.md` — лицензия дампа, хранится постоянно.

## Время полного прогона

Первый прогон после чистки — 138,8 с, повторный — 140,6 с. Раньше было 67 с;
разница от того, что удалённые `data/corpus/` и пики `__pycache__` не кэшируют
работу wiki-тестов. Постоянное время стабильно; если важно вернуть 67 с —
`data/corpus/` воспроизводится `tools/wiki_corpus.py`.
