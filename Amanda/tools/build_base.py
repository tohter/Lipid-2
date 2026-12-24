#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""СБОРКА БАЗЫ: текст -> учитель -> RuWordNet -> Википедия (без хардкода).

Один прогон для проверки вопроса «почему автомобиль остановился на красный?».

Порядок слоёв (дешёвое сначала):
  1. ТЕКСТ.      TextTeacher читает текст: понятия, определения, связи,
                 запрет -> PREVENTS, субстантивированное прилагательное.
  2. RuWordNet.  Для КАЖДОГО понятия текста (не для списка слов в коде):
                 гипероним -> parent + IS_A, синонимы, связанные (relate),
                 домен (DOMAIN); пара понятий -> кратчайший путь (≤depth).
  2b. Викисловарь. Локальный индекс: толкование понятия (description) и
                 упоминание других понятий в толковании -> relate с цитатой.
  3. Википедия.  Для каждой ПАРЫ понятий: локальный индекс -> статьи, где
                 оба слова в заголовке/lead -> полный текст (дамп, один
                 проход по индексу) -> ПРЕДЛОЖЕНИЯ с обоими словами ->
                 их читает тот же TextTeacher (его же анализаторы:
                 запрет -> PREVENTS и т.д.) -> связи с цитатой.

Ничего не пишется в базу проекта: результат ложится в --out (по умолчанию
`data/lipid_base.json` только по явному --write).

Запуск:
  python tools/build_base.py --text /tmp/probe_text.txt --out /tmp/base.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Dict, List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

os.environ.setdefault("AMANDA_OFFLINE", "1")


def _empty_base() -> Dict:
    return {"entities": {}, "synapses": []}


_LAST_QUOTES: List[str] = []
# Спорные карточки текущей сборки (из mine_links) — уходят в карантин (§10)
_SPORNYE_CARDS: List[Dict] = []


def _article_is_incident(title: str) -> bool:
    """Статья о СЛУЧАЕ, а не о теме? (ФИЛЬТР 3 — КАТЕГОРИИ)

    «Теракт в Анкаре (февраль 2016)», «Убийство Тупака Шакура» — рассказ
    об одном событии. По совстречаемости слов их не отличить от правила,
    а категории Вики говорят прямо: «Террористические акты 2016 года»,
    «Убийства, совершённые в 1996 году».

    Список начал категорий — в данных (`data/wiki_config.json`,
    `incident_by_category`), не в коде: решение «что такое случай»
    принадлежит хозяину.

    Нет категорий / нет файла — считаем, что статья годна (лучше
    пропустить фильтр, чем потерять знание).
    """
    try:
        from tools import wiki_search as ws
        with open(os.path.join(_ROOT, "data", "wiki_config.json"),
                  encoding="utf-8") as f:
            cfg = json.load(f)
        prefixes = [str(p).lower()
                    for p in (cfg.get("incident_by_category") or [])]
        if not prefixes:
            return False
        row = ws.article_row(title) or {}
        cats = row.get("categories") or []
    except Exception:  # noqa: BLE001 - фильтр вспомогательный
        return False
    for name in cats:
        low = str(name).lower()
        for prefix in prefixes:
            if low.startswith(prefix):
                return True
    return False


def _sentence_ok(sentence: str, teacher) -> bool:
    """Можно ли учить учителя на этом предложении?

    ФИЛЬТР 1 — ЯРЛЫК (engine.labels): единичный случай и прямая речь
    (`kind == "episode"`) знанием не становятся, даже если напечатаны в
    энциклопедии. Именно из такого предложения ("на красный сигнал
    светофора остановился транспорт с военным персоналом Генерального
    штаба Турции") в базу лезли `остановиться OBJECT_OF военный`
    и `сигнал REL_CAN_DO остановиться`.

    Список эпизодных видов берётся из конфига маршрутизатора
    (`routing.episode_kinds`), а не из кода: решение "что такое эпизод"
    уже записано в данных.

    Возвращает True, если предложение можно разбирать на связи.
    """
    if not (sentence or "").strip():
        return False
    try:
        from engine import router as route_module
        rules = route_module.load_config().get("routing") or {}
        episode_kinds = set(rules.get("episode_kinds") or ["episode"])
        drop_kinds = set(rules.get("drop_kinds") or [])
        from engine import labels as label_module
        from teachers import train_text as tt_module
        tokens = teacher._tokens_with_morph(sentence)
        lb = label_module.label_sentence(tokens, sentence,
                                         tt_module._MORPH)
    except Exception:  # noqa: BLE001 - фильтр вспомогателен: не портим обучение
        return True
    if (lb.kind or "") in episode_kinds:
        return False            # единичный случай/реплика — не знание
    if (lb.kind or "") in drop_kinds:
        return False            # объём: лишнее не пишем
    if getattr(lb, "speech", False):
        return False            # прямая речь персонажа — тоже эпизод
    return True


