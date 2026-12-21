"""СОН: проверка карантина.

Хозяин (ночь §22): сомнительные связи лежат в карантине и ждут сна; во сне
учитель/движок ходит за подтверждением (RuWordNet, локальная Википедия) и
поднимает или роняет доверие.

Этот проход делает ровно это, без предметных слов в коде:

  1. Берёт записи из `quarantine` JSON-базы.
  2. Ищет подтверждение ребра `source -[rel]-> target`:
       * RuWordNet: есть ли у источника (глагола) смысл, в имени которого
         стоят оба слова, и совпадает ли направление (INCREASES/DECREASES);
       * Википедия (локальный индекс): встречаются ли оба слова в lead
         одной статьи (слабое, но независимое свидетельство).
  3. Пересчитывает доверие: подтверждение поднимает на шаг, повтор
     свидетельства (evidence) — на шаг, отсутствие — не меняет.
  4. Ребро с доверием >= порога переносится из карантина в граф
     (`synapses`) с полем `origin: "sleep"`, отметкой `checks`.

Сон идемпотентен: повторный прогон ничего не портит.
Никакой сети здесь нет — только локальные данные; онлайн-слой (wiki_api)
оставлен на потом, он может только добавить подтверждений.
"""
from __future__ import annotations

import os
import sys
from typing import Dict, List, Optional

from engine import trust as trust_module

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ── подтверждения ────────────────────────────────────────────────────────


def _rwn_confirms(source_name: str, target_name: str, rel: str) -> bool:
    """RuWordNet подтверждает «source -[rel]-> target»?

    Имя смысла «ГЛАГОЛ СУЩЕСТВИТЕЛЬНОЕ» должно дать ту же пару и тот же
    знак: «ТЕРЯТЬ ДОВЕРИЕ» подтверждает «терять DECREASES доверие».
    Без пары — не подтверждено (лучше пропустить, чем поверить зря).
    """
    src = (source_name or "").strip().lower()
    tgt = (target_name or "").strip().lower()
    if not src or not tgt or rel not in ("INCREASES", "DECREASES"):
        return False
    idx = _name_index()
    if not idx:
        return False
    try:
        from teachers import lexicon
        morph = lexicon._ensure_morph()
        if morph is None:
            return False
        s_norm = morph.parse(src)[0].normal_form
        t_norm = morph.parse(tgt)[0].normal_form
    except Exception:
        s_norm, t_norm = src, tgt
    loss = idx.get((s_norm, t_norm))
    if loss is None:
        return False
    return (rel == "DECREASES") == bool(loss)


def _name_index() -> Dict[tuple, bool]:
    """Индекс пар «(глагол, существительное) -> знак потери» из имён смыслов.

    Одно имя смысла = одна пара: «ТЕРЯТЬ ДОВЕРИЕ» -> (терять, доверие).
    Знак потери — та же эвристика, что у учителя: «НЕ…»/«ПОТЕРЯ/НАРУШ…»
    даёт DECREASES, иначе INCREASES.
    """
    global _NAME_INDEX
    if _NAME_INDEX is not None:
        return _NAME_INDEX
    idx: Dict[tuple, bool] = {}
    try:
        from teachers.train_text import TextTeacher
        from teachers import lexicon
        morph = lexicon._ensure_morph()
    except Exception:
        _NAME_INDEX = {}
        return {}
    if morph is None:
        _NAME_INDEX = {}
        return {}
    for _sid, nm in TextTeacher._all_sense_names():
        words = (nm or "").lower().split()
        if len(words) != 2:
            continue
        try:
            a = morph.parse(words[0])[0]
            b = morph.parse(words[1])[0]
        except Exception:
            continue
        if a.tag.POS not in ("INFN", "VERB") or b.tag.POS != "NOUN":
            continue
        loss = (nm or "").lower().startswith("не") or \
            any(m in (nm or "").lower() for m in ("потер", "наруш", "лиш"))
        idx[(a.normal_form, b.normal_form)] = loss
    _NAME_INDEX = idx
    return idx


