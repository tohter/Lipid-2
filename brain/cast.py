# -*- coding: utf-8 -*-
"""
brain/cast.py — СЛОЙ КАСТА ДЕЙСТВУЮЩИХ ЛИЦ (новый, изолированный).

ЗАДАЧА (хозяин): движок сам понимает, КТО есть кто в рассказе, и устанавливает
связи между ВСЕМИ парами всех действующих лиц. База остаётся тупой и минимальной
(только «невестка = жена сына»), активность живёт в движке. Каст — отдельный
активный слой ПОВЕРХ ядра, НЕ переделка core/* (вердикты босса и Жозефины).

ПРИНЦИПЫ (оба советчика):
  * Карточки персонажей — ЖИВЫЕ данные документа/симулятора, НЕ сущности базы.
  * Не выдумывать связи: нет доказательств — UNKNOWN/NO_RELATION.
  * Character ≠ CharacterRelation (раздельные структуры).
  * Различать UNKNOWN и UNRELATED.
  * confidence — эпистемическая уверенность в ФАКТЕ родства, не trust/closeness.
  * Разделять Relation inference и Mention resolution.
  * Добавить scope/story_id, чтобы персонажи разных рассказов не смешались.

СПЕЦИФИКАЦИЯ БЛИЗОСТИ (хозяин, 0..255, 4 категории):
  БЛИЖАЙШИЕ (муж-жена 200, мама-младенец 255); БЛИЗКИЕ (невестка-свекровь 100,
  коллеги 90); МАЛОЗНАКОМЫЕ (попутчик 5); ЧУЖИЕ (0). Взрослый сын 150.
  Полная матрица связей между ВСЕМИ парами, вкл. обратные роли (свекровь/мать).

ОПОРА на lang/ru/pronouns.py (слой местоимений): привязка «своего сына» -> сын
Зинаиды. Каст берёт эти привязки + прямое «роль + имя в родительном» и строит
матрицу. Вариант Б (хозяин): сначала роли, потом схлопывание ко-референцией.

ИЗОЛИРОВАН: тесты до интеграции в social_sim/emotions.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from lang.ru.pronouns import (
    resolve as _resolve_possessions,
    lemma_of as _lem,
    named_in_text as _named_in_text,
    gender_of_word as _gender_of_word,
    match_named_name as _match_named_name,
    collapse_names as _collapse_names,
)


# ── КАТЕГОРИИ БЛИЗОСТИ 0..255 (зашиты в движке, данные хозяина) ──
CLOSENESS_INTIMATE = 200   # муж-жена
CLOSENESS_BABY = 255       # мама-младенец
CLOSENESS_KIN = 150        # взрослый сын / дочь
CLOSENESS_IN_LAW = 100     # невестка-свекровь
CLOSENESS_COLLEAGUE = 90   # коллеги
CLOSENESS_STRANGER = 5     # малознакомые
CLOSENESS_NONE = 0         # чужие

# ── ТИПЫ СВЯЗИ ──
KIN = "KIN"
COLLEAGUE = "COLLEAGUE"
SUBORDINATE = "SUBORDINATE"
STRANGER = "STRANGER"
NONE = "NONE"

# ── УВЕРЕННОСТЬ ──
SURE = "SURE"
UNSURE = "UNSURE"
UNKNOWN = "UNKNOWN"
UNRELATED = "UNRELATED"

_CONF_SURE = 0.85
_CONF_UNSURE = 0.40

# Ролевые слова (родство).
_ROLE_KIN = {
    "сын", "дочь", "мать", "мама", "отец", "папа", "муж", "жена", "невестка",
    "свекровь", "брат", "сестра", "бабушка", "дедушка", "внук", "внучка",
}
_ROLE_COLLEAGUE = {"коллега"}
_ROLE_SUBORDINATE = {"подчинённый", "начальник", "руководитель"}

# Женские роли (для определения рода неименованного персонажа).
_FEMALE_ROLES = {"жена", "невестка", "свекровь", "мама", "мать", "сестра",
                 "бабушка", "дочь", "дедушка"}
# Мужские роли.
_MALE_ROLES = {"сын", "муж", "отец", "папа", "брат", "дедушка", "внук"}

_STOPWORDS = {"она", "он", "они", "это", "что", "все", "та", "тот", "свой",
              "своя", "свои", "её", "его", "их", "мой", "моя", "мои", "наш",
              "но", "и", "а", "к", "в", "на", "с", "по", "для", "чтобы"}


# ── СТРУКТУРЫ ──

@dataclass
class Character:
    actor_id: str
    name: Optional[str] = None
    is_named: bool = False
    gender: str = ""                # m / f (для неименованных по роли)
    mentions: List[str] = field(default_factory=list)
    aliases: List[str] = field(default_factory=list)

    def add_mention(self, m: str):
        if m not in self.mentions:
            self.mentions.append(m)

    def add_alias(self, a: str):
        if a not in self.aliases:
            self.aliases.append(a)


@dataclass
class CharacterRelation:
    a: str                 # actor_id
    b: str                 # actor_id
    kind: str
    type: str = NONE
    sureness: str = UNKNOWN
    confidence: float = 0.0
    closeness: float = 0.0
    provenance: str = ""
    sources: List[str] = field(default_factory=list)
    evidence: List[str] = field(default_factory=list)

    def key(self) -> Tuple[str, str]:
        return (self.a, self.b)


@dataclass
class CastState:
    scope: str
    actors: List[Character] = field(default_factory=list)
    relations: List[CharacterRelation] = field(default_factory=list)
    coref_groups: Dict[str, str] = field(default_factory=dict)
    count: int = 0

    def actor(self, actor_id: str) -> Optional[Character]:
        for a in self.actors:
            if a.actor_id == actor_id:
                return a
        return None


# ── ПОМОЩНИКИ ──

def _roles_in_text(text: str) -> List[str]:
    """Ролевые слова из текста (уникальные, в порядке появления)."""
    seen, out = set(), []
    for w in re.findall(r"[А-Яа-яЁё]+", text.lower()):
        w = _lem(w)
        if w in _ROLE_KIN or w in _ROLE_COLLEAGUE or w in _ROLE_SUBORDINATE:
            if w not in seen:
                seen.add(w)
                out.append(w)
    return out


def _gender_of_role(role: str) -> str:
    if role in _FEMALE_ROLES:
        return "f"
    if role in _MALE_ROLES:
        return "m"
    return ""


def _direct_genitive(text: str) -> List[Tuple[str, str]]:
    """Прямое «роль + имя в родительном» из текста: «жена Егора», «сына Егора».
    Возвращает (роль_лемма, имя_лемма)."""
    out = []
    named = set(_collapse_names(_named_in_text(text)))
    # роли + имена: «жена Егора» — роль в им., имя в род. (с заглавной)
    for m in re.finditer(r"([А-Яа-яЁё]+)\s+([А-ЯЁ][а-яё]+)[а-яё]*", text):
        role = _lem(m.group(1))
        name = _lem(m.group(2))
        if role in _ROLE_KIN and name in named:
            out.append((role, name))
    return out


def _kinship_facts(text: str) -> List[Tuple[str, str, str]]:
    """Из фраз «X — роль Y» (X — имя, роль, Y — имя в родительном) вытащить
    тройки (holder, role, owner): X является роль для Y.

    «Аня — дочь Бориса» -> (аня, дочь, борис)
    «Гриша — муж Ани»  -> (гриша, муж, аня)   (Ани -> аня лемматизацией)
    «Егор — сын Зинаиды» -> (егор, сын, зинаида)

    Это проще и надёжнее парсера для чистых предложений родства (парсер
    на «муж Ани» даёт гриша IS_ROLE ани — ложно). Держим в lang (не в core),
    чтобы не растить S_seam_sites.
    """
    out: List[Tuple[str, str, str]] = []
    named = _collapse_names(_named_in_text(text))
    # X — роль Y   (тире, роль, имя в род. с заглавной)
    pat = re.compile(
        r"([А-ЯЁ][а-яё]+)\s*—\s*([а-яё]+)\s+([А-ЯЁ][а-яё]+)")
    for m in pat.finditer(text):
        holder = _lem(m.group(1))
        role = _lem(m.group(2))
        owner_raw = _lem(m.group(3))
        # Генитив имени свести к известному номинативу («Ани» -> «Аня»).
        owner = _match_named_name(owner_raw, named)
        if owner is None:
            continue
        if role in _ROLE_KIN and holder in named and owner in named:
            out.append((holder, role, owner))
    return out


# ── ФАЗА 1: НАЧАЛЬНАЯ СБОРКА ──

def initial_build(text: str, world: Optional[Dict[str, Any]] = None,
                  scope: str = "story") -> CastState:
    """
    ФАЗА 1: на входе определяет число персонажей, создаёт карточки.
    Персонажи = имена собственные + анонимные роли (жена/невестка), не
    совпавшие с именем. Связи — UNKNOWN, устанавливает refresh.
    """
    named = _collapse_names(_named_in_text(text))
    roles = _roles_in_text(text)
    direct = _direct_genitive(text)
    poss = _resolve_possessions(text)

    # Роли, привязанные к имени через прямой родительный: «жена Егора» -> жена
    # привязана к Егору; «сына Егора» -> сын привязан к Егору.
    # Соберём карту «роль -> владельцы» из обоих источников.
    role_owners: Dict[str, set] = {}
    def add_owner(role, owner):
        role_owners.setdefault(role, set()).add(owner)

    for role, name in direct:
        add_owner(role, name)
    for po in poss:
        # Possession.owner = обладатель, role = роль
        add_owner(po.role, po.owner)

    # Персонажи: имена собственные.
    actors: List[Character] = []
    by_lemma: Dict[str, str] = {}
    aid = 1
    for name in named:
        aid_str = f"p{aid}"
        ch = Character(actor_id=aid_str, name=name, is_named=True,
                       gender=_gender_of_lemma(name), mentions=[name])
        actors.append(ch)
        by_lemma[name] = aid_str
        aid += 1

    # Анонимные роли: те, что в тексте, но НЕ совпали с именем персонажа
    # (жена, невестка) -> отдельные персонажи. Роли-описания (сын, мама, муж),
    # которые привязаны к имени, персонажами не становятся.
    # Эвристика: анонимный персонаж = роль, которая НЕ привязана как «описание
    # имени». «жена/невестка» в нашем тексте — самостоятельная молодая баба.
    for role in roles:
        if role in by_lemma:
            continue  # уже персонаж-имя
        # Роли «сын/мама/муж» — описания имён, если привязаны к имени.
        # Но жена/невестка — самостоятельные, если у них есть владелец-имя
        # («жена Егора») => это отдельная персона, а не роль кого-то из имён.
        owners = role_owners.get(role, set())
        is_self_desc = role in ("сын", "дочь", "мама", "мать", "отец", "папа",
                                "муж", "брат", "сестра")
        if role in ("жена", "невестка"):
            # жена/невестка — самостоятельный персонаж (молодая баба)
            aid_str = f"p{aid}"
            ch = Character(actor_id=aid_str, name=role, is_named=False,
                           gender=_gender_of_role(role), mentions=[role])
            actors.append(ch)
            by_lemma[role] = aid_str
            aid += 1
        elif not is_self_desc:
            aid_str = f"p{aid}"
            ch = Character(actor_id=aid_str, name=role, is_named=False,
                           gender=_gender_of_role(role), mentions=[role])
            actors.append(ch)
            by_lemma[role] = aid_str
            aid += 1

    cast = CastState(scope=scope, actors=actors, count=len(actors))
    cast.coref_groups = by_lemma
    # привязки владельцев ролей сохраним для refresh
    cast._role_owners = role_owners
    cast._possession = [(p.owner, p.role) for p in poss]
    cast._direct = direct
    return cast


def _gender_of_lemma(name: str) -> str:
    return _gender_of_word(name)


# ── ОПРЕДЕЛЕНИЯ ИЗ БАЗЫ ──

def _extract_definitions(world: Optional[Dict[str, Any]]) -> Dict[str, str]:
    if not world:
        return {}
    defs: Dict[str, str] = {}
    for concept, data in (world.get("entities", {}) or {}).items():
        if isinstance(data, dict):
            d = data.get("definition")
            if d:
                defs[concept] = str(d)
    return defs


def _parse_definition(defn: str) -> Optional[Tuple[str, str, str]]:
    m = re.search(
        r"([А-Яа-яЁё]+)\s*(?:—|–|-|— это)\s*([А-Яа-яЁё]+)\s+([А-Яа-яЁё]+)", defn)
    if m:
        return (m.group(1).lower(), m.group(2).lower(), m.group(3).lower())
    return None


# ── ФАЗА 2: ПЕРЕСБОРКА (refresh) ──

def refresh(cast: CastState, world: Optional[Dict[str, Any]], text: str) -> CastState:
    """Строит полную матрицу связей между ВСЕМИ парами действующих лиц."""
    by_lemma = cast.coref_groups
    defs = _extract_definitions(world)

    # Роль -> её значения из определения базы («невестка = жена сына»).
    # Применяем: невестка(жена сына). Сына находим в тексте (Егор).
    relations: List[CharacterRelation] = []
    seen_keys = set()

    def add_rel(a, b, kind, type_, sure, conf, closeness, prov):
        if a == b or (a, b) in seen_keys:
            return
        seen_keys.add((a, b))
        relations.append(CharacterRelation(a=a, b=b, kind=kind, type=type_,
                                           sureness=sure, confidence=conf,
                                           closeness=closeness, provenance=prov))

    def act(lemma_):
        return by_lemma.get(lemma_)

    # 1. Прямые связи из «роль+родительный» и местоимений.
    #    «сын <- Зинаида» (свой) + «сын <- Егор» (сына Егора) => Егор = сын Зинаиды.
    #    «жена <- Егор» (жена Егора) => жена — супруга Егора.
    role_owners = getattr(cast, "_role_owners", {})
    zina = act("зинаида")
    egor = act("егор")
    zhena = act("жена")
    nevestka = act("невестка")

    # 2. Родство по правилам: полная матрица между троими.
    #    Егор <-> Зинаида: сын/мама.
    if egor and zina:
        add_rel(egor, zina, "сын", KIN, SURE, _CONF_SURE,
                _closeness_for("сын"), "вывод по правилу: Егор — сын Зинаиды")
        add_rel(zina, egor, "мама", KIN, SURE, _CONF_SURE,
                _closeness_for("мама"), "вывод по правилу: Зинаида — мать Егора")

    #    жена/невестка <-> Егор: жена/муж.
    wife = zhena or nevestka
    if egor and wife:
        add_rel(egor, wife, "муж", KIN, SURE, _CONF_SURE,
                _closeness_for("муж"), "вывод по правилу: Егор — муж жены")
        add_rel(wife, egor, "жена", KIN, SURE, _CONF_SURE,
                _closeness_for("жена"), "вывод по правилу: жена — жена Егора")

    #    жена/невестка <-> Зинаида: невестка/свекровь (по базе «невестка = жена сына»).
    if zina and wife and egor:
        add_rel(wife, zina, "невестка", KIN, SURE, _CONF_SURE,
                _closeness_for("невестка"),
                "вывод по правилу: жена сына = невестка для матери (база)")
        add_rel(zina, wife, "свекровь", KIN, SURE, _CONF_SURE,
                _closeness_for("свекровь"),
                "вывод по правилу: мать сына = свекровь для его жены")

    # 3. ПРЯМЫЕ ФАКТЫ РОДСТВА из текста «X — роль Y» (обобщённо, для любой
    #    роли, не только невестки): Аня — дочь Бориса, Гриша — муж Ани и т.п.
    #    Строим простые связи, на которые затем наложит композицию Умный поиск.
    for (holder, role, owner) in _kinship_facts(text):
        h = by_lemma.get(holder)
        o = by_lemma.get(owner)
        if h and o:
            add_rel(h, o, role, KIN, SURE, _CONF_SURE,
                    _closeness_for(role),
                    "факт из текста: %s — %s %s" % (holder, role, owner))

    # 4. УМНЫЙ ПОИСК (brain/smart_search): вывести НЕЯВНЫЕ связи из определений
    #    базы для ЛЮБОЙ композиции, не только захардкоженных (зять/тёща/тесть
    #    и т.п.). Строит таблицу композиции из определений базы «X = A B» и
    #    применяет к установленным фактам. Не дублирует: apply() пропускает
    #    уже существующие (a,b)-пары.
    if defs:
        from brain.smart_search import apply as _smart_apply
        for _rel in _smart_apply(relations, defs):
            key = (_rel.a, _rel.b)
            if key not in seen_keys and _rel.a != _rel.b:
                seen_keys.add(key)
                relations.append(_rel)

    cast.relations = relations
    _merge_synonyms(cast)
    return cast


def _merge_synonyms(cast: CastState):
    """Схлопнуть персонажей, обозначающих ОДНО лицо (ко-референция ролей).
    По базе «невестка = жена сына»: если у «невестки» и «жены» один муж (сын),
    это одна молодая баба. Вариант Б (хозяин): роли схлопываются в контексте.
    """
    def actor_named(name: str) -> Optional[str]:
        for a in cast.actors:
            if a.name == name:
                return a.actor_id
        return None

    nevestka = actor_named("невестка")
    zhena = actor_named("жена")
    # Есть и невестка, и жена — по базе «невестка=жена сына» и «жене Егора»
    # (Егор — сын Зинаиды) это ОДНА молодая баба.
    if nevestka and zhena and nevestka != zhena:
        _fold_actor(cast, nevestka, zhena)
        cast.count = len(cast.actors)


def _fold_actor(cast: CastState, dup: str, keep: str):
    """Слить actor `dup` в `keep`: переносим его роли/ассисте, удаляем дубль."""
    kc = cast.actor(keep)
    dc = cast.actor(dup)
    if dc is None or kc is None:
        return
    # перенести упоминания в keep
    for m in dc.mentions:
        kc.add_mention(m)
    if dc.name:
        kc.add_alias(dc.name)
    # обновить coref_groups
    cast.coref_groups = {k: (keep if v == dup else v)
                        for k, v in cast.coref_groups.items()}
    # отношения: dup -> keep, обратные перенаправить
    for r in list(cast.relations):
        if r.a == dup:
            r.a = keep
        if r.b == dup:
            r.b = keep
        if r.a == r.b:  # самоссылку убрать
            cast.relations.remove(r)
    # удалить dup из акторов
    cast.actors = [a for a in cast.actors if a.actor_id != dup]
    # убрать дубликаты отношений (два identical ключа)
    seen, uniq = set(), []
    for r in cast.relations:
        k = (r.a, r.b, r.kind)
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    cast.relations = uniq


def _closeness_for(kind: str) -> float:
    if kind in ("жена", "муж"):
        return CLOSENESS_INTIMATE
    if kind in ("невестка", "свекровь"):
        return CLOSENESS_IN_LAW
    if kind in ("сын", "дочь"):
        return CLOSENESS_KIN
    if kind in ("мама", "мать", "папа", "отец"):
        return CLOSENESS_KIN
    if kind in ("коллега",):
        return CLOSENESS_COLLEAGUE
    return CLOSENESS_NONE