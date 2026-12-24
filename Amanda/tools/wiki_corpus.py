#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""КОРПУС из ДАМПА Википедии (Задание 4, фаза 3).

Собирает пилотный корпус научных статей напрямую из дампа ruwiki, не читая
весь дамп целиком:

  1. По `data/corpus_domains.json` берём по названиям категорий пул статей из
     уже построенного индекса `textbooks/wiki/wiki_index.sqlite` (таблицы `category`
     и `article`). Из пула каждого домена случайно с фиксированным seed
     выбираем `articles_per_domain` статей.
  2. Названия выбранных статей ищем в multistream-индексе дампа
     (`ruwiki-...-multistream-index.txt.bz2`): `название -> смещение` в
     несжатом потоке. Читаем индекс одним проходом, собирая только нужные
     названия (память не растёт с размером дампа).
  3. Оставшиеся потоки дампа читаем через `tools/wiki_dump.articles(start=...)`
     начиная со смещения нужной статьи — не проходя 6 ГБ до неё.
  4. Вики-разметку (шаблоны, ссылки, таблицы, сноски, служебные блоки)
     чистим теми же функциями, что и индекс (`build_wiki_index`).
  5. Тело статьи делим на абзацы — каждый абзац становится документом.
     Короче `min_article_chars` не берём; перенаправления и страницы
     неоднозначностей пропускаем.
  6. Дедупликация по нормализованному хэшу абзаца и по набору предложений
     (шаблонные фразы, повторяющиеся в разных статьях, считаются один раз).
  7. Пишем `textbooks/corpus_pilot/pilot.jsonl`.

