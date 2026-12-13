#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ЧИТАТЕЛЬ ДАМПА Википедии — потоково, без распаковки на диск.

Дамп `ruwiki-latest-pages-articles-multistream.xml.bz2` — это XML, порезанный
на куски, каждый кусок сжат отдельно (multistream). Из-за этого:

  * читать можно потоком: распаковываем кусок за куском через `bz2`, память
    не растёт с размером дампа;
  * можно начинать с середины: индексный файл даёт смещения кусков, так что
    «первая статья» не требует прохода через 6 ГБ;
  * распаковка на диск НЕ нужна — читалка жуёт архив напрямую.

Здесь только чтение. Разбор вики-разметки и построение индекса — в
`tools/build_wiki_index.py`.
"""
import bz2
import io
import re
from typing import Dict, Iterable, Iterator, List, Optional, Tuple

# Заголовок страницы в XML. Пространство имён «Википедия:», «Категория:» и
# прочие служебные страницы отсекаются по префиксу до двоеточия.
SERVICE_NAMESPACES = frozenset({
    "Википедия", "Wikipedia", "Обсуждение", "Категория", "Category",
    "Шаблон", "Template", "Файл", "File", "Изображение", "Image",
    "Портал", "Portal", "Проект", "Project", "Справка", "Help",
    "Модуль", "Module", "MediaWiki", "Служебная", "Special",
    "Обсуждение Википедии", "Обсуждение категории", "Обсуждение шаблона",
    "Обсуждение файла", "Обсуждение участника", "Участник", "User",
    "Обсуждение портала", "Обсуждение проекта", "Обсуждение справки",
    "Арбитраж", "Инкубатор", "Список_статей",
})

# Подпись в индексе: `<смещение>:<идентификатор>:<заголовок>`.
INDEX_LINE = re.compile(r"^(\d+):(\d+):(.*)$")


def open_stream(path: str) -> io.BufferedReader:
    """Открыть дамп как поток байт. `.bz2` читаем на лету, без распаковки."""
    raw = open(path, "rb")
    if path.endswith(".bz2"):
        return bz2.BZ2File(raw)
    return raw


def read_index(path: str) -> Dict[str, int]:
    """Прочитать индексный файл: заголовок статьи -> смещение в дампе.

    Индекс позволяет начать читать дамп с нужного куска, не распаковывая
    всё до него. Служебные страницы в индекс не кладём.
    """
    offsets: Dict[str, int] = {}
    if path.endswith(".bz2"):
        handle = bz2.open(path, "rt", encoding="utf-8", errors="replace")
    else:
        handle = open(path, encoding="utf-8", errors="replace")
    with handle:
        for line in handle:
            match = INDEX_LINE.match(line.rstrip("\n"))
            if not match:
                continue
            offset, _page_id, title = match.groups()
            if is_service_title(title):
                continue
            offsets.setdefault(title, int(offset))
    return offsets


def is_service_title(title: str) -> bool:
    """Служебная ли страница: категория, шаблон, обсуждение, файл и подобное."""
    if ":" not in title:
        return False
    prefix = title.split(":", 1)[0].strip()
    return prefix in SERVICE_NAMESPACES


def page_blocks(stream: Iterable[bytes]) -> Iterator[str]:
    """Резать поток на страницы по границам `<page>`.

    Держим в памяти одну страницу, а не весь XML: 6 ГБ дампа проходят через
    память кусками.
    """
    buffer: List[str] = []
    inside = False
    for line in stream:
        text = line.decode("utf-8", errors="replace") if isinstance(
            line, bytes) else line
        if "<page>" in text:
            inside = True
            buffer = []
        if inside:
            buffer.append(text)
            if "</page>" in text:
                yield "".join(buffer)
                inside = False
                buffer = []


TITLE_RE = re.compile(r"<title>(.*?)</title>", re.DOTALL)
TEXT_RE = re.compile(r"<text[^>]*>(.*?)</text>", re.DOTALL)
NS_RE = re.compile(r"<ns>(\d+)</ns>")


def parse_page(block: str) -> Optional[Tuple[str, str]]:
    """Вернуть `(заголовок, вики-текст)` страницы или None, если это не статья.

    Служебные пространства имён (`<ns>` не 0) пропускаются: категории,
    шаблоны и обсуждения нам не нужны.
    """
    namespace = NS_RE.search(block)
    if namespace and namespace.group(1) != "0":
        return None
    title_match = TITLE_RE.search(block)
    if not title_match:
        return None
    title = unescape(title_match.group(1)).strip()
    if not title or is_service_title(title):
        return None
    text_match = TEXT_RE.search(block)
    if not text_match:
        return None
    return title, unescape(text_match.group(1))


def unescape(value: str) -> str:
    """Раскрыть минимальный набор XML-сущностей, которых ждём в тексте."""
    return (value.replace("&lt;", "<").replace("&gt;", ">")
            .replace("&quot;", '"').replace("&#160;", " ")
            .replace("&amp;", "&"))


def articles(path: str, start: Optional[int] = None,
             limit: Optional[int] = None,
             continuous: bool = False) -> Iterator[Tuple[str, str]]:
    """Поток статей дампа: `(заголовок, вики-текст)`.

    `start` — смещение в несжатом потоке (из индекса), `limit` — сколько
    статей отдать, прежде чем остановиться. Оба нужны, чтобы читать дамп
    партиями и продолжать с места остановки.

    `continuous=True` — при `start` не останавливаться на конце первого
    блока multistream, а идти дальше по всем блокам. По умолчанию False,
    чтобы прежнее поведение (один кусок от смещения) не менялось.
    """
    raw = open(path, "rb")
    try:
        if path.endswith(".bz2"):
            if start:
                raw.seek(0)
                decompressor = bz2.BZ2Decompressor()
                stream: Iterable[bytes] = _decompress_from(
                    raw, decompressor, start, continuous=continuous)
            else:
                stream = bz2.BZ2File(raw)
        else:
            if start:
                raw.seek(start)
            stream = raw
        given = 0
        skipped_xml = False
        for block in page_blocks(stream):
            # При старте с середины первая страница может быть обрезана:
            # её заголовок мог остаться в предыдущем куске. Пропускаем.
            if start and not skipped_xml:
                if "<title>" not in block:
                    skipped_xml = True
                    continue
                skipped_xml = True
            parsed = parse_page(block)
            if not parsed:
                continue
            yield parsed
            given += 1
            if limit and given >= limit:
                return
    finally:
        raw.close()


def _decompress_from(raw, decompressor: bz2.BZ2Decompressor,
                     start: int, continuous: bool = False) -> Iterator[bytes]:
    """Начать чтение сжатого потока со смещения `start` в СЖАТЫХ байтах.

    В multistream-индексе смещение указывает на байт в сжатом файле, с
    которого начинается отдельный сжатый блок — поэтому можно перепрыгнуть и
    продолжить, не распаковывая всё до него.
    """
    raw.seek(start)
    pending = b""
    carry = b""
    while True:
        chunk = pending or raw.read(1 << 20)
        pending = b""
        if not chunk:
            if carry:
                yield carry
            return
        try:
            out = decompressor.decompress(chunk)
        except OSError:
            if carry:
                yield carry
            return
        if out:
            # `page_blocks` ожидает поток СТРОК (как `bz2.BZ2File`), а
            # чанк может содержать много строк сразу. Дробим по `\n`,
            # держа недописанный хвост до следующего чанка.
            out = carry + out
            lines = out.split(b"\n")
            carry = lines.pop()
            for part in lines:
                yield part + b"\n"
        if decompressor.eof:
            # multistream: после конца блока сразу начинается следующий
            # сжатый блок. Хвост текущего чанка (`unused_data`) — уже
            # начало следующего блока, его НЕЛЬЗЯ терять: заводим новый
            # декомпрессор и скармливаем ему этот хвост.
            if not continuous:
                if carry:
                    yield carry
                return
            pending = decompressor.unused_data
            decompressor = bz2.BZ2Decompressor()
