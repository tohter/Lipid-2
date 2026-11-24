"""
brain/learner.py — Обучение из текста: предложение -> знание в графе.

МЕСТО В АРХИТЕКТУРЕ
  Мозг (Lipid2Brain) решает «что спросить и что ответить». Learner решает
  «что ИЗВЛЕЧЬ из того, что дали, и как это записать, не испортив уже
  известное». Он не знает про IR и Handlers и не ходит в HTTP: все внешние
  способности приходят функциями в конструкторе, поэтому тестируется без
  llama.cpp и без загрузки эмбеддингов.

ТРИ ГЛАВНЫХ ПРАВИЛА ЗАПИСИ (нарушение любого = тихая порча знаний)

  1. НЕ ПЕРЕЗАПИСЫВАТЬ. Существовала сущность с пятью свойствами — после
     обучения должно быть пять + новые, а не «одно, зато свежее». То же к
     иерархии и действиям. LLM выдаёт неполные записи; «обновить всёцело»
     означает деградировать базу при каждом удачном ответе модели.

  2. НЕ ВЫДУМЫВАТЬ СУЩНОСТЬ. Если слова нет в мире и Учитель молчит, узел
     всё равно участвует в связях («кошка сидит на подоконнике» — подоконник
     нужен в графе как вершина). Но в entities он не появляется: сущность без
     иерархии — это ложное «мы про неё знаем». Такие слова уходят в
     unknown_words с доказательством и счётчиком.

  3. ПОМНИТЬ ПРОИСХОЖДЕНИЕ. У каждого факта: источник, цитата, уверенность,
     число подтверждений. Знание из одного рассказа и онтология из Вики
     выглядят в графе одинаково — и через месяц нельзя отличить факт от
     правдоподобной выдумки локалки, а именно это решает, можно ли на знание
     опираться.

УВЕРЕННОСТЬ -> ВЕС СИНАПСА
  Граф оперирует весами 0..255, экстрактор — вероятностями 0..1. Это НЕ
  одно и то же, и переводить их молча нельзя: правдоподобная догадка из
  омонима не должна иметь вес проверенного факта.
      CAN_DO/HAS_PROPERTY:  90 + 130*conf   (уверенное — до 220)
      прочие отношения:     60 + 100*conf   (обстоятельства слабее по жизни)
      отрицание:            вес делится на 3 — «не боится» описывает отсутствие
  Повторное свидетельство adds support и слегка поднимает вес: два независимых
  предложения — уже не случайность.
"""
from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

if __package__ in (None, ""):        # прямой запуск: python brain/learner.py
    import os as _os, sys as _sys
    _sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

from core.extract import Fact, SimpleExtractor
from core.logchannel import status as _status
from core.morph import Morph
from core.records import (add_witness, lineage_of, record_weight,
                          merge_entity, merge_observation,
                          merge_unknown_entry, observation_weight,
                          stamp_ground)
from core.storage import NodeType, RelationType

# Ядро само себя языком не снабжает (C_core_reaches_lang = 0 вечен). Ученик —
# тот самый слой, который имеет право. Служба ставится ОДИН РАЗ НА ПРОЦЕСС, а
# не передаётся аргументом в merge_entity: у records свободные функции, и их
# зовут 17 мест (замер AST) — аргумент означал бы 17 мест, где можно забыть,
# и ровно такой дефект уже ловили мутантом в A2.1 (мозг мог не передать
# резолвер, и весь набор был зелёный). Забыть здесь тоже можно — это ловит
# tests/test_lemma_service_contract.py по каждому производственному входу.
from lang.ru.lemma import install as _install_lemma_service

_install_lemma_service()

try:
    from core.actions import profile_of
except Exception as _exc:                            # pragma: no cover
    # Без справочника глагол всё равно закрепится узлом ACTION, но БЕЗ профиля
    # K/M/S. Оставлять это НЕВидимым нельзя: предиктивный цикл перестанет
    # отличать одно действие от другого, а выглядит это как обычная работа.
    print(f"[learner] ⚠️ core.actions недоступен ({_exc}) — глаголы пишутся "
          "БЕЗ профиля K/M/S, предиктивный цикл их не различает",
          file=sys.stderr, flush=True)

    def profile_of(verb):
        return None

# Имя отношения в тексте -> enum. Обратная таблица для чтений из файла.
REL: Dict[str, RelationType] = {r.name: r for r in RelationType}
# Имя отношения экстрактора -> enum графа. Совесть требует НЕ сваливать всё
# в HAS_PROPERTY/CAUSES: «кошка боится грозы» и «кошка пушистая» — разные
# утверждения, и, сведя их к одному типу, мы навсегда потеряем различие
# «действие/объект» vs «свойство».
#
# ЗДЕСЬ БОЛЬШЕ НЕТ REL_ALIAS. Раньше стояло {"IS_ROLE": "IS_A"} и комментарий
# утверждал, что «IS_ROLE == IS_A по смыслу — это единственное допустимое
# слияние». Это НЕВЕРНО, и цена слияния ЗАМЕРЕНА (01.11, хозяин разрешил
# развести):
#   «Вася — инженер.»      -> вася IS_A инженер
#   «Инженер — это профессия.» -> инженер IS_A профессия
#   IS_A транзитивен: brain/simulator.py::_agents_of идёт по is_a() снизу
#   вверх, core/schemes.py::_matches — через _neighbors(..., "IS_A",
#   "transitive"); поэтому вывод даёт
#   цепочку вася -> инженер -> профессия, то есть «Вася ЯВЛЯЕТСЯ профессией».
#   Роль перестала быть ролью и уехала в категориальное наследование.
# Различие в том, что IS_A ТРАНЗИТИВЕН, а IS_ROLE — нет. Слияние двух имён
# делает ребро транзитивным молча: читающий код не узнал бы об этом без
# истории порождения ребра. Запрет на такую транзитивность заперт замком
# tests/test_role_category_contract.py.
#
# ОБРАТНОГО ПУТИ У СЛИЯНИЯ НЕТ: из наблюдения «вася|IS_A|инженер» уже нельзя
# восстановить, была ли это роль или порода. Именно необратимость (а не
# красота имён) здесь решающая.

# Тип узла по роли слова в предложении.
ROLE_TO_NODETYPE = {"subject": NodeType.ENTITY, "property": NodeType.PROPERTY,
                    "action": NodeType.ACTION}

# Два разных состояния «не знаю» (см. цикл обучения ниже): молча смешивать их
# нельзя — «спросили и не нашли» трогать больше не надо, «не спрашивали» надо
# спросить при первой возможности.
ASKED_EMPTY = "asked_empty"
NOT_ASKED = "not_asked"

#
# Сколько причин отказа разбора печатается в текстовом отчёте. Ограничение
# нужно: 84 фразы дают десятки строк, и журнал превращается в нечитаемую
# простыню. НО число скрытых заметок печатается ВСЕГДА — см. as_text и урок
# п.21: срез без числа неотличим от «больше ничего и не было».
#
PARSE_NOTE_LIMIT = 8
# Глагол, профиля которого нет в справочнике. Это НЕ ask_empty: «не нашли
# онтологию действия» было бы враньём — мы её и не искали, потому что
# Википедия и LLM описывают СУЩНОСТИ. Слово помечено как ЖДУЩЕЕ профиля: оно
# стоит в графе узлом ACTION, его связи работают, а K/M/S придут с замером.
ACTION_NO_PROFILE = "action_no_profile"


class TeacherUnavailable(RuntimeError):
    """
    Учитель НЕ ОТВЕТИЛ по causes вне его компетенции: канал выключен, сервер
    лёг, ответ обрезан по токенам, парсер упал.

    Существо — в том, что вызывающий обязан ОТЛИЧИТЬ это от честного «не знаю».
    «Не нашли» => asked_empty, слово больше не спрашиваем (экономия минут на
    запрос). «Не спросили» => not_asked, слово ОБЯЗАНО вернуться в очередь.
    Смешать их — значит либо молча сжигать часы на повторные запросы, либо
    НАВСЕГДА снять слово с изучения. Замерено в обоих направлениях.
    """


class TeacherDisabled(TeacherUnavailable):
    """
    Учителя СПРОСИТЬ БЫЛО НЕЛЬЗЯ: канал выключен пользователем или исчерпан
    лимит обращений урока.

    Выделиться отдельным типом нужно потому, что исход у этих случаев РАЗНЫЙ:
    при выключенном канале мы не имели права вообще записывать слово в
    unknown_words, а при исчерпанном лимите — имели и должны. Первое — наш
    собственный отказ, второе — обычная экономия бюджета урока.
    """


def _mark_unknown(rep: "LearningReport", lemma: str) -> None:
    """Одно место для счёта «осталось неизвестным»: поле unknown означает
    именно ИТОГ урока, а не «слово было незнакомым». Раньше в него попадали и
    выученные слова, поэтому отчёт говорил «неизвестных 1» про слово, которое
    только что выучил, и «распознано 0%» — про успешно пройденный урок."""
    rep.unknown_words += 1
    if lemma not in rep.unknown:
        rep.unknown.append(lemma)


