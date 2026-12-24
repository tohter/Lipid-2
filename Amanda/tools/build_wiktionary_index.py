# -*- coding: utf-8 -*-
"""Построить индекс Викисловаря для `WiktionaryVerifier` (фаза 6 задания 3).

Скачанный дамп `ruwiktionary-latest-pages-articles-multistream.xml.bz2`
(~0.4 ГБ) читается потоково (multistream), распаковывать целиком не нужно.
Для каждой основной статьи (слово = заголовок) извлекаем ПЕРВОЕ определение
(`# ...` из первого раздела `==== Значение ====`), очищаем разметку и пишем
в `data/wiktionary_index.sqlite` в ТОЙ ЖЕ схеме, что и `wiki_index.sqlite`
(article / lemma / category / progress). Отдельная база, основная не тронута.

`WiktionaryVerifier` уже использует этот формат: заголовок = слово, лид =
определение, мир — по категориям (у словаря их почти нет → `real`).

Команда (долгий запуск, возобновляем по `progress`):
    ../.venv/bin/python tools/build_wiktionary_index.py \
        /mnt/nvme/wikidump/ruwiktionary-latest-pages-articles-multistream.xml.bz2
"""
import os
import re
import sys
import time
from typing import Dict, Iterator, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import wiki_dump  # noqa: E402
from tools.build_wiki_index import (  # noqa: E402
    _lemmatizer, clean_markup, config, get_progress, hash_text, lemmas_of,
    open_index, set_progress, store_article, world_of)

DEFAULT_INDEX = os.path.join(ROOT, "textbooks", "wiki",
                             "wiktionary_index.sqlite")

# Заголовок раздела «Значение» в словарной статье.
VALUE_HEADING = re.compile(r"^\s*====\s*Значение\s*====\s*$", re.MULTILINE)
# Первое определение: строка, начинающаяся с `# ` (не служебные `#перевод`).
DEF_LINE = re.compile(r"^\s*#\s+(.*)$", re.MULTILINE)
# Редирект — не статья, определения нет.
REDIRECT = re.compile(r"^\s*#(REDIRECT|перенаправление)\b", re.IGNORECASE)


def extract_definition(wikitext: str) -> Optional[str]:
    """Первое определение слова из первого раздела «Значение».

    В словарной статье несколько частей речи (блоков `{{-ru-}}`), у каждого
    свой раздел «Значение». Берём первое определение первой части речи,
    очищаем от разметки. Если определения нет — None (страница-заглушка,
    редирект, или перечень без толкования).
    """
    if REDIRECT.search(wikitext):
        return None
    m = VALUE_HEADING.search(wikitext)
    if not m:
        return None
    # От раздела «Значение» до следующего раздела «==== ... ====».
    tail = wikitext[m.end():]
    # Хвост до конца текущей части речи (следующий `{{-ru-}}` блок уже вне).
    dm = DEF_LINE.search(tail)
    if not dm:
        return None
    raw = dm.group(1).strip()
    # Первое определение могло быть только пометой с переводом «# {{перевод|...}}»
    if not raw or raw.startswith("{{перевод"):
        return None
    lead = clean_markup(raw)
    return lead or None


def _latin_fragment(lead: str) -> str:
    """Хвост «(лат.)» в определении отделяем: в лиде он только мешает."""
    # Оставляем как есть; лемматизатор сам отсечёт латиницу.
    return lead


def build(dump_path: str, index_path: str = DEFAULT_INDEX,
          limit: Optional[int] = None, batch: int = 500,
          verbose: bool = True) -> Dict:
    """Построить словарный индекс партиями. Возвращает отчёт.

    Возобновляем: место записано в `progress.last_title`.
    """
    settings = config()
    connection = open_index(index_path)
    lemmatize = _lemmatizer(settings)
    start_title = get_progress(connection, "last_title")
    stats = {"articles": 0, "skipped_no_def": 0, "seconds": 0.0,
             "started_from": start_title, "lemmas": 0}
    started = time.time()
    write_part = 0
    seen_start = start_title is None

    for title, wikitext in wiki_dump.articles(dump_path):
        if not seen_start:
            if title == start_title:
                seen_start = True
            continue
        lead = extract_definition(wikitext)
        if not lead:
            stats["skipped_no_def"] += 1
            continue
        # У словаря категорий/миров практически нет → real по умолчанию.
        categories: List[str] = []
        world = world_of(categories, settings)
        lemmas = lemmas_of(lead, settings, lemmatize)
        store_article(connection, title, lead, categories, world, lemmas)
        stats["articles"] += 1
        stats["lemmas"] += len(lemmas)
        write_part += 1
        if write_part >= batch:
            set_progress(connection, "last_title", title)
            connection.commit()
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            write_part = 0
            if verbose:
                _say(stats, started)
        if limit and stats["articles"] >= limit:
            set_progress(connection, "last_title", title)
            break

    connection.commit()
    stats["seconds"] = round(time.time() - started, 1)
    stats["total_articles"] = connection.execute(
        "SELECT COUNT(*) FROM article").fetchone()[0]
    stats["total_lemmas"] = connection.execute(
        "SELECT COUNT(*) FROM lemma").fetchone()[0]
    connection.close()
    return stats


def _say(stats: Dict, started: float) -> None:
    """Короткая строка о ходе прогона."""
    per = (time.time() - started) / max(stats["articles"], 1)
    print(
        f"статей {stats['articles']} пустых {stats['skipped_no_def']} "
        f"лемм {stats['lemmas']} "
        f"{time.time() - started:6.0f} с ({per*1000:.1f} мс/ст.)",
        flush=True)


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dump", help="путь к дампу ruwiktionary ...xml.bz2")
    parser.add_argument("--index", default=DEFAULT_INDEX,
                        help="путь к индексу (по умолчанию textbooks/wiki/wiktionary_index.sqlite)")
    parser.add_argument("--limit", type=int, default=None,
                        help="сколько статей прочитать (для пробного прогона)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    stats = build(args.dump, args.index, limit=args.limit,
                  verbose=not args.quiet)
    print("ГОТОВО:", stats)
    return 0


if __name__ == "__main__":
    sys.exit(main())
