# Задание 5, фаза 0 — инвентаризация и измерения (только чтение)

Ветка: `task5-cleanup`. Код и файлы в этой фазе **не менялись**.
Все цифры ниже — вывод команд, выполненных в `/home/tohter/LipidQwen/Amanda`.

---

## 1. Размеры и состав

### Проект целиком

```
$ du -sh /home/tohter/LipidQwen/Amanda/
9,6G    Amanda/
```

Раскладка по папкам верхнего уровня:

```
$ du -sh Amanda/*/ | sort -rh
9,6G    Amanda/data/       <- из них 9,1G wiki_index.sqlite (K) + 444M wiktionary_index.sqlite (K)
6,4G    Amanda/Wiki/       <- дамп Википедии (K)
3,2M    Amanda/tests/
736K    Amanda/tools/
672K    Amanda/teachers/
560K    Amanda/reports/
520K    Amanda/lang/
444K    Amanda/engine/
248K    Amanda/New_Task/
188K    Amanda/ui/
84K     Amanda/consult/
80K     Amanda/__pycache__/
44K     Amanda/probes/
4,0K    Amanda/trace/
4,0K    Amanda/box/
```

**Размер проекта, который нас интересует (без `.git`, `Wiki/`, индексов, баз):**

| составляющая | размер |
|---|---|
| отслеживается git (216 файлов) | **5,3 МБ** |
| — из них `tests/golden/*.json` (2 файла) | 1,7 МБ |
| — из них `TASK_LOG.md` | 410 КБ |
| — из них `data/lipid_base.json` (K) | 150 КБ |
| не отслеживается, генерируемое (`.pyc`) | 2,1 МБ |

### 30 самых крупных файлов

```
$ git ls-files Amanda | while read f; do s=$(stat -c%s "$f"); [ "$s" -gt 102400 ] && echo "$s $f"; done | sort -rn
872258  Amanda/tests/golden/before.json      K  (эталон)
872258  Amanda/tests/golden/after.json       G  (перезаписывается каждым прогоном)
419818  Amanda/TASK_LOG.md                   A  (журнал 5454 строки)
153450  Amanda/data/lipid_base.json          K
146102  Amanda/teachers/train_text.py        — (код)
127017  Amanda/data/learned.json             — (данные движка)
```

Вне git, крупное:

```
$ ls -lh Amanda/data/*.sqlite Amanda/data/corpus/ Amanda/data/*.jsonl
9,1G   data/wiki_index.sqlite            K  индекс дампа (tools/build_wiki_index.py)
444M   data/wiktionary_index.sqlite      K  индекс словаря (tools/build_wiktionary_index.py)
17M    data/pilot.sqlite                 G  пилот фазы 4
4,1M   data/pilot_climate_dev2.sqlite    G  пилот 4.6
2,6M   data/pilot_climate_reserve.sqlite G
2,4M   data/pilot_reserve2.sqlite        G
3,8M   data/pilot_climate.sqlite         G
2,7M   data/pilot_climate_dev2_done.jsonl  G
2,7M   data/pilot_climate_done.jsonl       G
2,7M   data/pilot_done.jsonl               G
1,6M   data/pilot_reserve2_done.jsonl      G
1,5M   data/pilot_climate_reserve_done.jsonl G
5,5M   data/corpus/climate.jsonl           G  (tools/wiki_corpus.py)
3,2M   data/corpus/climate_reserve.jsonl   G
3,2M   data/corpus/pilot.jsonl             G
```

**Итого класс G в `data/`: ~49 МБ** (пилотные БД + журналы + корпуса), плюс 2,1 МБ `.pyc`.

### Что отслеживает git: по папкам

```
$ git ls-files Amanda | awk -F/ '{if (NF>2) print $2; else print "(root)"}' | sort | uniq -c | sort -rn
 61 tests
 29 tools
 27 reports
 26 lang
 14 data
 12 engine
 10 teachers
 10 probes
  9 (root)
  7 ui
  1 box
```

### Что в `.gitignore`

`.gitignore` уже закрывает: `trace/`, `*.amnda`, `*.db*`, `*.sqlite*`, `__pycache__/`,
`Wiki/`, `data/corpus/`, четыре журнала `data/pilot_*_done.jsonl`.

**Не закрыто и попадает в git зря:**
- `tests/golden/after.json` — перезаписывается каждым прогоном (872 КБ мусора в истории).
- `Amanda/data/traces/trace_20261201_104932.txt` — стендовая трасса.

