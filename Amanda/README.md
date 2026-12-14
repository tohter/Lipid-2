# Amanda

Думалка на графах, «движок смысла». Движок **активный и ничего не знающий**:
поведение задаётся данными, движок лишь исполняет связи.

## Задача сейчас

**Учитель извлекает смыслы из текста.** Движок, понималка и говорилка
подгоняются под то, что учитель реально умеет, — а не наоборот.

Смыслы берутся из трёх источников:

| источник | что даёт | объём |
|---|---|---|
| **RuWordNet** | иерархия понятий, related- и domain-связи | 97 МБ в venv |
| **Википедия** | ситуации и связи из текста статьи | 6,3 ГБ дамп + индекс 9,1 ГБ |
| **Викисловарь** | определения, синонимы | индекс 444 МБ |

## Что проверено

Родителя учитель создаёт сам из гиперонима RuWordNet:
```
автомобиль → автомототранспортное средство (0,6, reason=ok)
```

Родственные связи достаются в **два шага** (в один не выходит — даёт
«шофёр, бензин»):
```
автомобиль → дорожное движение → нарушение ПДД → ПДД
```

Энциклопедические связи RuWordNet не даёт, а Википедия даёт. «Светофор ↔
красный» в словаре отсутствует, но есть в статье «Правый поворот на красный
свет»: «…транспортным средствам на светофоре… при запрещающем (красном)
сигнале… до въезда на перекресток».

## Поиск по Википедии

Индекс `data/wiki_index.sqlite` (2 145 744 статьи) хранит таблицу `lemma` —
37 млн пар «слово → статья»:

```python
# пары ищутся хорошо, тройки шумят: «красный» встречается в 15 164 статьях
select title, count(*) from lemma
 where lemma in ('перекрёсток', 'красный')
 group by title order by count(*) desc
```

Правила, выведенные из замеров:
- идти **от редкого слова** (`перекрёсток` — 828 статей, `красный` — 15 164);
- **пара лучше тройки**: по трём сразу находится мусор;
- лид в индексе короткий (≈293 символа) — полный текст брать из дампа
  через `tools/wiki_corpus.read_articles` (статья «Светофор» — 46 837 символов).

## Структура

```
teachers/   train_text (учитель), lexicon (RWN/словарь), amanda_writer,
            parent_gate, teacher_wiki_amanda, syntax_uvod
lang/ru/    context (смыслы омонимов), understand, speak_answer,
            segmenter, lemma, frames, hearst, negation, split
engine/     store (SQLite), box_handler, router, relations, graph, compiler
tools/      wiki_dump, wiki_corpus, build_wiki_index, rwn_check,
            check_imports, audit_hardcode, run_tests
data/       corpus/, индексы data/*.sqlite (вне git)
```

## Запуск

```bash
cd /home/tohter/LipidQwen/Amanda
../.venv/bin/python -c "
import os; os.environ['AMANDA_OFFLINE']='1'
from teachers import lexicon
print(lexicon.pick_parent('автомобиль', set(), set()))"
```

Проверки:
```bash
../.venv/bin/python tools/check_imports.py
../.venv/bin/python tools/audit_hardcode.py
../.venv/bin/python tools/run_tests.py --tier smoke|affected|full
```

## Прошлое

Всё прежнее — `Amanda_old_archive.zip` (493 КБ, 143 файла): старая ручная база
449 карточек, 57 тестов, карантин, сон, пилот, бенчмарки, окно tkinter,
`simulate.py`. Правила и находки прошлых заданий — в `TASK_LOG.md`.
