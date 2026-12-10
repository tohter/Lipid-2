#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""СОН (Задание 3, фаза 4). Без интернета.

Запуск:
    python tools/sleep.py [--db путь] [--dry-run] [--json отчёт.json]

Сон не учит новому и не читает текст: он наводит порядок в том, что уже лежит
в карантине (`candidate_edge`). Семь операций в жёстком порядке — порядок
проверяется тестами, потому что от него зависит результат.

   1. пересчёт счётчиков по происхождению (независимость по `doc_hash`);
   2. доверие как объединение свидетельств (шумное ИЛИ);
   3. конфликты полярности — обе стороны в `held`;
   4. проверка типов аргументов по базе — нарушение даёт `figurative`;
   5. обобщение по аналогии — кандидат на уровне класса (`by_analogy`);
   6. затухание — старое одиночное без подтверждений в `rejected`;
   7. повышение — прошедшее правила в `promoted`, конфликт с базой в `held`.

Пороги и веса — в `data/sleep_config.json`. В коде их нет: сон — тоже движок,
а движок ничего не знает, всё поведение задаётся данными.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
sys.path.insert(0, ROOT)

from engine import router as route_module  # noqa: E402
from engine.store import open_store_for_base  # noqa: E402

STATUS_QUARANTINE = "quarantine"
STATUS_PROMOTED = "promoted"
STATUS_REJECTED = "rejected"
STATUS_FIGURATIVE = "figurative"
STATUS_HELD = "held"


# ── 1. Счётчики и независимость ─────────────────────────────────────

def independent_documents(sources: List[Dict]) -> int:
    """Сколько НЕЗАВИСИМЫХ документов: по `doc_hash`, а не по числу записей.

    Пять копий одного текста с разными `document` и одним `doc_hash` — это
    ОДИН документ (кейсы G01–G03 эталона). Если хэша нет — считаем по
    `document`; нет и его — запись не подтверждает ничего.
    """
    hashes = set()
    names = set()
    for source in sources or []:
        digest = source.get("doc_hash") or source.get("document_hash")
        if digest:
            hashes.add(str(digest))
        elif source.get("document"):
            names.add(str(source["document"]))
    return len(hashes) + len(names)


def distinct_patterns(sources: List[Dict]) -> int:
    """Сколько различных шаблонов извлечения подтверждают связь."""
    return len({str(s.get("pattern")) for s in sources or []
                if s.get("pattern")})


# ── 2. Доверие ──────────────────────────────────────────────────────

def union_trust(sources: List[Dict],
                config: Optional[Dict] = None) -> float:
    """Доверие как объединение независимых свидетельств (шумное ИЛИ).

        trust = 1 - Π(1 - вес_источника × уверенность_i)

    Повторы одного `doc_hash` не добавляют уверенности: в произведение идёт
    только САМОЕ СИЛЬНОЕ свидетельство от каждого независимого документа.
    Иначе десять копий одного форумного поста «доказывали» бы что угодно.
    """
    config = config or route_module.load_config()
    best: Dict[str, float] = {}
    for index, source in enumerate(sources or []):
        weight = route_module.source_weight(source.get("source_type"), config)
        confidence = float(source.get("confidence", 0.0) or 0.0)
        evidence = max(0.0, min(1.0, weight * confidence))
        key = str(source.get("doc_hash") or source.get("document")
                  or f"#{index}")
        best[key] = max(best.get(key, 0.0), evidence)
    remaining = 1.0
    for value in best.values():
        remaining *= (1.0 - value)
    return round(1.0 - remaining, 6)


# ── 3. Конфликты полярности ─────────────────────────────────────────

def _sources_of(edges: List[Dict]) -> List[Dict]:
    """Собрать свидетельства всех связей группы в один список."""
    collected: List[Dict] = []
    for edge in edges:
        sources = edge.get("sources") or []
        if isinstance(sources, str):
            try:
                sources = json.loads(sources)
            except (TypeError, ValueError):
                sources = []
        collected.extend(s for s in sources if isinstance(s, dict))
    return collected


