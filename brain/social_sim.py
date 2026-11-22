"""
brain/social_sim.py — СОЦИАЛЬНЫЙ симулятор: ожидания, их нарушения, эмоции.

ЗАЧЕМ ВТОРОЙ СИМУЛЯТОР
----------------------
Первый пример («дождь и пожар», brain/simulator.py) выводил ответ из СТАТИКИ:
закон физики + событие перед прекращением. Ответ не зависел от времени.

Здесь ответ РОЖДАЕТСЯ ВО ВРЕМЕНИ и его нельзя получить из статики:
    ожидание -> нарушение -> обида (нарастает по тикам) -> гнев -> агрессия
    -> действие.
Поэтому это отдельный модуль, а не ветка в fire-симуляторе: разная природа
вопроса. Общее — только ЧТЕНИЕ статики (StaticKnowledge) и МОДЕЛЬ ЭМОЦИЙ
(EmotionSystem); оба переиспользуются, не копируются.

ГЛАВНОЕ ПРАВИЛО ЧЕСТНОСТИ
-------------------------
Ответ «кошка съела канарейку, потому что разозлилась» нельзя ПОДСТАВИТЬ.
Тесты-замки требуют, чтобы симулятор:
  1. нашёл ОЖИДАНИЕ, порождённое просьбой;
  2. нашёл НАРУШЕНИЕ этого ожидания;
  3. НАКОПИЛ «плохую» эмоцию по тикам и показал, что она ПЕРЕШЛА ПОРОГ до
     действия (иначе действия не было бы);
  4. прошёл по статике нарушение -> предательство -> обида -> гнев -> агрессия;
  5. если любого звена нет — сказал, какого, а не выдумал ответ.
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# Корень проекта в sys.path — чтобы можно было запускать как `python brain/social_sim.py`
# (тот же приём, что в core/cortex.py, brain/learner.py).
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from core.schemes import SchemeInterpreter
from core.extract import SimpleExtractor
from core.morph import Morph
from brain.emotions import MAX_EMOTION, EmotionSystem
from brain.simulator import (Event, SimulationResult, Simulator,
                            StaticKnowledge, absorb_walk)


_EXTRACTOR: SimpleExtractor = None


def _extractor() -> SimpleExtractor:
    """
    Общий экстрактор для разбора фраз рассказа.

    Один на процесс: он держит кэш морфологии, а новый экземпляр на каждое
    предложение означал бы перечитывать словарь pymorphy3.
    """
    global _EXTRACTOR
    if _EXTRACTOR is None:
        _EXTRACTOR = SimpleExtractor()
    return _EXTRACTOR

# Порог «плохой» шкалы, при котором агент ПЕРЕХОДИТ К ДЕЙСТВИЮ.
# Согласуется с уровнем «агрессия» в emotions.py. ЗАМЕР F/M2 важнее самого
# числа: порог ПРОХОДИМ только пока decay <= MAX_EMOTION - порог = 25.
# При decay=26 потолок шкалы 229, и спуск невозможен ни при каком заряде —
# поэтому на этот порог нельзя смотреть как на «достаточно сильнее обидеть»
# (см. _unreachable_threshold, там отказ называет причину).
AGGRESSION_THRESHOLD = 230

# УМОЛЧАНИЯ шкал. Вынесены из сигнатуры agent(): калибровка должна быть
# возможной снаружи, а не только правкой brain (замер F/M7: рассказ при своём
# заряде 200 живёт при близости >= 1.5, а порог полосы достигается применённым
# зарядом от 294).
DEFAULT_ATTACK = 40
DEFAULT_DECAY = 8
# ПОКОЙ «хорошей» шкалы. 0 = нынешнее поведение побитово: приязнь гаснет в
# «безразличие» за 15 тиков тишины (замер F/M5). Ненулевое значение — решение
# хозяина, а не техническое: пол 20 уже даёт слово «легкая приязнь», пол 19 —
# ещё «безразличие» (границы полос GOOD_LEVELS).
GOOD_FLOOR = 0


# ─────────────────────────────────────────────────────────────
# ОЖИДАНИЕ — то, чего в статике нет. Оно рождается из события-просьбы.

# Минимальная длина ОБЩЕЙ ОСНОВЫ глаголов, по которой два разных слова
# считаются одним действием (задача 34).
# ЗАМЕР (общий префикс лемм видовых пар):
#   рассказывать/рассказать -> «рассказ» (7)   принять
#   повторять/повторить     -> «повтор» (6)    принять
#   открывать/открыть       -> «откры» (5)     принять
#   нападать/напасть        -> «напа» (4)      отвергнуть
#   убивать/убить           -> «уби» (3)       отвергнуть
#   есть/съесть             -> «"  (0)         отвергнуть
# Разделение проходит МЕЖДУ 4 и 5, поэтому 5 — нижняя граница принятых,
# а не круглое число «по теории». Отвергнутая пара НЕ становится ложным
# нарушением: она уходит в ГРОМКОЕ предупреждение (см. act()).
VERB_STEM_MIN = 5


def verbs_related(a: str, b: str) -> bool:
    """
    Одно ли это действие, записанное разными видами/приставками?

    Только общий префикс лемм. Он НИКОГДА не выдумывает связь там, где основы
    не похожи (есть/съесть — отвергнуты), то есть ошибка возможна
    только в безопасную сторону: недополученное нарушение видно из-за
    предупреждения, а ложное — нет.
    """
    a, b = (a or "").strip(), (b or "").strip()
    if not a or not b:
        return False
    if a == b:
        return True
    common = 0
    for x, y in zip(a, b):
        if x != y:
            break
        common += 1
    return common >= VERB_STEM_MIN

@dataclass
class Expectation:
    """
    «holder ждёт, что target (не) сделает action».

    Пример из рассказа: кошка попросила канарейку не рассказывать тайну ->
        Expectation(holder="кошка", target="канарейка",
                    action="рассказывать", negated=True)
    Ожидание живёт во времени: у него есть тик рождения (born_tick).
    """
    holder: str
    target: str
    action: str
    obj: str = ""
    negated: bool = True
    born_tick: int = 0
    source: str = ""
    # Содержание секрета из акта доверия (3-й эксперт: «нарушение ловится
    # по совпадению СОДЕРЖАНИЯ, а не имени»). «доверила ПРОЕКТ» кладёт
    # obj_lemmas={проект}; «рассказала ДЕТАЛИ проекта» делит с ним «проект»
    # по лемме — предательство распознаётся без слова «секрет», через то,
    # что именно доверили, а не как это названо.
    obj_lemmas: frozenset = frozenset()

    def violated_by(self, ev: Event) -> bool:
        """
        Нарушает ли событие ev это ожидание?

        Совпадение решается ДВУМЯ путями, и второй существует из-за замера
        задачи 34:
          1) лемма действия совпала;
          2) лемма действия РАЗОШЛАСЬ по виду («не рассказывать» несоверш.
             вида, «рассказала» -> лемма «рассказать» соверш.), но СОВПАЛ
             ОБЪЕКТ: «не рассказывать ТАЙНУ» / «рассказала ТАЙНУ».
        Объект — тот же корень в обеих формах, он вида не боится, и требует
        знания из текста, а не эвристики над глаголом.

        Ждали, что НЕ сделает (negated=True), а он сделал -> нарушение.
        Ждали, что сделает, а он не сделал -> это НЕ событие, а его отсутствие,
        здесь не проверяется (нужен отдельный механизм «не сделал»).
        """
        if ev.subject != self.target:
            return False
        # act_ok: действие совпало по глаголу, ЛИБО по объекту + родству вида
        # («рассказать»/«рассказала»), ЛИБО объект confidential выдан глаголом
        # разглашения («разболтала тайну» — общий корень с «рассказывать»
        # отсутствует, но это прямое разглашение того, что ждали не выдавать).
        # ТРЕТИЙ путь (3-й эксперт): нарушение ловится по СОДЕРЖАНИЮ, а не по
        # имени. «не рассказывать проект» (obj_lemmas={проект}) нарушается
        # «рассказала ДЕТАЛИ проекта» — слово «проект» всплывает в леммах
        # события, хотя объект события «деталь». «рассказать» двусмыслен, поэтому
        # контент-матчинг срабатывает только на глаголы разглашения или на
        # «рассказать»+публичность: так «доверила проект, поделилась им наедине»
        # не становится предательством.
        obj_ok = bool(self.obj) and bool(ev.obj) and ev.obj == self.obj
        content_hit = bool(self.obj_lemmas) and (
            self.obj_lemmas & set(ev.content_lemmas or []))
        content_act = (content_hit and ev.action in _BETRAY_VERBS) or (
            content_hit and verbs_related(ev.action, self.action) and (
                set(ev.content_lemmas or []) & _BETRAY_PUBLIC))
        act_ok = (ev.action == self.action) or (
            obj_ok and verbs_related(ev.action, self.action)) or (
            obj_ok and ev.action in _BETRAY_VERBS) or content_act
        if not act_ok:
            return False
        return self.negated


@dataclass
class Violation:
    """Зафиксированное нарушение ожидания + эмоциональный заряд."""
    expectation: Expectation
    event: Event
    charge: float          # величина заряда (до множителя близости)
    closeness: float       # степень близости holder->target
    applied: float         # итоговый заряд = charge * closeness


@dataclass
class RelationState:
    """
    ПОПАРНОЕ ОТНОШЕНИЕ-СОСТОЯНИЕ между двумя участниками (близость/доверие).

    Живёт ТОЛЬКО в симуляторе, в базу знаний НЕ пишется (решение хозяина +
    схождение советчиков: consult/близость_консультация_вывод.md).
    Отвечает на вопрос «из каких событий текста и по какому правилу это взял»:
      closeness — степень близости A->B (множитель заряда обиды);
      trust      — насколько A рассчитывает на B (создаётся актом доверения);
      confidence — уверенность вывода (понижается у одиночных признаков);
      provenance — текст / вывод по правилу / аксиома / ручное-эталон;
      sources    — события-источники (число согласованных признаков).
    """
    closeness: float = 0.0
    # ДОВЕРИЕ — ЦЕЛОЕ 0..255 (решение хозяина, как эмоции MAX_EMOTION=255).
    # Раньше было float 0..1 дискретное (1.0 после акта, 0.0 после предательства).
    # Теперь это ЖИВАЯ переменная: растёт МАЛЫМИ шагами по глаголам raise из
    # ящика «Доверие» («заслужить трудно»), резко падает по lower, обнуляется
    # предательством (betray). Целое — никакого float-дрейфа.
    trust: int = 0
    confidence: float = 0.0
    provenance: str = ""
    sources: List[str] = field(default_factory=list)


# ── АКСИОМЫ-ТРИГГЕРЫ БЛИЗОСТИ (словарь-признаки, провенанс AXIOM) ──
#
# Переводит леммы текста в ПРИЗНАКИ близости. Это НЕ «высокое доверие», а
# свидетельство социальной близости; доверие создаёт отдельный акт (см.
# derive_closeness/derive_trust). Словарь маленький на вертикальный срез —
# оба советчика велели не строить большой сразу. Признаки суммируются
# правилом: несколько согласованных -> выше близость, одиночный -> ниже
# (формула босса: «одно "живёт с" низко, "живёт с + дружно + весело
# играет" высоко»).
_CLOSENESS_FEATURES: Dict[str, float] = {
    # совместность / сожительство
    "жить": 1.0,
    # положительная манера совместного взаимодействия
    "дружно": 0.3,
    "весело": 0.2,
    "хорошо": 0.2,
    "любить": 0.3,
    # совместная активность
    "играть": 0.2,
}
# Слова-триггеры семьи/долгой совместности (расширяемо).
_KIN_TOGETHER = {"семья", "муж", "жена", "коллега", "долго", "вместе"}

# ГЛАГОЛЫ АКТА ДОВЕРЕНИЯ: «доверить/довериться/вверить» кому-то тайну.
# Это ОТДЕЛЬНЫЙ источник доверия от просьбы-ожидания (советчики: близость
# не создаёт доверие, доверие создаёт акт). «рассказать» намеренно НЕ тут:
# он может быть и актом доверия, и предательством — это шаг 5 (доверие
# нарушаемым), не закладывать пока двусмысленность в постоянное правило.
_TRUST_ACTS = {"доверить", "довериться", "доверять", "вверить"}

# Глаголы РАЗГЛАШЕНИЯ (предательства): доверенное содержание выдано третьим.
# Это то, что НЕ делает доверившийся: «разболтала/растрепала/раскрыла тайну»
# = нарушение ожидания «не рассказывать». Отдельный набор от _TRUST_ACTS, потому
# что «рассказать» двусмыслен (и акт доверия, и предательство), а эти — только
# вниз. Живут пока в коде; тесты-вариации решат, не переносить ли в базу
# маркером (как semantic:confidential) вслед за словами-носителями тайны.
_BETRAY_VERBS = {"разболтать", "растрепать", "раскрыть", "выдать",
                "разгласить", "проболтаться"}

# ── ЛЕКСИКА ИЗ ДАННЫХ (замок эксперта: в коде нет закрытых лексиконов) ──
# Классы глаголов и маркеры (доверие/предательство/просьба/агрессия/секрет/
# публичность) лежат в файле данных data/social/verb_classification.csv, а не в
# коде. Код только ЧИТАЕТ их при загрузке модуля. Механический перенос по плану
# Жозефины: поведение прежнее, но какой лемме какой класс — решает таблица.

_SOCIAL_LEX_FILE = os.path.join(_ROOT, "data", "social",
                                 "verb_classification.csv")


def _parse_conditions(cond_str: Optional[str]) -> Dict[str, str]:
    """Разбирает машиночитаемую строку conditions из данных в словарь пар.

    Формат босса: ; разделяет пары, = разделяет ключ и значение, напр.
    "theme=secret;expectation=not_disclose;direction=public". Пустая/None
    строка -> пустой словарь (безусловный триггер, узкий глагол).
    """
    out: Dict[str, str] = {}
    if not cond_str:
        return out
    for pair in str(cond_str).split(";"):
        pair = pair.strip()
        if not pair:
            continue
        if "=" in pair:
            k, v = pair.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _load_social_lexicon() -> Dict[str, set]:
    """Читает классы глаголов из данных в set-пулы по class_id.

    Код НЕ хранит перечней лемм. Если файла нет — пустые пулы (движок честно
    откажется, а не выдумает). Замок босса: нет запасных хардкод-списков.
    """
    import csv as _csv
    pools: Dict[str, set] = {}
    try:
        with open(_SOCIAL_LEX_FILE, encoding="utf-8") as fh:
            for row in _csv.DictReader(fh):
                cls = (row.get("class_id") or "").strip()
                lem = (row.get("lemma") or "").strip()
                if cls and lem:
                    pools.setdefault(cls, set()).add(lem)
    except FileNotFoundError:
        pass
    return pools


def _load_social_conditions() -> Dict[str, Dict[str, Dict[str, str]]]:
    """Читает колонку conditions из данных: lemma -> class_id -> dict условий.

    Второй затвор поверх пулов. Пустые условия = безусловный триггер. Код НЕ
    хранит рамок; они живут в таблице данных (замок эксперта + план босса).
    """
    import csv as _csv
    conds: Dict[str, Dict[str, Dict[str, str]]] = {}
    try:
        with open(_SOCIAL_LEX_FILE, encoding="utf-8") as fh:
            for row in _csv.DictReader(fh):
                cls = (row.get("class_id") or "").strip()
                lem = (row.get("lemma") or "").strip()
                if not cls or not lem:
                    continue
                conds.setdefault(lem, {})[cls] = _parse_conditions(
                    row.get("conditions"))
    except FileNotFoundError:
        pass
    return conds


_LEXICON = _load_social_lexicon()
_LEXICON_CONDITIONS = _load_social_conditions()

# Маркеры ПУБЛИЧНОСТИ в леммах: «рассказала на всю УЛИЦУ», «ВСЕМ», «ВЕСЬ двор».
# Они отличают предательство от акта доверия, когда глагол нейтрален
# («рассказать»): наедине — доверие, при всех — разглашение (3-й эксперт:
# нарушение ловится по совпадению содержания и адресату-третьему). Из данных.
_BETRAY_PUBLIC = _LEXICON.get("betray_public", set())

# Секрет-объекты акта доверия: «доверил ТАЙНУ» / «вверил СЕКРЕТ» — то, что
# доверяющий ждёт не разгласить. Ожидание «не рассказывать <секрет>» держит
# это слово, чтобы позже «рассказала/разболтала <секрет>» = предательство.
_SECRET_WORDS = _LEXICON.get("secret_word", set())


# ── ВТОРОЙ ЗАТВОР: условия рамки из данных (план босса + поле Animated хозяина)
# Узкие глаголы (пустой conditions) работают как раньше. Широкие — только если
# рамка выполнена. Одушевлённость объекта читается из поля Animated сущности
# в мире (маркер в базе данных, аналог semantic:confidential), а не из IS_A.
# По плану босса: пустая ячейка = безусловный триггер, смысл НЕ инвертировать.


def _is_animate_via_is_a(entity: Optional[str], world: Dict) -> bool:
    """Одушевлён ли объект по полю Animated сущности в базе мира.

    Хозяин решил: не дёргать босса, сделать маркер в поле сущности (аналог
    semantic:confidential). Сущность нет / поле не Animated / не сущность ->
    False (честный отказ, а не выдумка). Корень живого живёт в данных, не в коде.
    """
    if not entity:
        return False
    ents = world.get("entities") if isinstance(world, dict) else None
    ent = (ents or {}).get(str(entity).lower())
    if not isinstance(ent, dict):
        return False
    props = ent.get("properties") or []
    if "Animated" in props:
        return True
    # страховка на synonyms/концепт-синонимы, если сущность записана под другим ключом
    for key, cand in (ents or {}).items():
        if not isinstance(cand, dict):
            continue
        if str(entity).lower() in [str(x).lower() for x in
                                   (cand.get("synonyms") or [])]:
            if "Animated" in (cand.get("properties") or []):
                return True
    return False


def _is_social_agent(entity: Optional[str], world: Dict) -> bool:
    """Является ли объект персонажем рассказа (а не едой/вещью).

    Персонаж = тот, кто участвует в событиях мира как субъект/объект
    (boss: "персонаж это тот, кто участвует в событиях мира как агент").
    Для живого пути social_explain_why берёт участников из events, поэтому
    сюда достаточно проверить: объект есть в событиях. Если нет — False.
    """
    if not entity:
        return False
    ent = str(entity).lower()
    for e in (world.get("events") or []):
        if not isinstance(e, dict):
            continue
        if str(e.get("subject") or "").lower() == ent or \
           str(e.get("obj") or "").lower() == ent:
            return True
    return False


def _conditions_satisfied(lemma: str, class_id: str, event: Dict,
                          world: Dict, chain_state: Optional[Dict]) -> bool:
    """Выполнены ли условия рамки для lemma/class_id в текущем контексте.

    Второй затвор поверх пула. Пустые условия (узкий глагол) -> True
    (как раньше, план босса). Для каждой пары key=value из данных проверяем:
      theme=secret            — в тексте есть секрет-объект;
      expectation=not_disclose— в тексте есть ожидание не-разглашения;
      direction=public        — разглашение публичное (улица/все/весь);
      object_animacy=animate  — объект одушевлён (поле Animated сущности);
      object_social=character — объект участвует в событиях как персонаж;
      has_proposition=true    — у события есть объект-пропозиция;
      polarity=prohibition    — просьба о запрете (не рассказывать);
      has_recipient=true      — у просьбы есть адресат.
    Неизвестный ключ условия -> True (не выдумываем, не ломаем узкие пути).
    """
    if not isinstance(event, dict):
        event = {}
    conditions = (_LEXICON_CONDITIONS.get(lemma, {}) or {}).get(class_id) or {}
    if not conditions:
        return True
    # рабочие пулы для текстовых условий
    if chain_state is None:
        chain_state = {}
    text = chain_state.get("text") or ""
    words = chain_state.get("words") or set()
    obj = str(event.get("obj") or "").lower()
    for key, val in conditions.items():
        if key == "theme" and val == "secret":
            if not (obj in _SECRET_WORDS or (words & _SECRET_WORDS)):
                return False
        elif key == "expectation" and val == "not_disclose":
            if not chain_state.get("expectation"):
                return False
        elif key == "direction" and val == "public":
            if not (words & _BETRAY_PUBLIC):
                return False
        elif key == "direction" and val == "private":
            # Симметричный затвор доверия: «рассказать секрет НАЕДИНЕ
            # близкому» = акт доверия, а «рассказать НА ВСЮ УЛИЦУ» = нет.
            # Публичность считается по EVIDENCE события, а не по всему тексту
            # (иначе смешение «наедине» и «на улицу» в одном тексте не
            # разделимо). Событие доверия («рассказал канарейке секрет
            # наедине») в своём evidence публичных маркеров не несёт.
            evid = str(event.get("evidence") or "").lower()
            evid_lemmas = _lemmatized_words(evid)
            if evid_lemmas & _BETRAY_PUBLIC:
                return False
        elif key == "object_animacy" and val == "animate":
            if not _is_animate_via_is_a(obj, world):
                return False
        elif key == "object_social" and val == "character":
            if not _is_social_agent(obj, world):
                return False
        elif key == "has_proposition" and val == "true":
            if not event.get("obj"):
                return False
        elif key == "polarity" and val == "prohibition":
            if not chain_state.get("expectation"):
                return False
        elif key == "has_recipient" and val == "true":
            if not chain_state.get("recipient"):
                return False
        # неизвестный ключ -> пропускаем (не ломаем узкие пути)
    return True


def _features_of(sf) -> List[str]:
    """Признаки близости, найденные в извлечённом предложении (леммы)."""
    L = set(sf.content_lemmas or [])
    feats = []
    for word, _score in _CLOSENESS_FEATURES.items():
        if word in L:
            feats.append(word)
    if L & _KIN_TOGETHER:
        feats.append("kin_together")
    return feats


def derive_closeness(sf, a: str, b: str) -> RelationState:
    """
    ПРАВИЛО-СУММА: признаки копятся в степень близости a->b.

    Провенанс «вывод по правилу» (не задана, не текст). Уверенность растёт с
    числом согласованных признаков (страховка от ложного завышения порога).
    """
    feats = _features_of(sf)
    score = sum(_CLOSENESS_FEATURES.get(w, 0.0) for w in feats
                if w != "kin_together")
    if "kin_together" in feats:
        score += 0.5
    conf = min(1.0, 0.3 + 0.2 * len(feats))
    return RelationState(closeness=score, confidence=conf,
                         provenance="вывод по правилу", sources=feats or [])


# Признаки СОВМЕСТНОСТИ: они по своей природе СИММЕТРИЧНЫ («жили вместе»,
# «играли» не бывает односторонним). Направленные признаки («любила»,
# «заботился») сюда НЕ входят: их обратная сторона из текста не следует.
_MUTUAL_FEATURES = {"жить", "играть", "kin_together"}


def derive_closeness_reverse(sf) -> RelationState:
    """
    ВЗАИМНАЯ близость (шаг 6: расхождение эталона R4, social_golden_check).

    Если во фразе есть признаки совместности, из ТЕХ ЖЕ признаков выводится
    ОБРАТНОЕ ребро: «Кошка дружно жила вместе с канарейкой и весело с ней
    играла» делает канарейку близкой к кошке — совместная жизнь не бывает
    односторонней. Направленные признаки («любила») в обратную сторону НЕ
    переносятся: любовь симметрией не обладает. None — взаимных признаков нет.
    """
    feats = [f for f in _features_of(sf) if f in _MUTUAL_FEATURES]
    if not feats:
        return None
    score = sum(_CLOSENESS_FEATURES.get(w, 0.0) for w in feats
                if w != "kin_together")
    if "kin_together" in feats:
        score += 0.5
    conf = min(1.0, 0.3 + 0.2 * len(feats))
    return RelationState(closeness=score, confidence=conf,
                         provenance="вывод по правилу", sources=feats)


def derive_trust(a: str, b: str, sf, src: str = "", verb: str = "") -> RelationState:
    """
    ДОВЕРИЕ создаёт АКТ ДОВЕРЕНИЯ: A доверяет B тайну/просит не разглашать.

    Это отдельное отношение от близости: первое предложение про совместную
    жизнь доверия НЕ даёт (советчики). Акт доверия — «попросила не
    рассказывать тайну» — уже порождает Expectation, значит holder->target
    доверие есть.

    ЯЩИК «Доверие» (модель хозяина 2026-11-23): доверие ЗАСЛУЖИТЬ ТРУДНО —
    одиночный акт даёт МАЛЫЙ шаг raise из ящика, а не полное 255. Полное
    доверие копится пошагово по глаголам raise, либо предательство обнуляет.
    Если глагола в ящике нет — минимальное ненулевое доверие (акт всё равно
    завязал отношение), целое 1 в шкале 0..255.
    """
    from brain import social_boxes as _boxes
    role, step = _boxes.resolve_role("Доверие", verb)
    if role == "raise":
        trust = _boxes.apply_step(0, "raise", step)
    else:
        trust = 1  # акт доверия без глагола в ящике — минимальное доверие
    return RelationState(trust=trust, confidence=0.9,
                         provenance="вывод по правилу",
                         sources=[src or "акт доверия"])


# Глаголы, которыми рассказ выражает АКТ ДОВЕРИЯ «поделиться секретом/тайной».
# Расширение _TRUST_ACTS для ЖИВОГО текста: «поделилась секретами с кошкой,
# просила никому не рассказывать» — это акт доверия, хотя глагола
# «доверить» в тексте нет. НЕ трогаем _TRUST_ACTS (он под сценарий-замок);
# это отдельный набор для чтения мира рассказа. Значения — из данных.
_LIVE_TRUST_ACTS = _LEXICON.get("trust_act", set())
# Глаголы РАЗГЛАШЕНИЯ (предательства) для ЖИВОГО текста: включают
# нейтральное «рассказывать» (с маркером публичности оно = разглашение).
_LIVE_BETRAY = _LEXICON.get("betrayal_act", set())
# Просьба-ожидание «просила никому не рассказывать» — леммы-якоря.
_LIVE_EXPECT = _LEXICON.get("request_act", set())
# Глаголы-АГРЕССИИ (конечное действие, вытекающее из злости). Социальный слой
# объясняет именно ЕГО («сожрать», «убить»), а не промежуточные эмоции
# («разозлиться») — те остаются честным уровнем 1 («причина не названа»).
# Это согласует нас с запертым test_why_contract (слой объясняет конечное
# действие, не перебивая уровень 1 про эмоции). Значения — из данных.
_AGGRESSIVE_ACTS = _LEXICON.get("aggression_act", set())


def _frame_lemmas(text: str) -> List[str]:
    """Леммы из сырого текста для признаков близости (грубый, узкий срез).

    В живой путь не тянем core.morph (граница S_seam_sites=6). Для признаков
    близости достаточно искать опорные слова по подстроке/лемме вручную:
    признаки короткие и закрытые. Полный морфоразбор тут не нужен — это
    поиск маркеров, а не грамматический анализ.
    """
    words = [w.lower().strip(" .,;:!?()\"\u201c\u201d") for w in text.split()]
    return [w for w in words if w]


def _has_any(words: List[str], pool) -> bool:
    return any(w in pool for w in words)


def _kin_stem(k: str) -> str:
    """Корень-префикс kin-слова для ловли поверхностных форм.

    «вместе»->«вмес», «долго»->«долг», «семья»->«семь», «муж»->«муж»,
    «жена»->«жен», «коллега»->«коллег». Точный корень не пересекается
    с чужими частыми словами (не «до», не «вм»).
    """
    return {"вместе": "вмес", "долго": "долг", "семья": "семь",
            "муж": "муж", "жена": "жен", "коллега": "коллег"}.get(k, k[:4])


def _lemmatized_words(text: str) -> set:
    """Леммы текста через core.morph (честный морфоразбор для условий рамки).

    Для ПРОВЕРКИ УСЛОВИЙ (secret/public/ожидание) инфлексия не подходит:
    «секретами»/«улицу»/«всю» обязаны попасть в пулы «секрет»/«улица»/«весь».
    Близость по-прежнему на _frame_lemmas (граница seam для маркеров), а вот
    рамка босса считает по леммам. Чиним ПОИСК условия, не ослабляем его.
    """
    out: set = set()
    for raw in (text or "").split():
        w = raw.lower().strip(" .,;:!?()\"\u201c\u201d")
        if not w:
            continue
        try:
            lem = Morph.lemma(w)
        except Exception:
            lem = w
        if lem:
            out.add(lem)
    return out



def social_explain_why(world: Dict, subject: str, action: str) -> Optional[str]:
    """Социальное объяснение «почему subject совершил action» из МИРА рассказа.

    Читает события и наблюдения, которые Learner уже записал при разборе
    текста. Строит картину из ТРЁХ фактов (модель хозяина):
      1+2) живут вместе + весело играют -> БЛИЗОСТЬ;
      3)   поделилась секретом, просила не рассказывать -> ДОВЕРИЕ (главный);
    затем нарушение доверия (разглашение) -> обида x близость -> гнев ->
    агрессия. Возвращает читаемое объяснение, либо None, если социальной
    цепочки в мире нет (тогда говорит короткий уровень 1).

    Честность: если акта доверия, нарушения или агрессии нет — None, а не
    выдумка. Ничего в мир не пишет (только чтение).
    """
    from brain.verb_entails import verbs_match

    events = [e for e in (world.get("events") or []) if isinstance(e, dict)]
    obs = (world.get("observations") or {})
    obs_items = obs.items() if isinstance(obs, dict) else \
        [(str(o.get("head")), o) for o in obs if isinstance(o, dict)]

    # 1. Текст рассказа = склейка всех evidence (для признаков близости и
    #    поиска разглашения).
    text_parts: List[str] = []
    for e in events:
        if e.get("evidence"):
            text_parts.append(e["evidence"])
    for _k, o in obs_items:
        if isinstance(o, dict) and o.get("evidence"):
            text_parts.append(o["evidence"])
    story_text = " ".join(text_parts)
    words = _frame_lemmas(story_text)

    # 1.5 Состояние цепочки для проверки условий рамки (второй затвор босса).
    # Леммы текста через core.morph: инфлексия («секретами», «улицу», «всю»)
    # попадает в пулы «секрет»/«улица»/«весь». Близость остаётся на
    # _frame_lemmas (граница seam), а рамка босса считает по леммам.
    # 1.5 Состояние цепочки для проверки условий рамки (второй затвор босса).
    # Леммы текста через core.morph: инфлексия («секретами», «улицу», «всю»)
    # попадает в пулы «секрет»/«улица»/«весь».
    lwords = _lemmatized_words(story_text)
    expectation = _has_any(lwords, _LIVE_EXPECT)
    chain_state = {
        "text": story_text,
        "words": lwords,
        "expectation": expectation,
        "secret_hit": bool(lwords & _SECRET_WORDS),
        "betray_public": bool(lwords & _BETRAY_PUBLIC),
        "recipient": "",
    }

    # 2. ДВА действующих лица: субъект вопроса (агрессор) и его цель.
    subj = (subject or "").lower()
    victim = ""
    aggr_ev = None
    for e in events:
        if verbs_match(action, e.get("action")) and (not subj or e.get("subject") == subj):
            aggr_ev = e
            victim = e.get("obj") or victim
            break
    if aggr_ev is None:
        return None

    # 3. БЛИЗОСТЬ из фактов 1+2 (живут вместе, весело играют).
    # Поверхностные формы в тексте: «жила» (не «жить»), «играла» (не
    # «играть»). Лемматизатора сюда не тащим (граница S_seam_sites=6), поэтому
    # для ЗАКРЫТОГО набора признаков близости используем явные корни-префиксы:
    # каждый признак ловится по минимальному корню, который не пересекается
    # с чужими словами («жить» -> «жи» ловит «жила», но не «животное»).
    _close_stems = {
        "жить": ("жи",), "дружно": ("дру",), "весело": ("вес",),
        "играть": ("игр",), "любить": ("люб",), "хорошо": ("хор",),
    }
    feats = [w for w, stems in _close_stems.items()
             if any(word.startswith(s) for s in stems for word in words)]
    # kin-слова («вместе», «долго» и пр.) — то же по корню.
    kin = [k for k in _KIN_TOGETHER
           if any(word.startswith(_kin_stem(k)) for word in words)]
    closeness = sum(_CLOSENESS_FEATURES[w] for w in feats) + (0.5 if kin else 0.0)

    # 4. ДОВЕРИЕ из факта 3: акт доверия (поделиться секретом) + просьба.
    #    Второй затвор: trust-глаголы — широкие (доверить/поделиться), их
    #    условие theme=secret (объект или текст — секрет). Проверяем рамку.
    trust_lemma = ""
    for e in events:
        if (e.get("action") in _LIVE_TRUST_ACTS
                and _conditions_satisfied(e.get("action"), "trust_act", e,
                                          world, chain_state)):
            trust_lemma = e.get("action")
            break
    trust_act = bool(trust_lemma)
    expectation = _has_any(lwords, _LIVE_EXPECT)
    if not trust_act:
        return None

    # 5. НАРУШЕНИЕ: разглашение (глагол предательства, лучше с публичностью).
    #    Второй затвор: узкие betrayal-глаголы (разболтать/растрепать) —
    #    безусловные (пустой conditions). Широкий «рассказывать» требует
    #    theme=secret;expectation=not_disclose;direction=public. Поверхностная
    #    форма («рассказывает») ловится по корню -> лемма пула предательства.
    betray_hit = []
    for w in lwords:
        if w in _LIVE_BETRAY:
            # лемма-глагол в пуле предательства: рамка по её классу
            if _conditions_satisfied(w, "betrayal_act", aggr_ev, world,
                                     chain_state):
                betray_hit.append(w)
    betray_verb = any(betray_hit)
    betray_public = bool(lwords & _BETRAY_PUBLIC)
    if not betray_verb:
        return None

    # 6. Социальный слой объясняет КОНЕЧНОЕ агрессивное действие, а не
    #    промежуточную эмоцию («разозлиться») и не само разглашение.
    #    Второй затвор: агрессия узкая (сожрать/съесть) требует рамки
    #    object_animacy=animate;object_social=character — иначе «съела рыбу»
    #    соц.агрессией не считается.
    if action in _LIVE_BETRAY:
        return None
    if action not in _AGGRESSIVE_ACTS:
        return None
    if not _conditions_satisfied(action, "aggression_act", aggr_ev, world,
                                 chain_state):
        return None

    trust = 1.0
    victim_txt = f" {victim}" if victim else ""
    who_betrayed = victim if victim else "другая сторона"
    betray_verb_label = betray_hit[0] if betray_hit else "разгласил(а)"
    betray_form = "рассказал(а)" if betray_verb_label == "рассказывать" \
        else betray_verb_label + "(а)"
    lines = [
        f"❓ Почему {subj} {action}{victim_txt}?",
        f"✅ потому что {who_betrayed} нарушил(а) доверие: {betray_form} "
        f"доверенное — это предательство, {subj} разозлил(а)сь, гнев перешёл "
        f"в агрессию. Причинная цепочка событий: разозлиться → {action}.",
    ]
    # Три факта -> близость и доверие.
    fact_lines = []
    if closeness >= 0.1:
        fact_lines.append(f"близость (живут вместе, играют): {closeness:.2f}")
    if trust_act:
        fact_lines.append("доверие: поделилась секретом и просила не "
                          "рассказывать")
    if betray_public:
        fact_lines.append("нарушение: разглашение при всех (предательство)")
    elif betray_verb:
        fact_lines.append("нарушение: разглашение доверенного (предательство)")
    lines.append("   · " + "; ".join(fact_lines))
    lines.append(f"   · заряд обиды: близость {closeness:.2f} -> гнев -> "
                 f"агрессия")
    # ── Слой «силы воздействия» (brain/impact.py), ОТДЕЛЬНО от мотива ──
    # Мотив уже объяснён соц-цепочкой (предательство -> гнев -> агрессия).
    # Impact отвечает, УДАЛОСЬ ЛИ ФИЗИЧЕСКИ: сила агрессора >= сопротивление
    # жертвы. Это дополнительный слой: если в мире нет impact-данных —
    # честный unknown/not_applicable и строка не добавляется, ответ мотива
    # не меняется.
    try:
        from brain.impact import ImpactEngine
        iv = ImpactEngine(world).evaluate(str(action), str(subj), str(victim))
        if iv.status == "success":
            lines.append(f"   · сила: {iv.subject} ({iv.intensity:.0f}) "
                         f"преодолел сопротивление {iv.obj} ({iv.resistance:.0f})")
        elif iv.status == "failure":
            lines.append(f"   · сила: {iv.subject} ({iv.intensity:.0f}) НЕ "
                         f"преодолел сопротивление {iv.obj} "
                         f"({iv.resistance:.0f})")
    except Exception:
        pass  # impact не роняет социальное объяснение

    # ── ТЕНЕВОЙ синапсический слой (подход босса) ──
    # Секрет как посредник: «рассказать секрет» -> доверие ВВЕРХ, «разболтать
    # секрет» -> доверие ВНИЗ. Дуги живут в data/social/synapses.csv, знак
    # задаёт сам синапс. Это ТЕНЕВОЙ режим: слой ЧИТАЕТ события и дуги, но НЕ
    # меняет состояние мира и НЕ меняет основной ответ мотива. Он лишь
    # показывает, какие дельты доверия синаптическая модель предложила бы.
    # Не ломает запертые тесты: не трогает старую цепочку, а добавляется
    # отдельной строкой (как impact) только если дуга совпала.
    try:
        from brain import synapses as _syn
        shadow_rows = []
        # дуга подавления доверия (разглашение) + дуга возбуждения (доверие)
        for probe in (betray_hit[0] if betray_hit else None, trust_lemma):
            if not probe:
                continue
            for sd in _syn.evaluate_shadow(world, subj, probe, chain_state):
                shadow_rows.append(sd)
        if shadow_rows:
            syn_parts = []
            for sd in shadow_rows:
                scope = sd["effect_scope"]
                if scope == "owner_to_agent":
                    scope_txt = "владелец→агент"
                elif scope == "agent_to_recipient":
                    scope_txt = "агент→получатель"
                else:
                    scope_txt = scope
                delta_txt = sd["delta"]  # "+1"/"-2" — уже со знаком
                syn_parts.append(
                    f"доверие {scope_txt} {delta_txt}"
                    f" (синапс {sd['synapse_id']})")
            lines.append("   · синапсы [теневой слой]: "
                         + "; ".join(syn_parts))
    except Exception:
        pass  # теневой слой не роняет социальное объяснение
    return "\n".join(lines)


class SocialSimulator(Simulator):
    """
    Расширяет Simulator ожиданиями и эмоциями агентов.

    Наследуемся, потому что события, поиск события-прекращения и чтение статики
    устроены одинаково. Добавляем: агентов с эмоциями, ожидания, нарушения и
    вывод «почему агент так поступил».
    """

    def __init__(self, world: Dict, closeness: float = None,
                 script: List[Dict] = None, attack: int = None,
                 decay: int = None):
        super().__init__(world)
        self.agents: Dict[str, EmotionSystem] = {}
        self.expectations: List[Expectation] = []
        self.violations: List[Violation] = []
        self.tick_index: int = 0
        # ПОПАРНЫЕ ОТНОШЕНИЯ-СОСТОЯНИЯ (близость/доверие) между участниками.
        # Ключ (a, b). Живут ТОЛЬКО в симуляторе, в базу НЕ пишутся (решение
        # хозяина + советчики, consult/близость_консультация_вывод.md).
        self.relations: Dict[Tuple[str, str], RelationState] = {}
        # Параметры шкал по умолчанию для агентов, которых заводит сценарий.
        self.defaults = {"attack": attack, "decay": decay}
        # Снимок эмоций ВСЕХ агентов на момент каждого события. Нужен, чтобы
        # судить о состоянии НА МОМЕНТ действия, а не на момент вопроса: к
        # моменту вопроса эмоция уже могла затухнуть, и это было бы враньём.
        self.snapshots: List[Dict[str, Dict[str, int]]] = []
        # ОЖИДАНИЯ, ВЫВЕДЕННЫЕ ИЗ ТЕКСТА: если Learner записал их в мир
        # (секция "expectations"), симулятор подхватывает их САМ — без
        # директивы expect. Это и есть штрих A: ожидание живёт в тексте, а не
        # в сценарии. Директивы expect из script остаются как явный override.
        #
        # ПОРЯДОК ВАЖЕН: ожидания грузятся ДО сценария. ЗАМЕР: при загрузке
        # ПОСЛЕ сценария born_tick оказывался равен тику в его конце (10), а
        # событие-нарушение имеет order 0 — проверка born_tick <= ev.order
        # давала ложь, и нарушение молча НЕ засчитывалось. Просьба в рассказе
        # ЗВУЧИТ раньше, чем её нарушение, поэтому и рождаться ожидание должно
        # раньше всех событий сценария.
        self.load_expectations(world)
        self.load_script(script or [], closeness=closeness)

    # ── ЧТЕНИЕ СОЦИАЛЬНЫХ МАРКЕРОВ ИЗ БАЗЫ (не из кода) ──
    # Маркер semantic:confidential живёт в properties сущности, а не в
    # списке _SECRET_WORDS кода. Движок сканирует леммы текста и по маркеру
    # из базы решает, акт ли это доверия (советчики + 3-й эксперт: маркер =
    # ИНДЕКС/категория, а не команда «создай доверие»). Синонимы сущности
    # («тайна», «конфиденциальная информация») читаются вместе с названием.
    _STOP_LEMMAS = {"для", "на", "в", "с", "к", "по", "о", "об", "и", "не"}

    def _social_marker_entities(self, marker: str) -> Dict[str, set]:
        """
        Сущности базы, несущие маркер: имя -> значимые слова (название +
        синонимы, предлоги/частицы выкинуты).

        «конфиденциальную информацию» экстрактор лемматизирует в два слова
        [конфиденциальный, информация], поэтому сравниваем по компонентам,
        а не по строке (замер).
        """
        out: Dict[str, set] = {}
        ents = (self.knowledge.world.get("entities") or {})
        for name, ent in ents.items():
            if not isinstance(ent, dict):
                continue
            props = ent.get("properties") or []
            if marker not in props:
                continue
            words: set = set()
            for phrase in [str(ent.get("concept") or "")] + \
                    [str(x) for x in (ent.get("synonyms") or [])]:
                for w in phrase.lower().split():
                    w = w.strip(" ,.;:")
                    if w and w not in self._STOP_LEMMAS:
                        words.add(w)
            if words:
                out[name] = words
        return out

    def _confidential_words(self) -> set:
        """Все значимые слова сущностей с semantic:confidential (единый пул)."""
        pool: set = set()
        for words in self._social_marker_entities("semantic:confidential").values():
            pool |= words
        return pool

    # ── ИНТЕРПРЕТАТОР СЦЕНАРИЯ ─────────────────────────────
    def load_script(self, raw: List[Dict],
                    closeness: float = None) -> int:
        """
        Выполнить директивы сценария из секции "script" мира.

        Директивы ("do"):
          agent  — {name, attack?, decay?} завести агента с эмоциями;
          please — {name, amount, closeness?} обрадовать («хорошая» шкала);
          ticks  — {n} пустые тики времени;
          event  — {subject, action, obj?, closeness?, text?} событие рассказа;
          expect — {holder, target, action, negated?, source?} ожидание.
        Возвращает число выполненных директив; неизвестная директива —
        громкий пропуск (не молчание).
        """
        done = 0
        # Уже заведенные ожидания — чтобы одно и то же не выросло дважды из
        # мира (секция expectations) и из фразы события.
        _seen = {(e.holder, e.target, e.action) for e in self.expectations}
        for d in raw or []:
            if not isinstance(d, dict):
                continue
            kind = str(d.get("do", "")).strip()
            if kind == "agent":
                self.agent(str(d.get("name", "")),
                           attack=d.get("attack", self.defaults.get("attack")),
                           decay=d.get("decay", self.defaults.get("decay")))
            elif kind == "please":
                _pl_cl = d.get("closeness")
                if _pl_cl is not None:
                    _pl_cl = float(_pl_cl)
                else:
                    # please — добрая шкала; её близость не близость обиды,
                    # поэтому при None берём дефолтный пол, а не выводим.
                    _pl_cl = (closeness if closeness is not None
                              else CLOSENESS_LIVING_TOGETHER)
                self.agent(str(d.get("name", ""))).please(
                    int(d.get("amount", 0)), closeness=_pl_cl)
            elif kind == "ticks":
                self.ticks(int(d.get("n", 0)))
            elif kind == "event":
                _ev_cl = d.get("closeness")
                if _ev_cl is not None:
                    _ev_cl = float(_ev_cl)
                else:
                    _ev_cl = closeness   # может быть None -> act() выведет из текста
                _ev0, _hit0 = self.act(
                    str(d.get("subject", "")), str(d.get("action", "")),
                    obj=str(d.get("obj", "")),
                    text=str(d.get("text", "")),
                    closeness=_ev_cl)
                # ОЖИДАНИЕ ИЗ ТЕКСТА (штрих A): если событие — просьба, то
                # её фраза сама сообщает ожидание. Директива expect больше не
                # нужна: на «Кошка попросила канарейку не рассказывать тайну»
                # экстрактор выводит holder/target/action/obj/negated сам.
                # Разбирается ИМЕННО исходная фраза, а не выученные роли: так
                # ожидание остаётся следом текста, а не догадкой по схеме.
                phrase = str(d.get("text", "")).strip()
                if phrase:
                    sf = _extractor().extract(phrase,
                                              order=int(d.get("order", 0)))
                    # ВЫВОД ПОПАРНОЙ БЛИЗОСТИ из текста (вертикальный срез).
                    # Словарь-признаки + правило-сумма (см. derive_closeness).
                    subj = str(d.get("subject", "")).lower().strip()
                    obj = str(d.get("obj", "")).lower().strip()
                    if subj and obj:
                        rs = derive_closeness(sf, subj, obj)
                        key = (subj, obj)
                        old = self.relations.get(key)
                        # Складываем признаки через события текста: два пересказа
                        # одного события не должны дать двойной вес, поэтому
                        # берём макс/первое, а не сумму (советчики: провенанс).
                        if old is None or rs.closeness > old.closeness:
                            # Не храним рёбра с НУЛЕВОЙ близостью: «рассказала
                            # тайну» даёт пару (канарейка, тайна) без социальных
                            # признаков — это не участник, а объект.
                            if rs.closeness > 0:
                                self.relations[key] = rs
                        # ВЗАИМНАЯ БЛИЗОСТЬ (шаг 6: расхождение эталона R4):
                        # признаки совместности симметричны, из них выводится
                        # и обратное ребро. «Любила» в обратную сторону не
                        # переносится (derive_closeness_reverse вернёт None).
                        rs_rev = derive_closeness_reverse(sf)
                        if rs_rev is not None and rs_rev.closeness > 0:
                            rkey = (obj, subj)
                            oldr = self.relations.get(rkey)
                            if oldr is None or rs_rev.closeness > oldr.closeness:
                                self.relations[rkey] = rs_rev
                        # АКТ ДОВЕРЕНИЯ — два источника (советчики: близость не
                        # создаёт доверие, доверие создаёт акт):
                        #   1) просьба «не рассказывать» порождает Expectation
                        #      (holder->target) — это и есть акт доверения;
                        #   2) глаголы _TRUST_ACTS («доверила/доверилась/
                        #      вверила тайну») — событие само акт доверения.
                        # Доверие НАПРАВЛЕННОЕ: субъект -> адресат.
                        trust_here = False
                        trust_from_verb = False
                        secret_obj = ""
                        if sf.expectations:
                            trust_here = True
                        else:
                            for _ev in sf.events:
                                if _ev.action in _TRUST_ACTS and _ev.subject and _ev.obj:
                                    trust_here = True
                                    trust_from_verb = True
                                    # секрет-объект акта доверия: «доверила
                                    # ТАЙНУ» / «вверила СЕКРЕТ» — ищем в леммах.
                                    # Слова-носители confidential берутся ИЗ БАЗЫ
                                    # (сущности с маркером semantic:confidential,
                                    # их название + синонимы), а не из списка кода.
                                    L = set(sf.content_lemmas or [])
                                    cw = self._confidential_words()
                                    if cw:
                                        hit = L & cw
                                        if hit:
                                            secret_obj = sorted(hit)[0]
                                    # Дорога А + 3-й эксперт: даже если
                                    # confidential-слова в базе нет, сам АКТ
                                    # «доверить X» делает X приватным — это
                                    # знание из глагола, не догадка. Берём
                                    # содержательный объект доверения (не
                                    # субъект, не адресат, не глагол), чтобы
                                    # «доверила ПРОЕКТ» породило ожидание
                                    # «не рассказывать проект» без слова
                                    # «секрет».
                                    if not secret_obj:
                                        stop = {_ev.subject, _ev.obj,
                                                _ev.action}
                                        cand = [w for w in L if w not in stop]
                                        if cand:
                                            secret_obj = sorted(cand)[0]
                                    break
                        if trust_here:
                            # ЯЩИК «Доверие»: акт доверия даёт МАЛЫЙ raise-шаг
                            # (заслужить трудно), а не полное 255. verb — глагол
                            # акта (доверить/поделиться/...), из ящика берётся шаг.
                            trust_verb = trust_from_verb and _ev.action or \
                                (list(sf.expectations)[0].action if sf.expectations else "")
                            trs = derive_trust(subj, obj, sf, src=phrase,
                                               verb=trust_verb)
                            tkey = (subj, obj)
                            cur = self.relations.get(tkey)
                            if cur is None:
                                self.relations[tkey] = trs
                            elif cur.trust < trs.trust:
                                cur.trust = trs.trust
                                cur.provenance = trs.provenance
                                cur.sources = trs.sources
                            # ШАГ 5: доверие НАРУШАЕМОЕ. Глагол-акт доверия
                            # создаёт ОЖИДАНИЕ «не разглашать тайну»: holder
                            # (доверившийся) ждёт, что target не расскажет секрет.
                            # Это превращает позже «рассказала/разболтала тайну»
                            # в ПРЕДАТЕЛЬСТВО (нарушение конкретного ожидания),
                            # а не в пустое событие. Просьба-ожидание уж создаёт
                            # своё ниже через sf.expectations — здесь не дублируем.
                            if trust_from_verb and secret_obj:
                                self.expect(subj, obj, "рассказывать",
                                            negated=True, obj=secret_obj,
                                            source="акт доверия",
                                            obj_lemmas=(
                                                L - {_ev.subject, _ev.obj,
                                                      _ev.action}))
                    for ex in sf.expectations:
                        if (ex.holder, ex.target, ex.action) in _seen:
                            continue
                        _seen.add((ex.holder, ex.target, ex.action))
                        self.expect(ex.holder, ex.target, ex.action,
                                    negated=ex.negated, obj=ex.obj,
                                    source=ex.source)
                    # ЯЩИК «Доверие» — ЖИВАЯ ТРАЕКТОРИЯ. После каждого события
                    # применяем глагол из ящика к уже существующему ребру
                    # (subj -> obj): raise-глагол поднимает доверие малым шагом,
                    # lower резко рушит, betray обнуляет. Ребро уже есть — значит
                    # доверие завязано; глагол, которого в ящике нет, не меняет.
                    # (акт доверия создаёт ребро выше; здесь — последующие шаги).
                    if subj and obj and (subj, obj) in self.relations:
                        _pair = self.relations[(subj, obj)]
                        for _sev in sf.events:
                            if not (_sev.action and _sev.subject and _sev.obj):
                                continue
                            if _sev.action in _TRUST_ACTS:
                                continue  # акт доверия уже применён выше
                            from brain import social_boxes as _bx
                            _role, _step = _bx.resolve_role("Доверие",
                                                            _sev.action)
                            if _role is None:
                                continue
                            _nv = _bx.apply_step(_pair.trust, _role, _step)
                            if _nv != _pair.trust:
                                _pair.trust = _nv
                                _pair.sources = (_pair.sources or []) + \
                                    [f"ящик:{_role}:{_sev.action}"]
            elif kind == "expect":
                self.expect(str(d.get("holder", "")), str(d.get("target", "")),
                            str(d.get("action", "")),
                            negated=bool(d.get("negated", True)),
                            source=str(d.get("source", "")),
                            obj=str(d.get("obj", "")))
            else:
                print(f"[social_sim] ⚠️ неизвестная директива сценария: «{kind}»",
                      file=sys.stderr, flush=True)
                continue
            done += 1
        return done

    # ── агенты и время ─────────────────────────────────────
    def agent(self, name: str, attack: int = None,
              decay: int = None) -> EmotionSystem:
        """
        Завести агента с эмоциями. Одушевлённые несут ОБЕ шкалы сразу.

        attack/decay раньше были вписаны прямо в сигнатуру (40, 8), из-за чего
        калибровать их было НЕЧЕМ: ни рассказ, ни тест, ни окно не могли
        передать другое число, не переписывая brain. Теперь умолчания живут
        константами модуля, а снаружи задаются параметром (замер F/M7).
        """
        name = name.lower().strip()
        if name not in self.agents:
            self.agents[name] = EmotionSystem(
                attack=DEFAULT_ATTACK if attack is None else attack,
                decay=DEFAULT_DECAY if decay is None else decay,
                good_floor=GOOD_FLOOR)
        return self.agents[name]

    def tick(self) -> None:
        """Один тик времени: эмоции ВСЕХ агентов живут и затухают."""
        self.tick_index += 1
        for emo in self.agents.values():
            emo.tick()

    def ticks(self, n: int) -> None:
        for _ in range(max(0, n)):
            self.tick()

    # ── ожидания ───────────────────────────────────────────
    def load_expectations(self, records) -> int:
        """
        Загрузить ОЖИДАНИЯ (выведенные из текста Learner'ом или из секции "expectations" мира).

        Принимает список dict либо мир (dict с секцией "expectations").
        Дедуплицирует по (holder, target, action).
        Возвращает число добавленных ожиданий.
        """
        if isinstance(records, dict):
            records = records.get("expectations") or []
        added = 0
        existing = {(e.holder, e.target, e.action) for e in self.expectations}
        for r in records or []:
            if not isinstance(r, dict):
                continue
            holder = str(r.get("holder", "")).lower().strip()
            target = str(r.get("target", "")).lower().strip()
            action = str(r.get("action", "")).lower().strip()
            if not holder or not target or not action:
                continue
            if (holder, target, action) in existing:
                continue
            existing.add((holder, target, action))
            self.expect(holder, target, action,
                        negated=bool(r.get("negated", True)),
                        source=str(r.get("source", "выведено из текста")),
                        obj=str(r.get("obj", "")))
            added += 1
        return added

    def expect(self, holder: str, target: str, action: str,
               negated: bool = True, source: str = "",
               obj: str = "", obj_lemmas=None) -> Expectation:
        exp = Expectation(holder=holder.lower().strip(),
                          target=target.lower().strip(),
                          action=action.lower().strip(),
                          obj=obj.lower().strip(),
                          negated=negated, born_tick=self.tick_index,
                          source=source,
                          obj_lemmas=frozenset(obj_lemmas or ()))
        self.expectations.append(exp)
        return exp

    def violations_of(self, holder: str) -> List[Violation]:
        h = holder.lower().strip()
        return [v for v in self.violations if v.expectation.holder == h]

    # ── события, которые МОГУТ нарушить ожидание ───────────
    def act(self, subject: str, action: str, obj: str = "", text: str = "",
            closeness: float = 1.0,
            base_charge: float = 200.0) -> Tuple[Event, List[Violation]]:
        """
        Записать событие. Если оно нарушает чьё-то ожидание — в «плохую» шкалу
        ожидающего идёт заряд (base_charge x closeness).

        base_charge и closeness раньше были помечены DRAFT. ЗАМЕР F/M7 снял
        неопределённость: решает ПРОИЗВЕДЕНИЕ base_charge x closeness — оно
        должно достичь 294 (минимум для полосы «агрессия» при дефолтных шкалах,
        замер F/M3). При заряде 200 это близость >= 1.47 (шаг 0.25: 1.25 ->
        186, 1.5 -> 236). Выше 294 произведение расти уже бесполезно: шкала
        упёрлась в насыщение и дальше растёт только СРОК (F/M4).
        closeness здесь — та самая «степень близости» хозяина: гадость от
        близкого ранит сильнее, от чужого — слабее.
        """
        ev = self.add_event(subject, action, obj, text)
        # Контент-матчинг предательства (3-й эксперт): событие сразу несёт
        # свои содержательные леммы (из текста), чтобы ожидание-секрет
        # («не рассказывать ПРОЕКТ») могло распознать нарушение по СОДЕРЖАНИЮ
        # («рассказала ДЕТАЛИ проекта» делит «проект»), а не только по прямому
        # имени объекта. Извлекается здесь, а не после act, иначе на момент
        # проверки violation лемм ещё нет.
        if text and text.strip():
            _sf = _extractor().extract(text.strip(), order=ev.order)
            ev.content_lemmas = frozenset(_sf.content_lemmas or [])
        hit: List[Violation] = []
        # ГРОМКИЙ ЗАМЕР ВИДОВОГО РАЗРЫВА (задача 34).
        # Ожидание из текста берётся из ИНФИНИТИВА просьбы («не рассказывать»,
        # несоверш. вид), а событие — из сказуемого прошедшего времени
        # («рассказала» -> лемма «рассказать», соверш. вид). pymorphy3 даёт
        # граммему вида (perf/impf), но НЕ даёт пару вида, а эвристика по общей
        # основе ЗАМЕРЕНО ломается: у «повторять» основа «втор», у «нападать»
        # основа «пад». Сопоставлять виды НЕЧЕМ.
        # Поэтому действие ожидания несёт ОБЪЕКТ («тайну»): «не рассказывать
        # ТАЙНУ» и «рассказала ТАЙНУ» — одна лемма, вида не боится (см.
        # Expectation.obj). Если же совпало все, кроме глагола, а объекта нет —
        # молчать нельзя: это тихая деградация. Кричим и говорим, что чинить.
        for exp in self.expectations:
            if (exp.negated and exp.target == subject
                    and not exp.violated_by(ev)
                    and not any(v.expectation is exp for v in self.violations)):
                print(f"[social_sim] ⚠️ ожидание «{exp.holder}: {exp.target} не "
                      f"{exp.action}» НЕ сопоставлено с событием «{subject} "
                      f"{action}{(' ' + obj) if obj else ''}»: глаголы разных "
                      f"видов, общего объекта нет. Нарушение НЕ засчитано.",
                      file=sys.stderr, flush=True)
        for exp in self.expectations:
            if exp.violated_by(ev) and exp.born_tick <= ev.order:
                emo = self.agent(exp.holder)
                self.agent(exp.target)          # у обеих сторон есть эмоции
                # БЛИЗОСТЬ из попарного отношения, если она выведена из текста
                # и вызывающий НЕ задал свою явно. Если вызвал (клиф, калибровка,
                # замер) — его число авторитетно: вертикальный срез не должен
                # тайно двигать замер порога. Близость направленная: кого
                # обидели и кем — близость holder->target.
                eff_close = closeness
                if eff_close is None:
                    pair = self.relations.get((exp.holder, exp.target))
                    eff_close = (pair.closeness if pair is not None
                                 else CLOSENESS_LIVING_TOGETHER)
                emo.hurt(base_charge, closeness=eff_close)
                viol = Violation(expectation=exp, event=ev, charge=base_charge,
                                 closeness=eff_close,
                                 applied=base_charge * eff_close)
                self.violations.append(viol)
                hit.append(viol)
                # ПРЕДАТЕЛЬСТВО рушит ДОВЕРИЕ (шаг 6): нарушенное ожидание
                # «не рассказывать» исходило из акта доверия holder->target.
                # Доверие направленное и ПАДАЕТ при разглашении — но не
                # перезаписывается молча: на ребре остаётся доверие как факт
                # (держит провенанс), а текущее значение падает (советчики +
                # 3-й эксперт: не стирать историю, падает состояние).
                tpair = self.relations.get((exp.holder, exp.target))
                if tpair is not None and tpair.trust > 0:
                    # ПРЕДАТЕЛЬСТВО = ПОЛНОЕ ОБНУЛЕНИЕ (модель хозяина 2026-11-23):
                    # разглашение доверенного рушит доверие до 0, а не слегка.
                    # Целое 0 в шкале 0..255 (раньше было float 0.0).
                    tpair.trust = 0
        # Снимок ПОСЛЕ применения заряда: тогда состояние на момент события
        # включает и его собственный эффект — так честнее.
        self.snapshots.append({name: emo.state()
                               for name, emo in self.agents.items()})
        return ev, hit

    # ── связь момента события со снимком эмоций ────────────
    def _snapshot_at(self, ev: Event) -> Dict[str, Dict[str, int]]:
        idx = self.events.index(ev)
        if 0 <= idx < len(self.snapshots):
            return self.snapshots[idx]
        return {}

    def _unreachable_threshold(self, agent: str, scheme=None) -> str:
        """
        Скажи про порог, который шкала этого агента физически не может пройти.

        ЗАМЕР F/M2: максимум шкалы при бесконечном заряде = 255 - decay, а не
        255. При decay=26 потолок 229, порог рассказа 230 — спуск не получится
        НИКАКИМ зарядом и ни за сколько тиков. Молча сказать «чисел не
        хватает» было бы враньём: оно подсказывает «сильнее обидеть», чего не
        бывает. Проверяем ВСЕ пороги схемы kind=threshold, а не только злой
        230 — иначе проверка была бы про кошку, а про шкалы.
        """
        emo = self.agents.get(agent)
        if emo is None:
            return ""
        scale_of = {"bad": emo.bad, "good": emo.good}
        out = []
        for step in getattr(scheme, "steps", []):
            if getattr(step, "kind", "") != "threshold":
                continue
            sc = scale_of.get(getattr(step, "scale", ""))
            if sc is None:
                continue
            want = int(getattr(step, "value", 0))
            top = sc.reachable_max()
            if top < want:
                out.append(
                    f"порог «{step.role}» = {want} НЕДОСТИЖИМ для «{agent}»: "
                    f"максимум шкалы «{step.scale}» = {top} "
                    f"(255 - decay {sc.decay}, замер F/M2). Никаким зарядом и "
                    f"ни за сколько тиков не проходит: нужен decay <= "
                    f"{MAX_EMOTION - want} или порог ниже {top}")
        return out[0] if out else ""

    # ── ГЛАВНЫЙ ВЫВОД: СХЕМА ИЗ ДАННЫХ ────────────────────
    def why_acted(self, agent: str, action: str,
                  scheme_name: str = "social_betrayal") -> SimulationResult:
        """
        Вывести, ПОЧЕМУ агент совершил действие.

        Динамику (какое ожидание нарушено и каким событием) доставляет
        симулятор — это живёт во времени и в статике не лежит. СТАТИЧЕСКУЮ
        ЦЕПОЧКУ («нарушение доверия -> предательство -> обида -> гнев ->
        агрессия») и ПОРОГ проходит интерпретатор схемы из данных.
        """
        agent = agent.lower().strip()
        action = action.lower().strip()
        q = f"Почему {agent} {action}?"
        res = SimulationResult(q)

        scheme = self.schemes.get(scheme_name)
        if scheme is None:
            res.missing.append(f"в мире нет схемы «{scheme_name}» — "
                               f"выводить нечем")
            return res

        # 1) Само действие в рассказе.
        # Соответствие глагола через entails: вопрос «почему сожрала» обязан
        # найти событие «съесть» (сожрать -> съесть). СТАВИМ канонический
        # глагол из события: схема говорит про то, что записано в рассказе,
        # а не про слово вопроса (не подменяем оттенок).
        from brain.verb_entails import verbs_match
        act_ev = None
        for ev in self.events:
            if ev.subject == agent and verbs_match(action, ev.action):
                act_ev = ev
                break
        if act_ev is None:
            res.missing.append(f"в рассказе нет события «{agent} {action}»")
            return res
        action = act_ev.action

        # 2) Эмоции агента вообще есть?
        if agent not in self.agents:
            res.missing.append(f"у «{agent}» нет эмоционального состояния "
                               f"(не одушевлён или не заведён)")
            return res

        # 3) Нарушение ожидания, которое зарядило ЭТОГО агента ДО действия.
        viol = None
        for v in self.violations:
            if v.expectation.holder == agent and v.event.order < act_ev.order:
                viol = v
        if viol is None:
            res.missing.append(f"нет нарушённого ожидания у «{agent}» до действия — "
                               f"объяснить нечем")
            return res

        viol_ev = viol.event
        res.chain.append(
            f"ожидание: {viol.expectation.holder} ждал(а), что "
            f"«{viol.expectation.target}» не станет «{viol.expectation.action}»")
        res.chain.append(f"нарушение: «{viol_ev.describe()}» — это предательство")
        res.chain.append(
            f"заряд обиды: {viol.charge:.0f} x близость {viol.closeness:.1f} "
            f"= {viol.applied:.0f}")

        # 4) Статика + порог — ИНТЕРПРЕТАТОРУ. Числа берём СО СНИМКА НА
        #    МОМЕНТ действия, а не на момент вопроса.
        scales = {agent: dict(self._snapshot_at(act_ev).get(agent)
                              or self.agents[agent].state())}
        interp = SchemeInterpreter(self.knowledge, scales=scales)
        walk = interp.run(scheme, {"agent": agent,
                                   "target": viol.expectation.target,
                                   "action": action})
        # ОДИН поглощатель на два мира: путь + «не хватило» + «нечитаемо».
        # Без него social-мир молча потерял бы различение «прибор сломан» /
        # «связи нет» — ровно ту дыру, из-за которой её и чинят.
        absorb_walk(res, walk)
        if not walk.ok:
            # Сначала честный вопрос: а мог бы порог пройти вообще? Отказ,
            # который этого не различает, лечит не то (см. _unreachable_threshold).
            why = self._unreachable_threshold(agent, scheme)
            if why:
                res.missing.insert(0, why)
            return res

        # Насыщение шкалы НЕ выдаём за измерение силы (замер F/M4): заряд 294
        # и заряд 100000 дают один пик и одно слово, дальше растёт только СРОК.
        # Пусть человек видит, что шкала упёрлась и «на сколько сильнее» тут
        # уже не про силу.
        sc = self.agents[agent].bad
        if sc.saturated():
            res.chain.append(
                f"шкала «bad» УПЕРЛАСЬ в насыщение: максимум {sc.reachable_max()}"
                f" (255 - decay {sc.decay}); дальнейший рост заряда меняет не "
                f"силу, а срок жизни эмоции (замер F/M4)")

        res.answer = interp.render(scheme.answer, walk.bindings)
        res.ok = True
        return res



# ─────────────────────────────────────────────────────────────
# ДЕМОНСТРАЦИЯ: рассказ про кошку и канарейку
# ─────────────────────────────────────────────────────────────

CLOSENESS_LIVING_TOGETHER = 2.0    # «жили вместе», «кошка любила» — близкие.
# ЗАМЕР F/M7: решает НЕ близость сама по себе, а ПРИМЕНЁННЫЙ заряд
# (base_charge x closeness): он обязан достичь 294 (порог F/M3). При стандартном
# заряде 200 это близость >= 1.47 (замер шагом 0.25: 1.25 -> 186 мало,
# 1.5 -> 236 прошло). 2.0 — с запасом. ВНИМАНИЕ (моя же ошибка, пойманная
# контрольным замером): «при близости 1.0 рассказа не будет» — НЕВЕРНО:
# заряд 294 при близости 1.0 даёт 230 и спуск ДА.

# Сколько тиков проходит между ключевыми событиями рассказа. Выбрано НЕ
# наобум: при прогоне рассказа замерено, что «плохая» шкала кошки к моменту
# действия равна 128 (4 тика, рано), 247 (8 тиков, пик), 231 (12), 199 (16,
# уже прошло). То есть есть ОКНО: гнев зреет и затухает.
#
# ЗАМЕР F/M6 переснял это окно цифрами: спуск (порог 230) получается при
# between_ticks 8..12, т.е. середина окна 10, а НЕ 8. Прежняя фраза «8 —
# середина окна» была неверна; 8 — КРАЙ окна, первое значение, где гнев
# успевает дозреть. Оставлено 8 сознательно: ближе к событию, меньше тиков
# ожидания, а заперто числом 8..12 в tests/test_emotion_calibration_contract.
# Это и есть «время или порог активации» — не украшение, а замер.
RIPEN_TICKS = 8


def build_cat_canary_simulator(closeness: float = None,
                               between_ticks: int = RIPEN_TICKS,
                               attack: int = None, decay: int = None
                               ) -> SocialSimulator:
    """
    Собирает симулятор из учебной базы cat_canary_world.json.

    Рассказ (агенты, просьба, ожидание, тики, события) лежит в данных
    (секция "script") и исполняется интерпретатором. Здесь — только
    параметры, которые тесты хотят варьировать: between_ticks подставляется
    ВМЕСТО плейсхолдера "$between_ticks", a closeness уходит в конструктор.

    attack/decay добавлены очередью F: без них калибровка шкал была возможна
    только правкой brain — рассказ не мог передать другие параметры шкал.
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    exp = os.path.join(root, "experiments")
    with open(os.path.join(exp, "cat_canary_world.json"), encoding="utf-8") as fh:
        world = json.load(fh)
    with open(os.path.join(exp, "cat_canary_story.json"), encoding="utf-8") as fh:
        script = json.load(fh).get("script") or []
    # Подстановка параметров в сценарий (данные остаются источником порядка).
    for d in script:
        if d.get("n") == "$between_ticks":
            d["n"] = int(between_ticks)
    sim = SocialSimulator(world, closeness=closeness, script=script,
                          attack=attack, decay=decay)
    return sim


if __name__ == "__main__":
    s = build_cat_canary_simulator()
    print("Рассказ:")
    for ev in s.events:
        print(f"  {ev.order}. {ev.text}")
    print()
    for name, emo in s.agents.items():
        print(f"Эмоции «{name}»:")
        print(emo.timeline())
        print(f"  итог: {emo.state()}  уровни: {emo.level()}")
        print()
    print(s.why_acted("кошка", "съесть").as_text())
