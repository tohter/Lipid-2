#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ГРАМОТА: словарная проверка связи (знак и объект).

Портал gramota.ru держит несколько словарей, и они говорят о глаголе
то, чего не скажет статистика:

  * **Большой универсальный словарь** (БУС) — «Ант.» и «Син.» прямо в
    статье: «снизить» Ант. = повысить, увеличить; «уменьшить» Ант. =
    увеличить. **Антоним задаёт знак**: если у глагола в антонимах
    стоит увеличить/повысить, глагол означает «меньше» (−), и наоборот;
  * **Большой толковый словарь русских глаголов** (Бабенко) — модель
    управления и определения: «СОЧИНЯТЬ, что. Создавать какой-л.
    **текст**» — словарь сам называет объект.

Что это даёт карантину:
  * ребро INCREASES/DECREASES на глагол изменения проверяется
    антонимом: нашёлся антоним нужной стороны → знак подтверждён;
  * ребро на глагол, у которого словарь зовёт нужный объект в
    определении → объект подтверждён (но не знак).

Соответствие с проверкой в интернете (`engine/web_check.py`) то же:
свидетельство ставится в `checks` как `gramota`; **само по себе**
знака не выдумывает — если словарь называет антоним, тот и есть знак.

Сеть: только при `online=True`; `AMANDA_OFFLINE=1` — сразу отказ.
"""
from __future__ import annotations

import html
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, Iterable, List, Optional

UA = "Amanda/0.2 (meaning engine research; offline-first)"
POISK = "https://gramota.ru/poisk"

#: Правило частоты (заказчик): не больше 4 запросов в минуту → 15 с между
#: запросами. Счётчик свой: ошибка сервера запрос не возвращает.
DELAY = 15.0

#: Если портал ответил 468/429 (лимит) — пауза не меньше минуты.
RATE_WAIT = 60

#: Стороны знака в словарных антонимах: слово-антоним → какой знак
#: превращает глагол в «больше» / «меньше».
BIGGER = ("увеличить", "повысить", "поднять", "умножить", "усилить",
          "расширить", "удлинить")
SMALLER = ("уменьшить", "снизить", "понизить", "сократить", "сбавить",
           "убавить", "ослабить", "укоротить")


def offline() -> bool:
    import os
    return os.environ.get("AMANDA_OFFLINE", "").strip() in ("1", "true", "yes")


def _strip_accents(raw: str) -> str:
    """Убрать ударения gramota (спаны accent-no-color + U+0301)."""
    raw = re.sub(r'<span class="accent-no-color">(.*?)</span>',
                 lambda m: m.group(1).replace("\u0301", ""), raw)
    raw = re.sub(r"<script.*?</script>", " ", raw, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    return re.sub(r"\s+", " ", text)


#: Кэш ответов по словам: один и тот же глагол проверяется у многих
#: рёбер карантина (24 ребра — 4–5 слов). Без кэша длинный прогон
#: долбит портал и получает 468.
_CACHE: Dict[tuple, Optional[str]] = {}
_LAST_REQUEST: float = 0.0


def reset_cache() -> None:
    """Очистить кэш слов и метку последнего запроса (для тестов)."""
    global _LAST_REQUEST
    _CACHE.clear()
    _LAST_REQUEST = 0.0


def _wait_turn(delay: float = None) -> None:
    """Не чаще одного запроса за DELAY секунд (общий темп портала)."""
    global _LAST_REQUEST
    gap = DELAY if delay is None else float(delay)
    now = time.monotonic()
    wait = gap - (now - _LAST_REQUEST)
    if _LAST_REQUEST and wait > 0:
        time.sleep(wait)
    _LAST_REQUEST = time.monotonic()


def _fetch(word: str, mode: str = "slovari") -> Optional[str]:
    """Сырой запрос к порталу (без кэша; темп соблюдает _get)."""
    url = POISK + "?" + urllib.parse.urlencode({"query": word, "mode": mode})
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=25) as resp:
                raw = resp.read().decode("utf-8", "ignore")
            return _strip_accents(raw)
        except urllib.error.HTTPError as err:
            # 468 — портал ограничил темп; ждём один раз и повторяем.
            if err.code == 468 and attempt == 0:
                time.sleep(RATE_WAIT)
                continue
            return None
        except (urllib.error.URLError, OSError):
            return None
    return None


def _get(word: str, mode: str = "slovari") -> Optional[str]:
    """Ответ словаря по слову с кэшем и общим темпом запросов."""
    if offline():
        return None
    key = (" ".join((word or "").strip().lower().split()), mode)
    if key in _CACHE:
        return _CACHE[key]
    _wait_turn()
    result = _fetch(key[0], mode)
    _CACHE[key] = result
    return result


def prefetch(words: Iterable[str], mode: str = "slovari",
             kind: str = "antonyms") -> int:
    """Прогреть кэш по пачке слов: каждый уникальный глагол — один запрос.

    Возвращает число уникальных слов, для которых вызван словарь. В
    офлайне ничего не делает. После прогрева check_edge/object_words/
    confirms_object читают _CACHE без сети. kind: antonyms | objects |
    direct.
    """
    if offline():
        return 0
    if isinstance(words, str):
        words = [words]
    unique = []
    for w in words or ():
        key = (" ".join((w or "").strip().lower().split()), mode)
        if key[0] and key not in _CACHE and key[0] not in unique:
            unique.append(key[0])
    for w in unique:
        if kind == "antonyms":
            # через antonyms: он умеет отсылку сов. вида и кладёт в _CACHE
            antonyms(w)
        elif kind == "objects":
            object_words(w)
        else:
            _get(w, mode)
    return len(unique)


def antonyms(word: str, depth: int = 1) -> List[str]:
    """Антонимы глагола по БУС («Ант. ...»). Пусто — слова нет.

    Несовершенный вид в словаре отсылает к совершенному («снижать см.
    снизить») — идём по отсылке один раз (depth).
    """
    text = _get(word, "slovari")
    if not text:
        return []
    out: List[str] = []
    for m in re.finditer(r"Ант\.\s*([^.]+)\.", text):
        for piece in re.split(r"[,;]", m.group(1)):
            piece = piece.strip().strip("<>").strip()
            for w in piece.split():
                w = w.strip(".,<>()").lower()
                if len(w) > 2 and w not in out:
                    out.append(w)
    if not out and depth > 0:
        ref = re.search(r"\bсм\.\s*([А-Яа-яЁё-]+)", text)
        if ref:
            return antonyms(ref.group(1).lower(), depth - 1)
    return out


def sign_from_antonyms(word: str) -> Optional[int]:
    """Знак глагола по антонимам: +1 (растит), -1 (уменьшает), None.

    Логика проста: у «снизить» в антонимах стоит «увеличить» — значит
    снизить = уменьшить, знак −1. У «увеличить» в антонимах «уменьшить»
    — знак +1. Если антонимов нет — None (не угадываем).
    """
    ants = antonyms(word)
    if not ants:
        return None
    low = set(ants)
    if low & set(BIGGER):
        return -1
    if low & set(SMALLER):
        return 1
    return None


def object_words(word: str) -> List[str]:
    """Слова-объекты из определения БТС глаголов: «создавать ... текст».

    Возвращает подходящие слова (которые словарь сам назвал в
    определении). Пусто — нечего взять.
    """
    text = _get(word, "slovari")
    if not text:
        return []
    m = re.search(r"(?:несов|сов)\. \(сов\.|сов\. \(несов", text)
    if not m:
        return []
    seg = text[m.start(): m.start() + 900]
    words = re.findall(r"[А-Яа-яЁё][А-Яа-яЁё-]+", seg)
    return [w.lower() for w in words]


def _lemma(word: str) -> str:
    """Нормальная форма слова (для сравнения объекта со словарём)."""
    word = (word or "").strip().lower()
    if not word:
        return ""
    try:
        from teachers import lexicon
        morph = lexicon._ensure_morph()
        if morph is not None:
            return morph.parse(word)[0].normal_form
    except Exception:
        pass
    return word


def confirms_object(word: str, target: str,
                    source_type: Optional[str] = None) -> bool:
    """Словарь БТС называет объект `target` в определении глагола `word`?

    Это свидетельство объекта (не знака). Сравнение по нормальным формам:
    «создавать текст» и «создаю тексты» — один объект. Сеть только при
    online (offline() → False), энциклопедия сама себя не подтверждает.
    """
    if offline():
        return False
    if (source_type or "").strip().lower() == "encyclopedia":
        return False
    want = _lemma(target)
    if not want:
        return False
    for w in object_words(word):
        if _lemma(w) == want:
            return True
    return False


def check_edge(src: str, tgt: str, rel: str,
               source_type: Optional[str] = None) -> Dict:
    """Проверить ребро по словарям Грамоты.

    Возвращает {'ok', 'sign', 'why'}; sign — знак по антонимам (или None).
    `ok` = знак подтверждён словарём и совпал с rel.
    """
    out = {"ok": False, "sign": None, "why": "offline"}
    if offline():
        return out
    if (source_type or "").strip().lower() == "encyclopedia":
        out["why"] = "self_source"
        return out
    if rel not in ("INCREASES", "DECREASES"):
        out["why"] = "not_change"
        return out
    word = (src or "").strip().lower()
    if not word:
        return out
    sign = sign_from_antonyms(word)
    if sign is None:
        out.update(sign=None, why="no_antonyms")
        return out
    want = 1 if rel == "INCREASES" else -1
    out.update(sign=sign,
               ok=(sign == want),
               why="sign" if sign == want else "conflict")
    return out


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print(__doc__)
        return 0
    if "--offline" in args:
        import os
        os.environ["AMANDA_OFFLINE"] = "1"
        args.remove("--offline")
    for w in args:
        print(w, "| антонимы:", antonyms(w), "| знак:", sign_from_antonyms(w))
        time.sleep(DELAY)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