def _attach_quotes(teacher, quotes: List[str]) -> int:
    """Приписать связям без цитаты предложение-источник."""
    draft = teacher.writer.draft
    id2lem = teacher.writer.id_to_lemmas()
    low = [q.lower() for q in quotes]
    n = 0
    for s in draft.get("synapses", []):
        if s.get("quote"):
            continue
        a = (id2lem.get(int(s.get("source"))) or "").lower()
        b = (id2lem.get(int(s.get("target"))) or "").lower()
        stem_a = a[:max(4, len(a) - 2)] if a else ""
        stem_b = b[:max(4, len(b) - 2)] if b else ""
        best = ""
        for q, ql in zip(quotes, low):
            hit = (stem_a and stem_a in ql) + (stem_b and stem_b in ql)
            if hit == 2:
                best = q
                break
            if hit == 1 and not best:
                best = q
        if best:
            s["quote"] = best[:240]
            s["source_type"] = "wiki"
            n += 1
    return n


def _already_related(writer, ia, ib) -> bool:
    """Есть ли уже связь между двумя id (синапс или relate в любую сторону)."""
    ia, ib = int(ia), int(ib)
    for s in writer.draft.get("synapses", []):
        pair = (int(s.get("source") or 0), int(s.get("target") or 0))
        if pair in ((ia, ib), (ib, ia)):
            return True
    ents = writer.draft.get("entities", {})
    for card in ents.values():
        if not isinstance(card, dict):
            continue
        if int(card.get("id") or 0) == ia:
            names = card.get("relate") or []
            if any(isinstance(x, dict) and x.get("target") == ib
                   for x in names):
                return True
            for x in names:
                if not isinstance(x, str):
                    continue
                for name, other in ents.items():
                    if isinstance(other, dict) and int(other.get("id") or 0) == ib:
                        if x == name:
                            return True
        if int(card.get("id") or 0) == ib:
            names = card.get("relate") or []
            if any(isinstance(x, dict) and x.get("target") == ia
                   for x in names):
                return True
            for x in names:
                if not isinstance(x, str):
                    continue
                for name, other in ents.items():
                    if isinstance(other, dict) and int(other.get("id") or 0) == ia:
                        if x == name:
                            return True
    return False


def _link_cooccur(mw, concepts, quotes, writer, log, min_count: int = 2):
    """relate для понятий, которые сходятся в предложениях Википедии."""
    items = mw.cooccur(concepts, quotes, min_count=min_count)
    n = 0
    for it in items:
        a, b = it["a"], it["b"]
        ca = writer._entity_cache.get(a) or {}
        cb = writer._entity_cache.get(b) or {}
        ia, ib = ca.get("id"), cb.get("id")
        if not ia or not ib or ia == ib:
            continue
        # уже связано любым ребром — не дублируем
        if _already_related(writer, ia, ib):
            continue
        weight = min(200, 100 + 20 * int(it["count"]))
        if writer.add_relate(int(ia), int(ib), weight=weight,
                             quote=(it.get("quote") or "")[:240],
                             source_type="wiki",
                             condition="cooccur:%d" % int(it["count"]),
                             origin="wiki"):
            n += 1
    if n:
        log("   совместная встреча: +%d связей relate (из %d пар)" %
            (n, len(items)))
    return n