Всё, что можно положить в данные, лежит в `data/corpus_domains.json`;
здесь только механика чтения и чистки.
"""
import argparse
import bz2
import hashlib
import json
import os
import random
import re
import sqlite3
import sys
import time
from typing import Dict, Iterator, List, Optional, Set, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import wiki_dump  # noqa: E402
from tools import build_wiki_index as bwi  # noqa: E402

DOMAINS = os.path.join(ROOT, "data", "corpus_domains.json")
INDEX = os.path.join(ROOT, "textbooks", "wiki", "wiki_index.sqlite")


def _path(name: str, default: str = "") -> str:
    """Путь из data/paths.json/env (аудит 19.12.2026, R4: пути — в конфиг)."""
    try:
        from engine import paths
        got = paths.get(name)
        if got:
            return got
    except Exception:
        pass
    return default


DUMP = _path("wiki_dump")
DUMP_IDX = _path("wiki_dump_index")
OUT = os.path.join(ROOT, "textbooks", "corpus_pilot", "pilot.jsonl")

SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+")
WORD_ONLY = re.compile(r"[А-Яа-яЁёA-Za-z]+")
# Знак ударения в Википедии — комбинируемый акут (U+0301) после гласной.
# В корпусе он мешает: «У́гол» — не то же слово, что «Угол», лемматизатор
# даёт мусор. Снимаем после всех прочих чисток.
ACCENT_RE = re.compile("[\u0300-\u036f]")
# Пробел перед пунктуацией — след снятых ссылок/сносок: «слово .»
SPACE_PUNCT_RE = re.compile(r"\s+([,.;:!?…])")
# Пустые скобки ( «( )» ) — след снятых латинских/формульных вставок.
EMPTY_PARENS_RE = re.compile(r"\(\s*[—–-]?\s*\)")
# Служебные блоки: галереи картинок, формулы, таблицы — не текст статьи.
GALLERY_RE = re.compile(r"<gallery[^>]*>.*?</gallery>", re.DOTALL | re.I)
MATH_BLOCK_RE = re.compile(r"<math[^>]*>.*?</math>", re.DOTALL | re.I)
# Строка-отсылка к файлу/картинке (в т.ч. без квадратных скобок, в галерее).
FILE_LINE_RE = re.compile(
    r"^\s*(?:\[\[)?(?:Файл|File|Изображение|Image|[Фф]айл|[Ии]зображение)\s*:",
)

def normalize_paragraph(text: str) -> str:
    """Финальная чистка абзаца: без ударений и пробелов перед знаками."""
    text = ACCENT_RE.sub("", text)
    text = EMPTY_PARENS_RE.sub(" ", text)
    text = SPACE_PUNCT_RE.sub(r"\1", text)
    text = bwi.SPACES_RE.sub(" ", text).strip()
    return text


def load_domains(path: str = DOMAINS) -> Dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def pick_titles(settings: Dict, index_path: str = INDEX) -> List[Dict]:
    """Выбрать статьи по доменам из индекса. Возвращает список
    `{title, domain}` детерминированно (seed из данных)."""
    seed = int(settings.get("seed", 0))
    per = int(settings.get("articles_per_domain", 40))
    chosen: List[Dict] = []
    seen: Set[str] = set()
    # статьи, которые брать НЕЛЬЗЯ: они уже в размеченной выборке (dev).
    # Список — данные, не код: путь в `exclude_titles` файла тем.
    excluded: Set[str] = set()
    exclude_path = settings.get("exclude_titles") or ""
    if exclude_path:
        if not os.path.isabs(exclude_path):
            exclude_path = os.path.join(ROOT, exclude_path)
        if os.path.exists(exclude_path):
            excluded = set(json.load(open(exclude_path, encoding="utf-8")))
            seen |= excluded
    conn = sqlite3.connect(f"file:{index_path}?mode=ro", uri=True)
    try:
        for domain in settings.get("domains") or []:
            name = domain.get("name") or ""
            pool: Set[str] = set()
            for category in domain.get("categories") or []:
                rows = conn.execute(
                    "SELECT c.title FROM category c JOIN article a "
                    "ON a.title = c.title WHERE c.category = ?",
                    (category,))
                for (title,) in rows:
                    pool.add(title)
            # детерминированный порядок -> воспроизводимая случайная выборка
            pool_sorted = sorted(pool - seen)
            rnd = random.Random(f"{seed}:{name}")
            rnd.shuffle(pool_sorted)
            took = 0
            for title in pool_sorted:
                if took >= per:
                    break
                chosen.append({"title": title, "domain": name})
                seen.add(title)
                took += 1
    finally:
        conn.close()
    return chosen


def offsets_for(titles: Set[str],
                index_path: str = DUMP_IDX) -> Dict[str, int]:
    """Смещения нужных статей из multistream-индекса дампа.

    Индекс большой (миллионы строк), поэтому читаем одним проходом и
    запоминаем только смещения для искомых названий.
    """
    wanted = set(titles)
    result: Dict[str, int] = {}
    if not os.path.exists(index_path):
        return result
    handle = (bz2.open(index_path, "rt", encoding="utf-8", errors="replace")
              if index_path.endswith(".bz2") else open(index_path,
                                                       encoding="utf-8",
                                                       errors="replace"))
    with handle:
        for line in handle:
            match = wiki_dump.INDEX_LINE.match(line.rstrip("\n"))
            if not match:
                continue
            offset, _page_id, title = match.groups()
            if title in wanted and title not in result:
                result[title] = int(offset)
    return result


def read_articles(dump_path: str, offsets: Dict[str, int],
                  batch: int = 0) -> Iterator[Tuple[str, str]]:
    """Прочитать нужные статьи, прыгая по блокам дампа.

    Смещение из multistream-индекса — начало отдельного сжатого блока.
    Поэтому для каждой нужной статьи делаем `seek` на её блок, распаковываем
    ОДИН блок (до `eof`) и берём нужные статьи из него. Ни один гигабайт
    между статьями не читается, даже если их смещения разбросаны по всему
    дампу.
    """
    if not offsets:
        return
    # Смещения выстраиваем по возрастанию; на одном блоке может быть
    # несколько наших статей — их берём за один заход.
    ordered = sorted(set(offsets.values()))
    by_offset: Dict[str, Set[str]] = {}
    for title, offset in offsets.items():
        by_offset.setdefault(offset, set()).add(title)
    got: Set[str] = set()
    total = len(offsets)
    for offset in ordered:
        wanted = by_offset[offset] - got
        if not wanted:
            continue
        limit = 5000 if not batch else batch
        for title, wikitext in wiki_dump.articles(
                dump_path, start=offset, limit=limit):
            if title in wanted:
                got.add(title)
                yield title, wikitext
                if len(got) >= total:
                    return


def is_redirect(wikitext: str) -> bool:
    head = wikitext.lstrip()[:200].lower()
    return head.startswith("#redirect") or head.startswith("#перенаправление")


def is_disambiguation(wikitext: str, title: str) -> bool:
    low = wikitext.lower()
    if "неоднозначност" in low[:2000]:
        return True
    if title.lower().endswith("(значения)"):
        return True
    return False


def paragraphs(wikitext: str) -> Iterator[str]:
    """Тело статьи -> абзацы. Шаблоны снимаем целиком (инфобокс на десятки
    строк), затем режем по пустым строкам, списки/таблицы/заголовки
    выкидываем."""
    text = bwi.strip_templates(wikitext)
    text = GALLERY_RE.sub("\n", text)
    text = MATH_BLOCK_RE.sub(" ", text)
    text = bwi.HEADING_RE.sub("\n", text)
    text = bwi.COMMENT_RE.sub(" ", text)
    for block in bwi.BLANKS_RE.split(text):
        lines: List[str] = []
        for line in block.split("\n"):
            stripped = line.strip()
            if not stripped:
                continue
            if FILE_LINE_RE.match(stripped):
                continue
            if (stripped.startswith(("*", "#", "{|", "}", "|", "!", ";",
                                     "<!--", "<"))
                    or bwi.TABLE_LINE_RE.match(stripped)
                    or bwi.HEADING_RE.match(stripped)):
                continue
            lines.append(stripped)
        if not lines:
            continue
        raw = " ".join(lines)
        cleaned = bwi.clean_markup(raw)
        cleaned = cleaned.replace("[[", " ").replace("]]", " ")
        cleaned = bwi.UNNAMED_ENTITY_RE.sub(" ", cleaned)
        cleaned = bwi.SPACES_RE.sub(" ", cleaned).strip()
        cleaned = normalize_paragraph(cleaned)
        if cleaned:
            yield cleaned


def norm_hash(text: str) -> str:
    """Хэш нормализованного абзаца: нижний регистр, без пунктуации."""
    norm = re.sub(r"[^а-яёa-z0-9 ]+", " ", text.lower())
    norm = bwi.SPACES_RE.sub(" ", norm).strip()
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()


def sentence_set(text: str) -> str:
    """Ключ по набору предложений (шаблонные фразы в разных статьях)."""
    parts = sorted(wiki_dump.unescape(p).strip().lower()
                   for p in SENTENCE_SPLIT.split(text) if p.strip())
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()


def build(dump_path: str = DUMP, index_path: str = INDEX,
          dump_index: str = DUMP_IDX, out_path: str = OUT,
          settings: Optional[Dict] = None, limit_articles: Optional[int] = None,
          quiet: bool = False) -> Dict:
    """Собрать корпус и записать в jsonl. Возвращает статистику."""
    settings = settings or load_domains()
    min_chars = int(settings.get("min_article_chars", 1500))
    max_chars = int(settings.get("max_article_chars", 120000))
    started = time.time()
    chosen = pick_titles(settings, index_path)
    if limit_articles:
        chosen = chosen[:limit_articles]
    titles = {c["title"] for c in chosen}
    domain_of = {c["title"]: c["domain"] for c in chosen}
    if not quiet:
        print(f"выбрано статей: {len(chosen)} "
              f"(домены: {len(settings.get('domains') or [])})")
    offsets = offsets_for(titles, dump_index)
    if not quiet:
        print(f"найдено смещений: {len(offsets)} / {len(titles)}")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    stats = {
        "articles_total": len(titles),
        "articles_found": 0,
        "articles_redirect": 0,
        "articles_disambig": 0,
        "articles_short": 0,
        "docs": 0,
        "words": 0,
        "dup_paragraph": 0,
        "dup_sentences": 0,
        "bytes": 0,
        "per_domain": {},
    }
    seen_para: Set[str] = set()
    seen_sent: Set[str] = set()
    with open(out_path, "w", encoding="utf-8") as out:
        for title, wikitext in read_articles(dump_path, offsets):
            if title not in domain_of:
                continue
            domain = domain_of[title]
            stats["articles_found"] += 1
            if is_redirect(wikitext):
                stats["articles_redirect"] += 1
                continue
            if is_disambiguation(wikitext, title):
                stats["articles_disambig"] += 1
                continue
            if len(wikitext) < min_chars:
                stats["articles_short"] += 1
                continue
            if len(wikitext) > max_chars:
                wikitext = wikitext[:max_chars]
            doc_ctx = hashlib.sha1(title.encode("utf-8")).hexdigest()[:16]
            categories = bwi.extract_categories(wikitext)
            kept = 0
            for number, para in enumerate(paragraphs(wikitext)):
                if len(para) < 200 or len(WORD_ONLY.findall(para)) < 15:
                    continue
                ph = norm_hash(para)
                if ph in seen_para:
                    stats["dup_paragraph"] += 1
                    continue
                sh = sentence_set(para)
                if sh in seen_sent:
                    stats["dup_sentences"] += 1
                    continue
                seen_para.add(ph)
                seen_sent.add(sh)
                record = {
                    "doc": f"{doc_ctx}:{number}",
                    "doc_hash": doc_ctx,
                    "source_type": "encyclopedia",
                    "title": title,
                    "domain": domain,
                    "categories": categories[:20],
                    "text": para,
                }
                line = json.dumps(record, ensure_ascii=False)
                out.write(line + "\n")
                stats["docs"] += 1
                stats["words"] += len(WORD_ONLY.findall(para))
                stats["bytes"] += len(line.encode("utf-8")) + 1
                stats["per_domain"][domain] = \
                    stats["per_domain"].get(domain, 0) + 1
                kept += 1
            if not quiet:
                print(f"  [{domain}] {title}: {kept} абзацев")
    stats["seconds"] = round(time.time() - started, 1)
    return stats


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Корпус из дампа Википедии")
    parser.add_argument("--dump", default=DUMP)
    parser.add_argument("--index", default=INDEX)
    parser.add_argument("--dump-index", default=DUMP_IDX)
    parser.add_argument("--out", default=OUT)
    parser.add_argument("--domains", default=DOMAINS,
                        help="файл тем корпуса (data/corpus_domains.json или "
                             "тематический data/corpus_climate.json)")
    parser.add_argument("--limit", type=int, default=0,
                        help="взять не более N статей (для пробы)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    settings = load_domains(args.domains)
    stats = build(args.dump, args.index, args.dump_index, args.out,
                  settings=settings,
                  limit_articles=args.limit or None, quiet=args.quiet)
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
