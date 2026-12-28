#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ТАБЛИЦА ЯЗЫКОВЫХ РАМОК (Frames)

Единый ресурс для учителя и понималки: как оборот или глагол
превращается в отношение из реестра.

Строка таблицы:
  - pattern: шаблон или глагол (лемма)
  - rel: отношение из реестра (HAS_PART, CAUSES, и т.д.)
  - obj_case: падеж объекта (accs, datv, gent, ablt, loct)
  - direction: направление (src->dst, dst<-src, trf, enum)
  - enum: признак «перечисление» (True/False)
  - priority: приоритет (больше = выше)

Никаких слов предметной области — только слова языка и отношения.
"""
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Any
from enum import Enum

from engine.relations import REGISTRY


# ── ПАТТЕРН ВОПРОСА-НЕОБХОДИМОСТИ ────────────────────────────────────
# «что необходимо/нужно/требуется для X» -> ищем, что нужно X (REQUIRES X).
# Маркеры СЛУЖЕБНЫЕ (модальные предикаты необходимости) — это грамматика
# языка, а не слова предметной области, поэтому живут здесь как языковой ресурс.
NECESSITY_MARKERS = frozenset({
    "необходимо", "необходимы", "необходима", "необходим",
    "нужно", "нужны", "нужна", "нужен",
    "требуется", "требуются", "требовалось", "требовались",
})


def is_necessity_question(low: str) -> bool:
    """Вопрос «что необходимо/нужно/требуется для X» — о том, что нужно X.

    Структура: «что» + маркер необходимости + «для» + X. Маркеры — служебные
    слова (грамматика), не предметная область. Возвращает True, если вопрос
    спрашивает о REQUIRES упомянутой сущности.
    """
    if not low.startswith("что "):
        return False
    if not re.search(r"(?:^|\s)для(?:\s|$)", low):
        return False
    for w in re.findall(r"[а-яё]+", low):
        if w in NECESSITY_MARKERS:
            return True
    return False


class FrameType(Enum):
    """Тип рамки."""
    CAUSAL = "causal"           # X вызывает Y
    INCREASE = "increase"       # X увеличивает Y
    DECREASE = "decrease"       # X уменьшает Y
    STRUCTURE = "structure"     # X состоит из Y
    TRANSFORM = "transform"     # X превращается в Y
    LOCATION = "location"       # X хранится в Y
    DEPENDS = "depends"         # X зависит от Y
    MADE_FROM = "made_from"     # X создан из Y
    DEFINITION = "definition"   # X — это Y
    CAN_DO = "can_do"           # X может Y
    ENUM_SUBJECT = "enum"       # A, B и C делают D


@dataclass(frozen=True)
class Frame:
    """Описание языковой рамки."""
    pattern: str                # глагол или шаблон
    rel: str                    # отношение из реестра
    obj_case: str               # падеж объекта
    direction: str              # направление
    frame_type: FrameType       # тип рамки
    enum: bool = False          # перечисление (A, B и C)
    priority: int = 0           # приоритет (больше = выше)
    description: str = ""       # для документации


class FramesTable:
    """Таблица языковых рамок."""
    
    def __init__(self):
        self._by_pattern: Dict[str, List[Frame]] = {}
        self._register_defaults()
    
    def _register_defaults(self):
        """Зарегистрировать рамки по умолчанию."""
        
        # ── КАУЗАЛЬНЫЕ (порождает) -> CAUSES ──────────────────────────
        causal_verbs = [
            "вызывать", "порождать", "запускать",
            "обусловливать", "создавать", "образовывать", "вырабатывать",
            "производить", "обеспечивать", "поддерживать",
            "влиять", "изменять", "воздействовать", "оказывать",
            # научный регистр: «метильные группы привлекают белки»,
            # «взаимодействие приводит к потере», «шум разрушает когерентность»
            "привлекать", "разрушать", "инициировать", "стимулировать",
            "индуцировать",
            # «баланс определяет кинетику», «условия обусловливают исход»
            "определять", "определить", "обусловить", "предопределять",
        ]
        for verb in causal_verbs:
            self._add(Frame(
                pattern=verb,
                rel="CAUSES",
                obj_case="accs",
                direction="src->dst",
                frame_type=FrameType.CAUSAL,
                description=f"«{verb}» → CAUSES"
            ))

        # «приводить к чему», «придавать чему» → CAUSES (объект в дательном)
        for verb in ("приводить", "придавать"):
            self._add(Frame(
                pattern=verb,
                rel="CAUSES",
                obj_case="datv",
                direction="src->dst",
                frame_type=FrameType.CAUSAL,
                description=f"«{verb} к/чему» → CAUSES"
            ))
        
        # «X оборачивается Y» (творительный) → CAUSES X Y: речь о следствии
        # («спешка оборачивается тратой»). Тот же смысл, что «приводит к».
        for verb in ("оборачиваться", "обернуться", "оборачивает",
                     "выливаться", "превращаться"):
            self._add(Frame(
                pattern=verb,
                rel="CAUSES",
                obj_case="ablt",
                direction="src->dst",
                frame_type=FrameType.CAUSAL,
                description=f"«{verb} чем» → CAUSES"
            ))

        # ── ВОЗДЕЙСТВИЕ/ВЛИЯНИЕ (направленное) ───────────────────────
        increase_verbs = ["усиливать", "повышать", "увеличивать"]
        for verb in increase_verbs:
            self._add(Frame(
                pattern=verb,
                rel="INCREASES",
                obj_case="accs",
                direction="src->dst",
                frame_type=FrameType.INCREASE,
                description=f"«{verb}» → INCREASES"
            ))
        
        decrease_verbs = ["ослаблять", "снижать", "подавлять", "уменьшать"]
        for verb in decrease_verbs:
            self._add(Frame(
                pattern=verb,
                rel="DECREASES",
                obj_case="accs",
                direction="src->dst",
                frame_type=FrameType.DECREASE,
                description=f"«{verb}» → DECREASES"
            ))
        
        # ── СТРУКТУРА/ИЕРАРХИЯ ────────────────────────────────────────
        # «состоять из» → HAS_PART (новое отношение!)
        self._add(Frame(
            pattern="состоять",
            rel="HAS_PART",
            obj_case="gent",
            direction="dst<-src",
            frame_type=FrameType.STRUCTURE,
            description="«X состоит из Y» → X HAS_PART Y"
        ))
        
        # «содержать», «включать», «входить» → HAS_PART
        for verb in ["содержать", "включать", "входить"]:
            self._add(Frame(
                pattern=verb,
                rel="HAS_PART",
                obj_case="accs",
                direction="dst<-src",
                frame_type=FrameType.STRUCTURE,
                description=f"«{verb}» → HAS_PART"
            ))
        
        # «запрещать», «запрещаться» → PREVENTS (субъект запрещает объект)
        for verb in ["запрещать", "запрещаться", "запретить"]:
            self._add(Frame(
                pattern=verb,
                rel="PREVENTS",
                obj_case="accs",
                direction="src->dst",
                frame_type=FrameType.DECREASE,
                description=f"«{verb}» → PREVENTS"
            ))

        # «разрешать», «разрешаться» → REL_CAN_DO (разрешение = возможность)
        for verb in ["разрешать", "разрешаться", "разрешить"]:
            self._add(Frame(
                pattern=verb,
                rel="REL_CAN_DO",
                obj_case="accs",
                direction="src->dst",
                frame_type=FrameType.INCREASE,
                description=f"«{verb}» → REL_CAN_DO"
            ))

        # «требовать» → REQUIRES
        self._add(Frame(
            pattern="требовать",
            rel="REQUIRES",
            obj_case="gent",
            direction="dst<-src",
            frame_type=FrameType.DEPENDS,
            description="«X требует Y» → X REQUIRES Y"
        ))

        # «препятствовать чему» → DECREASES (падеж объекта дательный)
        self._add(Frame(
            pattern="препятствовать",
            rel="DECREASES",
            obj_case="datv",
            direction="src->dst",
            frame_type=FrameType.DECREASE,
            description="«X препятствует Y» → X DECREASES Y"
        ))
        
        # «наследовать», «относиться», «являться» → IS_A
        # («относиться к + дат», «являться + твор» — падежи объекта как в link_verbs)
        for verb, case in (("наследовать", "accs"), ("относиться", "datv"),
                           ("являться", "ablt"), ("представлять", "accs")):
            self._add(Frame(
                pattern=verb,
                rel="IS_A",
                obj_case=case,
                direction="dst<-src",
                frame_type=FrameType.STRUCTURE,
                description=f"«{verb}» → IS_A"
            ))
        
        # ── ПРЕВРАЩЕНИЕ ───────────────────────────────────────────────
        for verb in ["превращать", "превращаться", "переходить"]:
            self._add(Frame(
                pattern=verb,
                rel="TRANSFORMS_TO",
                obj_case="accs",
                direction="trf",
                frame_type=FrameType.TRANSFORM,
                description=f"«{verb}» → TRANSFORMS_TO"
            ))
        
        # ── ЛОКАТИВ (НОВОЕ!) ──────────────────────────────────────────
        # «храниться», «находиться», «располагаться» → LOCATED_IN
        locative_verbs = [
            "храниться", "находиться", "содержаться", "располагаться",
            "иметься", "лежать", "быть",
        ]
        for verb in locative_verbs:
            self._add(Frame(
                pattern=verb,
                rel="LOCATED_IN",
                obj_case="loct",  # местный падеж (в/на + предл. падеж)
                direction="dst<-src",
                frame_type=FrameType.LOCATION,
                description=f"«{verb}» → LOCATED_IN"
            ))
        
        # ── ЗАВИСИМОСТЬ (НОВОЕ!) ──────────────────────────────────────
        # «зависеть от» → DEPENDS_ON
        self._add(Frame(
            pattern="зависеть",
            rel="DEPENDS_ON",
            obj_case="gent",  # от + род. падеж
            direction="dst<-src",
            frame_type=FrameType.DEPENDS,
            description="«X зависит от Y» → X DEPENDS_ON Y"
        ))

        # ── НАУЧНЫЙ СТИЛЬ: глаголы корреляции/проявления/следования ────
        # Научные тексты связывают явления не только через «влияет/вызывает»,
        # но и через «способствует», «коррелирует с», «проявляется в»,
        # «связан/сопряжён с». Это ОБЩИЕ русские глаголы научного регистра,
        # не слова конкретной предметной области.
        #
        # «X способствует Y» (дат.) — Y следует за X / X ведёт к Y → CAUSES.
        for verb in ("способствовать", "содействовать"):
            self._add(Frame(
                pattern=verb,
                rel="CAUSES",
                obj_case="datv",
                direction="src->dst",
                frame_type=FrameType.CAUSAL,
                description=f"«{verb} чему» → CAUSES"
            ))

        # «X следует из Y» → DEPENDS_ON (следование, НЕ причинность:
        # причинность не утверждаем — прецедент «коррелирует с»). Сторож:
        # только с предлогом «из» — «следует отметить/учитывать» модальность,
        # ребра не даёт (разбор — _analyze_follows_from).
        self._add(Frame(
            pattern="следовать",
            rel="DEPENDS_ON",
            obj_case="gent",
            direction="dst<-src",
            frame_type=FrameType.DEPENDS,
            description="«X следует из Y» → X DEPENDS_ON Y"
        ))

        # «X коррелирует с Y» / «связан с Y» (твор.) → DEPENDS_ON
        # (явление сопутствует фактору; не утверждаем причинность).
        for verb in ("коррелировать", "связывать", "связать"):
            self._add(Frame(
                pattern=verb,
                rel="DEPENDS_ON",
                obj_case="ablt",
                direction="dst<-src",
                frame_type=FrameType.DEPENDS,
                description=f"«{verb} с чем» → DEPENDS_ON"
            ))

        # «X проявляется в Y» (предл.) → HAS_PROPERTY (свойство/признак Y)
        self._add(Frame(
            pattern="проявляться",
            rel="HAS_PROPERTY",
            obj_case="loct",
            direction="dst<-src",
            frame_type=FrameType.LOCATION,
            description="«X проявляется в Y» → HAS_PROPERTY"
        ))

        # «X выражается в Y» (предл.) → HAS_PROPERTY — паритет с
        # «проявляться в» (решение Виктора, §38 задания).
        self._add(Frame(
            pattern="выражаться",
            rel="HAS_PROPERTY",
            obj_case="loct",
            direction="dst<-src",
            frame_type=FrameType.LOCATION,
            description="«X выражается в Y» → HAS_PROPERTY"
        ))

        # «X характеризуется Y» (твор.) → HAS_PROPERTY
        self._add(Frame(
            pattern="характеризоваться",
            rel="HAS_PROPERTY",
            obj_case="ablt",
            direction="dst<-src",
            frame_type=FrameType.DEFINITION,
            description="«X характеризуется Y» → HAS_PROPERTY"
        )) 
        
        # ── МАТЕРИАЛ (НОВОЕ!) ─────────────────────────────────────────
        # «создаваться из», «образоваться из», «получаться из» → MADE_FROM
        made_from_verbs = ["создаваться", "образоваться", "получаться", "сделаться"]
        for verb in made_from_verbs:
            self._add(Frame(
                pattern=verb,
                rel="MADE_FROM",
                obj_case="gent",  # из + род. падеж
                direction="dst<-src",
                frame_type=FrameType.MADE_FROM,
                description=f"«{verb} из» → MADE_FROM"
            ))
        
        # ── СПОСОБНОСТЬ ───────────────────────────────────────────────
        # «мочь», «уметь», «способный» → CAN_DO (через HAS_PROPERTY)
        # CAN_DO — это свойство сущности, не синапс в графе
        for verb in ["мочь", "уметь", "способный"]:
            self._add(Frame(
                pattern=verb,
                rel="HAS_PROPERTY",  # CAN_DO хранится как свойство
                obj_case="inf",  # инфинитив
                direction="src->dst",
                frame_type=FrameType.CAN_DO,
                description=f"«{verb}» → CAN_DO (свойство)"
            ))
        
        # ── ОПРЕДЕЛЕНИЕ ────────────────────────────────────────────────
        # «это», «является» → IS_A (определение)
        self._add(Frame(
            pattern="это",
            rel="IS_A",
            obj_case="nomn",  # именительный
            direction="dst<-src",
            frame_type=FrameType.DEFINITION,
            description="«X — это Y» → X IS_A Y"
        ))

        # Примечание: «отвечать за», «использовать для», «служить для»,
        # «предназначаться для» НЕ живут здесь: они не лежат в старой
        # таблице связок и не дают честного синапса в активном разборе
        # (анти-тест test_anti_no_synapse: «служить источником» — не связь).
        # «использовать» разбирается _BIND_VERBS/use_to_make в учителе.
    
    def _add(self, frame: Frame):
        """Добавить рамку в таблицу."""
        if frame.pattern not in self._by_pattern:
            self._by_pattern[frame.pattern] = []
        self._by_pattern[frame.pattern].append(frame)
    
    def get_frames(self, pattern: str) -> List[Frame]:
        """Получить все рамки для шаблона/глагола."""
        return self._by_pattern.get(pattern, [])
    
    def get_frame(self, pattern: str, frame_type: FrameType = None,
                  obj_case: str = None, prep_phrase: bool = None) -> Optional[Frame]:
        """Получить рамку по шаблону и типу.

        Аудит 19.12.2026 (неоднозначность"первая рамка"): если у леммы
        НЕСКОЛЬКО рамок, нельзя молча брать первую («превращаться" — это и
        «превращаться чем" -> CAUSES, и «превращаться в" -> TRANSFORMS_TO).
        Выбор — только по доступной синтаксической информации:
          * frame_type — явно заданный тип рамки;
          * obj_case — падеж объекта (accs при «в", ablt при «чем");
          * prep_phrase — есть ли предлог (для "в/на" + accs).
        Если выбрать нельзя — None, чтобы не создать ложную связь.
        Одна рамка — возвращается как прежде.
        """
        frames = self._by_pattern.get(pattern, [])
        if not frames:
            return None
        if len(frames) == 1:
            f = frames[0]
            if frame_type is not None and f.frame_type != frame_type:
                return None
            return f
        if frame_type is not None:
            for f in frames:
                if f.frame_type == frame_type:
                    return f
        cand = list(frames)
        if obj_case:
            cand = [f for f in cand if f.obj_case == obj_case] or []
            if len(cand) == 1:
                return cand[0]
        if prep_phrase is True:
            cand = [f for f in cand if f.obj_case == "accs"] or []
            if len(cand) == 1:
                return cand[0]
        # несколько подходящих — не угадываем
        return None
    
    def all_patterns(self) -> List[str]:
        """Все шаблоны в таблице."""
        return list(self._by_pattern.keys())
    
    def all_frames(self) -> List[Frame]:
        """Все рамки."""
        result = []
        for frames in self._by_pattern.values():
            result.extend(frames)
        return result


# Глобальный экземпляр таблицы
TABLE = FramesTable()


# ── МОДАЛЬНЫЕ МАРКЕРЫ ─────────────────────────────────────────────
# Модальность — не тип связи, а степень уверенности ребра (см.
# engine/relations.py). Здесь — только ГРАММАТИКА: слова-маркеры,
# которые меняют статус уже найденной связи. Никаких предметных слов.
#
# САМ РАЗБОР ЖИВЁТ В `lang/ru/modality.py` (аудит 19.12.2026): там
# семь семантических классов (способность, вероятность, разрешение,
# обязанность, частотность, склонность, ирреальность) и их отображение
# в два бита модальности ребра. Здесь остались только имена классов
# и обёртка для совместимости (`detect_modality`, `MODAL_MAY`).
from lang.ru import modality as _modality  # noqa: E402

#: Совместимость: список слов, которые раньше означали «вероятность \nможет быть». Теперь он собирается из семантических классов.
MODAL_MAY = set(_modality.MODAL_MAY_WORDS)
#: Совместимость: раньше — «обычно нет». Теперь отрицательная частота\n#: вычисляется в modality.modality_of по сочетанию с «не».
MODAL_PROBABLY_NOT = frozenset()

# Служебные маркеры образа/чужого мнения: НЕ создают связь
# обобщения; ребро из такой клаузы в базу не пишется.
HEDGE_MARKERS = {
    "будто", "словно", "якобы",
    "как_будто", "как_если_бы",
    "казалось", "казался", "казалась", "казались",
    "кажется",
    "подумал", "подумала", "подумали", "думал", "думала", "думали",
    "верил", "верила", "верили", "верит",
    "мечтал", "мечтала", "мечтали",
}

# Не-фактивные обороты, состоящие из двух слов: «был уверен» ≠ «знал».
# Проверяются по паре соседних слов (с учётом расстояния не более 1).
HEDGE_BIGRAMS = {
    ("был", "уверен"), ("была", "уверена"), ("были", "уверены"),
    ("был", "уверена"), ("была", "уверен"),
    ("был", "убеждён"), ("была", "убеждена"),
    ("было", "видно"), ("похоже", "что"),
}

# Сравнительная группа: связь ВНУТРИ неё не пишется
# («слова были как нож» — не IS_A; «сердце разбилось на осколки» — не HAS_PART)
COMPARISON_MARKERS = {"как", "словно", "будто", "точно", "вроде"}

# Маркеры образа, которые можно вырезать, сохранив главную часть клаузы:
# «Тон наставника снижает напряжение, словно прохладная вода» -> главная
# часть «Тон наставника снижает напряжение». Одиночное «как» сюда НЕ входит:
# оно слишком многозначно («как известно», «в то время как»).
COMPARATIVE_HEDGE_MARKERS = ("как будто", "как если бы", "словно", "будто")


def find_comparative_marker(text: str):
    """Позиция первого сравнительного маркера: (start, end) или None.

    Нужна учителю, чтобы отрезать образ-хвост, а не выбрасывать всю клаузу.
    Ищет целые слова (multiword — через пробелы), регистр не важен.
    """
    best = None
    for marker in COMPARATIVE_HEDGE_MARKERS:
        pat = r"\b" + r"\s+".join(re.escape(w) for w in marker.split()) + r"\b"
        m = re.search(pat, text or "", flags=re.IGNORECASE)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), m.end())
    return best


def lower_words(text: str) -> List[str]:
    """Слова строки в нижнем регистре (грубая нарезка, без морфологии)."""
    return [w.lower() for w in re.findall(r"[а-яёА-ЯЁ]+(?:-[а-яёА-ЯЁ]+)?",
                                          text or "")]


def detect_modality(low_or_tokens) -> str:
    """Определить модальность клаузы по семантическим классам.

    Принимает строку или список токенов (лемм/слов). Возвращает имя
    модальности: must / may / probably_not (см. engine.relations).
    По умолчанию — must.

    Сам разбор — в `lang.ru.modality.modality_of`: он различает
    способность (must), вероятность/частотность/склонность/ирреальность
    (may) и отрицательную частоту (probably_not).
    """
    if isinstance(low_or_tokens, str):
        text = low_or_tokens
    else:
        text = " ".join(str(w) for w in (low_or_tokens or []))
    return _modality.modality_of(text)


def is_hedged(low_or_tokens) -> bool:
    """Есть ли в клаузе маркер образа/чужого мнения (связь не пишем)."""
    if isinstance(low_or_tokens, str):
        words = lower_words(low_or_tokens)
    else:
        words = [str(w).lower() for w in (low_or_tokens or [])]
    joined = " ".join(words)
    if "как будто" in joined or "как если бы" in joined:
        return True
    if any(w in HEDGE_MARKERS for w in words):
        return True
    return any((words[i], words[i + 1]) in HEDGE_BIGRAMS
               for i in range(len(words) - 1))


def has_comparison(low_or_tokens) -> bool:
    """Есть ли сравнительный оборот (внутри него связь не пишется)."""
    if isinstance(low_or_tokens, str):
        words = lower_words(low_or_tokens)
    else:
        words = [str(w).lower() for w in (low_or_tokens or [])]
    return any(w in COMPARISON_MARKERS for w in words)


# ── Функции для совместимости со старым link_verbs.py ─────────────────

def is_link_verb(lemma: str) -> bool:
    """Лемма — служебная связка (есть в таблице)."""
    return lemma in TABLE._by_pattern


def link_type(lemma: str) -> Optional[str]:
    """Тип синапса, который даёт связка."""
    frame = TABLE.get_frame(lemma)
    return frame.rel if frame else None


def link_direction(lemma: str) -> Optional[str]:
    """Направление связи."""
    frame = TABLE.get_frame(lemma)
    return frame.direction if frame else None


def link_obj_case(lemma: str) -> Optional[str]:
    """Падеж объекта."""
    frame = TABLE.get_frame(lemma)
    return frame.obj_case if frame else None


def get_frame_type(lemma: str) -> Optional[FrameType]:
    """Тип рамки."""
    frame = TABLE.get_frame(lemma)
    return frame.frame_type if frame else None


# ── Предлоги для локативных рамок ─────────────────────────────────────
# ЕДИНСТВЕННЫЙ источник правды — `lang/ru/prepositions.py`
# (аудит 19.12.2026, R3: было 5 копий).
from lang.ru.prepositions import LOCATIVE_PREPS  # noqa: E402,F401

# Глаголы, у которых одушевлённый объект снимает связку
ANIM_SUPPRESS_VERBS = {"вызывать", "усиливать", "ослаблять", "влиять", "изменять", "воздействовать"}


def is_locative_context(tokens: List[str]) -> bool:
    """Есть ли локативный предлог в контексте."""
    for t in tokens:
        if isinstance(t, str) and t.lower() in LOCATIVE_PREPS:
            return True
    return False


# Предлоги, которые с винительным падежом задают НАПРАВЛЕНИЕ («куда?»),
# а с предложным — место («где?»): «входила в паз» (accs) ≠ «в пазу» (loct).
DIRECTION_PREPS = {"в", "во", "на"}


def is_direction_phrase(prep: str, cases) -> bool:
    """«в/на» + словоформа без предложного разбора — направление («куда?»).

    Общее грамматическое правило русского языка (не предметное слово):
    «заготовка входила в паз» — куда?, а не «паз — часть заготовки».
    С «в/на» именительный падеж невозможен; если у формы НЕТ предложного
    разбора (`loct`/`loc2`), значит это винительный (направление).
    «в ядре/в пазу» — предложный, место.
    """
    if prep not in DIRECTION_PREPS:
        return False
    return not ({"loct", "loc2"} & set(cases or ()))


def anim_suppresses_link(lemma: str, obj_anim: bool, obj_case: str) -> bool:
    """Одушевлённый объект снимает связку."""
    return lemma in ANIM_SUPPRESS_VERBS and obj_anim and obj_case == "accs"


# ── Предлоги/глаголы происхождения (паритет с link_verbs) ────────────
_ORIGIN_PREPS = {"от", "из", "с", "со"}


def is_origin_verb(lemma: str) -> bool:
    """«происходить» — связка происхождения, только с предлогом от/из."""
    return lemma in ("происходить",)


def is_origin_context(tokens) -> bool:
    """Есть ли после «происходит» предлог от/из/с/со (источник происхождения)."""
    for t in tokens:
        lemma = getattr(t, "lemma", t)
        if lemma in _ORIGIN_PREPS:
            return True
    return False


# ── ГЛАГОЛЫ ИЗМЕНЕНИЯ СВОЙСТВА (непереходные: подлежащее само меняется) ──
# Не связки с двумя участниками, а изменение величины: «точность падает» ->
# DECREASES точность, «количество ошибок растёт» -> INCREASES. Это язык (как
# «приводить к»), а не знание о мире: словарь = рамка распознавания.
#   лемма -> знак изменения (+1 рост, -1 падение)
from lang.ru import lang_tables as _lang_tables

# Знак изменения свойства — ЯЗЫКОВАЯ таблица в данных
# (data/lang_tables.json, аудит 19.12.2026, R6): здесь чтение.
CHANGE_VERBS = _lang_tables.change_verbs()


def change_sign(lemma: str):
    """Знак изменения свойства: +1 (растёт), -1 (падает) или None."""
    return CHANGE_VERBS.get((lemma or "").strip().lower())


# ── ГЛАГОЛЫ ПРЕКРАЩЕНИЯ (снятие способности) ─────────────────────────────
# «человек перестаёт замечать собственные ошибки»: прекращение действия =
# потеря способности. Это язык (как «приводить к»), не знание о мире.
STOP_VERBS = {
    "переставать": -1,
    "перестать": -1,
    "прекращать": -1,
    "прекратить": -1,
    "бросать": -1,
    "бросить": -1,
    "разучиваться": -1,
    "отвыкать": -1,
}


def stop_sign(lemma: str):
    """Знак прекращения: -1 (перестал делать) или None."""
    return STOP_VERBS.get((lemma or "").strip().lower())
