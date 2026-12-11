#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ВЕРИФИКАТОР КАНДИДАТА ПО ИНДЕКСУ ВИКИПЕДИИ (фаза 6 задания 3).

Интерфейс из задания:

    Verifier.check(candidate) -> Evidence

где `Evidence` — список
`{источник, тип_источника, полярность, совпадение_отношения, подсказка_мира}`.

Реализация `WikiIndexVerifier` читает индекс дампа (`data/wiki_index.sqlite` из
фазы 5) ТОЛЬКО НА ЧТЕНИЕ и для кандидата ищет лид статьи, в котором тот же
разбор даёт ту же связь.

Правила (фаза 6):
1. Совпадения слов НЕДОСТАТОЧНО. Свидетельством считается лид-предложение, где
   разбор (тот же `rel`, та же полярность) даёт ту же связь. Счёт «сколько раз
   встретилось» запрещён — поэтому лид ПЕРЕРАЗБИРАЕТСЯ `TextTeacher`-ом, а не
   ищется по совпадению лемм.
2. Тип источника — `encyclopedia`, весит выше всего.
3. Мир определяется категориями статьи (уже посчитан в `article.world`),
   а не фактом нахождения в сети. Один и тот же ключ подтверждается в мире
   «реальность» и в мире «сказка» ОТДЕЛЬНО.
4. Живая сеть не используется — только локальный индекс.
5. Верификация ТОЛЬКО добавляет свидетельства к кандидату. Повышает по-прежнему
   сон.

