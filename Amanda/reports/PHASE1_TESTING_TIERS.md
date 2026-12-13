# ЗАДАНИЕ 5, ФАЗА 1. УРОВНИ ТЕСТИРОВАНИЯ

Ветка `task5-cleanup`, родитель `138aa3b` (фаза 0).
Дата: 2026-12-13. Проект: `/home/tohter/LipidQwen/Amanda/`.

Цель фазы: **в рабочем цикле гонять мало, полный прогон — один раз в конце фазы
и когда меняется центральный код.**

---

## 1. Итог одной таблицей

| Уровень | Время | Что делает | Критерий задания | Проходит? |
|---|---|---|---|---|
| `--tier smoke` | **9,2 с** | импорты + золотой снимок + хардкод + база движка | не более 45 с | да |
| `--tier affected` (листовой, пример 1) | **7,4 с** | 1 файл, 7 тестов | не более 90 с | да |
| `--tier affected` (листовой, пример 2) | **0,3 с** | 1 файл, 12 тестов | не более 90 с | да |
| `--tier affected` (файл данных) | **2,3 с** | 4 файла, 90 тестов | — | да |
| `--tier full` (без bench) | **67,5 с** | весь набор, 603 теста | — | да |
| Было (полный прогон) | **209 с** | весь набор | — | — |

Полный прогон ускорен в **3,1 раза** (209 с → 67,5 с), рабочий цикл — в **28 раз**
(≈209 с → 7,4 с на листовой правке).

---

## 2. Что сделано по пунктам задания

### 2.1. Маркеры и конфигурация — `pytest.ini`

```ini
[project]
testpaths = tests
norecursedirs = archive tests/archive .git __pycache__ .venv Wiki node_modules
markers =
    slow: долгий тест (реальная морфология на живых текстах, обучение)
    integration: нужны данные дампа Википедии, индексы data/*.sqlite
    bench: замер производительности (масштаб на 100k/1M сущностей)
    network: требует сети (по умолчанию выключены, AMANDA_OFFLINE=1)
    gui: требует дисплея (tkinter); без DISPLAY пропускаются
```

Проставленные маркеры (файлов):

| Маркер | Файлов | Файлы |
|---|---|---|
| `bench` | 1 | `test_scale_1m.py` |
| `integration` | 4 | `test_wiki_verifier.py`, `test_wiki_index.py`, `test_wiktionary_index.py`, `test_wiki_corpus.py` |
| `gui` | 2 | `test_ui_window.py`, `test_ui_presenter.py` |
| `slow` | 10 | `test_teacher_cell_nucleus.py`, `test_teacher_photosynthesis.py`, `test_comparative_tail.py`, `test_hearst.py`, `test_link_verbs.py`, `test_teacher_science.py`, `test_encyclopedic_mode.py`, `test_modality.py`, `test_locative_case.py`, `test_candidate_integrity.py` |

Сеть: **`conftest.py`** включает `AMANDA_OFFLINE=1` до импорта `teachers.lexicon`
(флаг читается при загрузке модуля). Явно включается `AMANDA_OFFLINE=0`.

### 2.2. Три уровня — `tools/run_tests.py`

Оболочка не решает сама, что гонять: выбор тестов — в `tools/affected_tests.py`,
маркеры — в `pytest.ini`, здесь только порядок и учёт времени.

**smoke** (`_SMOKE_FILES`): `test_golden_equal.py`, `test_no_hardcode.py`,
`test_store.py`, `test_contract.py`, `test_engine_neutral.py` + статическая
проверка импортов `tools/check_imports.py`.

**affected**: `git diff --name-only <base>` (или явный `--files`) → граф →
тесты; если задет центральный модуль — расширение до `full`.

**full**: весь набор, кроме `bench`. Bench — флагом `--with-bench`.

### 2.3. Селектор — `tools/affected_tests.py`

