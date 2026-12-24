#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ИНДЕКС ДАМПА ВИКИПЕДИИ (Задание 3, фаза 5). Отдельный файл, не база Amanda.

    python tools/build_wiki_index.py --dump Wiki/ruwiki-...xml.bz2 \
        --index Wiki/ruwiki-...-index.txt.bz2 --limit 5000

Что кладём в `textbooks/wiki/wiki_index.sqlite` (по заданию):
  * заголовок статьи;
  * ПЕРВЫЙ АБЗАДЦ (лид) — остальной текст не храним;
  * список категорий;
  * мешок лемм лида — для поиска.

Зачем лид, а не статья. Лид энциклопедии — это то место, где стоит
определение: «Щука — рыба семейства щуковых». Хвост статьи для верификации
(фаза 6) бесполезен, а место занимает. По заданию хранилище не больше 30 ГБ.

Чтение потоково, без распаковки архива: см. `tools/wiki_dump.py`. Партиями:
`--limit` отдать N статей и остановиться, `--start-key` продолжить с места.
Прогон прерывается командой — прогресс не теряется, повторный запуск
продолжает (INSERT OR REPLACE по заголовку).
"""
import argparse
import json
import os
import re
import sqlite3
import sys
import time
from typing import Dict, List, Optional, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, _HERE)

import wiki_dump  # noqa: E402

DEFAULT_DB = os.path.join(ROOT, "textbooks", "wiki", "wiki_index.sqlite")

SCHEMA = """
CREATE TABLE IF NOT EXISTS article (
    title       TEXT PRIMARY KEY,
    lead        TEXT NOT NULL,
    categories  TEXT NOT NULL,      -- JSON-список
    world       TEXT NOT NULL DEFAULT 'real',
    lead_tokens INTEGER NOT NULL DEFAULT 0,
    doc_hash    TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS lemma (
    lemma   TEXT NOT NULL,
    title   TEXT NOT NULL,
    weight  REAL NOT NULL DEFAULT 1.0,
    PRIMARY KEY (lemma, title)
);
CREATE TABLE IF NOT EXISTS category (
    category TEXT NOT NULL,
    title    TEXT NOT NULL,
    PRIMARY KEY (category, title)
);
CREATE TABLE IF NOT EXISTS progress (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lemma_lemma ON lemma(lemma);
CREATE INDEX IF NOT EXISTS idx_category_cat ON category(category);
"""

# ── Слова, которые должны жить в данных ─────────────────────────────
# Мир статьи определяется её категориями (требование фазы 6, п.3), поэтому
# словари категорий лежат в `data/wiki_config.json`, а не здесь. Тем не менее
# разметка вики — это свойство ВИКИПЕДИИ, а не нашего языка, её вычищаем кодом.

TEMPLATE_RE = re.compile(r"\{\{[^{}]*\}\}")
COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
REF_RE = re.compile(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", re.DOTALL)
TAG_RE = re.compile(r"<[^>]+>")
LINK_RE = re.compile(r"\[\[(?:[^\[\]|]*\|)?([^\[\]|]*)\]\]")
EXTLINK_RE = re.compile(r"\[https?://[^\]]*\]")
CATEGORY_RE = re.compile(r"\[\[Категория:([^\]|]+)(?:\|[^\]]*)?\]\]")
FILECAT_RE = re.compile(r"\[\[(?:Файл|File|Изображение|Image|[Фф]айл|[Ии]зображение):"
                        r"[^\]]*(?:\]\]|$)", re.DOTALL | re.IGNORECASE)
MATH_RE = re.compile(r"<math[^>]*>.*?</math>", re.DOTALL | re.IGNORECASE)
HEADING_RE = re.compile(r"^(=+).*?\1\s*$", re.MULTILINE)
QUOTES_RE = re.compile(r"'{2,}")
SPACES_RE = re.compile(r"[ \t\u00a0]+")
BLANKS_RE = re.compile(r"\n{2,}")
WORD_RE = re.compile(r"[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z\-]+")
# Строка начинается с куска таблицы/шаблона/файла — это метаданные статьи,
# а не её лид.
TABLE_LINE_RE = re.compile(r"^[!|]")
ENTITY_RE = re.compile(r"&(nbsp|thinsp|ensp|mdash|ndash|laquo|raquo|quot|amp);")
UNNAMED_ENTITY_RE = re.compile(r"&#?[0-9A-Za-z]+;")


def config() -> Dict:
    """Настройки индекса: сколько хранить, какие категории дают какой мир."""
    path = os.path.join(ROOT, "data", "wiki_config.json")
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def clean_markup(text: str) -> str:
    """Вычистить вики-разметку: шаблоны, ссылки, теги, курсив.

    Требование задания (п.4): проверка на случайной выборке, что разметка
    вычищена. Поэтому чистка — чистая функция без состояния, её легко
    проверить на таблице примеров.
    """
    text = COMMENT_RE.sub(" ", text)
    text = REF_RE.sub(" ", text)
    # Формулы TeX: в лиде от них остаются куски вроде `t_{\text{P}}`.
    text = MATH_RE.sub(" ", text)
    # Файлы и картинки — служебные, их в лиде быть не должно.
    text = FILECAT_RE.sub(" ", text)
    # Шаблоны вкладываются на глубину больше любой, какую даёт один проход
    # регулярки («{{Карточка|a={{lang|la}}}}»). Снимаем изнутри наружу.
    for _ in range(20):
        stripped = TEMPLATE_RE.sub(" ", text)
        if stripped == text:
            break
        text = stripped
    text = LINK_RE.sub(r"\1", text)
    text = EXTLINK_RE.sub(" ", text)
    text = TAG_RE.sub(" ", text)
    text = QUOTES_RE.sub("", text)
    text = ENTITY_RE.sub(" ", text)
    text = SPACES_RE.sub(" ", text)
    return text.strip()


def extract_categories(wikitext: str) -> List[str]:
    """Список категорий статьи в порядке появления, без дублей."""
    seen, out = set(), []
    for name in CATEGORY_RE.findall(wikitext):
        name = name.strip()
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


def strip_templates(text: str) -> str:
    """Снять шаблоны вместе с многострочными: `{{Карточка|…\n| …}}`.

    Регулярка на одной строке такое не берёт, а инфобокс в начале статьи
    занимает десятки строк. Поэтому ищем парные скобки счётчиком — это
    надёжнее любой регулярки и работает за один проход.
    """
    out: List[str] = []
    depth = 0
    index = 0
    while index < len(text):
        pair = text[index:index + 2]
        if pair == "{{":
            depth += 1
            index += 2
            continue
        if pair == "}}" and depth:
            depth -= 1
            index += 2
            if not depth:
                out.append(" ")
            continue
        if not depth:
            out.append(text[index])
        index += 1
    return "".join(out)


def lead_region(wikitext: str, settings: Dict) -> str:
    """Шапка статьи: всё до первого заголовка раздела.

    Лид всегда лежит до первого `== Раздел ==`. Поэтому чистить всю статью
    (тридцать килобайт) впустую не надо — достаточно шапки. Ú обрезка по
    числу ЗНАКОВ не годится: обрыв на полушаблоне съест весь лид
    (проверено — так терялось 1000 лидов из 3000). Граница по заголовку —
    структурная, её шаблон не рвёт.
    """
    max_lines = int(settings.get("lead_scan_lines", 400))
    out: List[str] = []
    for number, line in enumerate(wikitext.split("\n")):
        if number >= max_lines:
            break
        if HEADING_RE.match(line.strip()) and line.count("=") >= 2:
            break
        out.append(line)
    return "\n".join(out)


def extract_lead(wikitext: str, settings: Dict) -> str:
    """Первый абзац статьи (лид), вычищенный от разметки.

    Лид кончается на пустой строке, на заголовке раздела или на списке —
    что встретится раньше. Ограничиваем длину: в лидерах бывают простыни.
    Темплаты снимаются ДО разбиения на строки: инфобокс занимает десятки
    строк, и построчно его не убрать.
    """
    max_chars = int(settings.get("max_lead_chars", 2000))
    skip_prefixes = tuple(settings.get("lead_skip_prefixes") or ())
    # Берём не всю статью (30 КБ в среднем), а её шапку: инфобокс плюс
    # первые абзацы. Снять шаблоны со всей статьи — впустую.
    head = lead_region(wikitext, settings)
    text = COMMENT_RE.sub(" ", head)
    text = strip_templates(text)
    # Всё до первого заголовка раздела.
    text = HEADING_RE.sub("\n", text)
    collected: List[str] = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            if collected:
                break
            continue
        # Строка таблицы или списка — это не лид, а разметка вёрстки.
        if TABLE_LINE_RE.match(line):
            continue
        if (line.startswith(("*", "#", "{|", "}", ";", "<!--"))
                or line.startswith(skip_prefixes)):
            if collected:
                break
            continue
        cleaned = clean_markup(line)
        # Остатки незакрытых ссылок от многострочных конструкций: убираем
        # сами скобки, текст остаётся — это всё равно текст статьи.
        cleaned = cleaned.replace("[[", " ").replace("]]", " ")
        cleaned = UNNAMED_ENTITY_RE.sub(" ", cleaned)
        cleaned = SPACES_RE.sub(" ", cleaned).strip()
        # Строка целиком из шаблона/файла — после чистки пусто, пропускаем.
        if not cleaned or not WORD_RE.search(cleaned):
            continue
        collected.append(cleaned)
        if sum(len(c) for c in collected) >= max_chars:
            break
    lead = " ".join(collected).strip()
    lead = SPACES_RE.sub(" ", lead)
    return lead[:max_chars]


def world_of(categories: List[str], settings: Dict) -> str:
    """Мир статьи по её категориям (требование фазы 6, п.3).

    Один и тот же ключ может быть подтверждён в «реальности» и в «сказке»
    отдельно, поэтому мир — свойство источника, а не догадки.
    """
    rules = settings.get("world_by_category") or {}
    for world, prefixes in rules.items():
        for prefix in prefixes:
            for name in categories:
                if name.lower().startswith(prefix.lower()):
                    return world
    return settings.get("default_world", "real")


class LemmaCache:
    """Запомненные леммы по слову.

    В лидах 60% слов — повторы (замерено на 3000 статей: 35778 слов,
    14321 уникальных). Разбор через pymorphy3 занимает три четверти всего
    времени сборки, поэтому кэш даёт около двух с половиной раз.
    """

    def __init__(self, lemmatize, limit: int = 400000):
        self._lemmatize = lemmatize
        self._cache: Dict[str, str] = {}
        self._limit = limit

    def __call__(self, word: str) -> str:
        """Лемма слова, из кэша или из морфологии."""
        known = self._cache.get(word)
        if known is not None:
            return known
        lemma = lower(self._lemmatize(word)) or word
        # При переполнении кэш забывается частями: гарантия памяти важнее
        # максимума попаданий, а частые слова быстро вернутся.
        if len(self._cache) >= self._limit:
            self._cache.clear()
        self._cache[word] = lemma
        return lemma

    def __len__(self) -> int:
        return len(self._cache)


def lemmas_of(lead: str, settings: Dict, lemmatize) -> List[str]:
    """Мешок лемм лида: слова длиннее порога, служебные отброшены.

    Лемматизатор приходит снаружи (`lang.ru.lemma`), потому что язык живёт в
    `lang/`, а не в инструменте. Если лемматизатора нет — берём слово как
    есть, индекс всё равно строится.
    """
    min_len = int(settings.get("min_word_length", 3))
    stop = set(settings.get("stop_words") or [])
    out, seen = [], set()
    for word in WORD_RE.findall(lead):
        lowered = word.lower()
        if len(lowered) < min_len or lowered in stop:
            continue
        lemma = lower(lemmatize(lowered)) or lowered
        if lemma in seen:
            continue
        seen.add(lemma)
        out.append(lemma)
    return out


def lower(value: str) -> str:
    """Привести лемму к нижнему регистру, сохранив пустоту."""
    return str(value or "").strip().lower()


def open_index(path: str) -> sqlite3.Connection:
    """Открыть (или создать) индекс и поднять схему."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    connection = sqlite3.connect(path)
    connection.executescript(SCHEMA)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=NORMAL")
    # WAL без ограничения растёт до сотен мегабайт, и вставки начинают
    # тормозить (замерено падение с 220 до 186 статей в секунду).
    connection.execute("PRAGMA wal_autocheckpoint=2000")
    connection.execute("PRAGMA cache_size=-200000")
    return connection


def get_progress(connection: sqlite3.Connection, key: str) -> Optional[str]:
    """Где остановились: имя последней записанной статьи."""
    row = connection.execute("SELECT value FROM progress WHERE key = ?",
                             (key,)).fetchone()
    return row[0] if row else None


def set_progress(connection: sqlite3.Connection, key: str,
                 value: str) -> None:
    """Запомнить место остановки."""
    connection.execute(
        "INSERT INTO progress(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value))


def hash_text(text: str) -> str:
    """Отпечаток лида: два одинаковых лида — один документ (эталон сна, G)."""
    import hashlib

    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def store_article(connection: sqlite3.Connection, title: str, lead: str,
                  categories: List[str], world: str, lemmas: List[str],
                  categories_table: bool = True) -> None:
    """Записать статью и её мешок лемм."""
    connection.execute(
        "INSERT OR REPLACE INTO article"
        "(title, lead, categories, world, lead_tokens, doc_hash)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (title, lead, json.dumps(categories, ensure_ascii=False), world,
         len(lemmas), hash_text(lead)))
    if lemmas:
        connection.executemany(
            "INSERT OR REPLACE INTO lemma(lemma, title, weight) "
            "VALUES (?, ?, 1.0)",
            [(lemma, title) for lemma in lemmas])
    if categories_table and categories:
        connection.executemany(
            "INSERT OR REPLACE INTO category(category, title) VALUES (?, ?)",
            [(name, title) for name in categories])


def build(dump_path: str, index_path: Optional[str], db_path: str,
          limit: Optional[int] = None, batch: int = 500,
          verbose: bool = True) -> Dict:
    """Построить индекс партиями. Возвращает отчёт.

    `limit` — сколько статей прочитать за прогон (None — до конца дампа).
    Остановиться можно в любой момент: место записано в `progress`, повторный
    запуск продолжит с того же заголовка.
    """
    settings = config()
    connection = open_index(db_path)
    lemmatize = LemmaCache(_lemmatizer(settings))
    start_title = get_progress(connection, "last_title")
    stats = {"articles": 0, "skipped_empty": 0, "seconds": 0.0,
             "started_from": start_title, "lemmas": 0}
    started = time.time()
    write_part = 0
    seen_start = start_title is None

    for title, wikitext in wiki_dump.articles(dump_path):
        # Продолжение: всё, что было до записанного заголовка, пропускаем.
        if not seen_start:
            if title == start_title:
                seen_start = True
            continue
        lead = extract_lead(wikitext, settings)
        if not lead:
            stats["skipped_empty"] += 1
            continue
        categories = extract_categories(wikitext)
        world = world_of(categories, settings)
        lemmas = lemmas_of(lead, settings, lemmatize)
        store_article(connection, title, lead, categories, world, lemmas)
        stats["articles"] += 1
        stats["lemmas"] += len(lemmas)
        write_part += 1
        if write_part >= batch:
            set_progress(connection, "last_title", title)
            connection.commit()
            # Свернуть WAL: иначе он растёт и вставки замедляются.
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


def _lemmatizer(settings: Dict):
    """Взять лемматизатор языка, если он есть; иначе тождество.

    `lang.ru.lemma` отдаёт лемму через `core.morph`, а `core` живёт в
    корневой легаси-папке проекта — поэтому она тоже добавляется в `sys.path`.
    Без морфологии индекс всё равно строится, просто по словам: это
    хуже, но не отказ.
    """
    if not settings.get("use_lemmatizer", True):
        return lambda word: word
    parent_root = os.path.dirname(ROOT)
    if parent_root not in sys.path:
        sys.path.append(parent_root)
    try:
        from lang.ru import lemma as ru_lemma
        provider = ru_lemma.provider()
        provider("проверка")
        return provider
    except Exception:  # noqa: BLE001 - индекс обязан строиться и без морфологии
        return lambda word: word


def _say(stats: Dict, started: float) -> None:
    """Короткая строка о прогрессе."""
    elapsed = max(0.001, time.time() - started)
    rate = stats["articles"] / elapsed
    print(f"  статей {stats['articles']}, "
          f"{rate:.0f}/с, {elapsed:.0f}с", flush=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Индекс дампа Википедии")
    parser.add_argument("--dump", required=True, help="pages-articles.xml.bz2")
    parser.add_argument("--index", default=None,
                        help="файл индекса дампа (не обязателен)")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--limit", type=int, default=None,
                        help="сколько статей прочитать за прогон")
    parser.add_argument("--batch", type=int, default=500)
    parser.add_argument("--reset", action="store_true",
                        help="начать с начала, забыть прогресс")
    args = parser.parse_args(argv)

    if args.reset and os.path.exists(args.db):
        for suffix in ("", "-wal", "-shm"):
            if os.path.exists(args.db + suffix):
                os.remove(args.db + suffix)
        print(f"прогресс сброшен, файл {args.db} удалён")

    stats = build(args.dump, args.index, args.db, limit=args.limit,
                  batch=args.batch)
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