@dataclass
class LearningReport:
    """Измеримый итог одного сеанса обучения. Цифры — не косметика: без них
    невозможно сказать, стало ли системе лучше после правки правил."""
    text_len: int = 0
    sentences: int = 0
    content_words: int = 0
    known_words: int = 0
    unknown_words: int = 0
    teacher_calls: int = 0
    teacher_success: int = 0
    facts: int = 0
    entities_created: int = 0
    entities_updated: int = 0
    observations_new: int = 0
    observations_seen: int = 0
    events_new: int = 0
    expectations_new: int = 0
    # Варианты имён, выведенные из текста («бегемот, или гиппопотам»).
    # Отдельно от entities_created: здесь НОВАЯ сущность как раз НЕ
    # появляется, а появляется второе имя у уже существующей.
    aliases_new: int = 0
    # Сколько раз вариант имени реально дописан в поле "aliases"
    # существующей сущности. Отдельно от aliases_new: пара могла быть
    # выведена, но сущности под неё в этом уроке ещё нет.
    aliases_written: int = 0
    # Сколько записей участников действий переписано с варианта имени на
    # канон. Без этой ссылки «гиппопотам» остался бы в списке участников
    # действия, которого во Вселенной нет (сущность называется «бегемот»),
    # и это выглядит как заполненное поле, а не как битая ссылка.
    aliases_canonicalized: int = 0
    skipped: int = 0
    low_confidence: int = 0
    new_concepts: List[str] = field(default_factory=list)
    learned_concepts: List[str] = field(default_factory=list)
    unknown: List[str] = field(default_factory=list)
    # Глаголы урока, закреплённые узлами ACTION. Отдельно от learned_concepts:
    # глагол учится ДРУГИМ способом (отношение + профиль), и сваливать его в
    # общий список — значит позже снова перепутать его с сущностью.
    learned_actions: List[str] = field(default_factory=list)
    # Снятые со слова диагнозы asked_empty, выставленные НЕУМЕСТНЫМ вопросом
    # (искали сущность там, где действие). Удаление из unknown_words обязано
    # пережить слияние с чужим снимком — иначе неверный диагноз возвращается.
    retracted_unknown: List[str] = field(default_factory=list)
    # Сколько слов ПРИШЛО незнакомыми (в т.ч. те, что удалось выучить). Нужно
    # вместе с unknown_words, иначе «распознано 0 из 1» рядом с «неизвестных 0»
    # выглядит как вранье отчёта, а не как «не знал — выучил».
    seen_unknown_words: int = 0
    # Слова, оставленные неизвестными БЕЗ вопроса Учителю: канал был выключен
    # или исчерпан лимит. Это НЕ «мы не нашли» — это «мы не искали», и их надо
    # выучить позже. Терять это различие = терять слова навсегда.
    not_asked: List[str] = field(default_factory=list)
    # ОБРАЩЕНИЯ К КАЖДОМУ КАНАЛУ, проставляет мозг (Lipid2Brain). Без них
    # «выучено через Учителя» нельзя доказать: одно и то же число teacher_calls
    # получается и когда молчала Википедия, и когда не просыпалась Gemma, и
    # когда слово записал пользователь.
    channel_calls: Dict[str, int] = field(default_factory=dict)
    channel_found: Dict[str, int] = field(default_factory=dict)
    # БЮДЖЕТ обращений к Учителю на урок (п.21). Хранится СЧЁТЧИКОМ, а не
    # только текстом причины: без него «осталось 8 неспрошенных» неотличимо от
    # «на 8 слов не нашлось знания» — у этих двух исходов РАЗНОЕ лечение
    # (новое предложение против «Ищи дальше в этих словах»). ЗАМЕРЕНО: при
    # лимите 3 на уроке из 12 незнакомых слов отчёт говорил
    # «обращений к Учителю: 3» и перечислял слова без единого числа о лимите.
    teacher_budget: int = 0
    # Сколько слов остались НЕспрошенными ИМЕННО из-за лимита (а не из-за
    # выключенного канала). Отдельно от not_asked: там все причины вперемешку.
    blocked_by_limit: int = 0
    # Метрики предиктивного цикла на том же тексте (core/cortex.py). ПУСТО,
    # если цикл выключен. Держится отдельно от узнавания: «узнал слово» и
    # «угадал следующее слово» — РАЗНЫЕ утверждения, и в одну цифру их сводить
    # нельзя (замер: мягкая мера давала 59.6% там, где строго 0%).
    experience: Dict[str, Any] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)
    #
    # ЗАМЕТКИ РАЗБОРА (очередь, пункт B). Отдельный список, а НЕ часть notes,
    # и это разделение — контракт, запертый тестом. Две причины:
    #  1) ВЫТЕСНЕНИЕ. notes режется [:6]; до этого пункта там жили только
    #     причины по Учителю. Насыпать сверху причины разбора — значит на
    #     длинном уроке молча убрать «Учитель НЕ СПРАШИВАЛСЯ», то есть
    #     потерять ровно то, ради чего п.21 и лечили.
    #  2) РАЗНОЕ ЛЕЧЕНИЕ. «Учителя не спросили» чинится включением канала или
    #     повышением лимита; «придаточное без личного глагола» чинится
    #     правилом в core/extract.py. Свалить в один список — вернуть путаницу
    #     «не нашли» против «не спрашивали».
    # ЗАМЕРЕНО (26.10, золотой корпус, 84 фразы): sf.notes = 17, до отчёта
    # доходило 0; 13 фраз (15,5 %) теряли причину молча.
    parse_notes: List[str] = field(default_factory=list)
    # Сколько заметок разбора НЕ показано в as_text (см. PARSE_NOTE_LIMIT).
    # Хранится ЧИСЛОМ, а не «молча дорезано»: урок п.21 — срез без числа
    # неотличим от «больше ничего и не было».
    parse_notes_hidden: int = 0
    # Фразы, по которым экстрактор НЕ выдал ни фактов, ни событий. Это и есть
    # «потеряно молча»: до этого пункта такая фраза выглядела как «в тексте
    # нечего было брать», а не как «разбор отказал».
    sentences_silent: int = 0
    quality: Dict[str, bool] = field(default_factory=dict)

    @property
    def not_asked_words(self) -> int:
        return len(self.not_asked)

    def as_text(self) -> str:
        acc = (self.known_words / self.content_words) if self.content_words else 0.0
        lines = [
            "📚 Обучение из текста",
            f"  предложений: {self.sentences}   значимых слов: {self.content_words}"
            f"   распознано: {self.known_words} ({acc:.0%})   незнакомых: {self.seen_unknown_words}   выучено сейчас: {len(self.learned_concepts) + len(self.learned_actions)}",
            f"  фактов извлечено: {self.facts}   новых наблюдений: {self.observations_new}"
            f"   подтверждено существующих: {self.observations_seen}"
            f"   событий рассказа: {self.events_new}",
            f"   ожиданий из текста: {self.expectations_new}",
            f"   вариантов имён из текста: {self.aliases_new}",
            f"  сущностей создано: {self.entities_created}   дополнено: {self.entities_updated}",
            f"  обращений к Учителю: {self.teacher_calls}"
            + (f" из бюджета {self.teacher_budget}" if self.teacher_budget
               else "")
            + f"   успешно: {self.teacher_success}   пропущено фактов: {self.skipped}"
            f"   низкоуверенных: {self.low_confidence}",
        ]
        if self.channel_calls:
            # Раздельно по каналам: «успешно: 2» не говорит, КТО дал знание.
            names = {"llm": "локалка", "wiki": "Вики", "user": "ты"}
            lines.append("  каналы: " + "   ".join(
                f"{names.get(k, k)} {self.channel_found.get(k, 0)}/{v}"
                for k, v in self.channel_calls.items()))
        if self.learned_concepts:
            lines.append("  выучено: " + ", ".join(self.learned_concepts[:12]))
        if self.learned_actions:
            lines.append("  действия (ACTION): " + ", ".join(self.learned_actions[:12]))
        if self.new_concepts:
            # Не дубль learned_concepts: learned_concepts — слова, которых не было
            # в лексиконе; new_concepts — сущности, созданные ИМЕННО из этого
            # источника. Разница видна на переучивании: слово уже знакомо, а
            # сущность появилась новая (или наоборот).
            lines.append("  сущностей из этого источника: "
                         + ", ".join(self.new_concepts[:12]))
        if self.unknown:
            lines.append("  осталось неизвестным: " + ", ".join(self.unknown[:12]))
        # П.21: слова, до которых не дошёл не ОЧЕРЕДЬ, а БЮДЖЕТ. Причина по
        # каждому слову и раньше писалась в notes, но notes режутся [:6], а
        # not_asked — [:8], и на уроке из 12 слов сводки не было ни в одной
        # строке: «не спрашивали: 8 — джойстик, дыня, кактус, манго, полка,
        # сейф, финик, флюгер» читается как «знания нет», а не как «вышел
        # лимит 3, а слов было 8». Число обязано быть в самой строке итога.
        if self.blocked_by_limit:
            lines.append(
                f"  ⤳ БЮДЖЕТ Учителя исчерпан: обращений "
                f"{self.teacher_calls} из {self.teacher_budget}, без вопроса "
                f"осталось {self.blocked_by_limit} слов(а)"
                + (f": {', '.join(self.not_asked)}" if self.not_asked else "")
                + " — это НЕ «не нашли»; слова вернутся в следующий урок")
        lines.append(f"  из них НЕ спрашивали: {self.not_asked_words}"
                     + (f" — {', '.join(self.not_asked[:8])}" if self.not_asked else ""))
        exp = self.experience or {}
        if exp.get("disabled"):
            lines.append("  предиктивный цикл: ВЫКЛЮЧЕН (чисел предсказаний нет)")
        elif exp:
            # Покрытие обязательно рядом с точностью: «0 ошибок» при покрытии 0%
            # означает «опыта ещё нет», а не «ни разу не ошиблись».
            lines.append(
                f"  предсказание: тиков {exp.get('ticks', 0)}"
                f"   угадано продолжений: {exp.get('hits', 0)}"
                f"   ошибок: {exp.get('misses', 0)}"
                f"   без ожидания: {exp.get('no_expectation', 0)}"
                f"   точность: {exp.get('accuracy_strict', 0.0):.0%}"
                f"   покрытие: {exp.get('coverage', 0.0):.0%}")
            lines.append(
                f"  переходов накоплено: {exp.get('transitions', 0)}"
                f"   близко по битам, но НЕ то слово: {exp.get('soft_overlap_hits', 0)}"
                f"   новых: {exp.get('new_transitions', 0)}")
        if self.sentences_silent:
            # ЧИСЛО В СТРОКЕ ИТОГА, а не только в списке заметок: урок п.21
            # показал, что спрятанное в notes не читают. «0 фактов» и «0 фактов,
            # потому что разбор отказал в 3 фразах из 5» — РАЗНЫЕ отчёты, и
            # первый читается как «нечего было брать».
            lines.append(f"  фраз БЕЗ единой связи: {self.sentences_silent} из "
                         f"{self.sentences} — это НЕ «в тексте нечего было "
                         f"брать»: разбор отказал")
        for n in self.notes[:6]:
            lines.append("  ! " + n)
        # Причины отказа разбора (пункт B). Отдельной полосой и СО СВОИМ
        # ЧИСЛОМ скрытого: «! причина» без «ещё N» — то же молчание, что
        # лечили в п.21, только переехавшее в другое поле.
        if self.parse_notes:
            lines.append(f"  разбор предупредил ({len(self.parse_notes)}):")
            for n in self.parse_notes[:PARSE_NOTE_LIMIT]:
                lines.append("    ! " + n)
            hidden = len(self.parse_notes) - PARSE_NOTE_LIMIT
            if hidden > 0:
                lines.append(f"    ! ещё {hidden} — см. LearningReport.parse_notes")
        return "\n".join(lines)