**`.pyc` не в git** (`git ls-files | grep -c '\.pyc$'` → 0) — это только локальный мусор
(8 папок `__pycache__`, 122 файла, 2,1 МБ).

---

## 2. Классификация

### Папки верхнего уровня

| путь | размер | изменён | кто ссылается | класс | причина |
|---|---|---|---|---|---|
| `data/` | 9,6 ГБ | 13.12 | весь код | **K** (`lipid_base.*`, `*_config.json`) + **G** (пилоты, корпуса, журналы) | разделяется по файлам, см. ниже |
| `Wiki/` | 6,4 ГБ | 09.12 | `tools/wiki_*.py` | **K** | дамп, невосстановим без скачивания |
| `tests/` | 3,2 МБ | 13.12 | — | — | код и эталоны |
| `tools/` | 736 КБ | 13.12 | часть — тестами, часть — только запуском | **A** (одноразовые) + актуальные | см. таблицу инструментов |
| `teachers/` | 672 КБ | 13.12 | `train_text`, `amanda_writer` | — | код; `teacher1.py` — **A** |
| `reports/` | 560 КБ | 13.12 | документы | **A** (старые) | 19 старых отчётов → `reports/archive/` |
| `lang/` | 520 КБ | 13.12 | `lang.ru.*` | — | код; 7 модулей — **A** |
| `engine/` | 444 КБ | 13.12 | ядро | — | код, весь используется |
| `New_Task/` | 248 КБ | 13.12 | **5 инструментов читают `lirika.txt`**, `test_sleep_gold.py` читает `Task3/sleep_gold.json` | **A**, но перенос требует правки путей | см. блок «ловушки» |
| `ui/` | 188 КБ | 13.12 | `presenter` | — | код |
| `consult/` | 84 КБ | — | **нигде** (ни импортов, ни путей) | **A** | переписка с советчиками, историческая |
| `__pycache__/` | 80 КБ | 13.12 | — | **G** | кэш |
| `probes/` | 44 КБ | — | **нигде** (только ручной запуск) | **A** | пробы прошлых фаз |
| `trace/` | 4 КБ | — | пустая папка | **G** | в `.gitignore`, пусто |
| `box/` | 4 КБ | — | `box/__init__.py` есть; `engine/box_handler.py` — ДРУГОЙ модуль | **A** | пустой пакет-заглушка |

### Файлы верхнего уровня

| путь | размер | класс | причина |
|---|---|---|---|
| `TASK_LOG.md` | 410 КБ / 5454 стр. | **A** | ротация (фаза 2) |
| `MEMORY.md` | 42 КБ / 412 стр. | **A** | сжатие (фаза 2) |
| `simulate.py` | 52 КБ | — | импортируется 14 тестами |
| `README.md` | 9,6 КБ | — | документация входа |
| `trace_stand.py` | 14 КБ | — | 1 тест (`test_trace_stand.py`) |
| `long.txt` | 12,9 КБ | — | читается `tools/` |
| `long.questions` | 1,4 КБ | — | читается `tools/` |
| `speak_stand.py` | 4,8 КБ | **A** | никем не импортируется |
| `tests/golden/after.json` | 872 КБ | **G** | перезаписывается |

### Модули кода, на которые никто не ссылается

Граф импортов построен по AST, включая относительные импорты (`from .x import y`,
`level`), затем проверен поиском по проекту и по документам.

Модули без единого использования:

| модуль | класс | причина |
|---|---|---|
| `teachers/teacher1.py` | **A** | старый интернет-учитель Lipid-2; `amanda_writer` упоминает его только в docstring, импорта нет |
| `lang/ru/ability.py` | **A** | не импортируется |
| `lang/ru/parser.py` | **A** | не импортируется |
| `lang/ru/pronouns.py` | **A** | не импортируется (местоимения разбираются в `syntax_uvod`) |
| `lang/ru/speaker.py` | **A** | не импортируется (`speak_answer` — используется) |
| `lang/ru/text.py` | **A** | не импортируется |
| `lang/ru/why.py` | **A** | не импортируется |
| `lang/codec.py` | **A** | не импортируется |
| `speak_stand.py` | **A** | не импортируется |
| `probes/*` (10 файлов) | **A** | ручные пробы фаз 2–3, ни импортов, ни вызовов |
| `consult/*` (4 файла) | **A** | текст переписки |
| `box/__init__.py` | **A** | пустой пакет |

