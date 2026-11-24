СГЕНЕРИРОВАНО, руками не править

# Карта проекта

Сводка построена разбором Python AST. Модули проекта не импортируются
и не исполняются. Импортёрами считаются файлы, не отдельные строки.

## Файлы Python

| файл | каталог | строк | первая строка docstring | статус | импортёры вне tests | прямые тесты-импортёры | пометка |
|---|---|---:|---:|---:|---:|---:|---|
| `Boxes/adapter.py` | `Boxes` | 161 | Thin adapter from extractor records to the standalone Boxes event schema. | adapter | 4 | 1 | адаптер событий extractor для ящиков |
| `Boxes/demo_cat_canary.py` | `Boxes` | 37 | Run the CatCanary trust demonstration through extractor events. | демо | 1 | 0 | трасса доверия кошки и канарейки |
| `Boxes/engine.py` | `Boxes` | 578 | Standalone, data-driven engine for active semantic boxes. | рабочий | 3 | 1 | самостоятельный движок семантических ящиков |
| `Boxes/story_simulator.py` | `Boxes` | 331 | Tick-based social explanation built on active Boxes and brain.emotions. | экспериментальный_симулятор | 3 | 0 | социальная причина через Boxes и эмоции по тикам |
| `Boxes/test_boxes_engine.py` | `Boxes` | 180 | Boxes/test_boxes_engine.py — замки чистого движка ящиков. | контракты | 0 | 0 | 18 сохранённых тестов движка ящиков |
| `Boxes/test_story_simulator.py` | `Boxes` | 65 | Contracts for tick-based emotional explanations through active Boxes. | контракты | 0 | 0 | проверки социальной симуляции и эмоциональной причины |
| `archive/social_sim/brain/inquiry.py` | `archive/social_sim/brain` | 324 | brain/inquiry.py — СЛОЙ ВОПРОСОВ О РАССКАЗЕ (Q1–Q3 эксперта, новый, изолированный). | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/brain/synapses.py` | `archive/social_sim/brain` | 252 | brain/synapses.py — теневой слой СИНАПТИЧЕСКИХ дуг (подход босса). | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/goal_riddle.py` | `archive/social_sim` | 267 | ЦЕЛЬ ХОЗЯИНА, ЗАФИКСИРОВАННАЯ КАК ПРОГОН (красный тест вместо рассуждений). | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/social_boxes.py` | `archive/social_sim` | 133 | brain/social_boxes.py — ЯЩИКИ (активные семантические контуры). | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/social_sim.py` | `archive/social_sim` | 1494 | brain/social_sim.py — СОЦИАЛЬНЫЙ симулятор: ожидания, их нарушения, эмоции. | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/tests/test_closeness_derive_contract.py` | `archive/social_sim/tests` | 529 | Контракт ВЕРТИКАЛЬНОГО СРЕЗА: близость/доверие ВЫВОДЯТСЯ из текста. | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/tests/test_emotion_calibration_contract.py` | `archive/social_sim/tests` | 345 | Очередь F — ЗАМЕР эмоции заперт, а молчаливая невозможность — закричала. | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/tests/test_expect_contract.py` | `archive/social_sim/tests` | 218 | tests/test_expect_contract.py — ЗАМОК ОЖИДАНИЯ ИЗ ТЕКСТА (штрих A, задача 34). | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/tests/test_inquiry_contract.py` | `archive/social_sim/tests` | 140 | Контракты слоя ВОПРОСОВ О РАССКАЗЕ Q1–Q3 (brain/inquiry.py). | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/tests/test_question_contract.py` | `archive/social_sim/tests` | 110 | tests/test_question_contract.py — ЗАМОК РАЗБОРА ВОПРОСА (шаг C из п.29). | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/tests/test_schemes_contract.py` | `archive/social_sim/tests` | 165 | tests/test_schemes_contract.py — СХЕМЫ ВЫВОДА КАК ДАННЫЕ (задача 31). | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/tests/test_social_boxes_contract.py` | `archive/social_sim/tests` | 219 | Контракт ЯЩИКОВ (активные семантические контуры) — модель хозяина 2026-11-23. | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/tests/test_social_live_contract.py` | `archive/social_sim/tests` | 244 | Три факта рассказа -> близость(1+2) и доверие(3) в ЖИВОМ пути. | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/tests/test_social_sim_contract.py` | `archive/social_sim/tests` | 236 | Контракт СОЦИАЛЬНОГО симулятора (brain/social_sim.py + brain/emotions.py). | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/tests/test_story_gaps_contract.py` | `archive/social_sim/tests` | 185 | Narrow red contracts for unresolved story-level gaps. | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `archive/social_sim/tests/test_synapses_contract.py` | `archive/social_sim/tests` | 113 | Контракт теневого слоя СИНАПТИЧЕСКИХ дуг (подход босса, решение владельца). | архив | 0 | 0 | соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes) |
| `brain/__init__.py` | `brain` | 1 | Пакет brain: мозг, сон, эмоции, социальный слой и синапсы. | инициализатор_пакета | 13 | 0 | пакетный инициализатор |
| `brain/cast.py` | `brain` | 626 | brain/cast.py — СЛОЙ КАСТА ДЕЙСТВУЮЩИХ ЛИЦ (новый, изолированный). |  | 3 | 2 |  |
| `brain/curiosity.py` | `brain` | 469 | brain/curiosity.py — КОРТИЗОЛ КАК ФЛАГ ПОИСКА, ДОФАМИН КАК ПРАВО ЗАПИСИ. |  | 1 | 2 |  |
| `brain/emotions.py` | `brain` | 253 | brain/emotions.py — СЛОЙ ЭМОЦИЙ симулятора (черновик, «лёгкая симуляция»). |  | 4 | 0 |  |
| `brain/framefiller.py` | `brain` | 239 | ДУМАЛКА — заполнение ролевого каркаса из набора понятий. | заготовка_ждёт_подключения | 0 | 1 | ДУМАЛКА: заполнение ролевого каркаса из базы |
| `brain/impact.py` | `brain` | 253 | brain/impact.py — СЛОЙ «СИЛЫ ВОЗДЕЙСТВИЯ» (новый, изолированный, НЕ трогает |  | 2 | 1 |  |
| `brain/learner.py` | `brain` | 1471 | brain/learner.py — Обучение из текста: предложение -> знание в графе. |  | 5 | 18 |  |
| `brain/lipid2_brain.py` | `brain` | 2314 | Lipid2Brain: оркестратор обучения, памяти и сна нейроморфного ядра. | рабочий | 11 | 32 | мозг-оркестратор: обучение, память, сон |
| `brain/question.py` | `brain` | 319 | brain/question.py — РАЗБОР ВОПРОСА ШАБЛОНАМИ (шаг C из п.29). |  | 3 | 1 |  |
| `brain/simulator.py` | `brain` | 906 | brain/simulator.py — ЧЕРНОВИК симулятора Lipid-2. |  | 11 | 15 |  |
| `brain/sleep.py` | `brain` | 700 | brain/sleep.py — SLEEP CYCLE: единственный код, где ОПЫТ получает право |  | 4 | 3 |  |
| `brain/smart_search.py` | `brain` | 177 | brain/smart_search.py — УМНЫЙ ПОИСК (новый, изолированный). |  | 1 | 1 |  |
| `brain/storyload.py` | `brain` | 312 | brain/storyload.py — витрина без имён рассказов в коде. |  | 2 | 0 |  |
| `brain/thinker.py` | `brain` | 367 | brain/thinker.py — ДОМАШНЯЯ ДУМАЛКА: поиск связи, а не угадывание ответа. |  | 1 | 2 |  |
| `brain/verb_entails.py` | `brain` | 84 | brain/verb_entails.py — направленное семантическое родство глаголов (ENTAILS). |  | 4 | 1 |  |
| `core/__init__.py` | `core` | 1 | Пакет core: нейроморфное ядро (SDR, граф, storage, экстрактор). | инициализатор_пакета | 0 | 0 | пакетный инициализатор |
| `core/actions.py` | `core` | 195 | core/actions.py — ЕДИНЫЙ справочник действий (глаголов) и их профилей. |  | 4 | 4 |  |
| `core/bitsstore.py` | `core` | 263 | core/bitsstore.py — побитовый кэш SDR в ПЕРЕНОСИМОМ бинарном формате. |  | 1 | 1 |  |
| `core/cortex.py` | `core` | 570 | core/cortex.py — предиктивный цикл, гомеостаз и гормоны. |  | 2 | 5 |  |
| `core/encoder.py` | `core` | 603 | Кодировщики SDR для Lipid-2. |  | 4 | 4 |  |
| `core/extract.py` | `core` | 3093 | core/extract.py — Извлечение фактов из простого русского предложения. |  | 8 | 28 |  |
| `core/graph.py` | `core` | 367 | GraphMemory: граф памяти поверх StorageManager (SDR-индекс, синапсы). | рабочий | 3 | 11 | граф памяти поверх StorageManager |
| `core/index.py` | `core` | 201 | Индекс SDR-перекрытий. |  | 1 | 0 |  |
| `core/lemma.py` | `core` | 243 | Резолвер поверхностных форм слова. |  | 2 | 2 |  |
| `core/logchannel.py` | `core` | 186 | core/logchannel.py — канал статуса: чем система занята ПРЯМО СЕЙЧАС. |  | 8 | 2 |  |
| `core/morph.py` | `core` | 605 | core/morph.py — Морфологический слой: леммы, части речи, падежи, границы предложений. |  | 16 | 7 |  |
| `core/records.py` | `core` | 1518 | core/records.py — правила ЗАПИСИ и СЛИЯНИЯ записей об одной сущности. |  | 9 | 19 |  |
| `core/schemes.py` | `core` | 435 | core/schemes.py — СХЕМЫ ВЫВОДА КАК ДАННЫЕ (шаг 1 из архитектуры п.29). |  | 4 | 1 |  |
| `core/sdr.py` | `core` | 194 | Модуль Восприятия (SDR-Парсер) для проекта Липид-2. |  | 6 | 4 |  |
| `core/storage.py` | `core` | 310 | StorageManager: бинарное хранилище графа (узлы, типы, синапсы). | рабочий | 7 | 5 | бинарный storage + типы узлов/связей |
| `core/synapses.py` | `core` | 53 | core/synapses.py: исходящие синапсы узла как СПИСОК рёбер. |  | 2 | 0 |  |
| `core/transitions.py` | `core` | 543 | core/transitions.py — Сила ПЕРЕХОДА «концепт A -> концепт B». Отдельная величина. |  | 4 | 3 |  |
| `core/worldfile.py` | `core` | 267 | core/worldfile.py — единая точка чтения/записи lipid_world.json. |  | 12 | 13 |  |
| `data/__init__.py` | `data` | 1 | Пакет data: данные проекта, чтение таблиц и лексиконов. | инициализатор_пакета | 0 | 0 | пакетный инициализатор |
| `lang/__init__.py` | `lang` | 1 | Пакет lang: русский языковой интерфейс (понималка/говорилка). | инициализатор_пакета | 0 | 0 | пакетный инициализатор |
| `lang/ru/__init__.py` | `lang/ru` | 1 | Пакет lang.ru: русский парсер, спикер, вопросы и морфология. | инициализатор_пакета | 0 | 0 | пакетный инициализатор |
| `lang/ru/ability.py` | `lang/ru` | 183 | lang/ru/ability.py — русская сторона вопроса «МОЖЕТ ЛИ X СДЕЛАТЬ Y». |  | 2 | 2 |  |
| `lang/ru/lemma.py` | `lang/ru` | 107 | Русский лемматизатор, КОТОРЫЙ ПРИНОСЯТ ядру (шаг A2.2 границы языка). |  | 6 | 14 |  |
| `lang/ru/parser.py` | `lang/ru` | 327 | lang/ru/parser.py — понималка: текст -> ролевая структура (каркас говорилки). | заготовка_ждёт_подключения | 0 | 1 | понималка: текст -> ролевая структура |
| `lang/ru/pronouns.py` | `lang/ru` | 320 | lang/ru/pronouns.py — СЛОЙ МЕСТОИМЕНИЙ (новый, изолированный). |  | 2 | 1 |  |
| `lang/ru/questions.py` | `lang/ru` | 284 | lang/ru/questions.py — русский парсер ВОПРОСА (бывший brain/ir.py). |  | 1 | 2 |  |
| `lang/ru/speaker.py` | `lang/ru` | 319 | lang/ru/speaker.py — ГОВОРИЛКА-КОНСТРУКТОР (кирпич №1 по плану советчиков). | заготовка_ждёт_подключения | 0 | 3 | говорилка: структура -> предложение |
| `lang/ru/text.py` | `lang/ru` | 78 | lang/ru/text.py — русский текст -> IR на вход ядру. |  | 2 | 3 |  |
| `lang/ru/why.py` | `lang/ru` | 141 | lang/ru/why.py — русская сторона вопроса «ПОЧЕМУ X сделал Y». |  | 1 | 1 |  |
| `run.py` | `.` | 19 |  | точка_входа | 0 | 0 | запуск GUI |
| `teachers/__init__.py` | `teachers` | 1 | Пакет teachers: каналы знаний (локальный LLM и интернет-Учитель). | инициализатор_пакета | 0 | 0 | пакетный инициализатор |
| `teachers/teacher1.py` | `teachers` | 716 |  |  | 3 | 5 |  |
| `teachers/teacher_wiki.py` | `teachers` | 716 | INTERNET-УЧИТЕЛЬ LIPID-2 (Канал 2: Википедия) |  | 2 | 4 |  |
| `tests/test_ability_reasoning_contract.py` | `tests` | 261 | КОНТРАКТ: «МОЖЕТ ЛИ X СДЕЛАТЬ Y» — ПУТЬ, А НЕ УГАДКА. |  | 0 | 0 |  |
| `tests/test_action_intent_contract.py` | `tests` | 123 | Интент ACTION («что делает X») обязан ОТВЕЧАТЬ, а не извиняться. |  | 0 | 0 |  |
| `tests/test_alias_contract.py` | `tests` | 496 | tests/test_alias_contract.py — ВАРИАНТ ИМЕНИ НЕ ЗАВОДИТ ВТОРУЮ СУЩНОСТЬ. |  | 0 | 0 |  |
| `tests/test_alias_reading_contract.py` | `tests` | 174 | ВАРИАНТ ИМЕНИ ОБЯЗАН НАХОДИТЬ ЗНАНИЕ ПРИ ЧТЕНИИ. |  | 0 | 0 |  |
| `tests/test_bitsstore_contract.py` | `tests` | 310 | Контракт побитового кэша SDR (core/bitsstore.py) и еговязки с кодировщиком. |  | 0 | 0 |  |
| `tests/test_boxes_contract.py` | `tests` | 265 | Data and behavior contracts for the standalone Boxes engine. | контракты | 0 | 0 | общие контракты Boxes v2 |
| `tests/test_byte_confidence_contract.py` | `tests` | 141 | ДЫРА 7 (БАЙТ ДОВЕРИЯ, план 0.4 шаг 1): «уверенность» обязана быть ЦЕЛЫМ |  | 0 | 0 |  |
| `tests/test_cast_contract.py` | `tests` | 119 | Слой каста действующих лиц (brain/cast.py): движок сам понимает, КТО есть кто. |  | 0 | 0 |  |
| `tests/test_cause_extraction_contract.py` | `tests` | 305 | tests/test_cause_extraction_contract.py — замок очереди G: причина из текста. |  | 0 | 0 |  |
| `tests/test_certainty_contract.py` | `tests` | 194 | Ответ обязан называть свою достоверность: гипотеза — вслух, знание — прямо. |  | 0 | 0 |  |
| `tests/test_clean_world_contract.py` | `tests` | 507 | Контракт миграции накопленных данных (tools/clean_world.py). |  | 0 | 0 |  |
| `tests/test_compare_learn_contract.py` | `tests` | 148 | КОНТРАКТ: СРАВНЕНИЕ + ОБЛАДАНИЕ + ДООБУЧЕНИЕ ИЗ ВОПРОСА. |  | 0 | 0 |  |
| `tests/test_context_interpretation_contract.py` | `tests` | 139 | ДЫРА 7 шаг 2 (КОНТЕКСТ И ИНТЕРПРЕТАЦИЯ, план 0.4): запись несёт, ГДЕ и В |  | 0 | 0 |  |
| `tests/test_coordination_contract.py` | `tests` | 236 | КОНТРАКТ: ВТОРОЕ СКАЗУЕМОЕ ПРИ СОЮЗЕ (П3а). |  | 0 | 0 |  |
| `tests/test_coreference_contract.py` | `tests` | 218 | КОНТРАКТ: МЕСТОИМЕНИЕ-АКТОР И ЕГО АНТЕЦЕДЕНТ (П3б). |  | 0 | 0 |  |
| `tests/test_cortex_experience_contract.py` | `tests` | 835 | Контракт предиктивного цикла (core/cortex.py + core/transitions.py) и его места |  | 0 | 0 |  |
| `tests/test_decay_ladder_contract.py` | `tests` | 444 | КОНТРАКТ, ОЧЕРЕДЬ E: ЧТО НА САМОМ ДЕЛЕ ДЕЛАЕТ ЗАТУХАНИЕ СНА. |  | 0 | 0 |  |
| `tests/test_definition_curiosity_contract.py` | `tests` | 175 | КОНТРАКТ: пустой узел НЕ есть знание, а отказ обязан называть известное. |  | 0 | 0 |  |
| `tests/test_definition_with_parent_contract.py` | `tests` | 162 | ОПРЕДЕЛЕНИЕ НЕ ТЕРЯЕТСЯ, КОГДА У СУЩНОСТИ ЕСТЬ РОДИТЕЛЬ. |  | 0 | 0 |  |
| `tests/test_double_edge_contract.py` | `tests` | 117 | КОНТРАКТ ДЫРЫ 4: ЯДРО НЕ ЗАТИРАЕТ ВТОРОЕ ОТНОШЕНИЕ К ТОЙ ЖЕ ЦЕЛИ. |  | 0 | 0 |  |
| `tests/test_dug_edge_reaches_thinker_contract.py` | `tests` | 253 | КОНТРАКТ: «ДОБЫТОЕ УЧИТЕЛЕМ РЕБРО ОБЯЗАНО ДОЙТИ ДО ДУМАЛКИ». |  | 0 | 0 |  |
| `tests/test_e2e_verdict_contract.py` | `tests` | 265 | КОНТРАКТ: решающие меры сквозного прогона п.6 (tools/e2e_verdict.py). |  | 0 | 0 |  |
| `tests/test_eat_verb_contract.py` | `tests` | 262 | КОНТРАКТ, ОЧЕРЕДЬ C: «ЕСТЬ» ВЫПАДАЕТ ИЗ ГРАФА (SUBORDINATE_TASK.md, п.9.3). |  | 0 | 0 |  |
| `tests/test_events_contract.py` | `tests` | 148 | tests/test_events_contract.py — ЗАМОК РАЗДЕЛЕНИЯ СТАТИКИ И СОБЫТИЙ (задача 32). |  | 0 | 0 |  |
| `tests/test_evidence_link_contract.py` | `tests` | 271 | Свидетельство обязано быть СВЯЗЬЮ с достоверностью, а не счётчиком слова. |  | 0 | 0 |  |
| `tests/test_experience_choice_contract.py` | `tests` | 381 | КОНТРАКТ (п.26): ВЕС ОПЫТА НЕ ВЫБИРАЕТ ОПРЕДЕЛЕНИЕ, а выбор сейчас — это |  | 0 | 0 |  |
| `tests/test_fact_fate_contract.py` | `tests` | 366 | СУДЬБА ВЫСКАЗЫВАНИЯ: закон / событие / вымысел — НЕ ХРАНИТЬ ЛОЖЬ В БАЗЕ. |  | 0 | 0 |  |
| `tests/test_framefiller_contract.py` | `tests` | 333 | КОНТРАКТ: КИРПИЧ 5 «ДУМАЛКА» — ЗАПОЛНЕНИЕ КАРКАСА ИЗ НАБОРА ПОНЯТИЙ. |  | 0 | 0 |  |
| `tests/test_genitive_theft_contract.py` | `tests` | 413 | КОНТРАКТ ФАЗЫ 1: родительный определитель не крадёт дополнение глагола. |  | 0 | 0 |  |
| `tests/test_golden_bits.py` | `tests` | 146 | Золотые би́ты: защита от ТИХОЙ смены кодировщика. |  | 0 | 0 |  |
| `tests/test_golden_corpus_contract.py` | `tests` | 444 | Замок золотого корпуса (очередь, пункт A): метрика обязана мерить, а не врать. |  | 0 | 0 |  |
| `tests/test_graph_source_contract.py` | `tests` | 178 | КОНТРАКТ П1a: УЧИТЕЛЬ НЕ ИМЕЕТ ПРАВА ПИСАТЬ В ЯДРО РЕБРО БЕЗ ИМЕНИ КАНАЛА. |  | 0 | 0 |  |
| `tests/test_ground_contract.py` | `tests` | 264 | КОНТРАКТ: у знания есть ОСНОВАНИЕ, и ни один канал не выдаёт его себе сам. |  | 0 | 0 |  |
| `tests/test_gui_live.py` | `tests` | 50 | Живое окно под xvfb. Долго (~15 с: импорт torch неизбежен, он в цепочке |  | 0 | 0 |  |
| `tests/test_hierarchy_determinism_contract.py` | `tests` | 232 | КОНТРАКТ (п.A-остаток3): ПОРОЖДЕНИЕ ИЕРАРХИИ НЕ ЗАВИСИТ ОТ ПОРЯДКА КАНАЛОВ. |  | 0 | 0 |  |
| `tests/test_hormone_gate_contract.py` | `tests` | 261 | КОНТРАКТ: кортизол — РАБОЧИЙ ФЛАГ ПОИСКА, дофамин — РАЗРЕШЕНИЕ ПИСАТЬ. |  | 0 | 0 |  |
| `tests/test_impact_contract.py` | `tests` | 196 | Контракты слоя «СИЛЫ ВОЗДЕЙСТВИЯ» (brain/impact.py). |  | 0 | 0 |  |
| `tests/test_k_recipient_contract.py` | `tests` | 133 | КОНТРАКТ: предлог «к/ко» — адресат, а не место. |  | 0 | 0 |  |
| `tests/test_kinship_contract.py` | `tests` | 263 | КОНТРАКТ: РОДСТВЕННЫЕ СВЯЗИ ЧЕРЕЗ ДРУГУЮ СУЩНОСТЬ (хозяйский заказ 02.11). |  | 0 | 0 |  |
| `tests/test_kinship_edge_contract.py` | `tests` | 353 | КОНТРАКТ ФАЗЫ 2: родительный определитель оставляет после себя РЕБРО. |  | 0 | 0 |  |
| `tests/test_langborder_contract.py` | `tests` | 1146 | Контракт границы языка (очередь, IR-блок, шаг A0). |  | 0 | 0 |  |
| `tests/test_learning_contract.py` | `tests` | 699 | Контракт обучения: текст -> знание, и НИКАКОЙ тихой порчи известного. |  | 0 | 0 |  |
| `tests/test_lemma_service_contract.py` | `tests` | 598 | КОНТРАКТ ЯЗЫКОВЫХ СЛУЖБ ЯДРА (шаги A2.2 и A2.3 границы языка) |  | 0 | 0 |  |
| `tests/test_lineage_contract.py` | `tests` | 605 | КОНТРАКТ: подтверждением считается ОТДЕЛЬНОЕ ПРОИСХОЖДЕНИЕ, а не новый |  | 0 | 0 |  |
| `tests/test_memory_isolation_contract.py` | `tests` | 692 | Где живёт память и кто имеет право менять её состояние. |  | 0 | 0 |  |
| `tests/test_negation_contract.py` | `tests` | 245 | КОНТРАКТ: ОБЛАСТЬ ДЕЙСТВИЯ «НЕ» И НУЛЕВАЯ СВЯЗКА (очередь: баг «не A, а B»). |  | 0 | 0 |  |
| `tests/test_parse_notes_contract.py` | `tests` | 576 | Контракт «заметка разбора обязана дойти до отчёта» (очередь, пункт B). |  | 0 | 0 |  |
| `tests/test_parser_contract.py` | `tests` | 104 | Понималка (кирпич №4): текст -> ролевая структура (каркас говорилки). |  | 0 | 0 |  |
| `tests/test_prep_po_contract.py` | `tests` | 121 | КОНТРАКТ: предлог «по» — PATH (путь/колея) и время (CIRCUMSTANCE). |  | 0 | 0 |  |
| `tests/test_prep_s_contract.py` | `tests` | 148 | КОНТРАКТ: предлог «с/со» — WITH (совместность), PATH (источник), время. |  | 0 | 0 |  |
| `tests/test_prep_v_time_contract.py` | `tests` | 91 | КОНТРАКТ: «в/на» + слово времени = обстоятельство, а не место. |  | 0 | 0 |  |
| `tests/test_preposition_attachment_contract.py` | `tests` | 45 | Attachment contracts from the expert task; fixtures are data, not metric exceptions. |  | 0 | 0 |  |
| `tests/test_preposition_structure_contract.py` | `tests` | 16 | Structural contracts for the preposition table; inspect source before dict construction. |  | 0 | 0 |  |
| `tests/test_presentation_numbers_contract.py` | `tests` | 310 | Контракт цифр витрины PRESENTATION.md (очередь, п. ПРЕЗ, открыт 31.10). |  | 0 | 0 |  |
| `tests/test_presenter_contract.py` | `tests` | 354 | Контракт логики окна (ui/presenter.py) — БЕЗ Tkinter и без мозга. |  | 0 | 0 |  |
| `tests/test_project_map_contract.py` | `tests` | 66 | Contracts for the deterministic AST-only project map. |  | 0 | 0 |  |
| `tests/test_pronouns_contract.py` | `tests` | 98 | Слой местоимений (lang/ru/pronouns.py): привязка притяжательных к антецеденту. |  | 0 | 0 |  |
| `tests/test_provenance_scalar_contract.py` | `tests` | 204 | КОНТРАКТ П1b: СКАЛЯР ПРОИСХОЖДЕНИЯ ОБЯЗАН ОТРАЖАТЬ ПОСЛЕДНЕЕ ДОКАЗАТЕЛЬСТВО. |  | 0 | 0 |  |
| `tests/test_question_subject_contract.py` | `tests` | 198 | Замок п. F2: вопрос обязан искать ТОТ ЖЕ узел, который создаёт обучение. |  | 0 | 0 |  |
| `tests/test_recall_contract.py` | `tests` | 248 | Контрактные тесты узнавания: память обязана находить сущность по ЛЮБОЙ форме. |  | 0 | 0 |  |
| `tests/test_records_contract.py` | `tests` | 219 | Контракт записи об entity: что вообще имеет право называться знанием. |  | 0 | 0 |  |
| `tests/test_relation_naming_contract.py` | `tests` | 139 | КОНТРАКТ ИМЕНОВАНИЯ СВЯЗЕЙ (решение хозяина 0.1/0.3). |  | 0 | 0 |  |
| `tests/test_relation_read_contract.py` | `tests` | 274 | КОНТРАКТ ДЫРЫ F: ОТНОШЕНИЕ, КОТОРОЕ МИР ПИШЕТ, А СПРОСИТЬ НЕЧЕМ. |  | 0 | 0 |  |
| `tests/test_relcov_contract.py` | `tests` | 105 | Замок на ИЗМЕРИТЕЛЬ tools/relcov.py. До 01.11 у этой меры тестов не было |  | 0 | 0 |  |
| `tests/test_remaining_prepositions_contract.py` | `tests` | 116 | Remaining prepositions: named refusals preserve facts about the main clause. |  | 0 | 0 |  |
| `tests/test_repeat_witness_contract.py` | `tests` | 388 | Пересказ НЕ подтверждает. Достоверность растёт только от ОТДЕЛЬНОГО |  | 0 | 0 |  |
| `tests/test_reverse_query_contract.py` | `tests` | 294 | КОНТРАКТ П2: ОБРАТНЫЙ ЗАПРОС. «КТО ССЫЛАЕТСЯ НА ЭТО СЛОВО». |  | 0 | 0 |  |
| `tests/test_role_category_contract.py` | `tests` | 130 | РОЛЬ НЕ ЕСТ КАК КАТЕГОРИЯ. Замок на ложь, которую ничто другое не мерит. |  | 0 | 0 |  |
| `tests/test_sdr_contract.py` | `tests` | 323 | Контрактные тесты на слой SDR. |  | 0 | 0 |  |
| `tests/test_segmenter_contract.py` | `tests` | 253 | test_segmenter_contract.py — замок IR A2.4: разбор текста приносит язык. |  | 0 | 0 |  |
| `tests/test_shared_tail_contract.py` | `tests` | 202 | ОБЩИЙ ХВОСТ — НЕ ТОЖДЕСТВО. |  | 0 | 0 |  |
| `tests/test_sim_readonly_contract.py` | `tests` | 136 | Кирпич 9b: замок «симулятор не пишет» обязан быть зрячим. |  | 0 | 0 |  |
| `tests/test_simulator_contract.py` | `tests` | 162 | Контракт СИМУЛЯТОРА (brain/simulator.py) — механизм вывода «почему». |  | 0 | 1 |  |
| `tests/test_sleep_contract.py` | `tests` | 747 | КОНТРАКТ SLEEP CYCLE (очередь memory.txt, п.23-доработка, P1). |  | 0 | 0 |  |
| `tests/test_smart_search_contract.py` | `tests` | 110 | УМНЫЙ ПОИСК (brain/smart_search.py): вывод НЕЯВНЫХ связей из определений базы. |  | 0 | 0 |  |
| `tests/test_speaker_contract.py` | `tests` | 115 | КОНТРАКТ: ГОВОРИЛКА-КОНСТРУКТОР (кирпич №1 по плану советчиков). |  | 0 | 0 |  |
| `tests/test_speaker_extend_contract.py` | `tests` | 143 | КОНТРАКТ: ГОВОРИЛКА-КОНСТРУКТОР, расширение на примеры 2/3/4 |  | 0 | 0 |  |
| `tests/test_static_hygiene.py` | `tests` | 523 | Статическая проверка исходников: мёртвый код и «обещание без реализации». |  | 0 | 0 |  |
| `tests/test_step_rule_contract.py` | `tests` | 196 | КОНТРАКТ П4: ОБХОД ОБЯЗАН УМЕТЬ ОТКАЗАТЬ (правило шага). |  | 0 | 0 |  |
| `tests/test_story_kinship_contract.py` | `tests` | 91 | A learned definition is a rule, not a prewritten answer about a story. |  | 0 | 0 |  |
| `tests/test_subordinate_contract.py` | `tests` | 358 | КОНТРАКТ: ПРИДАТОЧНЫЕ (очередь, п.18). |  | 0 | 0 |  |
| `tests/test_success_is_a_written_record_contract.py` | `tests` | 286 | КОНТРАКТ: УСПЕХ КАНАЛА = ВОШЕДШАЯ ЗАПИСЬ, А НЕ НЕПУСТОЙ ОТВЕТ. |  | 0 | 0 |  |
| `tests/test_teacher_definition_contract.py` | `tests` | 150 | ДЫРА 5 «ПРОБЕЛ УЧИТЕЛЯ»: определения учителя не идут через extract_text. |  | 0 | 0 |  |
| `tests/test_teacher_prompt_contract.py` | `tests` | 198 | КОНТРАКТ ПРОМПТА ЛОКАЛЬНОГО УЧИТЕЛЯ (п.A-остаток2). |  | 0 | 0 |  |
| `tests/test_teacher_relation_contract.py` | `tests` | 190 | УЧИТЕЛЬ ОБЯЗАН УМЕТЬ СКАЗАТЬ «КТО КОМУ ПРИХОДИТСЯ», а не только «КТО ЧЕМУ». |  | 0 | 0 |  |
| `tests/test_teacher_staging_contract.py` | `tests` | 297 | Учитель учится в КАРАНТИН, а не во Вселенную (сво право хозяина). |  | 0 | 0 |  |
| `tests/test_u_phrase_contract.py` | `tests` | 177 | КОНТРАКТ: «у X Y» без глагола — указатель близости, движок решает тип. |  | 0 | 0 |  |
| `tests/test_unknown_status_contract.py` | `tests` | 445 | Два разных «не знаю»: спрашивали — или не спрашивали. |  | 0 | 0 |  |
| `tests/test_verb_entails_contract.py` | `tests` | 70 | Контракт направленного семантического родства глаголов (ENTAILS). |  | 0 | 0 |  |
| `tests/test_weight_authority_contract.py` | `tests` | 523 | Вес связи принадлежит ОСНОВАНИЮ, а не тому, кто громче высказался. |  | 0 | 0 |  |
| `tests/test_where_location_contract.py` | `tests` | 216 | КОНТРАКТ, ОЧЕРЕДЬ B: СВЯЗЬ «ГДЕ» С МЕСТОМ НЕ ЗАПИСАНА (SUBORDINATE_TASK.md, п.9). |  | 0 | 0 |  |
| `tests/test_why_contract.py` | `tests` | 166 | КОНТРАКТ: «почему» — честный уровень 1 (первый кирпич настоящей думалки). |  | 0 | 0 |  |
| `tests/test_wiki_quality_contract.py` | `tests` | 366 | Качество того, что УЧИТЕЛЬ приносит из Википедии: определение и свойства. |  | 0 | 0 |  |
| `tests/test_wiki_selfloop_contract.py` | `tests` | 194 | ДВЕ ДЫРЫ КАНАЛА ВИКИ, ИЗМЕРЕННЫЕ 08.11 В ВЕЧЕР. |  | 0 | 0 |  |
| `tests/test_wordorder_contract.py` | `tests` | 190 | КОНТРАКТ: ОБРАТНЫЙ ПОРЯДОК СЛОВ НЕ ИМЕЕТ ПРАВА МЕНЯТЬ СМЫСЛ (очередь, п.A1). |  | 0 | 0 |  |
| `tests/test_world_cache.py` | `tests` | 61 | Контракт кэша мира (очередь, п.13). |  | 0 | 0 |  |
| `tests/test_world_transaction.py` | `tests` | 79 | Контракт транзакций мира (очередь, п.11). |  | 0 | 0 |  |
| `tests/test_worldfile_contract.py` | `tests` | 290 | Контракт файла Вселенной (core/worldfile.py) и правила записи учителей. |  | 0 | 0 |  |
| `tools/ablation_teacher.py` | `tools` | 228 | АБЛЯЦИЯ: помогает ли СЛОТ ДЛЯ ОТНОШЕНИЯ в запросе к локальному Учителю. |  | 0 | 0 |  |
| `tools/clean_world.py` | `tools` | 334 | tools/clean_world.py — привести lipid_world.json к правилам записи. |  | 0 | 0 |  |
| `tools/compare_channels.py` | `tools` | 316 | СХЛЁСТКА КАНАЛОВ: один сюжет, два источника знания, сравнение ЧЕМ, а не «как». |  | 0 | 0 |  |
| `tools/cortex_demo.py` | `tools` | 65 | tools/cortex_demo.py — самопроверка предиктивного цикла (переехала из ядра). |  | 0 | 0 |  |
| `tools/e2e_gui.py` | `tools` | 266 | Сквозной прогон п.6 «выучил -> вспомнил» через окно. |  | 0 | 0 |  |
| `tools/e2e_live_teacher.py` | `tools` | 238 | ЧЕСТНЫЙ сквозной прогон с ЖИВЫМ Учителем (llama.cpp @8080). |  | 0 | 0 |  |
| `tools/e2e_verdict.py` | `tools` | 169 | Решающая логика сквозного прогона п.6 — ВЫНЕСЕНА ИЗ tools/e2e_gui.py. |  | 1 | 1 |  |
| `tools/genitive_theft.py` | `tools` | 135 | РОДИТЕЛЬНЫЙ ОПРЕДЕЛИТЕЛЬ ПРИ ПОДЛЕЖАЩЕМ — что он крадёт и где. |  | 0 | 0 |  |
| `tools/genitive_writer.py` | `tools` | 116 | РОДИТЕЛЬНЫЙ ПРИ СУЩЕСТВИТЕЛЬНОМ — доходит ли дело до выбора отношения. |  | 0 | 0 |  |
| `tools/golden_corpus.py` | `tools` | 365 | tools/golden_corpus.py — метрика качества экстрактора (очередь, пункт A). |  | 0 | 2 |  |
| `tools/kinship_mark_check.py` | `tools` | 266 | ЗАМЕР ПЕРЕД МЕХАНИЗМОМ В: достаточна ли иерархия как метка родства. |  | 0 | 0 |  |
| `tools/langborder.py` | `tools` | 723 | ГРАНИЦА ЯЗЫКА: кто и где смешивает русский с языконейтральным ядром. |  | 1 | 1 |  |
| `tools/measure_long_session.py` | `tools` | 234 | СКОЛЬКО СТОИТ долгая живая сессия: замер цены урока и сна, а не обещание. |  | 0 | 0 |  |
| `tools/p_kinship_relation.py` | `tools` | 103 | ЗАМЕР ПО РЕШЕНИЮ БОССА: можно ли менять ВЫБОР отношения экстрактором. |  | 0 | 0 |  |
| `tools/pilot_story.py` | `tools` | 266 | ПИЛОТ 0: короткий сюжет с семантической загадкой -> обучение -> вопросы. |  | 0 | 0 |  |
| `tools/presnum.py` | `tools` | 480 | Цифры витрины PRESENTATION.md снимаются здесь, а не в голове у автора. |  | 0 | 1 |  |
| `tools/project_map.py` | `tools` | 191 | Build a deterministic, AST-only map of this project without importing it. | инструмент | 0 | 1 | генератор карты проекта |
| `tools/relcov.py` | `tools` | 206 | Покрытие реестра отношений: ДВА числа, а не одно (замер, а не утверждение). |  | 1 | 1 |  |
| `tools/sleep_cycle.py` | `tools` | 305 | tools/sleep_cycle.py — измерить сон на ЖИВОЙ памяти и ничего не испортить. |  | 0 | 0 |  |
| `tools/static_past_check.py` | `tools` | 203 | ПРОХОДИТ ЛИ СТАТИКА ПРОШЕДШЕГО ВРЕМЕНИ В МИР — замер перед механизмом В. |  | 0 | 0 |  |
| `tools/story_without_lesson.py` | `tools` | 146 | ИСТОРИЯ БЕЗ УРОКА ОПРЕДЕЛЕНИЙ — что даёт один рассказ. |  | 0 | 0 |  |
| `ui/__init__.py` | `ui` | 1 | Пакет ui: графический интерфейс и headless-прогон. | инициализатор_пакета | 0 | 0 | пакетный инициализатор |
| `ui/app_gui.py` | `ui` | 1491 | ui/app_gui.py — окно Lipid-2: вкладки «Обучение» и «Симуляция». |  | 5 | 3 |  |
| `ui/headless.py` | `ui` | 496 | ui/headless.py — собрать окно, отработать событиям и закрыть без человека. | скрипт | 1 | 0 | скрипт для GUI-тестов |
| `ui/headless_xray.py` | `ui` | 130 | ui/headless_xray.py — собрать настоящее окно, загрузить соц. рассказ кошки и | инструмент | 0 | 0 | headless-повтор эксперимента через окно: вывод кнопки X-RAY в файл |
| `ui/presenter.py` | `ui` | 282 | ui/presenter.py — логика окна без Tkinter. |  | 2 | 3 |  |

## Сироты

Production-модули без импортёров вне `tests/` и `tools/`; пакеты
(`__init__.py`) перечислены в разделе «Пакеты». Список не является
рекомендацией удалить файлы; назначение оставлено владельцу.

- `Boxes/test_boxes_engine.py` — контракты
- `Boxes/test_story_simulator.py` — контракты
- `archive/social_sim/brain/inquiry.py` — архив
- `archive/social_sim/brain/synapses.py` — архив
- `archive/social_sim/goal_riddle.py` — архив
- `archive/social_sim/social_boxes.py` — архив
- `archive/social_sim/social_sim.py` — архив
- `archive/social_sim/tests/test_closeness_derive_contract.py` — архив
- `archive/social_sim/tests/test_emotion_calibration_contract.py` — архив
- `archive/social_sim/tests/test_expect_contract.py` — архив
- `archive/social_sim/tests/test_inquiry_contract.py` — архив
- `archive/social_sim/tests/test_question_contract.py` — архив
- `archive/social_sim/tests/test_schemes_contract.py` — архив
- `archive/social_sim/tests/test_social_boxes_contract.py` — архив
- `archive/social_sim/tests/test_social_live_contract.py` — архив
- `archive/social_sim/tests/test_social_sim_contract.py` — архив
- `archive/social_sim/tests/test_story_gaps_contract.py` — архив
- `archive/social_sim/tests/test_synapses_contract.py` — архив
- `brain/framefiller.py` — заготовка_ждёт_подключения
- `lang/ru/parser.py` — заготовка_ждёт_подключения
- `lang/ru/speaker.py` — заготовка_ждёт_подключения
- `run.py` — точка_входа
- `ui/headless_xray.py` — инструмент

## Пакеты

Инициализаторы пакетов (`__init__.py`). Они не считаются сиротами;
их назначение закреплено пакетом.

- `brain/__init__.py` — инициализатор_пакета
- `core/__init__.py` — инициализатор_пакета
- `data/__init__.py` — инициализатор_пакета
- `lang/__init__.py` — инициализатор_пакета
- `lang/ru/__init__.py` — инициализатор_пакета
- `teachers/__init__.py` — инициализатор_пакета
- `ui/__init__.py` — инициализатор_пакета

## Модули `core/` и `brain/` без прямого теста-импортёра

- `brain/__init__.py`
- `brain/emotions.py`
- `brain/storyload.py`
- `core/__init__.py`
- `core/index.py`
- `core/synapses.py`

## Модули `core/` и `brain/` без первой строки docstring

- нет

## Примечания владельца

- `Boxes/adapter.py` — adapter : адаптер событий extractor для ящиков
- `Boxes/demo_cat_canary.py` — демо : трасса доверия кошки и канарейки
- `Boxes/engine.py` — рабочий : самостоятельный движок семантических ящиков
- `Boxes/story_simulator.py` — экспериментальный_симулятор : социальная причина через Boxes и эмоции по тикам
- `Boxes/test_boxes_engine.py` — контракты : 18 сохранённых тестов движка ящиков
- `Boxes/test_story_simulator.py` — контракты : проверки социальной симуляции и эмоциональной причины
- `archive/social_sim/brain/inquiry.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/brain/synapses.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/goal_riddle.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/social_boxes.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/social_sim.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/tests/test_closeness_derive_contract.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/tests/test_emotion_calibration_contract.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/tests/test_expect_contract.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/tests/test_inquiry_contract.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/tests/test_question_contract.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/tests/test_schemes_contract.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/tests/test_social_boxes_contract.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/tests/test_social_live_contract.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/tests/test_social_sim_contract.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/tests/test_story_gaps_contract.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `archive/social_sim/tests/test_synapses_contract.py` — архив : соц-слой, ушёл в архив 2026-11-23 (реорганизация под Boxes)
- `brain/__init__.py` — инициализатор_пакета : пакетный инициализатор
- `brain/framefiller.py` — заготовка_ждёт_подключения : ДУМАЛКА: заполнение ролевого каркаса из базы
- `brain/lipid2_brain.py` — рабочий : мозг-оркестратор: обучение, память, сон
- `core/__init__.py` — инициализатор_пакета : пакетный инициализатор
- `core/adapter.py` — неясно_решение_владельца : вопрос хозяину: жив ли
- `core/graph.py` — рабочий : граф памяти поверх StorageManager
- `core/storage.py` — рабочий : бинарный storage + типы узлов/связей
- `data/__init__.py` — инициализатор_пакета : пакетный инициализатор
- `lang/__init__.py` — инициализатор_пакета : пакетный инициализатор
- `lang/ru/__init__.py` — инициализатор_пакета : пакетный инициализатор
- `lang/ru/parser.py` — заготовка_ждёт_подключения : понималка: текст -> ролевая структура
- `lang/ru/speaker.py` — заготовка_ждёт_подключения : говорилка: структура -> предложение
- `run.py` — точка_входа : запуск GUI
- `teachers/__init__.py` — инициализатор_пакета : пакетный инициализатор
- `tests/test_boxes_contract.py` — контракты : общие контракты Boxes v2
- `tools/project_map.py` — инструмент : генератор карты проекта
- `ui/__init__.py` — инициализатор_пакета : пакетный инициализатор
- `ui/headless.py` — скрипт : скрипт для GUI-тестов
- `ui/headless_xray.py` — инструмент : headless-повтор эксперимента через окно: вывод кнопки X-RAY в файл
