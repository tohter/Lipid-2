# -*- coding: utf-8 -*-
"""ТОНАЛЬНОСТЬ СЛОВА (RuSentiLex 2017, labinform).

RuSentiLex — открытый словарь тональности: слово, часть речи, лемма,
тональность (negative/positive/neutral/positive/negative), источник
(opinion — оценка, feeling — чувство, fact — факт), у многозначных —
имя понятия РуТез в кавычках.

Здесь проверяем чтение словаря (UTF-8, CRLF, кавычки-запятые) и
главный случай: тональность привязана к ЗНАЧЕНИЮ, а не к слову
(«скотина: НЕГОДЯЙ» = negative, «скотина: ЖИВОТНОЕ» = neutral).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import pytest

from tools import sem_probe as sp


@pytest.fixture(autouse=True)
def _tmp_dict(tmp_path, monkeypatch):
    """Маленький словарь-образец: тот же формат, что и настоящий rulex."""
    p = tmp_path / "rulex.txt"
    p.write_text(
        "!Словарь РуСентиЛекс\r\n"
        "! комментарий\r\n"
        "дура, Noun, дура, negative, opinion\r\n"
        "умница, Noun, умница, positive, opinion\r\n"
        "скотина, Noun, скотина, negative, opinion, \"НЕГОДЯЙ\"\r\n"
        "скотина, Noun, скотина, neutral, fact, "
        "\"СЕЛЬСКОХОЗЯЙСТВЕННОЕ ЖИВОТНОЕ\"\r\n"
        "авария, Noun, авария, negative, fact\r\n"
        "ампутация руки, NG, ампутация рука, negative, fact\r\n"
        "постный, Adj, постный, postive, fact\r\n"
        "картошка, Noun, картошка, neutral, fact\r\n",
        encoding="utf-8")
    monkeypatch.setattr(sp, "RUSENTILEX_PATHS", (str(p),))
    sp._CACHE.clear()
    yield str(p)
    sp._CACHE.clear()


def test_dict_is_read_utf8_and_skips_comments():
    """Файл — UTF-8 с CRLF, комментарии `!` пропускаются."""
    rows = sp.load()
    assert len(rows) == 8
    assert all(r["lemma"] for r in rows)
    # запятая внутри поля не ломает разбор (поле в кавычках)
    amp = [r for r in rows if r["lemma"] == "ампутация рука"]
    assert amp and amp[0]["sentiment"] == "negative"


def test_negative_and_positive_by_word():
    assert sp.sentiment_of("дура")["sentiment"] == "negative"
    assert sp.sentiment_of("умница")["sentiment"] == "positive"
    assert sp.sentiment_of("авария")["source"] == "fact"
    assert sp.sentiment_of("дура")["source"] == "opinion"


def test_unknown_word_is_empty():
    """Слова нет в словаре — честно пусто, а не «нейтрально»."""
    assert sp.sentiment_of("молодец") == {}


def test_typo_in_sentiment_is_fixed():
    """Опечатки словаря (`postive`) чинятся на входе, строка не теряется."""
    assert sp.sentiment_of("постный")["sentiment"] == "positive"


def test_ambiguity_is_not_guessed():
    """У многозначного слова тональность разная -> ambiguous, не угадывать.

    Это правило проекта: «ложная связь хуже пропущенной».
    """
    s = sp.sentiment_of("скотина")
    assert s["ambiguous"] is True
    assert s["sentiment"] == ""
    assert len(s["all"]) == 2


def test_ambiguity_resolved_by_concept():
    """Значение задаётся именем понятия РуТез — тональность по значению."""
    assert sp.sentiment_of("скотина", "НЕГОДЯЙ")["sentiment"] == "negative"
    assert sp.sentiment_of(
        "скотина", "СЕЛЬСКОХОЗЯЙСТВЕННОЕ ЖИВОТНОЕ")["sentiment"] == "neutral"


def test_case_insensitive_lookup():
    """Регистр не мешает: «ДУРА» == «дура»."""
    assert sp.sentiment_of("ДУРА")["sentiment"] == "negative"


def test_yo_insensitive_lookup(tmp_path, monkeypatch):
    """Ё не мешает: в словаре «жёлчь», спросили «желчь» — нашли."""
    p = tmp_path / "rulex_yo.txt"
    p.write_text("жёлчь, Noun, жёлчь, negative, opinion\r\n",
                 encoding="utf-8")
    monkeypatch.setattr(sp, "RUSENTILEX_PATHS", (str(p),))
    sp._CACHE.clear()
    assert sp.sentiment_of("желчь")["sentiment"] == "negative"
    sp._CACHE.clear()


def test_neg_and_pos_word_sets():
    neg = sp.neg_words()
    pos = sp.pos_words()
    assert "дура" in neg and "авария" in neg
    assert "умница" in pos
    assert "картошка" not in neg and "картошка" not in pos
    # фильтр по части речи
    assert "ампутация рука" in sp.neg_words(pos="NG")


def test_kartaslov_online_offline_is_honest(monkeypatch):
    """Без сети kartaslov_tags возвращает error, а не падает."""
    def _boom(*a, **kw):
        raise OSError("нет сети")
    monkeypatch.setattr(sp.urllib.request, "urlopen", _boom)
    r = sp.kartaslov_tags("дура")
    assert r.get("error") and not r.get("tags")