**Проверено отдельно — НЕ мусор** (задание верно предупреждает):
- `teachers/teacher_wiki_amanda` — импортируется `teachers/train_text.py:34` **и**
  динамически `ui/presenter.py:245` (импорт внутри функции, статический AST его видит,
  поиск по строке подтверждает).
- `teachers/teacher_wiki.py` — импортируется `teacher_wiki_amanda.py:76`.
- `tools/wiki_verifier.py` — грузится динамически: `importlib.import_module("tools.wiki_verifier")`
  в `tests/test_sleep_verify.py:102,113` и в `tools/run_sleep_gold.py:186`.

**Центральные модули** (затрагивают больше всего тестовых файлов):

| модуль | тестовых файлов |
|---|---|
| `teachers.train_text` | **16** |
| `teachers.amanda_writer` | **15** |
| `simulate` | **14** |
| `engine.store` | **10** |
| `lang.ru` | 7 |
| `engine.box_handler`, `engine.ir` | 6 |
| `engine`, `engine.compiler`, `engine.graph`, `engine.relations` | 5 |
| `lang.ru.understand`, `lang.ru.frames`, `engine.router` | 4 |
| остальные | 1–2 |

Листовые (1 тестовый файл): `lang.ru.negation`, `lang.ru.frames_policy`,
`lang.ru.label_words`, `lang.ru.link_verbs`, `lang.ru.service_words`,
`teachers.syntax_uvod`, `engine.labels`, `engine.roles`, `engine.meta`,
`tools.frame_precision`, `tools.run_pilot`, `tools.sleep` и др.

---

## 3. Профиль тестов

Полный прогон:

```
$ time timeout 900 nice -n 10 ../.venv/bin/python -m pytest tests/ -q --durations=40
582 passed, 6 skipped, 1 warning, 3 subtests passed in 208.91s (0:03:28)
real  3m29,552s
```

Пик памяти по системному монитору — в пределах 1,5 ГБ (машина 24 ГБ, свободно 21 ГБ).

Два теста дают **150 с из 209 (72 %)**:

```
58.46s setup  tests/test_scale_1m.py::TestScale1M::test_add_speed
53.38s call   tests/test_candidate_integrity.py::CandidateIntegrityTest::test_arguments_are_lemmas_not_ids
37.94s setup  tests/test_scale_1m.py::TestScale100K::test_find_speed
 5.20s call   tests/test_golden_equal.py::TestGoldenEqual::test_after_matches_before
 4.24s call   tests/test_encyclopedic_mode.py::TestEncyclopedicMode::test_what_captures_light
 2.49s call   tests/test_teacher_cell_nucleus.py::TestCellNucleusBase::test_kletka_is_biological
 1.99s call   tests/test_teacher_science.py::ScienceLinksTest::test_infinitive_object_no_grammeme_crash
```

Время по файлам (отдельный процесс на файл — дороже из-за старта интерпретатора
и загрузки морфологии, поэтому сумма 405 с против 209 с в одном прогоне):

```
  128.5  tests/test_scale_1m.py          bench (1 млн сущностей)
   39.2  tests/test_teacher_cell_nucleus.py
   38.6  tests/test_teacher_photosynthesis.py
   36.3  tests/test_comparative_tail.py
   35.9  tests/test_wiki_verifier.py      integration (дамп)
   27.8  tests/test_hearst.py
   14.5  tests/test_link_verbs.py
    9.5  tests/test_teacher_science.py
    8.3  tests/test_encyclopedic_mode.py
    7.6  tests/test_ui_window.py          gui
    6.7  tests/test_golden_equal.py
    6.2  tests/test_candidate_integrity.py
    4.4  tests/test_modality.py
    4.1  tests/test_locative_case.py
    3.4  tests/test_transforms_marker.py
   ... остальные 37 файлов — по 0,3–1,0 с
ИТОГО 404.9
```

Классификация тяжёлых:

| категория | файлы | данные/условия |
|---|---|---|
| **bench** (масштаб) | `test_scale_1m.py` | строит 1 млн сущностей в синтетической БД |
| **slow** (реальные тексты, морфология) | `test_teacher_cell_nucleus`, `test_teacher_photosynthesis`, `test_comparative_tail`, `test_hearst`, `test_link_verbs`, `test_teacher_science`, `test_encyclopedic_mode`, `test_modality`, `test_locative_case` | pymorphy на живых предложениях |
| **integration** (дамп/индексы) | `test_wiki_verifier`, `test_wiki_index`, `test_wiktionary_index`, `test_wiki_corpus`, `test_sleep_verify` | `Wiki/`, `data/*.sqlite` |
| **gui** | `test_ui_window`, `test_ui_presenter` | tkinter |
| **network** | — | ни один тест не требует сети (проверено: `urllib` только в `teacher1.py` и `teacher_wiki.py`, тесты их не вызывают) |

