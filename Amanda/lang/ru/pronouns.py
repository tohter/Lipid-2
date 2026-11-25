# -*- coding: utf-8 -*-
"""
lang/ru/pronouns.py — СЛОЙ МЕСТОИМЕНИЙ (новый, изолированный).

Задача (хозяин): в рассказе «Зинаида гостит в семье своего сына Егора» слово
«свой» — притяжательное, оно отсылает к Зинаиде. Мы с тобой это понимаем, а
модель — пока нет. Парсер сделали только для предлогов; местоимений нет.

Этот слой закрывает привязку местоимений (возвратно-притяжательное «свой» и
личные-притяжательные «его/её/их») к их антецеденту (обладателю). Изолированный,
с тестами — как советуют оба советчика (малый вертикальный срез, по очереди:
сначала «свой», потом «его/её/их»).

ОПОРА НА core.morph.Morph.parse — даёт надёжные метки:
  * Name=True  -> имя собственное (Зинаида, Егор);
  * Apro=True + Anph=True -> местоимённое прилагательное («свой», «её»);
  * Anph=True + NPRO      -> личное местоимение («он», «она», «его», «их»);
  * gender (f/m), case (nom/gen/acc), animacy.

ПРАВИЛА (малый набор):
  1. «свой/своя/своё/свои» (Apro+Anph, лемма «свой»): отсылает к ПОДЛЕЖАЩЕМУ
     текущего предложения. Подлежащее = имя собственное (Name) или одушевлённое
     существительное в именительном падеже перед глаголом.
  2. «его» (Anph+NPRO, род m): отсылает к последнему упомянутому мужскому лицу.
  3. «её» (Apro+Anph, род f): отсылает к последнему упомянутому женскому лицу.
  4. «их» (Anph+NPRO, мн.ч.): отсылает к последним упомянутым лицам (мн.ч.).

ВЫХОД: список привязок Possession(owner, role, kind, confidence, provenance).
Привязка «сын <- Зинаида» означает «сын» принадлежит Зинаиде (сын Зинаиды).

ИЗОЛИРОВАН: не менять существующий парсер; собственный лёгкий анализ на уровне
предложений, устойчивый к предлогам.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from lang.ru.lemma import provider as _lemma_provider


@dataclass
class Possession:
    """Привязка роли к обладателю через местоимение/притяжательность."""
    owner: str          # лемма обладателя (напр. «зинаида»)
    role: str           # лемма роли (напр. «сын»)
    confidence: float = 1.0
    provenance: str = ""  # «свой» / «его» / «её» / «их» / прямое «сын Егора»
    source_text: str = ""


def _parse(w: str) -> Dict:
    """Безопасный Morph.parse для слова."""
    try:
        from core.morph import Morph
        return Morph.parse(w) or {}
    except Exception:
        return {}


def _is_reflexive_poss(p: Dict) -> bool:
    """«свой/своя/своё/свои»: возвратно-притяжательное прилагательное
    (Apro+Anph+ADJF), отсылает к подлежащему предложения."""
    g = p.get("grammemes") or set()
    return bool("Apro" in g and "Anph" in g) and p.get("pos") == "ADJF" \
        and (_lemma(p.get("word", "")) == "свой")


def _is_possessive_adj(p: Dict) -> bool:
    """«её/его/их» (не-возвратное притяжательное прилагательное): Apro+Anph+ADJF,
    лемма НЕ «свой». Отсылает к последнему антецеденту подходящего рода."""
    g = p.get("grammemes") or set()
    return bool("Apro" in g and "Anph" in g) and p.get("pos") == "ADJF" \
        and (_lemma(p.get("word", "")) != "свой")



def _is_personal_pron(p: Dict) -> bool:
    """«он/она/его/её/их/они/себе»: личное местоимение (Anph+NPRO)."""
    g = p.get("grammemes") or set()
    return bool("Anph" in g) and p.get("pos") == "NPRO"


def _is_named(p: Dict) -> bool:
    """Имя собственное (Зинаида, Егор): метка Name (в граммемах)."""
    g = p.get("grammemes") or set()
    return bool("Name" in g)


def _is_noun_anim_nom(p: Dict) -> bool:
    """Одушевлённое существительное в именительном падеже (персонаж-существительное)."""
    return (p.get("pos") == "NOUN" and p.get("animacy") == "anim"
            and p.get("case") == "nom")


def _split_sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def _tokens(sent: str) -> List[Dict]:
    """Слова предложения -> их морфоразборы."""
    out = []
    for w in re.findall(r"[А-Яа-яЁё]+", sent):
        out.append((w, _parse(w)))
    return out


def _subject_of(sent_tokens: List[Tuple[str, Dict]]) -> Optional[str]:
    """
    Подлежащее предложения: первое имя собственное (Name) или одушевлённое
    существительное в именительном падеже ПЕРЕД первым глаголом.
    """
    for w, p in sent_tokens:
        if p.get("pos") == "VERB":
            break  # до первого глагола
        if _is_named(p) or _is_noun_anim_nom(p):
            return _lemma(w)
    return None


def _lemma(w: str) -> str:
    try:
        return _lemma_provider()(w) or w.lower()
    except Exception:
        return w.lower()


# ── ПУБЛИЧНЫЕ ПОМОЩНИКИ (для каста действующих лиц) ──

def parse_word(w: str) -> Dict:
    """Безопасный Morph.parse (публичный)."""
    return _parse(w)


def lemma_of(w: str) -> str:
    """Лемма слова (публичный)."""
    return _lemma(w)


def is_named_word(w: str) -> bool:
    """Имя собственное ли слово (публичный)."""
    return _is_named(_parse(w))


def named_in_text(text: str) -> List[str]:
    """Имена собственные в тексте, в порядке появления (публичный)."""
    named, seen = [], set()
    for w in re.findall(r"[А-ЯЁ][а-яё]+", text):
        p = _parse(w)
        if p.get("pos") == "NOUN" and "Name" in (p.get("grammemes") or set()):
            l = _lemma(w)
            if l not in seen:
                seen.add(l)
                named.append(l)
    return named


def gender_of_word(w: str) -> str:
    """Род слова через Morph (публичный): 'm'/'f' или пусто."""
    p = _parse(w.capitalize())
    return p.get("gender") or ""


def match_named_name(declined: str, known: List[str]) -> Optional[str]:
    """Сопоставить склонённое имя (обычно генитив) с известным номинативом.

    Русское склонение имён собственных не покрывается лемматизатором (Аня ->
    Ани, Валя -> Вали). Здесь — прагматичное сопоставление по суффиксам на
    множестве имён, известных из текста (их в рассказе немного):
      * уже есть точная лемма -> она;
      * женское на -я -> -и/ы: Аня -> Ани, Оля -> Оли;
      * мужское на согласный -> -а/-я: Егор -> Егора, Иван -> Ивана;
      * женское на -а -> -ы/-и: Наташа -> Наташи.
    Возвращает None, если сопоставить не удалось (ложную связь не строим).
    """
    decl = declined.lower()
    if decl in known:
        return decl
    for k in known:
        if k == decl:
            return k
        # женское на -я: Аня -> Ани
        if k.endswith("я") and decl == k[:-1] + "и":
            return k
        if k.endswith("я") and decl == k[:-1] + "е":
            return k
        # женское на -а: Наташа -> Наташи/-ы
        if k.endswith("а") and (decl == k[:-1] + "ы" or decl == k[:-1] + "и"):
            return k
        # мужское на согласный: Егор -> Егора
        if k.endswith(('б', 'в', 'г', 'д', 'ж', 'з', 'к', 'л', 'м', 'н',
                       'п', 'р', 'с', 'т', 'ф', 'х', 'ц', 'ч', 'ш', 'щ',
                       'й')) and decl == k + "а":
            return k
        # мужское на -й/-ь: Игорь -> Игоря, Сергей -> Сергея
        if k.endswith(('й', 'ь')) and decl == k[:-1] + "я":
            return k
    return None


def collapse_names(names: List[str]) -> List[str]:
    """Свести склонённые формы имён к номинативу (Ани -> Аня).

    named_in_text собирает все слова-имена, в т.ч. генитивы (Ани из Ани,
    Бориса из Борис). Здесь две формы одного имени схлопываются в номинатив,
    чтобы не плодить фантомных персонажей. Возвращает канонический список в
    порядке появления.
    """
    out: List[str] = []
    for name in names:
        canonical = name
        for base in names:
            if base != name and match_named_name(name, [base]) == base:
                canonical = base
                break
        if canonical not in out:
            out.append(canonical)
    return out


# ── ОСНОВНОЙ ВХОД ──

def resolve(text: str) -> List[Possession]:
    """
    Разобрать текст и вернуть привязки «роль <- обладатель» через местоимения.
    Возвращает список Possession. Антецеденты (упомянутые персонажи) копятся
    по тексту для «его/её/их».
    """
    result: List[Possession] = []
    # антецеденты: список уже встреченных имён/персонажей с родом
    antecedents: List[Tuple[str, str]] = []  # (лемма, род) в порядке появления

    for sent in _split_sentences(text):
        toks = _tokens(sent)
        if not toks:
            continue
        subj = _subject_of(toks)

        # Регистрируем антецеденты этого предложения (имена до первого местоимения).
        # Но местоимения могут ссылаться на предшествующее предложение, поэтому
        # копим глобально.

        # Проход по словам: находим роль + притяжательное перед ней.
        # «своего сына» -> роль «сын», притяжательное «своего» -> подлежащее.
        for i, (w, p) in enumerate(toks):
            lem = _lemma(w)

            # Притяжательное местоимение/прилагательное.
            if _is_reflexive_poss(p):
                # «свой» (возвратно-притяжательное) -> подлежащее текущего предложения.
                if subj:
                    owner = subj
                    role = _immediately_following_noun(toks, i)
                    if role:
                        result.append(Possession(
                            owner=owner, role=role, provenance="свой",
                            source_text=sent))
            elif _is_possessive_adj(p):
                # «её/его/их» (не-возвратное притяжательное прилагательное, Apro+Anph+ADJF
                # без леммы «свой») -> последний антецедент подходящего рода.
                role = _immediately_following_noun(toks, i)
                if role:
                    owner = _antecedent_for(lem, antecedents)
                    if owner:
                        result.append(Possession(
                            owner=owner, role=role, provenance=lem,
                            source_text=sent))
            elif _is_personal_pron(p):
                # «его/её/их» — ПРИТЯЖАТЕЛЬНОЕ только если родительный/винительный падеж
                # (иначе это подлежащее «он/она» или дательный-адресат «ей/ему»), и роль
                # в той же именной группе. Дательный «ей/ему» — адресат, не притяжание.
                case = p.get("case") or ""
                if case in ("gen", "acc"):
                    role = _immediately_following_noun(toks, i)
                    if role:
                        owner = _antecedent_for(lem, antecedents)
                        if owner:
                            result.append(Possession(
                                owner=owner, role=role, provenance=lem,
                                source_text=sent))
            elif _is_named(p):
                antecedents.append((lem, p.get("gender") or ""))

    return result


def _immediately_following_noun(toks: List[Tuple[str, Dict]], after: int) -> Optional[str]:
    """Первое существительное, стоящее непосредственно рядом после индекса `after`
    (без глагола между) — то есть часть той же именной группы, а не объект через глагол."""
    for w, p in toks[after + 1:]:
        pos = p.get("pos")
        if pos == "NOUN":
            return _lemma(w)
        if pos in ("ADJF", "ADJS", "PRTF"):
            continue
        # глагол, предлог, союз, местоимение, частица — именная группа оборвана
        return None
    return None


def _antecedent_for(lemma: str, antecedents: List[Tuple[str, str]]) -> Optional[str]:
    """
    Антецедент для притяжательного местоимения. «её» ищет женский род, «его» —
    мужской, «их» — последнее лицо (мн.ч. пока не различить). ВОЗВРАЩАЕТ ТОЛЬКО
    подходящий по роду антецедент; если подходящего НЕТ — None (ложная связь хуже
    отсутствующей, закон проекта: не связывать с чужим родом).
    """
    gender = None
    if lemma in ("её", "ее"):
        gender = "f"
    elif lemma in ("его",):
        gender = "m"
    for lem, g in reversed(antecedents):
        if gender and g == gender:
            return lem
        if not gender:
            # «их» — берём последний антецедент
            return antecedents[-1][0]
    return None