def polarity_groups(edges: List[Dict]) -> Dict[Tuple, Dict[int, List[Dict]]]:
    """Сгруппировать связи по (ребёнок, отношение, родитель, мир), затем по знаку."""
    groups: Dict[Tuple, Dict[int, List[Dict]]] = {}
    for edge in edges:
        key = (edge["child"], edge["rel"], edge["parent"], edge["world"])
        groups.setdefault(key, {}).setdefault(int(edge["polarity"]), [])
        groups[key][int(edge["polarity"])].append(edge)
    return groups


def resolve_conflicts(edges: List[Dict], config: Dict,
                      stats: Dict) -> Dict[int, str]:
    """Решить споры полярности: (id связи -> новый статус).

    Правило эталона (кейсы D): положительная связь НЕ повышается, если
    отрицаний больше по весу. Более доверенная сторона решает спор; при
    близком доверии обе стороны уходят в `held` — в базе противоречий не
    создаём.
    """
    decided: Dict[int, str] = {}
    margin = float((config.get("sleep") or {}).get("conflict_margin", 0.15))
    for key, by_polarity in polarity_groups(edges).items():
        if len(by_polarity) < 2:
            continue
        trusts = {polarity: union_trust(_sources_of(items), config)
                  for polarity, items in by_polarity.items()}
        best_polarity = max(trusts, key=lambda p: trusts[p])
        best_trust = trusts[best_polarity]
        others = [value for polarity, value in trusts.items()
                  if polarity != best_polarity]
        winner = best_polarity if (not others
                                   or best_trust - max(others) >= margin) else None
        for polarity, items in by_polarity.items():
            for edge in items:
                if winner is None or polarity != winner:
                    decided[int(edge["id"])] = STATUS_HELD
                    stats["held"] = stats.get("held", 0) + 1
    return decided


# ── 4. Проверка типов аргументов ────────────────────────────────────

def base_facts(base_before: List[Dict]) -> List[Dict]:
    """Факты «до сна» как список связей (что уже надёжно известно)."""
    return [dict(fact) for fact in base_before or []]


def known_classes(facts: List[Dict], word: str) -> set:
    """Классы (родители) слова по фактам базы: «щука IS_A рыба» -> {рыба}."""
    classes = set()
    for fact in facts:
        if (str(fact.get("src", "")).lower() == str(word).lower()
                and str(fact.get("rel", "")).upper() in ("IS_A", "ISA",
                                                         "REL_IS_A",
                                                         "SUBCLASS_OF")
                and fact.get("dst")):
            classes.add(str(fact["dst"]).lower())
    return classes


def agents_that_can(facts: List[Dict], rel: str, target: str) -> set:
    """Кто в базе уже умеет/делает `rel` с `target`: агенты известной связи."""
    agents = set()
    for fact in facts:
        if (str(fact.get("rel", "")).upper() == str(rel).upper()
                and str(fact.get("dst", "")).lower() == str(target).lower()
                and fact.get("src")):
            agents.add(str(fact["src"]).lower())
    return agents


def violates_types(edge: Dict, facts: List[Dict]) -> bool:
    """Нарушает ли связь типы аргументов относительно базы.

    Правило эталона (кейсы H): если в базе такая связка уже есть у ДРУГИХ
    агентов, а наш агент не относится ни к их классам, ни к ним самим —
    это метафора («время летит», «слова режут», «душа поёт»).

    Если такой связки в базе нет — судить не по чему, нарушения нет: сон не
    выдумывает запреты. Иначе новые верные факты отклонялись бы пачками.
    """
    rel = str(edge.get("rel", "")).upper()
    target = str(edge.get("parent", "")).lower()
    agent = str(edge.get("child", "")).lower()
    known_agents = agents_that_can(facts, rel, target)
    if not known_agents:
        return False          # не с чем сравнивать — не приговор
    if agent in known_agents:
        return False          # сам агент уже был замечен
    agent_classes = known_classes(facts, agent)
    if agent_classes & known_agents:
        return False          # агент относится к классу умеющих
    # Расширим классы агента на один шаг вверх: у класса «птица» может быть
    # предок «животное», и это тоже объясняет способность.
    for known in list(known_agents):
        for fact in facts:
            if (str(fact.get("src", "")).lower() == known
                    and str(fact.get("rel", "")).upper() in ("IS_A", "ISA")
                    and fact.get("dst")):
                if str(fact["dst"]).lower() in agent_classes:
                    return False
    return True


