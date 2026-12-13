# -*- coding: utf-8 -*-
"""ВОРОТА РОДИТЕЛЯ (задание 2, фаза 5).

Одна точка проверки для всех записей поля ``parent`` (RuWordNet, определения,
называния, повышение кандидатов). Правила:

  1. Часть речи родителя совпадает с частью речи понятия: существительное с
     существительным, прилагательное с прилагательным, глагол с глаголом.
     Прилагательное-родитель не даётся существительному/глаголу.
  2. Слишком общий родитель (количество, часть, совокупность, ...) не даётся:
     такой «класс» ничего не классифицирует.
  3. Глагольная иерархия ЭКСПЕРИМЕНТАЛЬНА: родитель действия пока пишется
     только в кандидаты, базой не потребляется.

Здесь нет предметных слов: общие родители — языковой ресурс
(``lang/ru/hearst_patterns.py``). Порог/решение принимает вызывающий код.
"""
from typing import Tuple

from lang.ru.hearst_patterns import TOO_GENERIC_PARENTS

_SERVICE_POS = {"PREP", "CONJ", "PRCL", "INTJ", "NPRO", "NUMR"}
_VERB_POS = {"INFN", "VERB", "GRND", "PRTF", "PRTS"}
_HEAD_VERB_POS = {"INFN", "VERB"}
_ADJ_POS = {"ADJF", "ADJS", "COMP"}

_MORPH = None


def _morph():
    global _MORPH
    if _MORPH is None:
        try:
            import pymorphy3
            _MORPH = pymorphy3.MorphAnalyzer()
        except Exception:
            _MORPH = False
    return _MORPH or None


def _content_tokens(phrase: str):
    """Слова фразы без предлогов/союзов/частиц/местоимений."""
    m = _morph()
    out = []
    import re
    for w in re.findall(r"[а-яёА-ЯЁ-]+", (phrase or "").lower()):
        if not m:
            out.append((w, "", w))
            continue
        try:
            p = m.parse(w)[0]
        except Exception:
            continue
        # pymorphy отдаёт GrammarTag, а не строку: сравнение тега с чужим
        # словом (напр. с "") поднимает ValueError. Падеж/ПОС держим строками.
        pos = str(p.tag.POS) if p.tag.POS else ""
        if pos not in _SERVICE_POS:
            out.append((w, pos, p.normal_form.lower()))
    return out


def head_token(phrase: str):
    """Главное слово именной/глагольной группы: (поверхность, POS, лемма).

    Если группа НАЧИНАЕТСЯ с глагола/инфинитива, главное слово — он
    («приблизиться на расстояние»). Иначе главное — первое существительное
    («населённый пункт» -> пункт, «улица в населённом пункте» -> улица,
    «мягкая древесина» -> древесина). Причастие/деепричастие внутри или в
    начале именной группы головой не считается: это определение.
    Если существительного нет — первое знаменательное слово.
    """
    content = _content_tokens(phrase)
    if content and content[0][1] in _HEAD_VERB_POS:
        return content[0]
    for surface, pos, normal in content:
        if pos == "NOUN":
            return surface, pos, normal
    if content:
        return content[0]
    return "", "", ""


def head_pos(phrase: str) -> str:
    return head_token(phrase)[1]


def head_lemma(phrase: str) -> str:
    return head_token(phrase)[2]


def child_pos(word: str) -> str:
    m = _morph()
    if not m:
        return ""
    try:
        p = m.parse((word or "").strip().lower())[0]
        return str(p.tag.POS) if p.tag.POS else ""
    except Exception:
        return ""


def is_generic(parent: str) -> bool:
    """Родитель — слишком общее слово (количество/часть/совокупность...)."""
    return head_lemma(parent) in TOO_GENERIC_PARENTS


def pos_compatible(child: str, parent: str) -> Tuple[bool, str]:
    cp = child_pos(child)
    pp = head_pos(parent)
    if not pp:
        return False, "parent_pos_unknown"
    if cp in _ADJ_POS:
        return (pp in _ADJ_POS), "pos"
    if pp in _ADJ_POS:
        return False, "adjective_parent"
    if cp in _VERB_POS:
        return (pp in _VERB_POS), "pos"
    if pp in _VERB_POS:
        return False, "pos"
    return (cp == pp), "pos"


def allow(child: str, parent: str) -> Tuple[bool, str]:
    """Пускать ли родителя в базу. Возвращает (ok, reason)."""
    if not (parent or "").strip():
        return False, "empty"
    cp = child_pos(child)
    if cp in _VERB_POS:
        return False, "verb_experimental"
    ok, reason = pos_compatible(child, parent)
    if not ok:
        return False, reason
    if is_generic(parent):
        return False, "generic"
    return True, "ok"