_NAME_INDEX: Optional[Dict[str, set]] = None


_NAMES_CACHE: Optional[List[str]] = None


def _wiki_confirms(source_name: str, target_name: str,
                   limit: int = 3) -> bool:
    """Локальный индекс Википедии: независимое свидетельство связи.

    Ищем статьи, где в ЗАГОЛОВКЕ или lead есть одно понятие, и смотрим,
    встречается ли в lead той же статьи второе. Слабо, но независимо от
    RuWordNet и от текста-источника.
    """
    if not source_name or not target_name:
        return False
    try:
        sys.path.insert(0, os.path.join(_ROOT, "tools"))
        import wiki_search  # noqa: WPS433
    except Exception:
        return False
    src4 = source_name.lower()[:4]
    tgt4 = target_name.lower()[:4]
    for word, other in ((source_name, tgt4), (target_name, src4)):
        try:
            hits = wiki_search.search([word], limit=limit)
        except Exception:
            continue
        for hit in hits or []:
            title = hit.get("title") or ""
            try:
                row = wiki_search.article_row(title)
            except Exception:
                row = None
            lead = ((row or {}).get("lead") or "").lower()
            if other in lead:
                return True
    return False


# ── сам сон ──────────────────────────────────────────────────────────────


def _names_of(base: Dict) -> Dict[int, str]:
    out: Dict[int, str] = {}
    for lemma, meta in (base.get("entities") or {}).items():
        if isinstance(meta, dict) and meta.get("id") is not None:
            try:
                out[int(meta["id"])] = lemma
            except (TypeError, ValueError):
                pass
    return out


def _ask_user(item: Dict, src: str, tgt: str, cfg: Dict) -> Dict:
    """Запись для очереди вопросов пользователю.

    Когда сон не смог подтвердить связь ни локально, ни в интернете —
    вопрос не повисает в карантине навсегда: он попадает в `questions`
    (линия §22: «машина спрашивает пользователя»). Вопрос — это пара
    слов и их связь, без доменных слов в коде.
    """
    return {
        "source": int(item["source"]), "target": int(item["target"]),
        "rel": str(item.get("rel") or "").upper(),
        "source_name": src, "target_name": tgt,
        "ask": "верна ли связь: {} —{}→ {}?".format(
            src, str(item.get("rel") or "").upper(), tgt),
        "confidence": float(item.get("confidence", 0.0)),
        "origin": item.get("origin"),
        "attempts": list(item.get("checks") or []),
        "status": "waiting",
    }


def _ask_queue(base: Dict) -> list:
    """Очередь вопросов пользователю (создаёт при отсутствии)."""
    q = base.get("questions")
    if not isinstance(q, list):
        q = []
        base["questions"] = q
    return q