def _link_wikt(writer, concepts, log):
    """Локальный Викисловарь: толкования и упоминания понятий в них -> relate."""
    path = os.path.join(_ROOT, "textbooks", "wiki", "wiktionary_index.sqlite")
    if not os.path.exists(path):
        return 0
    import sqlite3
    conn = None
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        leads = {}
        for c in concepts:
            variants = {c.lower(), c.lower().replace("ё", "е"),
                        c.lower().replace("е", "ё")}
            row = None
            for v in variants:
                row = conn.execute(
                    "SELECT title, lead FROM article WHERE lower(title) = ?",
                    (v,)).fetchone()
                if row:
                    break
            if row and (row[1] or "").strip():
                leads[c] = (row[0], row[1].strip())
        # толкование в пустую карточку — знание из словаря
        n_desc = 0
        for c, (_title, lead) in leads.items():
            card = writer._entity_cache.get(c) or {}
            if not card.get("description"):
                writer.add_entity(c, {"description": lead[:220]})
                n_desc += 1
        # упоминание другого понятия в толковании — контекстная связь relate
        n_rel = 0
        cset = list(concepts)
        for c, (_title, lead) in leads.items():
            low = lead.lower()
            ca = writer._entity_cache.get(c) or {}
            ia = ca.get("id")
            if not ia:
                continue
            for other in cset:
                if other == c:
                    continue
                stem = other.lower()
                if len(stem) > 5:
                    stem = stem[:-1]
                if len(stem) < 4 or stem not in low:
                    continue
                cb = writer._entity_cache.get(other) or {}
                ib = cb.get("id")
                if not ib or _already_related(writer, ia, ib):
                    continue
                if writer.add_relate(int(ia), int(ib), weight=90,
                                     quote=lead[:240], source_type="wikt",
                                     condition="definition_mention",
                                     origin="wikt"):
                    n_rel += 1
        if leads:
            log("   Викисловарь: толкований %d (новых %d), связей relate %d" %
                (len(leads), n_desc, n_rel))
        return n_rel
    except Exception:  # noqa: BLE001 - слой источника вспомогательный
        return 0
    finally:
        if conn is not None:
            conn.close()


def _prune_orphan_actions(writer, log) -> int:
    """Убрать из черновика карточки-действия, не участвующие ни в одной связи."""
    ents = writer.draft.get("entities", {}) or {}
    id2lem = {int(m["id"]): k for k, m in ents.items()
              if isinstance(m, dict) and "id" in m}
    used = set()
    for s in writer.draft.get("synapses", []) or []:
        used.add(id2lem.get(int(s.get("source") or 0), ""))
        used.add(id2lem.get(int(s.get("target") or 0), ""))
    for k, m in ents.items():
        if not isinstance(m, dict):
            continue
        for rl in m.get("relate") or []:
            target = rl.get("target") if isinstance(rl, dict) else rl
            if target in ents:
                used.add(k)
                used.add(str(target).lower())
    drop = []
    for name, card in ents.items():
        if not isinstance(card, dict) or card.get("kind") != "action":
            continue
        if name in used:
            continue
        if card.get("relate") or card.get("parent"):
            continue
        drop.append(name)
    for name in drop:
        ents.pop(name, None)
        writer._entity_cache.pop(name, None)
    if drop:
        log("   гигиена: убрано голых действий %d" % len(drop))
    return len(drop)