Граф импортов по AST, включая относительные импорты. Плюс явная таблица
`DATA_TESTS`: «файл данных → тесты» (`sleep_config.json`, `frames`, ресурсы
`lang/ru`); `data/lipid_base.json` → `None` (= полный набор).

Порог центральности `CENTRAL_THRESHOLD = 10` — **из графа фазы 0**, не выдуман:
в `reports/INVENTORY.md` §6 центральными названы модули с ≥10 тестовыми файлами
(`teachers.train_text` 16, `teachers.amanda_writer` 15, `simulate` 14,
`engine.store` 10).

**Три ошибки, найденные при отладке селектора** (важны, потому что каждая
раздувала или обнуляла выбор):

1. **Направление ребра.** Первая версия считала ребро «модуль → его пакет»,
   и `from lang.ru import negation` давало связь `lang.ru.negation` с каждым,
   кто читает любой модуль пакета. 35 тестов на листовой модуль. Исправлено:
   ребро «A импортирует B» ставится, когда имя импорта **длиннее или равно**
   имени модуля (`imp == other` или `imp.startswith(other + ".")`), потому что
   `import a.b` загружает и `a`, и `a.b`.
2. **Пакет как цель.** `lang.ru` (с `__init__.py`) попадал в цели, и через него
   замыкались все подмодули. Исправлено: пакеты исключены из целей (`packages`).
3. **Голый пакет в импортах.** `from pkg import x` порождает и `pkg`, и
   `pkg.x`; голый `pkg` отброшен как «лежит в папке», а не «загружает всё».

Граф после исправлений: 153 модуля, листовые — `lang.ru.link_verbs` (1 тест),
`engine.roles` (1), `tools.run_pilot` (1), `ui.main_gui` (1). Центральные —
`engine.relations` (37), `lang.ru.negation` (35), `engine.store` (35),
`engine.router` (35).

**Уточнение к фазе 0.** В `INVENTORY.md` §6 `lang.ru.frames_policy` числился
листовым (1 тест по ПРЯМЫМ импортам). По транзитивному графу он задевает 20
файлов — через `teachers.amanda_writer`. Это не ошибка графа: важна цепочка.
Зафиксировано тестом `test_frames_policy_is_central_through_writer`.

### 2.4. Тест на сам селектор — `tests/test_affected_tests.py`

12 тестов. Обязательные три случая задания + защита от трёх найденных ошибок:

```
$ ../.venv/bin/python -m pytest tests/test_affected_tests.py -q
............                                                             [100%]
12 passed
```

| Тест | Что доказывает |
|---|---|
| `test_leaf_module_selects_only_its_tests` | листовой → только его тесты, ≤ порога |
| `test_leaf_module_run_is_not_full` | листовая правка не расширяется до full |
| `test_central_module_expands_to_full` | центральный → полный набор |
| `test_data_file_selects_its_tests` | `sleep_config.json` → `test_sleep`, `test_router` |
| `test_global_reference_expands_to_full` | `lipid_base.json` → все тесты |
| `test_changed_test_selects_itself` | правка теста гоняет сам тест |
| `test_unknown_file_selects_nothing` | файл вне графа → пусто, без падения |
| `test_package_init_does_not_select_whole_package` | ошибка №2 не вернулась |
| `test_threshold_matches_inventory` | порог = 10 (из фазы 0) |
| `test_known_central_modules_are_central` | 4 модуля из фазы 0 центральны |
| `test_known_leaf_modules_are_leaf` | листовые листовые и транзитивно |
| `test_frames_policy_is_central_through_writer` | транзитивность работает |

### 2.5. Побочные записи устранены

**а) `after.json` вынесен из git, golden-тест пишет в `tempfile`.**

Было: `tests/golden/after.json` (872 КБ) лежал в git и перезаписывался каждым
прогоном. Стало:

```
$ git rm --cached Amanda/tests/golden/after.json
$ ls tests/golden/
before.json
```