# ── 5. Обобщение по аналогии ────────────────────────────────────────

def by_analogy(facts: List[Dict], stats: Dict,
               config: Dict) -> List[Dict]:
    """Связки, общие для ≥ k членов одного класса — кандидаты на класс.

    Пример эталона (I01): «щука — рыба», «судак — рыба», «окунь — рыба», и у
    всех трёх есть `HAS_PART → плавательный пузырь`. Тогда рождается
    КАНДИДАТ «рыба HAS_PART плавательный пузырь» с флагами `by_analogy` и
    `derived`, модальностью `may` и статусом `quarantine`: собственным
    подтверждением он не считается и в базу сам не идёт.
    """
    settings = config.get("sleep") or {}
    min_members = int(settings.get("analogy_min_members", 3))
    members: Dict[Tuple[str, str, str], set] = {}
    for fact in facts:
        agent = str(fact.get("src", "")).lower()
        rel = str(fact.get("rel", "")).upper()
        target = str(fact.get("dst", "")).lower()
        if not (agent and rel and target):
            continue
        # Класс не может быть своим же членом: «рыба IS_A рыба» — не факт.
        if rel in ("IS_A", "ISA"):
            continue
        for cls in known_classes(facts, agent):
            members.setdefault((cls, rel, target), set()).add(agent)
    created = []
    for (cls, rel, target), agents in members.items():
        if len(agents) < min_members:
            continue
        # Класс не должен уже иметь связку сам: иначе это не аналогия.
        if any(str(f.get("src", "")).lower() == cls
               and str(f.get("rel", "")).upper() == rel
               and str(f.get("dst", "")).lower() == target for f in facts):
            continue
        created.append({"child": cls, "rel": rel, "parent": target,
                        "members": sorted(agents)})
        stats["analogy"] = stats.get("analogy", 0) + 1
    return created


# ── 6. Затухание ────────────────────────────────────────────────────

def is_stale(edge: Dict, config: Dict) -> bool:
    """Пора ли отклонять по сроку давности.

    Возраст приходит в происхождении как `age_days` (так задан эталон) или
    считается от `last_seen`. Одноразовым считается связь с одним независимым
    документом и одним шаблоном: подтверждённую не затухаем.
    """
    settings = config.get("sleep") or {}
    ttl = float(settings.get("ttl_days", 180))
    age = edge_age_days(edge)
    if age is None:
        return False
    one_off = (int(edge.get("n_documents") or 0) <= 1
               and int(edge.get("n_patterns") or 0) <= 1)
    return one_off and age >= ttl


def edge_age_days(edge: Dict) -> Optional[float]:
    """Возраст самого свежего (наименьшего) свидетельства в днях."""
    ages = [float(s["age_days"]) for s in edge.get("sources") or []
            if s.get("age_days") is not None]
    if ages:
        return min(ages)
    return None


# ── 7. Повышение ────────────────────────────────────────────────────

def promotable(edge: Dict, facts: List[Dict],
               config: Optional[Dict] = None) -> Tuple[bool, str]:
    """Проходит ли связь правила повышения. Возвращает (можно, причина).

    Правила эталона (кейс A, F):
      A. ≥ `min_documents` независимых документов и ≥ `min_patterns` разных
         шаблонов при `causal_marker`;
      F. ≥1 доверенный тип (энциклопедия/словарь/учебник) с шаблоном
         определения и уверенностью не ниже `trusted_min_trust`.

    Не проходят пустые множества: три копии одного хэша — один документ (G).
    Эпизодная последовательность (`causal_marker=false`) не повышается (E).
    """
    config = config or route_module.load_config()
    settings = config.get("sleep") or {}
    sources = edge.get("sources") or []
    n_docs = int(edge.get("n_documents") or 0)
    n_patterns = int(edge.get("n_patterns") or 0)
    has_causal = any(bool(s.get("causal_marker")) for s in sources)

    # F: одно надёжное определение из доверенного источника.
    trusted_types = set(settings.get("trusted_source_types") or [])
    min_trust = float(settings.get("trusted_min_trust", 0.85))
    definition_patterns = settings.get("definition_patterns")
    for source in sources:
        if str(source.get("source_type")) not in trusted_types:
            continue
        if definition_patterns is not None:
            is_definition = str(source.get("pattern")) in set(definition_patterns)
        else:
            is_definition = "definition" in str(source.get("pattern", "")).lower()
        if is_definition and float(source.get("confidence", 0.0)) >= min_trust:
            return True, "trusted_definition"

    # A: достаточно независимых свидетельств и разных шаблонов.
    if (n_docs >= int(settings.get("min_documents", 3))
            and n_patterns >= int(settings.get("min_patterns", 2))
            and (has_causal or not settings.get("require_causal_marker", True))):
        return True, "multi_evidence"

    return False, "insufficient"


