# -*- coding: utf-8 -*-
"""ПРОБА ТОНАЛЬНОСТИ СО СЛОВОМ (RuSentiLex 2017 от labinform).

Что это: открытый словарь тональности русского языка (Ю. Рубцова,
Лаборатория «Информ» — «RuSentiLex»). Каждая строка:

    слово/словосочетание, часть речи, лемматизированная форма,
    тональность (negative|positive|neutral|positive/negative),
    источник (opinion — оценка, feeling — чувство, fact — факт)

Строки, начинающиеся с `!`, — комментарии словаря. Файл лежит в UTF-8
с CRLF. У части слов (многозначных) есть 6-е и далее поле — имя понятия
РуТез в кавычках: тональность у них РАЗНАЯ по значениям
(«скотина: НЕГОДЯЙ» = negative, «скотина: СЕЛЬСКОХОЗЯЙСТВЕННОЕ ЖИВОТНОЕ»
= neutral). Это ровно то, что нам нужно для полисемии: тональность
привязывается к значению, а не к слову.

ВАЖНО: RuSentiLex НЕ знает тегов «бранное/оскорбительное» — это только
тональность (хорошо/плохо). Помету «бранное слово» даёт словарь Ушакова
на kartaslov.ru (внешний источник, online=True), см. `kartaslov_tags`.
"""
from __future__ import annotations

import os
import re
import urllib.parse
import urllib.request

AMANDA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(AMANDA)

#: Где лежит словарь. Task3 периодически чистится — переносить в data/.
RUSENTILEX_PATHS = (
    os.path.join(AMANDA, "textbooks", "services", "rusentilex", "rulex.txt"),
    os.path.join(AMANDA, "data", "rulex.txt"),
)

VALID_SENTIMENTS = ("negative", "positive", "neutral", "positive/negative")

#: Опечатки самого словаря — чиним на входе, а не отбрасываем строки.
SENTIMENT_TYPOS = {
    "postive": "positive", "posititve": "positive", "posiive": "positive",
    "posititve": "positive", "negaitve": "negative",
}

_CACHE: dict = {}


def path() -> str:
    """Путь к файлу RuSentiLex (первый существующий)."""
    for p in RUSENTILEX_PATHS:
        if os.path.exists(p):
            return p
    return ""


def _split(line: str) -> list:
    """Разделить строку словаря на поля, не ломая запятые в кавычках."""
    parts, buf, in_q = [], [], False
    for ch in line:
        if ch == '"':
            in_q = not in_q
            buf.append(ch)
        elif ch == "," and not in_q:
            parts.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf).strip())
    return parts