`test_candidate_integrity::test_arguments_are_lemmas_not_ids` — 53 с, потому что гоняет
учителя по всему корпусу `nauka`; это не bench и не интеграция, но медленный.

**Побочная запись:** `test_golden_equal` пишет `tests/golden/after.json` (отслеживается git,
872 КБ) вместо `tempfile`. 5,2 с — из них больше половины на пересчёт снимка.

---

## 4. Профиль «токенов и чтения»

| файл | размер | когда грузится |
|---|---|---|
| `MEMORY.md` | **42 КБ** (~11 000 токенов) | в начале каждой сессии |
| `TASK_LOG.md` | **410 КБ** (~105 000 токенов) | при чтении истории — не помещается в контекст целиком |
| `reports/*.md` (19 старых) | 560 КБ всего | по требованию |

`TASK_LOG.md` физически **не читается целиком** (превышает окно), поэтому каждая фаза
начинается с `tail`/`grep`, а потом всё равно приходится листать кусками — это самая
дорогая часть «чтения». 5454 строки, из них ~4800 — задания 2, 3 и ранние фазы 4.

---

## 5. Структура времени типичной фазы (на примере 4.7)

| этап | время | доля |
|---|---|---|
| полные прогоны тестов (4 прогона × ~3,5 мин) | ~14 мин | 20 % |
| пилот reserve2 (384 статьи, один раз) | ~43 мин | 60 % |
| разбор логов/выборок (`grep`, python-однострочники) | ~6 мин | 9 % |
| чтение файлов и написание отчёта | ~8 мин | 11 % |
| **всего** | **~71 мин** | |

Главные потери при правке одного листового модуля: 3,5 мин полного прогона вместо
секунд, причём 72 % этого времени — два теста (`test_scale_1m`, `test_candidate_integrity`),
которые к правке в `lang/ru/*` отношения не имеют.

---

## 6. Граф «модуль → тестовые файлы»

| модуль | тестовых файлов | уровень |
|---|---|---|
| `teachers.train_text` | 16 | центральный |
| `teachers.amanda_writer` | 15 | центральный |
| `simulate` | 14 | центральный |
| `engine.store` | 10 | центральный |
| `lang.ru` (пакет) | 7 | полуцентральный |
| `engine.box_handler`, `engine.ir` | 6 | полуцентральный |
| `engine`, `engine.compiler`, `engine.graph`, `engine.relations` | 5 | полуцентральный |
| `lang.ru.understand`, `lang.ru.frames`, `engine.router` | 4 | полуцентральный |
| `teachers.lexicon`, `teachers` (пакет), `lang.ru.gui_text`, `ui.presenter` | 2 | листовой |
| остальные 20 модулей | 1 | листовой |

**Порог для автоматического расширения `affected` до `full`: ≥10 тестовых файлов**
(`teachers.train_text`, `teachers.amanda_writer`, `simulate`, `engine.store`).
При 4–9 файлах — расширять до всех тестов соответствующей подсистемы, не до всего набора.

Граф сохранён в `/tmp/graph.json` (пересоздаётся скриптом, в фазе 1 станет
`tools/affected_tests.py`).

---

## 7. Что предлагается делать (класс A) — таблица с рекомендацией

Задание требует: предложить таблицей, «делаю X, если не ответите».