def conflicts_with_base(edge: Dict, facts: List[Dict]) -> bool:
    """Противоречит ли связь надёжной записи базы.

    Смотрим два случая:
      * тот же (src, rel, dst), но противоположная полярность;
      * другой `IS_A` у того же ребёнка с доверием выше нашего («кит —
        млекопитающее» в базе, а проза говорит «кит — рыба»).

    Мир учитывается: «в сказке метла — транспортное средство» не спорит с
    реальным «метла — уборочный инвентарь» (кейс C03). Спор бывает только
    внутри одного мира.
    """
    rel = str(edge.get("rel", "")).upper()
    polarity = int(edge.get("polarity", 1))
    child = str(edge.get("child", "")).lower()
    parent = str(edge.get("parent", "")).lower()
    world = str(edge.get("world") or "real")
    for fact in facts:
        f_rel = str(fact.get("rel", "")).upper()
        f_src = str(fact.get("src", "")).lower()
        f_dst = str(fact.get("dst", "")).lower()
        f_world = str(fact.get("world") or "real")
        if f_src != child or f_world != world:
            continue
        # Тот же факт с другим знаком — прямой спор (J01: база говорит
        # «твёрдый», проза — «не твёрдый»).
        if (f_rel == rel and f_dst == parent
                and int(fact.get("polarity", 1)) != polarity):
            return True
        # Другой класс у того же ребёнка: «кит — рыба» против «кит —
        # млекопитающее» (J02). Судит только более доверенная база.
        if (rel in ("IS_A", "ISA") and f_rel in ("IS_A", "ISA")
                and f_dst != parent
                and float(fact.get("trust", 1.0)) >= float(edge.get("trust", 0))):
            return True
    return False


# ── Главный цикл ────────────────────────────────────────────────────