def run(base: Dict, *, use_wiki: bool = True,
        config: Optional[Dict] = None,
        online: bool = False,
        ask_user: bool = True) -> Dict:
    """Проход сна над базой (мутирует base). Возвращает статистику.

    Свидетельства:
      * wiki   — оба слова в lead одной статьи локального индекса;
      * rwn    — имя смысла «ГЛАГОЛ СУЩ» даёт ту же пару и знак,
                 но НЕ для рёбер, взятых из имён смыслов (тавтология);
      * web    — интернет (только при online=True): знак по номинализации
                 OpenAlex или цитата из Википедии (engine/web_check);
      * repeat — ребро пришло больше одного раза (evidence >= 2).
    Каждое свидетельство поднимает доверие; перейдя порог, ребро уходит
    из карантина в граф с `origin: "sleep"` и списком `checks`.

    Если связи не подтвердились (при ask_user=True) — запись уходит в
    очередь вопросов пользователю (`questions`), а не остаётся висеть.
    """
    cfg = config or trust_module.load_config()
    thr = trust_module.threshold(cfg)
    ids = _names_of(base)
    q = trust_module.ensure_quarantine(base)
    stats = {"checked": 0, "confirmed": 0, "promoted": 0, "left": 0,
             "web_checked": 0, "web_confirmed": 0, "object_confirmed": 0,
             "wd_entity_confirmed": 0, "oa_mention_confirmed": 0,
             "kartaslov_found": 0, "source_conflicts": 0,
             "gramota_prefetched": 0, "asked": 0}
    web = None
    kart = None
    if online:
        try:
            from engine import web_check as web  # noqa: WPS433
        except Exception:
            web = None
        try:
            from tools import kartaslov_check as kart  # noqa: WPS433
        except Exception:
            kart = None

    in_graph = {(int(s.get("source")), int(s.get("target")),
                 str(s.get("rel")).upper())
                for s in base.get("synapses") or []
                if s.get("source") is not None and s.get("target") is not None}

    # БАТЧ-запрос слов Грамоты: много рёбер карантина делят один глагол
    # (24 ребра — 4–5 слов). Греем кэш по уникальным словам до цикла, чтобы
    # длинный прогон не долбил портал и не получал 468.
    if web is not None and q:
        try:
            from tools import gramota_check
            change_words, object_words = set(), set()
            for it in q:
                src_name = ids.get(int(it["source"]), "")
                if not src_name:
                    continue
                if (it.get("source_type") or "").strip().lower() == "encyclopedia":
                    continue
                rel_name = str(it.get("rel") or "").upper()
                if rel_name in ("INCREASES", "DECREASES"):
                    change_words.add(src_name)
                elif rel_name == "OBJECT_OF":
                    object_words.add(src_name)
            if change_words:
                stats["gramota_prefetched"] += gramota_check.prefetch(
                    sorted(change_words), kind="antonyms")
            if object_words:
                stats["gramota_prefetched"] += gramota_check.prefetch(
                    sorted(object_words), kind="objects")
        except Exception:  # noqa: BLE001 - прогрев вспомогательный
            pass

    keep: List[Dict] = []
    for item in q:
        stats["checked"] += 1
        src = ids.get(int(item["source"]), "")
        tgt = ids.get(int(item["target"]), "")
        rel = str(item.get("rel") or "").upper()
        conf = float(item.get("confidence", 0.0))
        checks = list(item.get("checks") or [])
        confirmed = False
        conflict = False

        # Википедия — независимое свидетельство, годится для любого ребра,
        # КРОМЕ ребра, порождённого самой Википедией (self_source): внешний
        # источник не подтверждает сам себя.
        if (use_wiki and src and tgt
                and (item.get("source_type") or "").strip().lower()
                != "encyclopedia"
                and _wiki_confirms(src, tgt)):
            confirmed = True
            if "wiki" not in checks:
                checks.append("wiki")
        # RuWordNet — только не для рёбер из имён смыслов (тавтология).
        if (not confirmed and src and tgt and rel in ("INCREASES", "DECREASES")
                and item.get("origin") != "rwn_sense"
                and _rwn_confirms(src, tgt, rel)):
            confirmed = True
            if "rwn" not in checks:
                checks.append("rwn")
        # Согласованность со структурой: обе стороны ребра уже связаны в
        # графе (понятие встречается в знании), значит ребро не висит в
        # воздухе — слабое свидетельство, но своё.
        if not confirmed and src and tgt:
            nodes = {s.get("source") for s in base.get("synapses") or []}
            nodes |= {s.get("target") for s in base.get("synapses") or []}
            if (int(item["source"]) in nodes
                    and int(item["target"]) in nodes):
                confirmed = True
                if "structure" not in checks:
                    checks.append("structure")
        # Повтор: то же ребро пришло ещё раз (evidence >= 2).
        if not confirmed and int(item.get("evidence", 1)) >= 2:
            confirmed = True
            if "repeat" not in checks:
                checks.append("repeat")
        # ИНТЕРНЕТ (только в явном online, никогда в тестах).
        # Два разных вида свидетельства и разная им цена:
        #   * sign  — знак подтверждён номинализацией (OpenAlex);
        #   * quote — фраза есть в Википедии, но О ЗНАКЕ НЕ ГОВОРИТ
        #             («уменьшить вес» и «увеличить вес» — обе фразы);
        #             поэтому одна цитата доверие НЕ повышает: она даёт
        #             лишь право спросить человека («фраза есть — верна ли
        #             связь?»).
        # Ребро из самой Википедии она подтверждать не вправе
        # (self_source).

        # ГРАМОТА (словарь, не статистика): знак по антонимам БУС.
        # Антоним — прямое словарное знание: «снизить» Ант.=повысить,
        # увеличить → знак −1. Свидетельство твёрже цитаты, поэтому оно
        # поднимает доверие так же, как знак из интернета (оба — web).
        # Взять её можно только при online=True и не для encyclopedia.
        if (not confirmed and web is not None and src and tgt
                and rel in ("INCREASES", "DECREASES")):
            try:
                from tools import gramota_check
                got = gramota_check.check_edge(
                    src, tgt, rel, source_type=item.get("source_type"))
            except Exception:
                got = None
            if got and got.get("ok"):
                confirmed = True
                stats["web_confirmed"] += 1
                item["web_sign"] = got.get("sign")
                if "web" not in checks:
                    checks.append("web")
                if "gramota" not in checks:
                    checks.append("gramota")
            elif got and got.get("why") == "conflict":
                # Словарь говорит знак НАОБОРОТ: это противоречие, а не
                # молчание. Не скрываем и не даём слабым источникам его
                # перекрыть; ниже спросим третьего (web) для сверки.
                conflict = True
                if "conflict" not in checks:
                    checks.append("conflict")

        # ГРАМОТА, ОБЪЕКТ: БТС называет объект в определении глагола
        # («создавать текст») -> свидетельство `object` (факт, не знак).
        # Нужно рёбрам OBJECT_OF, у которых у глагола нет антонимов.
        if (not confirmed and web is not None and src and tgt
                and rel == "OBJECT_OF"
                and (item.get("source_type") or "").strip().lower()
                != "encyclopedia"):
            try:
                from tools import gramota_check
                if gramota_check.confirms_object(
                        src, tgt, source_type=item.get("source_type")):
                    confirmed = True
                    stats["object_confirmed"] += 1
                    if "object" not in checks:
                        checks.append("object")
            except Exception:
                pass

        web_kind = None
        if web is not None and src and tgt and not confirmed:
            stats["web_checked"] += 1
            got = web.check_edge(src, tgt, rel,
                                 source_type=item.get("source_type"))
            if got.get("sign") and got.get("ok"):
                web_kind = "sign"
                item["web_sign"] = got["sign"]
            elif got.get("why") == "conflict":
                # Второй источник (OpenAlex/словарь) противоречит — сверка
                # зафиксирована, подтверждать нельзя.
                conflict = True
                if "conflict" not in checks:
                    checks.append("conflict")
            elif got.get("quote"):
                web_kind = "quote"
                item["web_quote"] = got["quote"]
            if web_kind == "sign":
                confirmed = True
                stats["web_confirmed"] += 1
                if "web" not in checks:
                    checks.append("web")
            elif web_kind == "quote" and "web_phrase" not in checks:
                checks.append("web_phrase")

        # ДВА НОВЫХ СВИДЕТЕЛЬСТВА (только online, после знака и цитаты):
        #   * wd_entity — оба понятия есть в Wikidata (Q-номера);
        #   * oa_mention — фраза «A B» встречается в аннотациях OpenAlex.
        # Оба — фактические (не знак): идут по шагу факта.
        if (not confirmed and web is not None and src and tgt
                and web_kind is None):
            try:
                if web.wd_entity(src, tgt,
                                 source_type=item.get("source_type")):
                    confirmed = True
                    stats["wd_entity_confirmed"] += 1
                    if "wd_entity" not in checks:
                        checks.append("wd_entity")
            except Exception:  # noqa: BLE001 - внешнее свидетельство вспомогательно
                pass
        if (not confirmed and web is not None and src and tgt
                and web_kind is None):
            try:
                if web.oa_mention(src, tgt):
                    confirmed = True
                    stats["oa_mention_confirmed"] += 1
                    if "oa_mention" not in checks:
                        checks.append("oa_mention")
            except Exception:  # noqa: BLE001
                pass

        # kartaslov.ru — ТРЕТЬЯ СВЕРКА цитатой (толкования, примеры,
        # ассоциации). Он не называет знак (`kind="quote"`), поэтому
        # доверие НЕ поднимает: только «фраза есть» и право спросить
        # человека. Он независим от Википедии, поэтому годится и для
        # перепроверки уже найденной цитаты (web_phrase), и как fallback,
        # когда локальные/веб-источники промолчали.
        if (not confirmed and not conflict and kart is not None
                and src and tgt):
            try:
                got = kart.check_edge(src, tgt, rel,
                                      source_type=item.get("source_type"))
            except Exception:  # noqa: BLE001 - внешнее вспомогательно
                got = None
            if got and got.get("ok") and got.get("kind") == "quote":
                stats["kartaslov_found"] += 1
                item["kartaslov_quote"] = got.get("quote")
                if "kartaslov" not in checks:
                    checks.append("kartaslov")

        item["checks"] = checks
        # Любое явное противоречие сильнее положительного голоса: связь
        # не подтверждаем (ложная связь хуже пропущенной).
        if conflict:
            confirmed = False
            stats["source_conflicts"] += 1
        if confirmed:
            stats["confirmed"] += 1
            # каждое свидетельство поднимает на шаг; повторы считаются по
            # числу наблюдений (evidence-1) — знание крепнет с повтором
            # шаг доверия: рамка текста уже дала часть (0.45), независимое
            # свидетельство добавляет весомо — и знание может дойти до порога.
            # Шаги — из данных (sleep.confidence_step).
            steps = (cfg.get("sleep") or {}).get("confidence_step") or {}
            step_fact = float(steps.get("fact", 0.4))
            step_sign = float(steps.get("sign", 0.47))
            step_repeat = float(steps.get("repeat", 0.2))
            # ЗНАК (gramota/web) — словарное/научное свидетельство, а не
            # «фраза где-то есть»: он идёт по своему шагу (sign). Одно
            # свидетельство может иметь два имени в checks (web+gramota) —
            # это ОДНО знание, считаем его группой.
            signs = sum(1 for c in checks if c in ("web", "gramota"))
            signs = 1 if signs else 0
            facts = sum(1 for c in checks if c in (
                "wiki", "rwn", "object", "wd_entity", "oa_mention"))
            repeats = max(0, int(item.get("evidence", 1)) - 1)
            conf = round(min(1.0, conf + step_sign * signs
                            + step_fact * facts + step_repeat * repeats), 4)
        item["confidence"] = conf

        key = (int(item["source"]), int(item["target"]), rel)
        if conf >= thr and key not in in_graph:
            edge = {
                "source": key[0], "target": key[1], "rel": rel,
                "weight": int(item.get("weight", 200)),
                "confidence": conf, "origin": "sleep",
            }
            for k in ("quote", "source_type", "condition"):
                if item.get(k):
                    edge[k] = item[k]
            if checks:
                edge["checks"] = list(checks)
            base.setdefault("synapses", []).append(edge)
            in_graph.add(key)
            stats["promoted"] += 1
            continue
        if not confirmed:
            stats["left"] += 1
        keep.append(item)

    # ОЧЕРЕДЬ ВОПРОСОВ ПОЛЬЗОВАТЕЛЮ: связь не подтверждена ни локально,
    # ни в интернете — спрашиваем человека (§22). Одно ребро — один вопрос.
    if ask_user and keep:
        queue = _ask_queue(base)
        known = {(int(x.get("source", 0)), int(x.get("target", 0)),
                  str(x.get("rel") or "").upper()) for x in queue}
        for item in keep:
            checks = item.get("checks") or []
            if "conflict" not in checks and (
                    "web" in checks
                    or any(c in checks
                           for c in ("wiki", "rwn", "repeat", "object",
                                     "wd_entity", "oa_mention"))):
                continue
            key = (int(item["source"]), int(item["target"]),
                   str(item.get("rel") or "").upper())
            if key in known:
                continue
            queue.append(_ask_user(
                item, ids.get(int(item["source"]), ""),
                ids.get(int(item["target"]), ""), cfg))
            known.add(key)
            stats["asked"] += 1

    # МЯГКИЕ ЗНАНИЯ (may): рамка из прозы уже в графе как «возможно».
    # Сон подтверждает их тем же способом и поднимает до must, если
    # доверие дошло до порога.
    stats["may_checked"] = 0
    stats["may_promoted"] = 0
    for edge in base.get("synapses") or []:
        if (edge.get("modality") or "must") != "may":
            continue
        stats["may_checked"] += 1
        src = ids.get(int(edge.get("source", 0)), "")
        tgt = ids.get(int(edge.get("target", 0)), "")
        rel = str(edge.get("rel") or "").upper()
        conf = float(edge.get("confidence", 0.45))
        checks = list(edge.get("checks") or [])
        ok = False
        if use_wiki and src and tgt and _wiki_confirms(src, tgt):
            ok = True
            checks.append("wiki")
        elif (src and tgt and rel in ("INCREASES", "DECREASES")
                and edge.get("origin") != "rwn_sense"
                and _rwn_confirms(src, tgt, rel)):
            ok = True
            checks.append("rwn")
        if ok:
            steps = (cfg.get("sleep") or {}).get("confidence_step") or {}
            conf = round(min(1.0, conf + float(steps.get("fact", 0.4))), 4)
            edge["confidence"] = conf
            edge["checks"] = checks
            if conf >= thr:
                edge.pop("modality", None)
                edge["origin"] = "sleep"
                stats["may_promoted"] += 1

    base["quarantine"] = keep
    stats["left_total"] = len(keep)
    return stats


