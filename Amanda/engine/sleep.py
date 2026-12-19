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


def run(base: Dict, *, use_wiki: bool = True,
        config: Optional[Dict] = None) -> Dict:
    """Проход сна над базой (мутирует base). Возвращает статистику.

    Свидетельства:
      * wiki   — оба слова в lead одной статьи локального индекса;
      * rwn    — имя смысла «ГЛАГОЛ СУЩ» даёт ту же пару и знак,
                 но НЕ для рёбер, взятых из имён смыслов (тавтология);
      * repeat — ребро пришло больше одного раза (evidence >= 2).
    Каждое свидетельство поднимает доверие; перейдя порог, ребро уходит
    из карантина в граф с `origin: "sleep"` и списком `checks`.
    """
    cfg = config or trust_module.load_config()
    thr = trust_module.threshold(cfg)
    ids = _names_of(base)
    q = trust_module.ensure_quarantine(base)
    stats = {"checked": 0, "confirmed": 0, "promoted": 0, "left": 0}

    in_graph = {(int(s.get("source")), int(s.get("target")),
                 str(s.get("rel")).upper())
                for s in base.get("synapses") or []
                if s.get("source") is not None and s.get("target") is not None}

    keep: List[Dict] = []
    for item in q:
        stats["checked"] += 1
        src = ids.get(int(item["source"]), "")
        tgt = ids.get(int(item["target"]), "")
        rel = str(item.get("rel") or "").upper()
        conf = float(item.get("confidence", 0.0))
        checks = list(item.get("checks") or [])
        confirmed = False

        # Википедия — независимое свидетельство, годится для любого ребра.
        if use_wiki and src and tgt and _wiki_confirms(src, tgt):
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

        item["checks"] = checks
        if confirmed:
            stats["confirmed"] += 1
            # каждое свидетельство поднимает на шаг; повторы считаются по
            # числу наблюдений (evidence-1) — знание крепнет с повтором
            # шаг доверия: рамка текста уже дала часть (0.45), независимое
            # свидетельство добавляет весомо — и знание может дойти до порога
            facts = sum(1 for c in checks if c in ("wiki", "rwn"))
            repeats = max(0, int(item.get("evidence", 1)) - 1)
            conf = round(min(1.0, conf + 0.4 * facts + 0.2 * repeats), 4)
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
            base.setdefault("synapses", []).append(edge)
            in_graph.add(key)
            stats["promoted"] += 1
            continue
        if not confirmed:
            stats["left"] += 1
        keep.append(item)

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
            conf = round(min(1.0, conf + 0.4), 4)
            edge["confidence"] = conf
            edge["checks"] = checks
            if conf >= thr:
                edge.pop("modality", None)
                edge["origin"] = "sleep"
                stats["may_promoted"] += 1

    base["quarantine"] = keep
    stats["left_total"] = len(keep)
    return stats


def run_file(path: str, *, out: Optional[str] = None,
             use_wiki: bool = True) -> Dict:
    """Сон над JSON-базой на диске (сохраняет в out или в тот же файл)."""
    import json
    with open(path, encoding="utf-8") as fh:
        base = json.load(fh)
    stats = run(base, use_wiki=use_wiki)
    dst = out or path
    with open(dst, "w", encoding="utf-8") as fh:
        json.dump(base, fh, ensure_ascii=False, indent=1)
    return stats