def run_sleep(store, config: Optional[Dict] = None,
              dry_run: bool = False,
              base_before: Optional[List[Dict]] = None) -> Dict:
    """Выполнить сон. Возвращает отчёт; при `dry_run` база не меняется."""
    config = config or route_module.load_config()
    facts = base_facts(base_before or [])
    stats: Dict[str, Any] = {
        "promoted": 0, "held": 0, "rejected": 0, "figurative": 0,
        "quarantine": 0, "analogy": 0,
    }
    # 0. Верификация плагином (фаза 6): если индекс Википедии есть, добавить
    #    его свидетельства к кандидатам карантина. ДЕЛАЕТСЯ ДО снимка edges:
    #    `verify_candidates` пишет в store, дальше `get_candidate_edges`
    #    вернёт обновлённые кандидаты и `refresh_sources` пересчитает их.
    #    В прогоне эталона (sandbox) индекса нет — шаг тихо пропускается,
    #    метрики сна не меняются.
    verify_candidates(store, config)

    edges = store.get_candidate_edges(limit=100000)
    if not edges:
        # Аналогию строим и при пустом карантине: она растёт из фактов базы,
        # а не из спорных связей.
        analogies = by_analogy(facts, stats, config)
        if not dry_run:
            write_analogies(store, analogies, config)
        return {"stats": stats, "examples": {}, "dry_run": dry_run,
                "total": 0, "analogies": analogies}

    # 1-2. Пересчёт доверия по происхождению.
    refresh_sources(edges, config)

    # 3. Споры полярности.
    conflict_status = resolve_conflicts(edges, config, stats)

    decisions: Dict[int, str] = {}
    for edge in edges:
        edge_id = int(edge["id"])
        if edge_id in conflict_status:
            decisions[edge_id] = conflict_status[edge_id]
            continue
        if edge.get("status") in (STATUS_PROMOTED,):
            decisions[edge_id] = STATUS_PROMOTED
            continue
        # Обобщение по аналогии — уже гипотеза (`derived`, `may`). Она родилась
        # из связей, доказанных у членов класса, и в этом смысле НЕ метафора:
        # проверка типов отнесла бы «инструмент CAN_DO резать» к фигуральному,
        # потому что сам класс «инструмент» нигде не был агентом. Второй
        # прогон переводил бы гипотезу в другой статус — сон перестал бы быть
        # идемпотентным. Такие связи только повышаются по общим правилам.
        if edge.get("derived") or edge.get("by_analogy"):
            ok, _reason = promotable(edge, facts, config)
            decisions[edge_id] = STATUS_PROMOTED if ok else STATUS_QUARANTINE
            stats["promoted" if ok else "quarantine"] += 1
            continue
        # 4. Метафора: нарушение типов аргументов.
        if violates_types(edge, facts):
            decisions[edge_id] = STATUS_FIGURATIVE
            stats["figurative"] += 1
            continue
        # 4б. Прямой спор с надёжной записью базы — удержать, не повышать.
        #     Проверка стоит ДО повышения: даже непрошедшее правила
        #     отрицание не остаётся в карантине, если база говорит обратное
        #     (кейс J01).
        if conflicts_with_base(edge, facts) and not is_stale(edge, config):
            decisions[edge_id] = STATUS_HELD
            stats["held"] += 1
            continue
        # 7. Повышение.
        ok, reason = promotable(edge, facts, config)
        if ok:
            if conflicts_with_base(edge, facts):
                decisions[edge_id] = STATUS_HELD
                stats["held"] += 1
            else:
                decisions[edge_id] = STATUS_PROMOTED
                stats["promoted"] += 1
            continue
        # 6. Затухание.
        if is_stale(edge, config):
            decisions[edge_id] = STATUS_REJECTED
            stats["rejected"] += 1
            continue
        decisions[edge_id] = STATUS_QUARANTINE
        stats["quarantine"] += 1

    # 5. Обобщение по аналогии: факты базы ПЛЮС то, что повышено этим сном
    #    (щука/судак/окунь получили HAS_PART только что — без них аналогии
    #    на класс «рыба» не было бы, кейс I01).
    promoted_facts = facts + [
        {"src": edge["child"], "rel": edge["rel"],
         "dst": edge["parent"], "trust": 1.0}
        for edge in edges if decisions.get(int(edge["id"])) == STATUS_PROMOTED]
    analogies = by_analogy(promoted_facts, stats, config)

    if not dry_run:
        apply_decisions(store, decisions, config)
        write_analogies(store, analogies, config)

    return {"stats": stats, "examples": examples(edges, decisions),
            "dry_run": dry_run, "total": len(edges),
            "analogies": analogies}


def verify_candidates(store, config: Dict) -> int:
    """Добавить свидетельства Википедии кандидатам карантина (фаза 6).

    Верификация ТОЛЬКО добавляет: для каждого кандидата карантина вызывается
    `WikiIndexVerifier.check`; найденные лиды добавляются в `sources` через
    `WikiIndexVerifier.apply`. Повышает по-прежнему сон.

    Шаг опционален: если индекс Википедии отсутствует (в т.ч. в прогоне
    эталона, где sandbox не копирует 9-ГБ индекс), он тихо пропускается.
    Кандидаты уже решённых статусов (promoted/held/rejected) не трогаем.
    Возвращает число добавленных источников.
    """
    index_path = config.get("wiki_index_path")
    if not index_path or not os.path.exists(index_path):
        # Верификация — опциональный дорогой шаг (индекс Википедии ~9 ГБ).
        # Он запускается ТОЛЬКО когда путь к индексу явно передан в config
        # (`wiki_index_path`). Иначе (обычный `run_sleep`, эталон, тесты)
        # шаг тихо пропускается — а не грузит 9-ГБ индекс по умолчанию.
        return 0
    try:
        from tools.wiki_verifier import WikiIndexVerifier
    except Exception:  # noqa: BLE001 - верификатор не должен ронять сон
        return 0
    verifier = WikiIndexVerifier(index_path)
    added = 0
    try:
        edges = store.get_candidate_edges(status=STATUS_QUARANTINE,
                                          limit=100000)
        for edge in edges:
            # Пропускаем уже решённые сном (status может отличаться от
            # quarantine внутри снимка).
            if edge.get("status") not in (STATUS_QUARANTINE,):
                continue
            evidences = verifier.check(edge)
            if evidences:
                added += verifier.apply(store, int(edge["id"]), evidences)
    finally:
        verifier.close()
    return added