class Learner:
    """
    Обучение из простых текстов. Зависимости — только функции, переданные
    в конструктор (см. выше «место в архитектуре»).

        load_world() -> dict          чтение Вселенной
        save_world(dict) -> None      запись Вселенной
        core                            GraphMemory (может быть None)
        known_forms(word) -> lemma|None морфологическое/семантическое ядро форм
        teacher(lemma) -> entity|None   канал знания (LLM/Wiki), может быть None
    """

    def __init__(self, load_world: Callable[[], dict],
                 save_world: Callable[[dict], None],
                 core=None,
                 known_forms: Optional[Callable[[str], Optional[str]]] = None,
                 teacher: Optional[Callable[[str], Optional[dict]]] = None,
                 extractor: Optional[SimpleExtractor] = None,
                 max_teacher_calls: int = 3,
                 min_confidence: float = 0.30):
        self.load_world = load_world
        self.save_world = save_world
        self.core = core
        self.known_forms = known_forms
        self.teacher = teacher
        self.extractor = extractor or SimpleExtractor()
        self.max_teacher_calls = max_teacher_calls
        # Факты ниже этого порога не пишутся в вес: правдоподобная догадка на
        # омониме не должна становиться памятью. Они считаются и отчётливы.
        self.min_confidence = min_confidence

    # ── ПУБЛИЧНЫЙ ВХОД ─────────────────────────────────────

    def learn_from_text(self, text: str, source: str = "text",
                        allow_teacher: bool = True,
                        document: str = "") -> LearningReport:
        # Оригинал текста сохраняется: ниже text может быть перезаписан
        # заметкой учителя/резолвера, а для каста нужен ИМЕННО рассказ.
        story_text = text
        rep = LearningReport(text_len=len(text or ""),
                             quality={"morph": Morph.available,
                                      "teacher": self.teacher is not None})
        # Бюджет пишется В ОТЧЁТ, а не остаётся внутри Learner: пользователь
        # обязан видеть «3 из 3», а не вычитать лимит из текста причины (п.21).
        rep.teacher_budget = self.max_teacher_calls
        if not text or not text.strip():
            rep.notes.append("пустой текст")
            return rep
        if not Morph.available:
            rep.notes.append("pymorphy3 недоступен: разбор на эвристике, "
                             "часть фактов будет потеряна")
            _status("⚠️ морфология деградировала на эвристику (нет pymorphy3)")

        world = self.load_world()
        entities = world.setdefault("entities", {})
        observations = world.setdefault("observations", {})
        unknowns = world.setdefault("unknown_words", {})

        # Омонимия снимается в том числе известным: «стоит» = 0.33 стоить /
        # 0.33 стоять, но если ядро знает «стоять», выбор однозначен.
        self.extractor.set_known(set(entities.keys()))

        sentences = self.extractor.extract_text(text)
        rep.sentences = len(sentences)

        # ЗАМЕТКИ РАЗБОРА ДОХОДЯТ ДО ОТЧЁТА (очередь, пункт B).
        #
        # Почему это стояло здесь, а не в _record_facts: заметка относится ко
        # ВСЕМУ разбору предложения, а не к одной связи, и часть заметок
        # рождается раньше, чем learner вообще начинает что-либо записывать
        # («нет ни подлежащего» — это приговор всему предложению).
        #
        # Что было (замер 26.10 по золотому корпусу, 84 фразы): sf.notes = 17,
        # до отчёта доходило 0, 13 фраз (15,5 %) теряли причину МОЛЧА. Отчёт
        # говорил «фактов извлечено: 0» — и «разбор отказал» было неотличимо от
        # «в тексте нечего было брать». Тот же класс дефекта, что E4 (сон убивал
        # переходы без единой строки) и G-остаток (заметки не доходили до окна).
        #
        # ЛОГИКУ ЭКСТРАКТОРА ЭТО НЕ МЕНЯЕТ: только переносим текст, который
        # экстрактор уже писал, в место, где его видно.
        for sf in sentences:
            for n in sf.notes:
                # Дедупликация обязательна: одно предложение даёт несколько
                # заметок, а один и тот же текст мог встретиться в уроке дважды
                # — раздувать отчёт дублями нельзя.
                if n not in rep.parse_notes:
                    rep.parse_notes.append(n)
            # «Молчаливая» фраза = ни фактов, НИ событий. Судить по одному
            # sf.facts было бы враньём: фраза, давшая событие EventRecord,
            # попала бы в молчаливые (у SentenceFacts events — отдельный
            # список, core/extract.py).
            if not sf.facts and not getattr(sf, "events", []):
                rep.sentences_silent += 1
        rep.parse_notes_hidden = max(0, len(rep.parse_notes) - PARSE_NOTE_LIMIT)
        if rep.parse_notes:
            _status(f"разбор предупредил: {len(rep.parse_notes)} причин "
                    f"(скрыто срезом: {rep.parse_notes_hidden})")
        if rep.sentences_silent:
            _status(f"фраз без единой связи: {rep.sentences_silent} из "
                    f"{rep.sentences}")

        # ВАРИАНТЫ ИМЁН применяются ДО резолвера, а не после. Порядок здесь
        # важнее содержания: вариант имени («гиппопотам») встречается в тексте
        # раньше, чем мы успеем его осмыслить. Резолвер, построенный без
        # алиасов, отдаёт «неизвестное слово» -> Учитель -> ВТОРАЯ сущность с
        # отдельным набором связей. Разлепить их потом можно только руками,
        # поэтому карта вариант->канон строится первой.
        alias_map = self._record_aliases(sentences, entities, observations,
                                         source, rep, document)
        if rep.aliases_new:
            _status(f"вариантов имён добавлено: {rep.aliases_new} "
                    f"(всего известно {len(alias_map)})")

        # Слово -> каноническое имя сущности. Строится ОДИН раз на сеанс:
        # поиск по форме — самая дорогая операция (эмбеддинги).
        resolve = self._make_resolver(entities, alias_map)
        _status(f"разобрал текст: {rep.sentences} предложений, "
                f"{sum(len(sf.facts) for sf in sentences)} возможных фактов")

        # 1) словарь: кого мы знаем, кого нет
        vocab: Dict[str, dict] = {}
        # Глаголы — вне этой охоты. см. SentenceFacts.action_lemmas.
        verbs: Dict[str, str] = {}
        for sf in sentences:
            for lemma in sf.action_lemmas:
                verbs.setdefault(lemma, sf)
            for lemma in sf.content_lemmas:
                vocab.setdefault(lemma, {"node": self._role_of_lemma(sf, lemma),
                                         "evidence": sf.sentence})
        rep.content_words = len(set(vocab) | set(verbs))

        for lemma in sorted(verbs):
            sf = verbs[lemma]
            if resolve(lemma):
                # Глагол уже стоит в графе — он НЕ незнакомец, иначе процент
                # распознавания падал бы просто из-за глаголов в тексте.
                rep.known_words += 1
            # Снимаем с очереди «неизвестных сущностей», если слово попало туда
            # на УРОКАХ ДО появления глагольного пути.
            if lemma in unknowns and unknowns[lemma].get("status") == ASKED_EMPTY:
                # Прежний диагноз выставлен НЕУМЕСТНЫМ вопросом (искали
                # сущность там, где действие). Силы он не имеет.
                _status(f"«{lemma}»: снимаю прежний asked_empty — это глагол, "
                        "он изучается как действие, а не как сущность")
                del unknowns[lemma]
                rep.retracted_unknown.append(lemma)
            self._store_action(entities, sf, lemma, source, rep, observations,
                               document)
            if not resolve(lemma):
                # Глагол пришёл незнакомым и закреплен узлом ACTION: он ВЫУЧЕН,
                # но СПОСОБ другой, поэтому учитывается в своей строке отчёта.
                rep.seen_unknown_words += 1
            unknowns.pop(lemma, None)

        for lemma, info in sorted(vocab.items()):
            if lemma in verbs:
                # ГЛАГОЛ НЕ УЧАСТВУЕТ в охоте на «сущность с иерархией».
                # Глагол — не «ещё одна сущность», а отношение: узел ACTION со
                # связями CAN_DO / OBJECT_OF. Гнать его через Википедию или
                # «онтологический разбор» — категориальная ошибка: статью-
                # онтологию на глагол Википедия не даёт, слово получало
                # asked_empty и БОЛЬШЕ не спрашивалось. ЗАМЕРЕНО на
                # «Гладкий шар катится по столу»: «катиться» гонялось в сеть.
                continue
            canon = resolve(lemma)
            if canon:
                rep.known_words += 1
                info["canon"] = canon
                continue
            _status(f"изучаю слово «{lemma}»")
            unknowns_seen = unknowns.get(lemma)
            if unknowns_seen and unknowns_seen.get("status") == ASKED_EMPTY:
                # Спрашивали и ничего не нашли — повторно НЕ гоним Учителя:
                # ответ LLM стоит секунды-минуты, и без этого правила каждое
                # упоминание слова платит за поиск заново.
                unknowns_seen["count"] = int(unknowns_seen.get("count", 1)) + 1
                unknowns_seen["last_seen"] = int(time.time())
                _mark_unknown(rep, lemma)
                info["canon"] = None
                continue
            entity = None
            # Чем КОНЧИЛСЯ вопрос, а не намерение его задать. От этого зависит
            # статус слова — см. TeacherUnavailable.
            outcome, why = "not_asked", "Учитель не подключён"
            if allow_teacher and self.teacher is not None:
                if rep.teacher_calls < self.max_teacher_calls:
                    _status(f"ищу значение «{lemma}» у Учителя "
                            f"({rep.teacher_calls + 1}/{self.max_teacher_calls})")
                    try:
                        entity = self.teacher(lemma)
                        rep.teacher_calls += 1
                        outcome = "empty" if not entity else "ok"
                    except TeacherDisabled as exc:
                        # СПРОСИТЬ БЫЛО НЕЛЬЗЯ (канал выключен). Обращение НЕ
                        # засчитывается: бюджета урока не тратили, а иначе
                        # выключенный канал съедал лимит и остальные слова
                        # оставались вообще без попытки.
                        outcome, why = "disabled", str(exc)
                    except TeacherUnavailable as exc:
                        # Обратились и получили отказ (сервер лёг, ответ
                        # обрезан). Время потрачено — в бюджет идёт.
                        rep.teacher_calls += 1
                        outcome, why = "broken", str(exc)
                    except Exception as exc:
                        rep.teacher_calls += 1
                        outcome, why = "broken", f"{type(exc).__name__}: {exc}"
                else:
                    outcome, why = "limit", (
                        f"лимит обращений к Учителя ({self.max_teacher_calls}) "
                        f"исчерпан")
            asked = (outcome == "ok") or (outcome == "empty")
            # ДЫРА 5 (ПРОБЕЛ УЧИТЕЛЯ): определение — полноценное содержимое
            # записи. Запись с одним definition («Невестка — жена сына»)
            # раньше отбрасывалась как degenerate: hierarchy/properties пусты,
            # а definition не учитывался. Непустое определение = знание.
            usable = bool(entity) and bool(entity.get("hierarchy")
                                        or entity.get("properties")
                                        or entity.get("definition"))
            if outcome == "ok" and not usable:
                # Ответ ПРИШЕЛ, но в нём нет ни категории, ни свойств: брать
                # нечего. Это НЕ сбой канала и НЕ «молчание» — Учитель ответил
                # пустой структурой, и называть это падением нельзя.
                outcome = "degenerate"
            if outcome != "ok":
                # Формулировка обязана СООТВЕТСТВОВАТЬ причине. «Учитель упал»
                # про выключенный канал — то же враньё в журнале, что и
                # «не нашли» про невыполненный вопрос.
                text = {
                    "empty": f"«{lemma}»: Учитель ответил «не знаю» — спрашивать "
                             f"повторно не будем",
                    "degenerate": f"«{lemma}»: ответ Учителя ПУСТ по составу "
                                  f"(ни категории, ни свойств, ни определения) — "
                                  f"спрашивать повторно не будем",
                    "disabled": f"«{lemma}»: Учитель НЕ СПРАШИВАЛСЯ — {why}; "
                                f"слово оставлено КАК НЕСПРОШЕННОЕ",
                    "broken": f"учитель по «{lemma}» НЕ ОТВЕТИЛ: {why}; "
                              f"слово оставлено КАК НЕСПРОШЕННОЕ",
                    "limit": f"«{lemma}»: {why} — слово оставлено "
                             f"КАК НЕСПРОШЕННОЕ, его ещё предстоит выучить",
                    "not_asked": f"«{lemma}»: {why} — слово НЕ изучалось"}[outcome]
                if text not in rep.notes:
                    rep.notes.append(text)
            if usable:
                rep.teacher_success += 1
                _status(f"«{lemma}» получено: {(entity.get('hierarchy') or ['?'])[0]}, "
                        f"свойств {len(entity.get('properties') or [])}")
                self._store_entity(entities, lemma, entity, source,
                                   info["evidence"], rep, observations, document)
                info["canon"] = lemma
                self._mark_learned(rep, lemma)
                rep.seen_unknown_words += 1
                # Выучили — значит слово больше НЕ неизвестное. Оставлять его
                # в unknown_words нельзя: файл начинает утверждать про одно и то
                # же слово «не знаю» и «вот что оно такое», а GUI показывает обе
                # счётчика рядом («сущностей N · неизвестных M») и выглядит
                # сломанным. ЗАМЕРЕНО: после «Пчела опыляет цветок на лугу»
                # пчела и цветок остались в обоих списках.
                if lemma in unknowns:
                    del unknowns[lemma]
            else:
                # Сущность НЕ создаём (правило 2), но слово помним.
                # СТАТУС пишется, потому что два случая выглядят одинаково, а
                # обращаться с ними надо по-разному:
                #   ASKED_EMPTY — СПРОСИЛИ честным вопросом, ответа нет:
                #                 больше не спрашиваем (экономия минут на запрос);
                #   NOT_ASKED   — НЕ спрашивали (канал выключен, сервер лёг,
                #                 лимит исчерпан): слово ОБЯЗАНО быть спрошено
                #                 позже.
                # Без этого различия «снял галочку на одном уроке» означало
                # «слово запрещено учить всегда»: первая тренировка с выключенным
                # каналом ставила всем встреченным словам пожизненный диагноз.
                # ЗАМЕРЕНО на GUI-прогоне: «опылять/пчела/цветок» остались
                # неизвестными навсегда, хотя Учитель был просто выключен.
                rep.seen_unknown_words += 1
                _mark_unknown(rep, lemma)
                if outcome == "limit":
                    rep.blocked_by_limit += 1
                _status(f"«{lemma}» осталось неизвестным "
                        + ("(спросили — пусто)" if asked else
                           f"(НЕ спрашивали: {outcome})"))
                entry = dict(unknowns.get(lemma) or {"first_seen": int(time.time())})
                entry.update({
                    "count": int(entry.get("count", 0)) + 1,
                    "last_seen": int(time.time()),
                    "evidence": info["evidence"][:200],
                    "source": source,
                    # Любой исход, кроме честного пустого ответа Учителя,
                    # означает НЕ СПРАШИВАЛИ: слово ОБЯЗАНО вернуться в
                    # очередь следующего урока.
                    "status": ASKED_EMPTY if asked else NOT_ASKED,
                })
                if outcome == "disabled":
                    entry["status_note"] = f"канал недоступен: {why[:120]}"
                unknowns[lemma] = entry
                if not asked:
                    rep.not_asked.append(lemma)
                info["canon"] = None

        # 2) связи
        for sf in sentences:
            _status(f"раскладываю предложение: «{sf.sentence[:80]}»")
            for fact in sf.facts:
                self._apply_fact(fact, sf, resolve, entities, observations,
                                 source, rep, document)

        # 2b) СОБЫТИЯ — в отдельную секцию мира, НЕ в онтологию.
        # «Кошка СЪЕЛА канарейку» — происшествие во времени, а не знание о
        # кошке. Смешать их — значит утверждать «кошка ест канареек» из одного
        # случая. События нужны СИМУЛЯТОРУ (порядок во времени), и он читает их
        # из этой секции.
        self._record_events(world, sentences, source, rep)

        # resolved=выученные: удаление из unknown_words — ТОЖЕ изменение,
        # которое обязано пережить слияние, иначе «чужой писатель» resurrect-ит
        # старую запись и файл снова враньё про одно и то же слово.
        # Сюда же попадают действия и СНЯТЫЕ диагнозы: удаление из unknown
        # ничем не отличается от удаления выученного существительного.
        # Поле "aliases" дозаполняется ПОСЛЕ создания сущностей, а не
        # в _record_aliases: текст сначала называет пару имён, и только
        # в этом же уроке резолвер заводит сущность.
        self._apply_aliases_to_entities(entities, alias_map, rep)
        self._canonicalize_participants(entities, alias_map, rep)

        # Полный текст рассказа сохраняется в мир: социальный слой
        # (Boxes.adapter.events_from_text) пересобирает события с обобщённым
        # relations-триггером (исправление адресата, восстановление
        # придаточного и просьбы), а brain хранит только сырые события.
        world["story_text"] = story_text

        self._commit(world, resolved=list(rep.learned_concepts)
                     + list(rep.learned_actions) + list(rep.retracted_unknown))
        # КАСТ ДЕЙСТВУЮЩИХ ЛИЦ (двухфазность, одобрена хозяином): после
        # обучения строим каст рассказа из текста+мира и храним в
        # world["cast"] — это СОСТОЯНИЕ СИМУЛЯЦИИ (персонажи и их связи
        # внутри истории), а НЕ глобальная база определений. Симулятор читает
        # каст (who_to_whom), но НЕ пишет в него («яйца курицу не учат»).
        # Каст хранится в мире, чтобы пережить перезагрузку (reload в тесте).
        try:
            self._store_cast(world, story_text, source, document)
        except Exception:
            pass
        rep.facts = sum(len(sf.facts) for sf in sentences)
        _status(f"записано: фактов {rep.observations_new}, подтверждено "
                f"{rep.observations_seen}, пропущено {rep.skipped}")
        rep.low_confidence = sum(1 for sf in sentences for f in sf.facts
                                 if f.confidence < self.min_confidence)
        # Действия — НЕ «новые концепты»: для них есть своя строка отчёта
        # (learned_actions). Свалить их сюда — значит получить «сущностей 3»
        # там, где сущностей две, а третье — глагол.
        rep.new_concepts = sorted({k for k in entities
                                   if (entities[k] or {}).get("learned_from") == source
                                   and (entities[k] or {}).get("kind") != "action"})
        # Резолвер форм должен увидеть новичков СРАЗУ: иначе следующее
        # предложение того же текста спросит LLM про уже выученное слово.
        if self.core is not None and hasattr(self.core, "sync_lemmas"):
            try:
                self.core.sync_lemmas()
            except Exception:
                pass
        return rep

    # ── РЕЗЕРВНАЯ КОПИЯ И ТОЧКА ВОССТАНОВЛЕНИЯ ─────────────
    def _record_events(self, world: dict, sentences, source: str,
                       rep: LearningReport) -> None:
        """
        Записать СОБЫТИЯ рассказа в секцию "events" мира.

        Ключ дедупликации — (subject, action, obj, order): один и тот же
        рассказ, прочитанный дважды, не должен удваивать события (иначе
        симулятор увидит два пожара и найдёт причину не там).
        """
        events = world.setdefault("events", [])
        seen = {(e.get("subject"), e.get("action"), e.get("obj"), e.get("order"))
                for e in events if isinstance(e, dict)}
        for sf in sentences:
            for ev in sf.events:
                key = (ev.subject, ev.action, ev.obj, ev.order)
                if key in seen:
                    continue
                seen.add(key)
                record = {
                    "subject": ev.subject, "action": ev.action, "obj": ev.obj,
                    "tense": ev.tense, "order": ev.order,
                    "evidence": (ev.evidence or sf.sentence)[:220],
                    "source": source,
                }
                # Причина переживает урок ТОЛЬКО если она была названа. Пустую
                # строку не пишем: формат события читают storyload и симулятор,
                # и пустое поле у каждой записи — шум без смысла (заперто
                # тестом test_generic_event_without_cause_got_no_empty_field).
                if getattr(ev, "cause", ""):
                    record["cause"] = ev.cause
                events.append(record)
                rep.events_new += 1

        # ОЖИДАНИЯ, выведенные ИЗ ТЕКСТА (конструкция просьбы/запрета).
        # Живут рядом с событиями, в динамике мира: ожидание — не знание о
        # мире, а след рассказа. Дедуп по (holder,target,action,order).
        exps = world.setdefault("expectations", [])
        seen_ex = {(e.get("holder"), e.get("target"), e.get("action"),
                    e.get("order")) for e in exps if isinstance(e, dict)}
        for sf in sentences:
            for ex in sf.expectations:
                key = (ex.holder, ex.target, ex.action, ex.order)
                if key in seen_ex:
                    continue
                seen_ex.add(key)
                exps.append({
                    "holder": ex.holder, "target": ex.target,
                    "action": ex.action, "obj": ex.obj,
                    "negated": bool(ex.negated),
                    "order": ex.order,
                    "evidence": (ex.evidence or sf.sentence)[:220],
                    "source": ex.source or source,
                })
                rep.expectations_new += 1

    def replay_observations(self, world: dict) -> int:
        """
        Наблюдения -> граф. Вызывается при старте мозга: граф собирается из
        JSON, и без этого шага все связи, выученные из рассказов, исчезали бы
        при перезапуске — обучение работало бы «до закрытия окна».
        Возвращает число восстановленных связей.
        """
        if self.core is None:
            return 0
        n = 0
        for key, obs in (world.get("observations") or {}).items():
            try:
                head, rel_name, tail = key.split("|", 2)
            except ValueError:
                continue
            rel = REL.get(rel_name)
            if rel is None:
                continue
            src = obs.get("source", "replay")
            hn = self.core.get_or_create_node(head, self._node_type(obs, "head"),
                                             source=src,
                                             evidence=obs.get("evidence", "")[:200])
            tn = self.core.get_or_create_node(tail, self._node_type(obs, "tail"),
                                             source=src)
            # ВЕС БЕРЁТСЯ ИЗ ЗАПИСИ (observation_weight), а НЕ пересчитывается
            # на глаз от confidence. Разница ЗАМЕРЕНА и она не нулевая: сон
            # понизил вес 220 -> 190 в данных, а replay пересчитывал по формуле
            # и возвращал 210 — понижение опыта NEVER доходило до графа, оставая
            # правкой JSON, которую никто не читает.
            w = observation_weight(obs)
            # Понижать граф replay имеет право ТОЛЬКО если наблюдение НЕСЁТ
            # записанный weight (его положил авторитетный писатель: learner или
            # сон). Записей без weight полно в живом мире — они старше поля, и
            # обнулять из-за этого выученные связи значило бы потерять знание
            # при перезапуске. Правило «повторный replay не делает память
            # хуже» сохраняется: weight — производная conf/support/negated, а
            # они при слиянии берутся по max, значит второй replay даёт то же
            # число, а не меньшее.
            self._connect(hn, tn, rel, w, allow_lower=("weight" in obs))
            n += 1
        return n

    def _commit(self, world: dict, resolved=()) -> None:
        """
        СОХРАНЕНИЕ = ПЕРЕЧИТАТЬ И СЛИТЬ, а не «перезаписать свой снимок».

        Между чтением мира и записью файл может изменить КТО-ТО ДРУГОЙ.
        Это НЕ теоретическая предосторожность: lipid_world.json пишут пятеро —
        этот learner, AgentTeacherV2 (tool-call локальной модели, пока мы
        «думаем» над предложением), teacher_wiki, канал ответа пользователя и
        соседняя копия проекта (/home/tohter/Lipid2) тем же путём. Его ответ был получен за реальные деньги и за секунды
        ожидания, и потерять его молча — значит научиться забывать дороже,
        чем не научиться. Поэтому перед записью файл перечитывается, и обе
        стороны сливаются аддитивно (core.records.merge_entity).
        """
        try:
            fresh = self.load_world()
        except Exception:
            fresh = world                      # читать не смогли — пишем своё
        fe = fresh.setdefault("entities", {})
        for name, ent in (world.get("entities") or {}).items():
            fe[name] = merge_entity(fe.get(name), ent)
        fo = fresh.setdefault("observations", {})
        for key, obs in (world.get("observations") or {}).items():
            cur = fo.get(key)
            if cur is None:
                fo[key] = obs
                continue
            # ЗАКОН СЛИЯНИЯ — В ОДНОМ МЕСТЕ (core.records.merge_observation).
            # Эта копия была местной и переносила support/confidence/negated,
            # но НЕ журнал и НЕ происхождение: замер 08.11 показал, что
            # отказавшее свидетельство добавлялось в память и исчезало с
            # диска. Два писателя с двумя версиями одного закона — это закон,
            # который соблюдает только один из них.
            fo[key] = merge_observation(cur, obs)
        # СОБЫТИЯ — аддитивно, как наблюдения: чужой рассказ не должен теряться.
        fev = fresh.setdefault("events", [])
        if not isinstance(fev, list):
            fev = fresh["events"] = []
        seen_ev = {(e.get("subject"), e.get("action"), e.get("obj"),
                    e.get("order")) for e in fev if isinstance(e, dict)}
        for e in (world.get("events") or []):
            if not isinstance(e, dict):
                continue
            key = (e.get("subject"), e.get("action"), e.get("obj"),
                   e.get("order"))
            if key not in seen_ev:
                seen_ev.add(key)
                fev.append(e)
        # ОЖИДАНИЯ — тоже аддитивно, по (holder,target,action,order).
        fex = fresh.setdefault("expectations", [])
        if not isinstance(fex, list):
            fex = fresh["expectations"] = []
        seen_ex = {(e.get("holder"), e.get("target"), e.get("action"),
                    e.get("order")) for e in fex if isinstance(e, dict)}
        for ex in (world.get("expectations") or []):
            if not isinstance(ex, dict):
                continue
            key = (ex.get("holder"), ex.get("target"), ex.get("action"),
                   ex.get("order"))
            if key not in seen_ex:
                seen_ex.add(key)
                fex.append(ex)
        fu = fresh.setdefault("unknown_words", {})
        for key, u in (world.get("unknown_words") or {}).items():
            cur = fu.get(key)
            if cur is None:
                fu[key] = u
            else:
                # Слияние по СТАРШИНСТВУ диагноза, а не по порядку чтения
                # (очередь, п.15). Раньше count брали max, а status не сливали
                # вовсе — и asked_empty мог быть завален старым not_asked.
                fu[key] = merge_unknown_entry(cur, u)
        # Удаление — это тоже правка. Без этого шага снятие статуса «не знаю»
        # пропадало: слияние видело старую запись чужого снимка и возвращало
        # её, так что выученное слово снова числилось неизвестным.
        for key in resolved:
            if key in fu and key not in (world.get("unknown_words") or {}):
                del fu[key]
        # Полный текст рассказа переживает слияние: это состояние последней
        # истории, нужное социальному слою (Boxes.adapter пересобирает из него
        # события с обобщённым relations-триггером). Аналогично world["cast"].
        if world.get("story_text"):
            fresh["story_text"] = world["story_text"]
        self.save_world(fresh)

    def _store_cast(self, world: dict, text: str, source: str,
                    document: str) -> None:
        """Двухфазная сборка каста и хранение в world["cast"].

        ФАЗА 1 (initial_build): кто в комнате — по тексту (имена + анонимные
        роли). ФАЗА 2 (refresh): кто кому кем приходится — по тексту + базе
        определений (включая Умный поиск: композиция из определений базы).

        Это СОСТОЯНИЕ СИМУЛЯЦИИ (персонажи и их связи внутри истории), а НЕ
        глобальная база. Симулятор (who_to_whom) только ЧИТАЕТ каст. Каст
        переживает перезагрузку, т.к. лежит в world["cast"].
        """
        from brain.cast import initial_build, refresh
        fresh = self.load_world()
        cast = initial_build(text, fresh)
        refresh(cast, fresh, text)
        # Сериализуем в ОБЫЧНЫЙ словарь (world["cast"] лежит в JSON):
        # coref_groups (лемма -> актёр) и relations (нужны только a/b/kind
        # для who_to_whom.identity_proof). Каст — состояние симуляции.
        fresh["cast"] = {
            "scope": cast.scope,
            "count": cast.count,
            "coref_groups": dict(cast.coref_groups),
            "relations": [{"a": r.a, "b": r.b, "kind": r.kind}
                           for r in cast.relations],
        }
        self.save_world(fresh)

    # ── ВНУТРЕННЕЕ ─────────────────────────────────────────

    # ── ВАРИАНТЫ ИМЁН (синонимия) ──────────────────────────

    def _world_aliases(self, entities: dict, observations: dict) -> Dict[str, str]:
        """
        Известная карта: вариант имени -> канон.

        Два источника, оба — то, что УЖЕ лежит во Вселенной:
          1) поле "aliases" сущности (одно имя, два написания);
          2) наблюдения SYNONYM_OF (вариант -> канон), пережившие перезапись.
        """
        out: Dict[str, str] = {}
        for name, ent in (entities or {}).items():
            canon = str(name).lower().strip()
            if not canon:
                continue
            for al in ((ent or {}).get("aliases") or []):
                al = str(al).lower().strip()
                if al and al != canon:
                    out[al] = canon
        for obs in (observations or {}).values():
            if not isinstance(obs, dict) or obs.get("negated"):
                continue
            if str(obs.get("relation", "")).upper() != "SYNONYM_OF":
                continue
            variant = str(obs.get("head", "")).lower().strip()
            canon = str(obs.get("tail", "")).lower().strip()
            if variant and canon and variant != canon:
                out[variant] = canon
        return out

    def _record_aliases(self, sentences, entities: dict, observations: dict,
                        source: str, rep: LearningReport,
                        document: str = "") -> Dict[str, str]:
        """
        Записать варианты имён, ВЫВЕДЕННЫЕ ИЗ ТЕКСТА («бегемот, или
        гиппопотам»), и вернуть карту вариант -> канон для резолвера.

        ЗАЧЕМ ДО РЕЗОЛВЕРА: имена в тексте встречаются в произвольном
        порядке. Если сначала строить словарь слов, а алиасы применять
        потом, второе имя успеет попасть в «неизвестные», у Учителя
        спросят про него, и во Вселенной встанут ДВЕ сущности со своими
        связями у каждой. Слияние постфактум обратимо только руками,
        поэтому пара применяется ДО первого разрешения слова.

        Пишется ДВА места: поле "aliases" сущности (читается человеком) и
        наблюдение SYNONYM_OF (унифицировано с остальными фактами и
        переживает слияние _commit).
        """
        alias_map = self._world_aliases(entities, observations)
        for sf in sentences:
            for pair in (getattr(sf, "aliases", None) or []):
                try:
                    canon, variant = pair
                except (TypeError, ValueError):
                    continue
                canon = str(canon).lower().strip()
                variant = str(variant).lower().strip()
                if not canon or not variant or canon == variant:
                    continue
                if alias_map.get(variant) not in (None, canon):
                    # ОДНО ИМЯ УЖЕ привязано к ДРУГОМУ канону. Молча
                    # переприсваивать нельзя: «гиппопотам» из одного текста
                    # мог оказаться вариантом «бегемота», а из другого —
                    # «носорога». Это конфликт данных, он обязан быть виден.
                    rep.notes.append(
                        f"имя «{variant}» уже известно как вариант "
                        f"«{alias_map[variant]}» — вариант «{canon}» НЕ принят")
                    continue
                alias_map[variant] = canon
                rep.aliases_new += 1
                key = f"{variant}|SYNONYM_OF|{canon}"
                obs = observations.get(key)
                if obs is None:
                    # ОСНОВАНИЕ И ВЕС СТАВИТ ОДНА ФУНКЦИЯ (stamp_ground) —
                    # здесь и в двух других местах записи. Держать формулу
                    # веса в трёх писателях значило бы иметь три закона:
                    # мутирование показало, что красный тест при этом всё
                    # равно остаётся зелёным, если повредить не то место.
                    observations[key] = stamp_ground({
                        "head": variant, "relation": "SYNONYM_OF",
                        "tail": canon, "confidence": 0.9, "negated": False,
                        "evidence": sf.sentence[:220], "source": source,
                        "support": 1, "first_seen": int(time.time()),
                        # ОТКУДА ПРИЕХАЛО (tests/test_lineage_contract.py,
                        # тест 13): без имени документа запись остаётся без
                        # происхождения, и любое её повторение навечно
                        # повисает UNKNOWN. Честно, но дорого: вызывающий
                        # обязан назвать файл, когда читает файл.
                        "lineage": lineage_of(source, document),
                    })
                    rep.observations_new += 1
                else:
                    # Рост поддержки — ЧЕРЕЗ ОБЩЕЕ ПРАВИЛО, а не прямым
                    # «support += 1»: второй прогон того же рассказа поднимал
                    # поддержку синонима на глазок, без единого нового
                    # наблюдения — тот же класс дыры, что и в тесте
                    # test_ground_contract 7, только на ветке aliases.
                    if add_witness(obs, source=source,
                                   evidence=sf.sentence,
                                   confidence=0.9,
                                   relation="SYNONYM_OF",
                                   document=document):
                        rep.observations_seen += 1
                if canon in entities:
                    ent = entities[canon]
                    have = list(ent.get("aliases") or [])
                    if variant not in have:
                        have.append(variant)
                        ent["aliases"] = have
                else:
                    rep.notes.append(
                        f"«{variant}» записан вариантом «{canon}», но сущность "
                        f"«{canon}» ещё не создана — связи появятся, когда она "
                        f"будет выучена")
        return alias_map

    def _apply_aliases_to_entities(self, entities: dict,
                                   alias_map: Dict[str, str],
                                   rep: LearningReport) -> None:
        """
        Дописать варианты имён в ТЕ сущности, которые появились ПОЗЖЕ самой
        пары (текст сначала говорит «бегемот, или гиппопотам», и лишь в этом
        же уроке резолвер заводит сущность).

        _record_aliases такую пару честно заметил и ГРОМКО сказал, что сущности
        ещё нет, — но обещание «связи появятся, когда она будет выучена» надо
        было выполнить, иначе заметка врёт: поле "aliases" осталось бы пустым
        навсегда, а SYNONYM_OF жил бы в наблюдениях один. Держать два места про
        одно и то же и не синхронизировать их — тот же баг в двух местах.
        """
        for variant, canon in (alias_map or {}).items():
            ent = entities.get(canon)
            if not isinstance(ent, dict):
                continue          # сущность так и не выучена: замечено ранее
            have = list(ent.get("aliases") or [])
            if variant in have:
                continue
            have.append(variant)
            ent["aliases"] = have
            rep.aliases_written += 1

    def _canonicalize_participants(self, entities: dict,
                                   alias_map: Dict[str, str],
                                   rep: LearningReport) -> None:
        """
        Заменить варианты имён на канон в списках участников действий.

        ЗАЧЕМ. «Бегемот, или гиппопотам, живёт в реке. Гиппопотам ест
        водоросли.» без этого шага даёт действие «есть» с участником
        «гиппопотам», которого во Вселенной НЕТ: сущность называется
        «бегемот». Такая ссылка ни к чему не ведёт — ни при вопросе, ни при
        проходе схемы, — и молчит: она выглядит как заполненное поле.
        Модель хозяина требует обратного: имён может быть два, ссылка одна.

        Шаг идёт ПОСЛЕ создания сущностей (там же, где _apply_aliases), потому
        что до них канон ещё не знает, каким именем его заведут.
        """
        if not alias_map:
            return
        for ent in (entities or {}).values():
            parts = ent.get("participants") if isinstance(ent, dict) else None
            if not isinstance(parts, dict):
                continue
            for role in ("agent", "object"):
                raw = parts.get(role)
                if not isinstance(raw, list):
                    continue
                fixed, changed = [], False
                for name in raw:
                    canon = alias_map.get(str(name).lower().strip())
                    if canon and canon not in fixed:
                        fixed.append(canon)
                        changed = True
                    elif name not in fixed:
                        fixed.append(name)
                if changed:
                    parts[role] = fixed
                    rep.aliases_canonicalized += 1

    def _make_resolver(self, entities: dict,
                       aliases: Optional[Dict[str, str]] = None
                       ) -> Callable[[str], Optional[str]]:
        """
        Лемма/форма -> имя сущности во Вселенной. Порядок:
          1) точное совпадение леммы;
          2) ВАРИАНТ ИМЕНИ из карты алиасов — дешёвый и детерминированный
             шаг, поэтому идёт ДО дорогого поиска по форме;
          3) форма слова сущности (падеж/число) через переданный резолвер;
          4) лемма, найденная по форме среди самих имён сущностей.
        """
        names = list(entities.keys())
        cache: Dict[str, Optional[str]] = {}
        exact = {n.lower(): n for n in names}
        alias = {str(k).lower(): str(v) for k, v in (aliases or {}).items()}

        def resolve(word: str) -> Optional[str]:
            w = (word or "").lower().strip()
            if not w:
                return None
            if w in cache:
                return cache[w]
            out = exact.get(w)
            if out is None:
                # Вариант имени канонизируется, даже если канон ещё НЕ выучен:
                # сущность будет заведена под каноническим именем, а не под
                # тем из написаний, которое оказалось в тексте первым.
                out = alias.get(w)
            if out is None and self.known_forms is not None:
                try:
                    hit = self.known_forms(w)
                except Exception:
                    hit = None
                if hit:
                    out = exact.get(hit.lower(), hit.lower())
            if out is None:
                # «кошки» -> «кошка» даже без ядра: лемма уже получена морфологией
                lem = Morph.lemma(w)
                out = exact.get(lem)
            cache[w] = out
            return out

        # имена сущностей, которых нет среди лемм («кошки» как имя сущности):
        # добавляем их формы в кэш, чтобы не гонять резолвер на каждое слово
        if self.known_forms is None:
            for n in names:
                cache.setdefault(Morph.lemma(n), exact.get(n))
        resolve._names = names          # type: ignore[attr-defined]
        return resolve

    def _apply_fact(self, fact: Fact, sf, resolve, entities, observations,
                    source: str, rep: LearningReport,
                    document: str = "") -> None:
        if fact.confidence < self.min_confidence:
            rep.skipped += 1
            return
        if fact.is_event:
            # СОБЫТИЕ — не знание о мире, а происшествие. В онтологию оно НЕ
            # идёт (см. _record_events): иначе «кошка съела канарейку» станет
            # утверждением «кошка ест канареек». Факт учтён как событие.
            rep.skipped += 1
            return
        head = resolve(fact.head) or fact.head
        tail = resolve(fact.tail) or fact.tail
        if head == tail:
            rep.skipped += 1
            return
        if not (head and tail):
            rep.skipped += 1
            return

        # ИМЯ берётся у факта БЕЗ переименования: отношение, которое назвал
        # экстрактор, тем и осядет в мире (см. комментарий у REL выше).
        rel_name = fact.relation
        if rel_name not in REL:
            rep.skipped += 1
            rep.notes.append(f"неизвестное отношение {rel_name} — факт пропущен")
            return
        key = f"{head}|{rel_name}|{tail}"
        obs = observations.get(key)
        if obs is None:
            # ОСНОВАНИЕ И ВЕС СТАВИТ ОДНА ФУНКЦИЯ (см. синонимную ветку
            # выше). ВЕС ЗАПИСЫВАЕТСЯ В ДАННЫЕ: раньше он существовал только
            # внутри процесса, а experience_conflicts() читал его из
            # observations и вечно получал 0 (core/records.py).
            observations[key] = stamp_ground({
                "head": head, "relation": rel_name, "tail": tail,
                "confidence": fact.confidence, "negated": bool(fact.negated),
                "evidence": (fact.evidence or sf.sentence)[:220],
                "source": source, "support": 1, "first_seen": int(time.time()),
                # ПРОИСХОЖДЕНИЕ: имя документа, из которого приехала фраза.
                # Пусто — значит назвать нечем, и это UNKNOWN: свидетельство
                # сохранится в журнале, но достоверности не добавит.
                "lineage": lineage_of(source, document),
            })
            rep.observations_new += 1
        else:
            # ПЕРЕСКАЗ НЕ ПОДТВЕРЖДАЕТ (слова Хозяина 08.11, замер
            # tests/test_repeat_witness_contract.py): одна и та же фраза,
            # прогнанная три раза, поднимала support 1 -> 2 -> 3 и вес
            # 200 -> 210 -> 220, хотя НИ ОДНОГО нового наблюдения в мире не
            # было. Правило живёт в core/records.py::add_witness — ОДНОМ на
            # оба писателя, иначе brain и learner расходуются в законе.
            if add_witness(obs, source=source,
                           evidence=(fact.evidence or sf.sentence),
                           confidence=fact.confidence,
                           negated=bool(fact.negated), relation=rel_name,
                           document=document):
                rep.observations_seen += 1

        if self.core is not None:
            hn = self.core.get_or_create_node(head, NodeType.ENTITY, source=source,
                                             evidence=(fact.evidence or "")[:200])
            tn = self.core.get_or_create_node(tail, self._tail_type(fact),
                                              source=source)
            rel = REL[rel_name]
            # ГРАФ ПОЛУЧАЕТ ТОТ ЖЕ ЧИСЛО, ЧТО ЛЕЖИТ В ЗАПИСИ, а не пересчёт
            # от самоотчёта разбора. Прежнее self._weight(fact.confidence, ...)
            # умножало на уверенность экстрактора: две одинаковые по основанию
            # связи получали в графе разную силу потому, что разбор фразы
            # оказался убедительнее (замер: 161..220 при одном основании).
            self._connect(hn, tn, rel, record_weight(observations[key]))

    def _store_action(self, entities: dict, sf, verb: str, source: str,
                      rep: LearningReport, observations: dict,
                      document: str = "") -> None:
        """
        Закрепить глагол КАК ДЕЙСТВИЕ, а не как сущность.

        Записывается узел ACTION: категория «действие», участники из этого же
        предложения (кто может / над чем) и профиль K/M.S, ЕСЛИ он есть в
        справочнике core/actions.py. Профиля нет — мы ЕГО НЕ ВЫДУМЫВАЕМ:
        профиль участвует в матчинге предиктивного цикла, и выдуманное число
        молча порождает ложные предсказания. Отсутствие профиля фиксируется
        громко — в notes отчёта и в журнале.
        """
        prof = profile_of(verb)
        agents = [f.head for f in sf.facts
                  if f.relation == "CAN_DO" and f.tail == verb]
        objects = [f.tail for f in sf.facts
                   if f.relation in ("OBJECT_OF", "LOCATED_IN", "DIRECTION")
                   and f.head == verb]
        rec = {
            "concept": verb,
            "kind": "action",
            "hierarchy": ["действие"],
            "participants": {"agent": agents[:6], "object": objects[:6]},
        }
        if prof:
            rec["action_profile"] = prof
        # mark_learned=False: глагол живёт в своей строке отчёта
        # (learned_actions), а не в списке выученных сущностей. Два списка —
        # чтобы «выучено 3» и «действия 1» не складывались в «выучено 4».
        self._store_entity(entities, verb, rec, source, sf.sentence, rep,
                           observations, document, mark_learned=False)
        if not prof:
            # Формулировка обязана описывать НАСТОЯЩЕГО потребителя профиля.
            # Здесь было «предиктивный цикл это действие не оценит»; после
            # подключения цикла (core/cortex.py) он читает ТОЛЬКО силу
            # переходов и к K/M/S не обращается вовсе — warning ссылался на
            # несуществующего потребителя. Профиль нужен самому профилированию
            # действий (memory.txt п.1), о чём и следует сообщать.
            note = (f"«{verb}»: действие закреплено БЕЗ профиля K/M/S — "
                    f"в справочнике core/actions.py такого нет. Узел и связи "
                    f"работают; не заполнена только тройка K/M/S (сейчас она "
                    f"есть у одного глагола — см. memory.txt п.1)")
            if note not in rep.notes:
                rep.notes.append(note)
                _status("⚠️ " + note)
        if verb not in rep.learned_actions:
            rep.learned_actions.append(verb)

    @staticmethod
    def _mark_learned(rep: "LearningReport", lemma: str) -> None:
        """
        Слово в список выученных — НЕ ПОВТОРЯЯСЬ.

        Один и тот же концепт попадает сюда из двух мест: из основного цикла
        («учитель ответил») и из _store_entity («сущность создана»). Без
        проверки отчёт печатал «выучено: вода, вода, гасить, гасить, пламя,
        пламя» на три слова — ЗАМЕРЕНО в живом GUI. Числа отчёта обязаны
        сходиться со словами, иначе весь отчёт перестаёт быть измерением.
        """
        if lemma and lemma not in rep.learned_concepts:
            rep.learned_concepts.append(lemma)

    def _store_entity(self, entities: dict, lemma: str, data: dict,
                      source: str, evidence: str, rep: LearningReport,
                      observations: dict, document: str = "",
                      mark_learned: bool = True) -> None:
        """
        СЛИЯНИЕ БЕЗ СТИРАНИЯ (правило 1). Существующие непустые поля
        дополняются, но не заменяются; списки объединяются без повторов.
        """
        prev = entities.get(lemma) or {}
        provenanced = dict(data)
        provenanced["provenance"] = [{"source": source, "evidence": evidence[:200],
                                      "at": int(time.time())}]
        # Слияние — НЕ здесь: одна функция на все каналы (core/storage.merge_entity),
        # иначе правила «что можно перезаписать» разъедутся по модулям.
        merged = merge_entity(prev, provenanced)
        merged.setdefault("concept", lemma)
        merged["learned_from"] = source
        entities[lemma] = merged
        if prev:
            rep.entities_updated += 1
        else:
            rep.entities_created += 1
            if mark_learned:
                self._mark_learned(rep, lemma)
        if self.core is not None and hasattr(self.core, "integrate_knowledge"):
            try:
                self.core.integrate_knowledge({"concept": lemma,
                                               "properties": merged.get("properties", []),
                                               "actions": [a if isinstance(a, str) else a.get("name", "")
                                                           for a in merged.get("actions", [])],
                                               "category": (merged.get("hierarchy") or [None])[0],
                                               # КАНАЛ ИДЁТ ВМЕСТЕ С РЕБРОМ. Ребро
                                               # ядра живёт между прогонами дольше,
                                               # чем запись в observations: без
                                               # имени канала выдумка модели через
                                               # неделю становится «фактом».
                                               "source": source,
                                               "evidence": evidence},
                                              weight=200)
            except Exception:
                pass
            # ДЫРА 5 (ПРОБЕЛ УЧИТЕЛЯ): определение учителя разбирается через
            # extract_text. Принимаются только ОПРЕДЕЛЯЮЩИЕ связи — IS_A/IS_ROLE
            # (голова = концепт) и RELATION_TO (родственные отношения). Шум
            # (OBJECT_OF/LOCATED_IN/ABOUT/PART_OF/HAS_PROPERTY из определения)
            # отбрасывается: эти поля приходят от учителя структурированно
            # (hierarchy, properties), иначе «экосистема ... на поверхности
            # Земли» дало бы экосистема OBJECT_OF земля.
            self._integrate_definition(lemma, merged.get("definition"),
                                       source, evidence, observations, document)

    def _integrate_definition(self, lemma: str, definition, source: str,
                              evidence: str, observations: dict,
                              document: str = "") -> None:
        """Разобрать определение учителя в рёбра графа (дыра 5).

        Определение — текстовый источник, а не второй набор готовых рёбер:
        его нельзя интегрировать без промежуточной проверки. Разбор делает
        тот же extract_text, но принимается УЗКИЙ список отношений, иначе
        родственное определение «невестка — жена сына» теряло бы RELATION_TO,
        а шумное «экосистема ... на поверхности Земли» замусоривало бы граф
        ребром OBJECT_OF земля (вердикт Жозефины).

        Принятое ребро пишется В ДВА места: в ядро (как раньше, через
        _connect) И в world["observations"] тем же способом, что _apply_fact,
        — иначе StaticKnowledge.identity_path, читающий только observations,
        определения не увидит и цепочка родства не соберётся. Происхождение —
        отдельное (lineage от определения, не от рассказа).
        """
        if not definition or self.core is None or self.extractor is None:
            return
        try:
            for sf in self.extractor.extract_text(str(definition)):
                for f in sf.facts:
                    if f.negated:
                        continue
                    rel = f.relation
                    if rel in ("IS_A", "IS_ROLE") and f.head == lemma:
                        pass  # определяющая связь про сам концепт
                    elif rel == "RELATION_TO":
                        pass  # родственное отношение из определения
                    else:
                        continue  # шум: в граф не входит
                    # Запись в observations — ровно та же форма, что у
                    # _apply_fact (stamp_ground + lineage): определения и
                    # наблюдения обязаны говорить на одном языке. Роль НЕ
                    # выдумывается — берётся из extract_text как есть.
                    try:
                        key = f"{f.head}|{rel}|{f.tail}"
                        if observations.get(key) is None:
                            observations[key] = stamp_ground({
                                "head": f.head, "relation": rel,
                                "tail": f.tail,
                                "confidence": f.confidence,
                                "negated": False,
                                "evidence": (f.evidence or sf.sentence)[:220],
                                "source": source, "support": 1,
                                "first_seen": int(time.time()),
                                "lineage": lineage_of(source, document),
                            })
                    except Exception:
                        pass
                    try:
                        hn = self.core.get_or_create_node(
                            f.head, NodeType.ENTITY, source=source,
                            evidence=(f.evidence or "")[:200])
                        tn = self.core.get_or_create_node(
                            f.tail, NodeType.ENTITY, source=source)
                        self._connect(hn, tn, REL[rel], 200)
                    except Exception:
                        continue
        except Exception:
            pass
    # ── мелочь, но с решением ──────────────────────────────

    @staticmethod
    def _connect(hn, tn, rel: RelationType, weight: int,
                 allow_lower: bool = False) -> None:
        """
        Вес ПО УМОЛЧАНИЮ НЕ понижаем. Две фразы об одном факте не должны
        приводить к худшей памяти, чем была: повторное свидетельство либо
        усиливает, либо оставляет как было.

        allow_lower=True нужен ОДНОМУ месту — проекции наблюдений в граф
        (replay_observations), где вес пришёл ИЗ ДАННЫХ, а не из разбора. На
        графе нет своего мнения о уверенности: он её проецирует, и «только
        повышать» превращало понижение опыта в тихий no-op (замер: сон записал
        190 в JSON, граф после перезапуска — 210).
        """
        cur = hn.out_synapses_typed.get(tn.name) or {}
        if cur:
            have = int(cur.get("weight", 0))
            if weight <= have and not allow_lower:
                return
            if weight == have:
                return
        hn.connect_to(tn, rel_type=rel, weight=weight)

    @staticmethod
    def _tail_type(fact: Fact) -> int:
        if fact.relation in ("CAN_DO", "PURPOSE"):
            return NodeType.ACTION
        if fact.relation in ("HAS_PROPERTY", "ABOUT", "VALUE", "CIRCUMSTANCE",
                           "CONDITION"):
            return NodeType.PROPERTY
        return NodeType.ENTITY

    @staticmethod
    def _node_type(obs: dict, which: str) -> int:
        """Тип узла при восстановлении из наблюдений (типа в записи нет)."""
        rel = obs.get("relation", "")
        if which == "tail":
            if rel == "CAN_DO":
                return NodeType.ACTION
            if rel in ("HAS_PROPERTY", "ABOUT", "VALUE", "CIRCUMSTANCE", "CONDITION"):
                return NodeType.PROPERTY
        return NodeType.ENTITY

    @staticmethod
    def _role_of_lemma(sentence, lemma: str) -> str:
        for t in sentence.tokens:
            if t["lemma"] == lemma and t["content"]:
                return t["role"]
        return "subject"


if __name__ == "__main__":
    sys.path.insert(0, os.getcwd())
    world = {"entities": {"кошка": {"concept": "кошка", "hierarchy": ["животные"],
                                    "properties": [], "actions": []}},
             "observations": {}, "unknown_words": {}}
    lr = Learner(lambda: world, lambda w: None)
    report = lr.learn_from_text(
        "Кошка сидит на широком подоконнике. Пушистая кошка боится грозы. "
        "У кошки есть хвост. Вася — это инженер.")
    print(report.as_text())
    print("\nнаблюдения:")
    for k, v in world["observations"].items():
        print(f"  {k:52s} conf={v['confidence']} support={v['support']}")
    print("\nнеизвестные слова:", list(world["unknown_words"]))