Цель выхода: на `sleep_gold.json` категории C (мир) и D (отрицание) проходят
полностью; отрицание не превращается в подтверждение мифа.
"""
import os
import sqlite3
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_INDEX = os.path.join(ROOT, "data", "wiki_index.sqlite")

# Википедия — энциклопедия: тип источника из `data/sleep_config.json`, весит
# больше всего. Имя живёт в конфиге сна; здесь только дефолт, если конфиг не
# знает тип — маршрутизатор даст вес из данных.
SOURCE_TYPE = "encyclopedia"
PATTERN = "wiki_lead"

# Отношение, которое сон повышает, — в этом реестре. Проверяется, что разбор
# лида дал РОВНО это отношение (после нормализации через aliases).
from engine.relations import REGISTRY  # noqa: E402
from engine.store import Store  # noqa: E402


@dataclass
class Evidence:
    """Одно свидетельство: лид Википедии, где тот же разбор даёт ту же связь.

    Совпадает с полями, требуемыми заданием: источник (заголовок статьи),
    тип источника, полярность, совпало ли отношение, подсказка мира.
    """

    source: str                 # заголовок статьи Википедии
    source_type: str = SOURCE_TYPE
    polarity: int = 1           # полярность, которую дал лид
    rel_match: bool = True      # дал ли лид то же отношение
    world_hint: str = "real"    # мир статьи (по категориям)
    confidence: float = 0.9     # уверенность переразбора лида
    lead: str = ""              # сам лид (для отчёта и прозрачности)


def _rel_canonical(rel: str) -> str:
    """Привести отношение к каноничному имени реестра (с учётом алиасов).

    `CAN_DO` и `REL_CAN_DO` — одно отношение; парсер пишет `IS_A`, реестр
    зовёт его `IS_A`. Нормализуем через реестр, чтобы сравнение не
    зависело от написания.
    """
    name = str(rel or "").strip().upper().replace("-", "_")
    canon = REGISTRY.get_by_name(name)
    if canon is not None:
        return str(canon.name)
    # Неизвестное отношение — не родним молча, вернём как есть.
    return name


def _normalize_word(word: str) -> str:
    """Слово как оно в индексе: нижний регистр, обрезка."""
    return str(word or "").strip().lower()


class WikiIndexVerifier:
    """Проверяет кандидата по индексу Википедии (read-only)."""

    def __init__(self, index_path: str = DEFAULT_INDEX):
        self.index_path = index_path
        self._conn: Optional[sqlite3.Connection] = None
        # Кэш переразбора: один `TextTeacher` на все лиды. Иначе каждый лид
        # заново грузил бы морфологию (pymorphy3, ruwordnet ~минута).
        self._teacher_store = None
        self._writer = None
        self._teacher = None
        self._parse_tmp = None

    # ── соединение (только чтение) ───────────────────────────────────

    def _connect(self) -> sqlite3.Connection:
        if self._conn is None:
            if not os.path.exists(self.index_path):
                raise FileNotFoundError(
                    f"индекса Википедии нет: {self.index_path}. "
                    "Постройте его фазой 5 (tools/build_wiki_index.py).")
            self._conn = sqlite3.connect(
                f"file:{self.index_path}?mode=ro", uri=True)
            self._conn.execute("PRAGMA busy_timeout=20000")
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
        # Освободить временный store переразбора и его папку.
        if self._teacher_store is not None:
            try:
                self._teacher_store.close()
            except Exception:  # noqa: BLE001
                pass
            self._teacher_store = None
            self._writer = None
            self._teacher = None
        if self._parse_tmp is not None:
            import shutil
            shutil.rmtree(self._parse_tmp, ignore_errors=True)
            self._parse_tmp = None

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ── поиск статей по леммам ───────────────────────────────────────

    def _articles_with_both(self, child: str, parent: str,
                            limit: int = 40) -> List[Tuple[str, str]]:
        """Статьи, в лиде которых есть обе леммы (child и parent).

        Это только ПРЕДВАРИТЕЛЬНЫЙ фильтр (п.1: совпадения слов недостаточно) —
        по его результату лид переразбирается. Возвращает (title, world).
        """
        connection = self._connect()
        rows = connection.execute(
            """SELECT a.title, a.world FROM article a
               WHERE a.title IN (
                   SELECT l.title FROM lemma l WHERE l.lemma = ?)
                 AND a.title IN (
                   SELECT l.title FROM lemma l WHERE l.lemma = ?)
               LIMIT ?""",
            (_normalize_word(child), _normalize_word(parent), limit)).fetchall()
        return [(str(r[0]), str(r[1])) for r in rows]

    def _lead_of(self, title: str) -> str:
        """Лид статьи по заголовку."""
        connection = self._connect()
        row = connection.execute(
            "SELECT lead FROM article WHERE title = ?", (title,)).fetchone()
        return str(row[0]) if row else ""

    # ── переразбор лида и извлечение связей ─────────────────────────

    def _parse_lead(self, lead: str) -> List[Dict]:
        """Переразобрать лид `TextTeacher`-ом и вернуть связи (словами).

        Возвращает список: `{child, rel, parent, polarity, modality}`.
        Разбор идёт на временном store, чтобы НИЧЕГО не писать в основную базу
        Amanda и не трогать золотой снимок. Ловим связи из `draft["synapses"]`
        (source/target — id), а id → слово даёт `draft["entities"]`.

        Один `TextTeacher` переиспользуется на все лиды (морфология грузится
        один раз); draft чистится между лидами, чтобы сущности одного лида
        не пересекались с другим.
        """
        if not lead or not lead.strip():
            return []
        if self._teacher is None:
            # Путь к движку Amanda — в sys.path уже должен быть (ROOT).
            from teachers.amanda_writer import AmandaWriter
            from teachers.train_text import TextTeacher
            self._parse_tmp = tempfile.mkdtemp(prefix="wiki_ver_")
            db = os.path.join(self._parse_tmp, "s.sqlite")
            self._teacher_store = Store(db)
            self._writer = AmandaWriter(
                base_path=db, draft_path=os.path.join(self._parse_tmp, "d.json"),
                store=self._teacher_store)
            self._teacher = TextTeacher(writer=self._writer)
            self._teacher.source_type = SOURCE_TYPE
        writer = self._writer
        teacher = self._teacher
        # Чистим draft между лидами: сущности и связи прошлого лида не нужны.
        writer.clear()
        try:
            teacher.train(lead, document_id=f"wiki:{lead[:32]}")
        except Exception:  # noqa: BLE001 - плохой лид не должен ронять поиск
            return []
        entities = dict(writer.draft.get("entities") or {})
        # id -> слово: берём первое слово леммы (у «злюка, злыдень» —
        # первое), нижний регистр.
        by_id: Dict[Any, str] = {}
        for lemma, meta in entities.items():
            entity_id = meta.get("id") if isinstance(meta, dict) else None
            if entity_id is None:
                continue
            by_id[entity_id] = _normalize_word(lemma.split(",")[0])
        out: List[Dict] = []
        for syn in writer.draft.get("synapses") or []:
            child = by_id.get(syn.get("source"))
            parent = by_id.get(syn.get("target"))
            if not child or not parent:
                continue
            out.append({
                "child": child,
                "rel": _rel_canonical(syn.get("rel", "")),
                "parent": parent,
                "polarity": int(syn.get("polarity", 1)),
                "modality": syn.get("modality", "must"),
            })
        # Инструментальный транзитивный вывод: «ведьма умеет летать (X)
        # на метле» — это ведьма CAN_DO X и X OBJECT_OF метла ⟹
        # ведьма CAN_DO метла. Лид разбирается целиком, связь выводится
        # из его разбора, счёт вхождений не ведётся.
        can = [s for s in out if s["rel"] in ("REL_CAN_DO", "CAN_DO")]
        # «летать OBJECT_OF метла» -> objects[летать] = метла
        objects = {s["child"]: s["parent"]
                   for s in out if s["rel"] == "OBJECT_OF"}
        for s in can:
            # ведьма CAN_DO летать + objects[летать] = метла
            # ⟹ ведьма CAN_DO метла (инструмент)
            tool = objects.get(s["parent"])
            if tool:
                out.append({
                    "child": s["child"], "rel": s["rel"],
                    "parent": tool, "polarity": s["polarity"],
                    "modality": s["modality"], "tool": tool,
                })
        return out

    # ── проверка кандидата ──────────────────────────────────────────

    def check(self, candidate: Dict) -> List[Evidence]:
        """Найти свидетельства Википедии для кандидата.

        ``candidate`` — словарь из `candidate_edge` (child, rel, parent,
        polarity, world). Возвращает список `Evidence` — лиды, где тот же
        разбор даёт ту же связь с той же полярностью И мир статьи совпадает
        с миром кандидата (п.3).

        Требование п.1: совпадение слов — лишь фильтр; решает переразбор лида.
        Требование D: лид с polarity=+1 НЕ подтверждает кандидата с polarity=-1
        (отрицание не превращается в подтверждение мифа).
        """
        child = _normalize_word(candidate.get("child", ""))
        rel = _rel_canonical(candidate.get("rel", ""))
        parent = _normalize_word(candidate.get("parent", ""))
        cand_polarity = int(candidate.get("polarity", 1))
        cand_world = str(candidate.get("world") or "real")
        if not child or not parent:
            return []
        # Требование D: отрицание не превращается в подтверждение мифа.
        # Разбор не извлекает отрицание в полярность — лид «кофе не вызывает
        # болезнь» и «кофе вызывает болезнь» дают одинаковое ребро +1. Честно
        # подтвердить ОТРИЦАТЕЛЬНУЮ связь лид не может, поэтому для
        # кандидата с polarity=-1 свидетельств НЕ выдаём (иначе лид с +1
        # стал бы «подтверждением» отрицания).
        if cand_polarity < 0:
            return []

        found: List[Evidence] = []
        for title, article_world in self._articles_with_both(child, parent):
            # п.3: мир статьи должен совпадать с миром кандидата.
            # Сказочная «ведьма CAN_DO метла» подтверждается только статьёй
            # в мире сказки; реальная — только в мире реальности.
            if article_world != cand_world:
                continue
            lead = self._lead_of(title)
            for parsed in self._parse_lead(lead):
                # Связь даёт лид? Переразбор может дать её ПРЯМО, а для
                # инструментальной связи (ведьма CAN_DO метла = «ведьма умеет
                # летать на метле») — ТРАНЗИТИВНО через глагол и объект.
                matched = self._link_matches(parsed, child, rel, parent,
                                             cand_polarity)
                if matched:
                    found.append(Evidence(
                        source=title, polarity=matched["polarity"],
                        rel_match=True, world_hint=article_world,
                        confidence=self._confidence_of(matched.get("modality")),
                        lead=lead[:400],
                    ))
                    break  # одна статья — одно свидетельство
        return found

    def _link_matches(self, parsed: Dict, child: str, rel: str, parent: str,
                      cand_polarity: int) -> Optional[Dict]:
        """Совпадает ли связь лида с кандидатом (тот же разбор).

        Прямое совпадение: разбор дал `child rel parent`. Для
        инструментальной связи (`CAN_DO`-стиль: «ведьма умеет летать на
        метле» = ведьма CAN_DO метла) допустим ТРАНЗИТИВНЫЙ вывод:
        `child CAN_DO X` и `X OBJECT_OF parent` ⟹ `child CAN_DO parent`.
        Полярность и `rel` должны совпасть в обоих случаях (п.1, D).
        """
        # Прямое совпадение: «метла — транспортное средство».  (C03)
        if (parsed.get("child") == child and parsed.get("parent") == parent
                and parsed.get("rel") == rel
                and parsed.get("polarity") == cand_polarity):
            return parsed
        # Транзитивный вывод по инструменту (C01/C02).
        if rel in ("REL_CAN_DO", "CAN_DO", "IS_USED_FOR") \
                and cand_polarity == 1 and parsed.get("polarity") == 1:
            if parsed.get("child") == child and parsed.get("rel") == rel:
                if parsed.get("tool", "") == parent:
                    return parsed
        return None

    def _confidence_of(self, modality: str) -> float:
        """Уверенность по модальности лида (may < must)."""
        table = {"must": 0.95, "may": 0.7,
                 "probably_not": 0.5, "not": 0.4}
        return float(table.get(str(modality or ""), 0.6))

    # ── добавление свидетельств к кандидату ─────────────────────────

    def apply(self, store: Store, edge_id: int, evidences: List[Evidence],
              doc: str = "ruwiki") -> int:
        """Добавить найденные свидетельства к кандидату (только добавление).

        Кладёт в `sources` кандидата по одному источнику на каждое
        свидетельство: `source_type=encyclopedia`, `pattern=wiki_lead`,
        `doc_hash` = хэш лида (независимый документ, G-логика сна), мир по
        категориям. Повышает по-прежнему сон.

        Возвращает число добавленных источников.
        """
        if not evidences:
            return 0
        added = 0
        edge = store.get_candidate_edge_by_id(edge_id)
        if not edge:
            return 0
        for ev in evidences:
            source = {
                "document": f"{doc}:{ev.source}",
                "doc_hash": _hash_text(ev.lead or ev.source),
                "source_type": ev.source_type,
                "pattern": PATTERN,
                "polarity": ev.polarity,
                "world_hint": ev.world_hint,
                "confidence": float(ev.confidence),
                "causal_marker": True,
                "extractor_version": "wiki_verifier",
                "sentence_hash": _hash_text(ev.lead or ev.source),
                "wiki_title": ev.source,
            }
            store.add_candidate_edge(
                edge["child"], edge["rel"], edge["parent"],
                polarity=int(edge["polarity"]), world=edge["world"],
                kind=edge["kind"], status="quarantine",
                source=source, trust=float(ev.confidence))
            added += 1
        return added


def _hash_text(text: str) -> str:
    """Отпечаток текста: два одинаковых лида — один документ (сна G-логика)."""
    import hashlib
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


class WiktionaryVerifier(WikiIndexVerifier):
    """Верификатор по определениям словаря (Викисловарь).

    Тот же интерфейс и логика, что у `WikiIndexVerifier`, но:
      * тип источника — `dictionary` (словарные определения весят больше всех,
        фаза 6, п.2);
      * ищет статью-определение по заголовку слова (в словаре слово = статья),
        а не статью с обоими леммами в лиде;
      * индекс по умолчанию — `data/wiktionary_index.sqlite` (фаза 5 строила
        только ruwiki; если словарного индекса нет — честно возвращает пусто).
    """

    DEFAULT_DICT_INDEX = os.path.join(ROOT, "data", "wiktionary_index.sqlite")

    def __init__(self, index_path: str = DEFAULT_DICT_INDEX):
        super().__init__(index_path)

    def check(self, candidate: Dict) -> List[Evidence]:
        """Свидетельства словарных определений для кандидата.

        Ищем статью-определение, чей заголовок — это `child` или `parent`,
        и в лиде-определении тот же разбор даёт ту же связь. Мир словаря
        обычно «реальность»; сказочные слова — по категориям определения.
        """
        child = _normalize_word(candidate.get("child", ""))
        rel = _rel_canonical(candidate.get("rel", ""))
        parent = _normalize_word(candidate.get("parent", ""))
        cand_polarity = int(candidate.get("polarity", 1))
        cand_world = str(candidate.get("world") or "real")
        if not child or not parent:
            return []
        if cand_polarity < 0:
            # То же правило D: отрицание не подтверждается словарём,
            # который не разбирает отрицание в полярность.
            return []
        # Статьи-определения по заголовку слова (child или parent).
        titles = self._definition_titles(child, parent, cand_world)
        found: List[Evidence] = []
        for title in titles:
            lead = self._lead_of(title)
            for parsed in self._parse_lead(lead):
                matched = self._link_matches(parsed, child, rel, parent,
                                             cand_polarity)
                if matched:
                    found.append(Evidence(
                        source=title, polarity=matched["polarity"],
                        source_type="dictionary",
                        rel_match=True,
                        world_hint=self._world_of_definition(title),
                        confidence=self._confidence_of(matched.get("modality")),
                        lead=lead[:400],
                    ))
                    break
        return found

    def _definition_titles(self, child: str, parent: str,
                           world: str) -> List[str]:
        """Заголовки определений-статей, чьё слово = child или parent.

        Словарь хранит заголовок-слово; для подтверждения связи ищем статью,
        у которой заголовок — это `child` (или `parent`), а определение
        содержит оба понятия. Мир — по категориям статьи (если их нет —
        «реальность»).
        """
        try:
            connection = self._connect()
        except FileNotFoundError:
            return []  # словарного индекса нет — честно пусто
        rows = connection.execute(
            "SELECT title FROM article WHERE lower(title) IN (?, ?) "
            "AND lower(title) IN ("
            "   SELECT l.title FROM lemma l WHERE l.lemma = ?"
            ") AND lower(title) IN ("
            "   SELECT l.title FROM lemma l WHERE l.lemma = ?)",
            (child, parent, parent, child)).fetchall()
        return [str(r[0]) for r in rows]

    def _world_of_definition(self, title: str) -> str:
        """Мир определения по его категориям (или `real`)."""
        try:
            connection = self._connect()
            row = connection.execute(
                "SELECT world FROM article WHERE title = ?",
                (title,)).fetchone()
            return str(row[0]) if row else "real"
        except Exception:  # noqa: BLE001
            return "real"