def build(text: str, out_path: str, depth: int = 1,
          wiki: bool = True, wiki_limit: int = 2,
          wiki_online: bool = False, train_sentences: bool = True,
          log=print) -> Dict:
    """Собрать базу из текста и источников. Возвращает словарь-базу."""
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher
    from engine.store import open_store_for_base

    base_path = out_path
    draft_path = out_path + ".draft"
    with open(base_path, "w", encoding="utf-8") as f:
        json.dump(_empty_base(), f, ensure_ascii=False)
    with open(draft_path, "w", encoding="utf-8") as f:
        json.dump(_empty_base(), f, ensure_ascii=False)

    store = open_store_for_base(base_path)
    writer = AmandaWriter(base_path=base_path, draft_path=draft_path,
                          store=store)
    teacher = TextTeacher(writer=writer)

    # ── слой 1: текст ───────────────────────────────────────────────
    stats = teacher.train(text) or {}
    log("1. текст: сущностей %s, синапсов %s" %
        (len(writer.draft.get("entities", {})),
         len(writer.draft.get("synapses", []))))

    def _used_in_text(cards, syns) -> set:
        """Имена/ id, реально участвующие в связях текстового слоя."""
        id2lem = {int(m["id"]): k for k, m in cards.items()
                  if isinstance(m, dict) and "id" in m}
        used = set()
        for s in syns:
            used.add(id2lem.get(int(s.get("source") or 0), ""))
            used.add(id2lem.get(int(s.get("target") or 0), ""))
        for k, m in cards.items():
            if not isinstance(m, dict):
                continue
            for rl in m.get("relate") or []:
                target = rl.get("target") if isinstance(rl, dict) else rl
                if target in cards:
                    used.add(k)
                    used.add(str(target).lower())
        used.discard("")
        return used

    # В RWN идём только за понятиями, которые уже участвуют в знании текста
    # (или не являются голым глаголом): карточка-действие без единой связи
    # («подъехал» рядом с остановкой) — шум, плодящий случайных родителей.
    text_used = _used_in_text(writer.draft.get("entities", {}),
                              writer.draft.get("synapses", []))
    concepts = []
    for c in writer.draft.get("entities", {}):
        card = writer.draft["entities"][c]
        if not isinstance(card, dict) or card.get("kind") == "class":
            continue
        if card.get("kind") == "action" and c.lower() not in text_used:
            continue
        concepts.append(c)
    log("   понятий текста: %d  %s" % (len(concepts), concepts[:12]))

    # ── слой 2: RuWordNet ────────────────────────────────────────────
    res = {}
    if concepts:
        from tools import mine_links as ml
        res = ml.mine(concepts, writer=writer, depth=depth)
        log("2. RuWordNet: %s" % json.dumps(res["stats"], ensure_ascii=False))
        _SPORNYE_CARDS[:] = res.get("spornye") or []
    # понятия ПОСЛЕ RWN: текст + найденные соседи («светофор» и т.п.)
    rwn_concepts = [c for c in writer.draft.get("entities", {})
                    if writer.draft["entities"][c].get("kind") != "class"]

    # ── слой 2b: Викисловарь (локальный индекс) ──────────────────────
    if rwn_concepts:
        _link_wikt(writer, rwn_concepts, log)

    # ── слой 3: Википедия ────────────────────────────────────────────
    if wiki and len(concepts) >= 1:
        from tools import mine_wiki as mw
        pairs = []
        for i, a in enumerate(concepts):
            for b in concepts[i + 1:]:
                pairs.append([a, b])
        if pairs:
            facts = mw.mine_pairs(pairs, limit=wiki_limit,
                                  local=not wiki_online)
            n_sent = 0
            n_incident = 0
            quotes = []
            for item in facts:
                for art in item["articles"]:
                    # ФИЛЬТР 3 (КАТЕГОРИИ): статья-случай не источник правила.
                    if _article_is_incident(art["title"]):
                        n_incident += 1
                        continue
                    for s in art["sentences"]:
                        if s["hit"] >= 2:      # оба слова в одном предложении
                            n_sent += 1
                            quotes.append(s["text"])
            # ВОЛНА 2: статьи, чьё имя — само понятие (индекс хранит только
            # lead, а нужное предложение может быть в теле статьи).
            # Берём понятия текста + те, что нашёл RWN (светофор и т.п.).
            now_concepts = [c for c in writer.draft.get("entities", {})
                            if writer.draft["entities"][c].get("kind")
                            != "class"]
            tfacts = mw.mine_titles(now_concepts, local=not wiki_online)
            extra_quotes = []
            for it in tfacts:
                # ФИЛЬТР 3: статья-случай не даёт знания (у «Светофора»
                # категории «Организация дорожного движения» — пройдёт).
                if _article_is_incident(it["title"]):
                    n_incident += 1
                    continue
                # из тела статьи берём несколько самых «плотных» предложений
                for s in it["sentences"][:4]:
                    n_sent += 1
                    quotes.append(s["text"])
                # остальные — только как свидетели для цитат (учитель на них
                # не учится: иначе в базу полезет шум)
                for s in it["sentences"][4:]:
                    extra_quotes.append(s["text"])
            log("3. Википедия: статей %d (+по имени %d), предложений с парой %d" %
                (sum(len(i["articles"]) for i in facts), len(tfacts), n_sent))
            log("   фильтр категорий: отсеяно статей-случаев %d" % n_incident)
            # ФИЛЬТР 1 (ЯРЛЫК): единичный случай/реплика — не знание.
            # Сам ярлык уже есть (engine.labels), но учитель его только
            # «зеркалит» в карантин, а в черновик пишет всё равно. Здесь
            # мы решаем ДО обучения: на эпизодных предложениях не учимся
            # вообще, и в цитаты-свидетели они тоже не идут.
            n_before = len(quotes)
            quotes = [q for q in dict.fromkeys(quotes)
                      if _sentence_ok(q, teacher)]
            extra_quotes = [q for q in dict.fromkeys(extra_quotes)
                            if _sentence_ok(q, teacher)]
            log("   фильтр ярлыка: оставлено %d из %d предложений" %
                (len(quotes), n_before))
            # предложения читает ТОТ ЖЕ учитель: его анализаторы дают
            # типизированные связи (PREVENTS и т.д.) с цитатой
            if train_sentences and quotes:
                extra = "\n".join(q for q in dict.fromkeys(quotes))
                st2 = teacher.train(extra) or {}
                log("   учитель на цитатах: %s" %
                    {k: v for k, v in st2.items() if v})
                # каждой новой связи — цитата-источник: предложение, в котором
                # встретились ОБА её конца (иначе — источник, где есть хотя бы
                # одно слово). Проверяемо: вывод опирается на факт-текст.
                _attach_quotes(teacher, quotes + extra_quotes)
                # СОВМЕСТНАЯ ВСТРЕЧА: понятия, которые в Википедии раз за
                # разом стоят в ОДНОМ предложении (12 раз «красный» и
                # «светофор»), — связь `relate` по голосу источника.
                # Только устойчивый костяк понятий (текст + RWN-соседи):
                # все слова из случайных цитат дают 90+ ложных пар.
                _link_cooccur(mw, rwn_concepts, quotes + extra_quotes,
                              writer, log)
            writer.draft.setdefault("wiki_quotes", []).extend(
                dict.fromkeys(quotes))
            _LAST_QUOTES[:] = list(dict.fromkeys(quotes))

    # ГИГИЕНА: голое действие без единой связи (карточка, рождённая
    # разбором случайного глагола из цитаты) — шум, в базу не идёт.
    _prune_orphan_actions(writer, log)
    writer.save()
    from teachers.amanda_writer import merge_learned
    merge_learned(base_path=base_path, draft_path=draft_path, store=store)
    data = store.export_to_json()
    # СПОРНЫЕ КАРТОЧКИ — в карантин базы (§10), человек разбирает их
    # через tools/sleep_questions.py --pick/--text
    if _SPORNYE_CARDS:
        try:
            from tools import cards_quarantine as cq
            added = cq.add_questions(data, list(_SPORNYE_CARDS))
            log("карантин карточек: %d" % added)
        except Exception as exc:
            log("карантин карточек не записался: %s" % exc)
    with open(base_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    log("итог: сущностей %d, синапсов %d" %
        (len(data.get("entities", {})), len(data.get("synapses", []))))
    return data


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="сборка базы: текст + RWN + Вики")
    ap.add_argument("--text", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--depth", type=int, default=1)
    ap.add_argument("--no-wiki", action="store_true")
    ap.add_argument("--wiki-limit", type=int, default=2)
    ap.add_argument("--wiki-online", action="store_true")
    args = ap.parse_args(argv)
    text = open(args.text, encoding="utf-8").read()
    build(text, args.out, depth=args.depth, wiki=not args.no_wiki,
          wiki_limit=args.wiki_limit, wiki_online=args.wiki_online)
    return 0


if __name__ == "__main__":
    sys.exit(main())
