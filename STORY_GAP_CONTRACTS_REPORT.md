# Отчёт: узкие story-gap контракты

Дата: 2026-11-22. Контракты переписаны в `tests/test_story_gaps_contract.py`; предложения встроены в тесты. `CatCanary.txt` не читался, `experiments/synframe/runner.py` не импортировался. `core/`, `brain/`, `lang/` в рабочей копии не менялись.

## Результаты контрактов

| Контракт | Результат | Фактическое сообщение / причина |
|---|---|---|
| G1a | expectedFailure | `G1a: share event has negated=True; evidence='Кошка разрабатывала искусственный интеллект и поделилась секретами проекта с канарейкой, просила никому не рассказывать'` |
| G1б | expectedFailure | `G1b: expected request record missing; expectations=[]` — опущенный адресат просьбы не наследуется из «с канарейкой». |
| Контроль G1б | PASS | Явный адресат «Кошка попросила канарейку никому не рассказывать» породил ожидаемую запись. |
| G1в | skip | `время событий и тики живут в коде симулятора, в базе таких понятий нет` |
| G2 | expectedFailure в рабочем дереве | `False` против ожидаемого `True`; фактический отказ: `в рассказе нет события «кошка сожрать»`. |
| Контроль G2 | PASS | `why_acted("кошка", "убежать").ok == False`. |
| G3 | expectedFailure | `G3: 'лиса' not found in {} : animate actor did not receive emotional state; actors in events=['ворона', 'лиса']; agents=[]` |
| Контроль G3 | PASS | Для неодушевлённого камня эмоционального состояния нет. |

Четыре красных теста — ровно G1a, G1б, G2, G3; все четыре остались `expectedFailure`. Три зелёных контроля проходят.

## Полный прогон

Команда: `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 LIPID2_STATUS=0 LIPID2_MEMORY_DIR=/tmp/lipidqwen_gap_contracts_memory .venv/bin/python -m unittest discover -s tests`.

`Ran 1414 tests in 200.515s; FAILED (failures=2, skipped=1, expected failures=4)`. Два отказа — известные ограничения среды: `test_gui_live` не может подключиться к display `:109`; `test_wiki_quality_contract.TestDefinition.test_definition_reaches_the_world_file` получил пустой результат из-за отсутствия сетевых данных WikiTeacher. Новых отказов тестов нет.

`tools/presnum.py --fix` обновил pin штатно; `tools/presnum.py --check` сообщил «витрина сверена с замером: расхождений нет».

| Метрика | До | После |
|---|---:|---:|
| Z (Z_language_ruslits) | 728 | 728 |
| A4 (P_ir_output_price) | 1053 | 1053 |
| msg_only (P_msg_only_checks) | 993 | 993 |
| langborder швы | 8 sites / 5 files | 8 sites / 5 files |
| golden dev recall / strict precision | 0.9434 / 0.7463 | 0.9434 / 0.7463 |
| golden held-out recall / strict precision | 0.8103 / 0.5341 | 0.8103 / 0.5341 |

`clean_world` запускался с `LIPID2_MEMORY_DIR=/tmp/lipidqwen_gap_contracts_memory` на `experiments/cat_canary_world.json`: 12 сущностей → 12, unknown 0 → 0, мусора не найдено. Рабочая память не затрагивалась.

## Часть Б: разведка и патч G2

В `data/social/verb_classification.csv` уже задано направленное `сожрать → съесть`. `brain/verb_entails.py::verbs_match` умеет его разрешать, но `SocialSimulator.why_acted` выбирал событие по точному `ev.action == action`, поэтому связь не участвовала в поиске действия. Временная копия `/tmp/lipidqwen_g2_workcopy` проверила патч: поиск через `verbs_match(action, ev.action)` и дальнейший запуск схемы с канонической леммой `act_ev.action`. Это 3 строки логики без новых русских литералов. G2 и контроль стали зелёными; golden и langborder остались неизменными. Рабочий файл мозга не правился.

Unified diff сохранён в [G2_SOCIAL_SIM_PATCH.diff](G2_SOCIAL_SIM_PATCH.diff). В копии снята только метка `expectedFailure` с G2, чтобы проверить его переход в зелёный; в рабочем тесте метка остаётся.

## Что не сделано и почему

G1в отложен владельцем: время событий и тики живут в коде симулятора, в базе таких понятий нет. G1a, G1б и G3 остаются красными контрактами; исправления ядра, мозга и языка не входят в эту часть работы. Патч G2 только подготовлен, в рабочее дерево не применён.