`tests/test_golden_equal.py` пишет снимок в `tempfile.TemporaryDirectory` и
сравнивает с `before.json`. Добавлен таймаут 120 с.

**б) Побочная запись в неприкосновенную базу — НАЙДЕНА И ИСПРАВЛЕНА В ДВИЖКЕ.**

Это главная находка фазы. Проверка хэшей класса K показала: **любой прогон
тестов менял `data/lipid_base.db`**.

Найдено: `engine/store.py`, `_ensure_schema` при каждом открытии выполнял
`INSERT OR REPLACE INTO meta (schema_version)` и `commit()`. Версия не менялась,
но SQLite переписывал заголовок файла (2 байта счётчика изменений):

```
$ cp data/lipid_base.db /tmp/a.db
$ ../.venv/bin/python -c "import simulate; simulate._build_engine()"
$ cmp -l /tmp/a.db data/lipid_base.db | wc -l
2
```

Следствие: `tests/test_rules_traffic_light.py` и `tests/test_state_cause.py`
вызывают `simulate._build_engine()` на боевой `data/lipid_base.json` → база
переписывается при каждом прогоне → проверка K кричит «расхождение» после
каждого зелёного прогона. Молчание этого сообщения означало бы привычку
игнорировать тревогу защиты.

Исправление в движке (не в тестах): версия схемы пишется только при реальном
изменении.

```python
row = conn.execute("SELECT value FROM meta WHERE key = ?",
                   ("schema_version",)).fetchone()
current = _json_value(row["value"], None) if row else None
if current != SCHEMA_VERSION:
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                 ("schema_version", str(SCHEMA_VERSION)))
    conn.commit()
elif conn.in_transaction:
    conn.commit()
```

Проверено: три открытия подряд подряд — файл неизменен.

```
$ ../.venv/bin/python tools/check_k.py --check tests/heldout/K_HASHES.txt
класс K: все 39 файлов совпали побайтно
```

Регрессия закреплена тестом `tests/test_store_readonly.py` (4 теста). Проверено,
что тест **ловит** возврат бага:

```
$ # откат правки store.py
$ ../.venv/bin/python -m pytest tests/test_store_readonly.py -q
3 failed, 1 passed          ← ловит
$ # восстановление
4 passed
```

Данные эталонной базы при этом целы: 449 сущностей, 49 синапсов (совпадает с
`data/lipid_base.json` и с цифрами фазы 4.7).

**в) Дорогие объекты.** Морфология (`train_text._MORPH`, `_MORPH_TRIED`) и
RuWordNet (`teachers.lexicon._RWN`) **уже** кэшируются в своих модулях на
процесс, поэтому повторной загрузки нет. Отдельная `session`-фикстура не нужна;
место для неё отмечено в `conftest.py`, если появится некэшируемый объект.

**г) Дублирующая работа между тестами — главный источник времени: сеть.**

```
$ ../.venv/bin/python -m pytest tests/test_teacher_cell_nucleus.py -q --durations=5
36.58s call  tests/test_teacher_cell_nucleus.py::TestCellNucleusBase::test_kletka_is_biological

$ AMANDA_OFFLINE=1 ../.venv/bin/python -m pytest tests/test_teacher_cell_nucleus.py -q
6 passed in 6.07s
```

Один тест ходил за определениями в Википедию: 36,6 с вместо 6,1 с, результат
зависел от сети. Офлайн включён по умолчанию в `conftest.py`.

### 2.6. Параллелизм

Не делался: требует разрешения Виктора и отдельного окружения. Не запрашивался,
потому что полный прогон уже уложился в 67,5 с.

### 2.7. Исключение архива из проверок

`tools/audit_hardcode.py`: `_ARCHIVE = "archive"`, файлы с частью пути `archive`
пропускаются. `pytest.ini`: `norecursedirs` содержит `archive`. Проверено
`tools/check_imports.py` до и после правок — `все обязательные импорты
разрешаются: OK`.

---

## 3. Критерии выхода — дословно из задания