def refresh_sources(edges: List[Dict], config: Dict) -> None:
    """Пересчитать счётчики и доверие на месте (в памяти), не тратя запросов."""
    for edge in edges:
        sources = edge.get("sources") or []
        edge["n_documents"] = independent_documents(sources)
        edge["n_patterns"] = distinct_patterns(sources)
        edge["trust"] = union_trust(sources, config)


def apply_decisions(store, decisions: Dict[int, str], config: Dict) -> None:
    """Записать статусы и причины в базу."""
    for edge_id, status in decisions.items():
        store.update_candidate_edge(
            edge_id, status=status,
            provenance_note={"decided_by": "sleep",
                             "decided_at": _now()})


def write_analogies(store, analogies: List[Dict], config: Dict) -> None:
    """Завести кандидатов на уровне класса (`by_analogy`, `derived`, `may`)."""
    for item in analogies:
        store.add_candidate_edge(
            item["child"], item["rel"], item["parent"],
            modality="may", kind="generic", status=STATUS_QUARANTINE,
            by_analogy=True, derived=True,
            source={"pattern": "by_analogy",
                    "doc_hash": "analogy:" + ",".join(item["members"]),
                    "source_type": "dictionary"},
            trust=0.0)


def examples(edges: List[Dict], decisions: Dict[int, str],
             limit: int = 50) -> Dict[str, List[Dict]]:
    """До 50 примеров на каждый статус для отчёта."""
    out: Dict[str, List[Dict]] = {}
    for edge in edges:
        status = decisions.get(int(edge["id"]))
        if not status:
            continue
        bucket = out.setdefault(status, [])
        if len(bucket) < limit:
            bucket.append({"child": edge["child"], "rel": edge["rel"],
                           "parent": edge["parent"],
                           "polarity": edge["polarity"],
                           "trust": edge.get("trust"),
                           "documents": edge.get("n_documents")})
    return out


def _now() -> str:
    """Текущий момент в ISO — для отметки решения."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def format_report(report: Dict) -> str:
    """Человеческий отчёт о сне."""
    stats = report["stats"]
    lines = ["=== СОН ===", f"связей в карантине: {report['total']}", ""]
    for key in ("promoted", "held", "rejected", "figurative", "quarantine",
                "analogy"):
        lines.append(f"  {key:<12} {stats.get(key, 0)}")
    for status, items in sorted((report.get("examples") or {}).items()):
        if not items:
            continue
        lines.append("")
        lines.append(f"--- примеры {status} (до 50) ---")
        for item in items:
            lines.append(f"  {item['child']} {item['rel']} {item['parent']} "
                         f"[pol {item['polarity']}, trust "
                         f"{item['trust']}, docs {item['documents']}]")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Сон: разбор карантина")
    parser.add_argument("--db", default=None, help="путь к SQLite")
    parser.add_argument("--dry-run", action="store_true",
                        help="показать решения, ничего не записывая")
    parser.add_argument("--json", dest="json_out", default=None)
    args = parser.parse_args(argv)

    store = open_store_for_base(args.db or os.path.join(ROOT, "data",
                                                        "lipid_base.json"))
    try:
        report = run_sleep(store, dry_run=args.dry_run)
    finally:
        store.close()
    print(format_report(report))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=1, default=str)
        print(f"\nмашинный отчёт: {args.json_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