def answer_question(base: Dict, index: int, yes: bool) -> Dict:
    """Ответ пользователя на вопрос из очереди (`questions`).

    Да — связь верна: ребро переходит из карантина в граф с
    `origin: "user"`, `confidence: 1.0`, свидетельством `user`.
    Нет — запись удаляется из карантина, вопрос помечается `rejected`.

    Возвращает статистику {'answered','promoted','rejected'}.
    """
    queue = _ask_queue(base)
    if not (0 <= int(index) < len(queue)):
        return {"answered": 0, "promoted": 0, "rejected": 0}
    item = queue[int(index)]
    key = (int(item["source"]), int(item["target"]),
           str(item.get("rel") or "").upper())
    quarantine = trust_module.ensure_quarantine(base)
    quarantine[:] = [x for x in quarantine
                     if (int(x["source"]), int(x["target"]),
                         str(x.get("rel") or "").upper()) != key]
    item["status"] = "approved" if yes else "rejected"
    out = {"answered": 1, "promoted": 0, "rejected": 0}
    if yes:
        edge = {
            "source": key[0], "target": key[1], "rel": key[2],
            "weight": 200, "confidence": 1.0, "origin": "user",
            "checks": ["user"],
        }
        for k in ("quote", "source_type", "condition"):
            if item.get(k):
                edge[k] = item[k]
        base.setdefault("synapses", []).append(edge)
        out["promoted"] = 1
    else:
        out["rejected"] = 1
    return out


def pending_questions(base: Dict) -> List[Dict]:
    """Вопросы, ждущие ответа пользователя."""
    return [q for q in (base.get("questions") or [])
            if (q.get("status") or "waiting") == "waiting"]


def run_file(path: str, *, out: Optional[str] = None,
             use_wiki: bool = True, online: bool = False,
             ask_user: bool = True) -> Dict:
    """Сон над JSON-базой на диске (сохраняет в out или в тот же файл)."""
    import json
    with open(path, encoding="utf-8") as fh:
        base = json.load(fh)
    stats = run(base, use_wiki=use_wiki, online=online, ask_user=ask_user)
    dst = out or path
    with open(dst, "w", encoding="utf-8") as fh:
        json.dump(base, fh, ensure_ascii=False, indent=1)
    return stats