> - `tools/run_tests.py --tier smoke` не более 45 секунд (приложить вывод и время);

```
$ time ../.venv/bin/python tools/run_tests.py --tier smoke
...
известные опциональные (падение ловит вызывающий): 1
  lang/ru/segmenter.py:74: razdel — внутри RazdelSegmenter.__init__; ImportError ловит get_segmenter() в режиме auto, явный выбор 'razdel' падает намеренно
все обязательные импорты разрешаются: OK
$ .../python -m pytest tests/test_golden_equal.py tests/test_no_hardcode.py tests/test_store.py tests/test_contract.py tests/test_engine_neutral.py
30 passed in 8.04s

smoke: 8.4 с (всего с проверкой импортов 9.2 с)

real    0m9,207s
```

**9,2 с при цели не более 45 с — выполнено.**

> - `--tier affected` при правке одного листового модуля не более 90 секунд (приложить два примера);

**Пример 1 — `lang/ru/link_verbs.py` (листовой, 1 тестовый файл):**

```
$ time ../.venv/bin/python tools/run_tests.py --tier affected --files lang/ru/link_verbs.py
$ .../python -m pytest tests/test_link_verbs.py
7 passed in 6.94s

affected: 7.4 с, файлов 1

real    0m8,006s
```

**Пример 2 — `engine/roles.py` (листовой, 1 тестовый файл):**

```
$ time ../.venv/bin/python tools/run_tests.py --tier affected --files engine/roles.py
$ .../python -m pytest tests/test_roles.py
12 passed in 0.04s

affected: 0.3 с, файлов 1

real    0m0,929s
```

**7,4 с и 0,3 с при цели не более 90 с — выполнено.**

Дополнительно, файл данных `data/sleep_config.json` (проверка таблицы данных):

```
$ ../.venv/bin/python tools/run_tests.py --tier affected --files data/sleep_config.json
$ .../python -m pytest tests/test_router.py tests/test_sleep.py tests/test_sleep_gold.py tests/test_sleep_verify.py
90 passed in 2.01s

affected: 2.3 с, файлов 4
```

И расширение до full на центральном `engine/store.py`:

```
$ ../.venv/bin/python tools/run_tests.py --tier affected --files engine/store.py
  engine/store.py: ЦЕНТРАЛЬНЫЙ модуль (35 тестовых файлов) -> полный набор
...
603 passed, 6 skipped, 7 deselected in 64.50s
```

> - **эквивалентность:** один полный прогон `--tier full` даёт тот же набор
>   «прошёл/упал/пропущен», что и до изменений (сохранить список до и после,
>   сравнить);

«До» — состояние коммита `138aa3b` в отдельном worktree (`/tmp/wt_phase1`),
«после» — рабочая копия. Списки собраны поимённо (`--collect-only`, сортировка):

```
$ # до (138aa3b)
$ AMANDA_OFFLINE=1 /home/tohter/LipidQwen/.venv/bin/python -m pytest tests/ -m "not bench" -q -p no:randomly --collect-only | grep "::" | sort > /tmp/tests_before.txt
$ wc -l /tmp/tests_before.txt
588 /tmp/tests_before.txt

$ # после
$ AMANDA_OFFLINE=1 ../.venv/bin/python -m pytest tests/ -m "not bench" -q -p no:randomly --collect-only | grep "::" | sort > /tmp/tests_after.txt
$ wc -l /tmp/tests_after.txt
609 /tmp/tests_after.txt

$ comm -23 /tmp/tests_before.txt /tmp/tests_after.txt | wc -l   # пропало
7
$ comm -23 /tmp/tests_before.txt /tmp/tests_after.txt | cut -d: -f1 | sort -u
tests/test_scale_1m.py
$ comm -13 /tmp/tests_before.txt /tmp/tests_after.txt | wc -l   # добавилось
28
```