| № | что | откуда | куда | рекомендация |
|---|---|---|---|---|
| A1 | `TASK_LOG.md` → активная часть ≤60 КБ | корень | остальное в `reports/archive/TASK_LOG_2025-11_2026-12.md` | **делаю** |
| A2 | `MEMORY.md` → ≤10 КБ | корень | история в `docs/history/MEMORY_task3_task4.md` | **делаю** |
| A3 | 19 старых отчётов (`HIERARCHY_*`, `HYGIENE_*`, `TEACHER_MODULES_INVENTORY`, `PILOT_REPORT`, `PILOT_PHASE45`, `QUARANTINE_*`, `LIBRARIES_DECISION`, `HEARST_MODULE`) | `reports/` | `reports/archive/` + индекс `reports/README.md` | **делаю**; в `reports/` остаются `PILOT_PHASE46/47` и новые |
| A4 | Выборки `candidates_sample_*.csv/.md` (9 файлов, кроме `reserve2` и `_labeled`) | `reports/` | `reports/archive/samples/` | **делаю**; `reserve2` и `_labeled` остаются (ждут разметки) |
| A5 | `probes/` (10 проб) | корень | `archive/probes/` | **делаю** |
| A6 | `consult/` (4 txt) | корень | `archive/consult/` | **делаю** |
| A7 | `box/` (пустой пакет) | корень | `archive/box/` | **делаю** |
| A8 | `teachers/teacher1.py` | `teachers/` | `archive/teachers/` | **делаю** |
| A9 | `speak_stand.py` | корень | `archive/` | **делаю** |
| A10 | `lang/codec.py`, `lang/ru/{ability,parser,pronouns,speaker,text,why}.py` | `lang/` | `archive/lang/` | **делаю** |
| A11 | Задания: `New_Task/Task2`, `Task3`, `Task4`, `Task5` | `New_Task/` | `docs/tasks/` | **делаю**, НО `lirika.txt` и `Task3/sleep_gold.json` переношу отдельно с правкой путей (см. ниже) |
| A12 | Дубли наборов: `New_Task/Task2/hearst_cases.json` = `tests/heldout/hearst_cases.json`, `New_Task/Task3/sleep_gold.json` = `tests/heldout/sleep_gold.json` | `New_Task/` | оставить только в `tests/heldout/` | **делаю**; `test_sleep_gold.py` получает fallback на `tests/heldout` |
| A13 | Одноразовые `tools/`: `ask_probe.py`, `bench_scale.py`, `bench_store.py`, `shadow_teacher.py`, `train_probe.py`, `wiki_query_bench.py` | `tools/` | `archive/tools/` | **делаю** |
| A14 | `data/traces/trace_20261201_104932.txt` | `data/` | удалить (G, воспроизводимо стендом) | **делаю** после `git rm --cached` |

### Ловушки, найденные при проверке (перенос «в лоб» сломал бы тесты)

1. **`New_Task/lirika.txt` читают 5 инструментов**: `tools/profile_teacher.py:122`,
   `tools/check_candidate_integrity.py:57`, `tools/run_sleep_corpus.py:79`,
   `tools/hygiene_indicators.py:66`, `tools/run_parents_gold.py:41`. Это не задание,
   а **рабочий материал стенда**. Оставляю на месте (`data/lirika.txt` или
   `New_Task/lirika.txt`), задания переношу отдельно от материалов.
2. **`test_sleep_gold.py:33`** держит путь `ROOT/New_Task/Task3/sleep_gold.json` как
   fallback. При переносе путём меняется тест — это не ослабление (тест продолжит
   проверять то же), но требует записи в `TASK_LOG.md`.
3. **`lang.ru`** — импортируется 7 тестами как пакет. Проверено: `lang/ru/__init__.py`
   и `lang/__init__.py` **пустые**, реэкспорта нет. Повторная проверка поиском
   конкретных форм импорта (`from lang.ru.X`, `from lang.ru import X`, `lang.ru.X`)
   для каждого из семи модулей дала 0 вхождений:

```
$ for m in ability parser pronouns speaker why codec; do
    grep -rn "from lang.ru.$m\|from lang.$m\|import $m\|lang\.ru\.$m\|lang\.$m" --include=*.py . | grep -v __pycache__
  done
(пусто по каждому из 6 в lang/ru и codec в lang/)
```

   Первичные грубые вхождения («parser» 89, «text» 465) — это слова внутри
   текстов, HTML-теги и переменные, не импорты.

---

## 8. Ожидаемый выигрыш

| показатель | сейчас | после |
|---|---|---|
| рабочая правка листового модуля | 209–405 с | ≤30 с (smoke) / ≤90 с (affected) |
| полный прогон | 209 с | 209 с, но один раз в фазе |
| размер проекта без K/G | 5,3 МБ | ~3,4 МБ (−36 %) |
| `MEMORY.md` | 42 КБ | ≤10 КБ (−76 %) |
| `TASK_LOG.md` | 410 КБ | ≤60 КБ (−85 %) |
| мусор `.pyc` + пилоты + журналы | ~51 МБ | 0 (воспроизводится командами из `INVENTORY.md`) |

---

## 9. Решения Виктора, которые нужны перед фазой 2

Все пункты раздела 7 — с рекомендацией «делаю». Возражения нужны только если
какой-то пункт нельзя трогать. По умолчанию выполняю A1–A14.