def load(path: str = "") -> list:
    """Прочитать словарь: список записей {word, pos, lemma, sentiment,
    source, concept}."""
    p = path or globals()["path"]()
    if not p:
        return []
    if p in _CACHE:
        return _CACHE[p]
    out = []
    with open(p, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("!"):
                continue
            parts = _split(line)
            if len(parts) < 5:
                continue
            word, pos, lemma, sent, source = (parts[0].lower(),
                                              parts[1], parts[2].lower(),
                                              parts[3].lower(), parts[4])
            sent = SENTIMENT_TYPOS.get(sent, sent)
            if sent not in VALID_SENTIMENTS:
                continue
            concept = parts[5] if len(parts) > 5 else ""
            out.append({"word": word, "pos": pos, "lemma": lemma,
                        "sentiment": sent, "source": source,
                        "concept": concept})
    _CACHE[p] = out
    return out


def _index() -> dict:
    """Индекс lemma -> список записей."""
    p = path()
    key = "_idx:" + p
    if key in _CACHE:
        return _CACHE[key]
    idx: dict = {}
    for r in load(p):
        idx.setdefault(r["lemma"], []).append(r)
    _CACHE[key] = idx
    return idx


def sentiment_of(word: str, concept: str = None) -> dict:
    """Тональность слова.

    Возвращает {"word", "sentiment", "source", "concept",
                "ambiguous": bool, "all": [...]}
    или {} если слова нет в словаре.

    if concept — взять тональность конкретного значения (по имени понятия
    РуТез, как в словаре). Иначе: если у слова значения расходятся
    (positive/negative или negative/neutral) — в поле `ambiguous` True,
    и `sentiment` = "" (нужно выбирать значение, а не угадывать).
    """
    idx = _index()
    rows = idx.get((word or "").strip().lower(), [])
    if not rows and word:
        # ё-независимый поиск
        w = re.sub("ё", "е", word.strip().lower())
        rows = [r for r in load(path())
                if re.sub("ё", "е", r["lemma"]) == w]
    if not rows:
        return {}
    if concept:
        c = concept.strip().strip('"').upper()
        hit = [r for r in rows
               if r["concept"].strip('"').upper() == c]
        if hit:
            rows = hit
    sentiments = {r["sentiment"] for r in rows}
    ambiguous = len(sentiments) > 1
    # «positive/negative» — сам словарь говорит «зависит от контекста»
    context = "positive/negative" in sentiments
    return {
        "word": word,
        "sentiment": ("" if ambiguous else next(iter(sentiments))),
        "source": rows[0]["source"],
        "concept": rows[0]["concept"],
        "ambiguous": ambiguous,
        "context": context,
        "all": rows,
    }


def neg_words(pos: str = "", source: str = "") -> set:
    """Множество лемм с отрицательной тональностью.

    pos — фильтр части речи («Noun», «Adj», …); source — «opinion»,
    «feeling», «fact».
    """
    out = set()
    for r in load():
        if r["sentiment"] not in ("negative", "positive/negative"):
            continue
        if pos and r["pos"] != pos:
            continue
        if source and r["source"] != source:
            continue
        out.add(r["lemma"])
    return out


def pos_words(pos: str = "", source: str = "") -> set:
    """Множество лемм с положительной тональностью."""
    out = set()
    for r in load():
        if r["sentiment"] not in ("positive", "positive/negative"):
            continue
        if pos and r["pos"] != pos:
            continue
        if source and r["source"] != source:
            continue
        out.add(r["lemma"])
    return out


# ── kartaslov.ru: помета «бранное слово» (словарь Ушакова) ─────────────
KARTASLOV_URL = ("https://kartaslov.ru/"
                 "%D0%B7%D0%BD%D0%B0%D1%87%D0%B5%D0%BD%D0%B8%D0%B5-%D1%81%D0%BB%D0%BE%D0%B2%D0%B0/{}")
_BRAN_RE = re.compile(
    r"бранное слово|бранн|ругательн|оскорбительн|уничижительн|"
    r"презрит|неодобрит|пренебрежительн", re.I)


def kartaslov_tags(word: str, timeout: int = 20) -> dict:
    """Помета «бранное/презрительное» со страницы kartaslov.ru.

    online=True: сеть. Возвращает {"word", "url", "tags": [...],
    "fragments": [...]} или {"error": ...}. Источник — словари Ушакова и
    Евгеньевой (печатные, через kartaslov.ru) — тот, где Викисловарь молчит
    («дура»: «Бранное слово, то же, что дурак… презрит.», Ушаков).
    """
    url = KARTASLOV_URL.format(urllib.parse.quote(word))
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Amanda sem_probe)"})
        html = urllib.request.urlopen(req, timeout=timeout).read().decode(
            "utf-8", "replace")
    except Exception as exc:                       # сеть только при online
        return {"word": word, "url": url, "error": str(exc)}
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text.replace("&nbsp;", " "))
    frags = [text[max(0, m.start() - 60):m.end() + 20]
             for m in _BRAN_RE.finditer(text)]
    tags = sorted({t for t in (
        "бранное слово", "презрит", "неодобр", "пренебреж",
        "ругательн", "оскорбительн", "уничижительн") if t in text.lower()})
    return {"word": word, "url": url, "tags": tags, "fragments": frags[:5]}


def sp_neg_pos(rows, sentiment: str, pos: str, source: str) -> set:
    """Леммы заданной тональности/части речи/источника (для --stats)."""
    return {r["lemma"] for r in rows
            if r["sentiment"] == sentiment and r["pos"] == pos
            and r["source"] == source}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="проба тональности (RuSentiLex)")
    ap.add_argument("words", nargs="*", help="слова для проверки")
    ap.add_argument("--path", default="", help="путь к rulex.txt")
    ap.add_argument("--pos", default="", help="фильтр части речи")
    ap.add_argument("--online", action="store_true",
                    help="спросить kartaslov.ru (сеть)")
    ap.add_argument("--stats", action="store_true",
                    help="объёмы словаря по тональностям и частям речи")
    a = ap.parse_args(argv)
    if a.path:
        globals()["path"] = lambda: a.path      # noqa: PLW0642
    if not load(a.path or path()):
        print("нет словаря RuSentiLex (нет rulex.txt)")
        return 1
    print("словарь: %s  (%d записей)" % (a.path or path(), len(load())))
    if a.stats:
        from collections import Counter
        rows = load(a.path or path())
        print("тональности:", Counter(r["sentiment"] for r in rows).most_common())
        print("источники:", Counter(r["source"] for r in rows).most_common(6))
        print("части речи:", Counter(r["pos"] for r in rows).most_common(8))
        for s, p in (("negative", "Noun"), ("positive", "Noun")):
            n = len(sp_neg_pos(rows, s, p, "opinion"))
            print("  %s/%s/opinion: %d лемм" % (s, p, n))
        print("многозначных (с именем понятия РуТез): %d"
              % len({r["lemma"] for r in rows if r["concept"]}))
    for w in a.words:
        s = sentiment_of(w)
        line = "%s -> %s" % (w, s.get("sentiment") or
                             ("неопределено" if s.get("context") else
                              ("разные значения" if s.get("ambiguous")
                               else "НЕТ")))
        if s:
            line += "  [%s, %s%s]" % (
                s["source"], "значений: %d" % len(s["all"]),
                (" (%s)" % s["concept"]) if s["concept"] else "")
        print(line)
        if a.online:
            k = kartaslov_tags(w)
            print("   kartaslov:", k.get("tags") or k.get("error", "—"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