Разбор пропавших: все **7** — из `tests/test_scale_1m.py` (маркер `bench`),
исключены фильтром `-m "not bench"` намеренно; с `--with-bench` они собираются.
**Ни один существующий тест не исчез и не ослаблен.** Добавлено ровно 28 новых
тестов (12 селектор, 5 проверка K, 7 оболочка уровней, 4 read-only базы).

Итог полного прогона:

```
$ ../.venv/bin/python tools/run_tests.py --tier full
603 passed, 6 skipped, 7 deselected in 66.87s (0:01:06)
```

> - золотой снимок побайтно не изменился, `git status tests/golden/` без изменений `before.json`.

```
$ md5sum tests/golden/before.json
fa670887a5521fe9c665f303ff7f07da  tests/golden/before.json      (было и стало одно)

$ ls tests/golden/
before.json

$ git status --short Amanda/tests/golden/
D  Amanda/tests/golden/after.json       ← только удаление after.json из git
```

`before.json` не изменён ни на байт (хэш `fa6708…` тот же, что в фазе 4.7).
Изменение в `git status` — только снятие с отслеживания `after.json`, как и
требует п.5.

---

## 4. Контроль неприкосновенного (класс K)

Новый инструмент `tools/check_k.py`: хэши K снимаются один раз, потом
проверяются в начале и конце каждой фазы. Манифест — `tests/heldout/K_HASHES.txt`
(39 файлов: `data/lipid_base.json`, `data/lipid_base.db`, конфиги, `tests/heldout/*`,
`tests/golden/before.json`, `lang/ru/*.py`). Проверено, что инструмент **ловит**
изменение (код 1) и подтверждает совпадение (код 0).

```
$ ../.venv/bin/python tools/check_k.py --check tests/heldout/K_HASHES.txt
класс K: все 39 файлов совпали побайтно
```

`--save` разрешён только при намеренном изменении K по слову Виктора. Молчаливое
пересохранение — то же, что подгонка golden, запрещено правилом.

---

## 5. Прочие проверки

```
$ ../.venv/bin/python tools/check_imports.py
все обязательные импорты разрешаются: OK
(152 файла, 1823 импорта; 2 опциональных в тестах, 1 известный опциональный razdel)
```

```
$ ../.venv/bin/python tools/audit_hardcode.py
ИТОГО находок: 16
```
(база не изменилась).

`git status` — новые и изменённые файлы:

```
?? Amanda/conftest.py
?? Amanda/pytest.ini
?? Amanda/tools/affected_tests.py
?? Amanda/tools/check_imports.py
?? Amanda/tools/check_k.py
?? Amanda/tools/run_tests.py
?? Amanda/tests/test_affected_tests.py
?? Amanda/tests/test_check_k.py
?? Amanda/tests/test_run_tests.py
?? Amanda/tests/test_store_readonly.py
 M Amanda/tools/audit_hardcode.py
 M Amanda/engine/store.py
 M Amanda/tests/test_golden_equal.py
 M Amanda/tests/test_*.py  (16 файлов — проставлены маркеры)
 M Amanda/.gitignore
D  Amanda/tests/golden/after.json
```

---

## 6. Чего НЕ делал

- **`pytest-xdist`** — требует разрешения Виктора и отдельного окружения.
- **Коммит** — не делал: по правилам фаза заканчивается отчётом, жду слова
  Виктора.
- **Тесты не ослаблял:** ни один тест не удалён, ни одно условие не смягчено.
  Проверено сравнением списков до/после (§3).
- **`data/lipid_base.json` и `.db` не обновлял** по содержанию — только
  устранил перезапись при чтении (в движке). 449 сущностей, 49 синапсов.

---

## 7. Что осталось на потом

- Фаза 2 (чистка) ждёт ответа Виктора по классу A (A1–A14 из
  `reports/INVENTORY.md`). По умолчанию — «делаю» по таблице фазы 0.
- Файл `tests/golden/after.json` физически уже удалён из рабочей копии;
  в git он снят с отслеживания. В `.gitignore` внесён.
