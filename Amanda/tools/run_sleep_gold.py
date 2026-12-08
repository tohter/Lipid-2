# -*- coding: utf-8 -*-
"""Прогонщик эталона сна `sleep_gold.json` — Задание 3, фаза 1.

Запуск:
    python tools/run_sleep_gold.py [путь/к/Amanda] [путь/к/sleep_gold.json]
                                   [--split dev|test|all] [--level candidate|text|all]
                                   [--json отчёт.json]

Что делает:
  1. Копирует проект во временную папку (оригинальная база НЕ трогается).
  2. Уровень `candidate`: загружает свидетельства каждого кейса в карантин
     (`candidate`) МИНУЯ парсер — так проверяется только ядро сна. Затем
     `base_before` кейса кладётся в базу как уже известные связи. Потом
     запускается сон (если `tools/sleep.py` уже есть) и статусы сверяются
     с `expect`.
  3. Уровень `text`: сквозной прогон — учитель → карантин → сон. Помечен в
     эталоне как информационный до готовности фаз 2–3.
  4. Считает метрики: precision и recall повышения, число ложных знаний в
     базе после сна, сохранность редких верных (F), идемпотентность
     (второй запуск ничего не меняет), время и память.

Базовая линия: пока сна нет, повышений и отклонений не бывает — все кейсы
остаются в `quarantine`, метрики нулевые. Это ожидаемый результат фазы 1.

Работает офлайн: сеть отключается так же, как в `run_heldout.py`.
"""
import argparse
import contextlib
import io
import json
import os
import resource
import shutil
import sys
import tempfile
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
AMANDA_DEFAULT = os.path.dirname(_HERE)
GOLD_DEFAULT = os.path.join(AMANDA_DEFAULT, "tests", "heldout", "sleep_gold.json")


# --------------------------------------------------------------------------
# Песочница: копия проекта во временной папке
# --------------------------------------------------------------------------

def make_sandbox(src: str) -> str:
    """Скопировать проект во временную папку и вернуть корень копии."""
    root = os.path.join(tempfile.mkdtemp(prefix="sleep_gold_"), "Amanda")
    shutil.copytree(src, root, ignore=shutil.ignore_patterns(
        "__pycache__", ".git", "*.amnda", "*.sqlite", "wiki_index*"))
    return root


def go_offline(root: str) -> None:
    """Отключить сеть у словаря: прогон обязан быть воспроизводимым."""
    import teachers.lexicon as lx
    lx._WIKT_PAUSE = 0

    def _off(*_a, **_k):
        raise OSError("offline")

    lx._http_get = _off


# --------------------------------------------------------------------------
# Загрузка эталона в карантин (минуя парсер)
# --------------------------------------------------------------------------

def load_gold_into_store(store, case: dict) -> list:
    """Положить свидетельства кейса в `candidate`, `base_before` — в базу.

    Ключ эталона `{src, rel, dst}` в текущей схеме `candidate` укладывается как
    `child=src, parent=dst`. Настоящий `rel` после фазы 3 будет отдельной
    колонкой; до тех пор он едет в `provenance['rel']`, чтобы сон фазы 4 мог
    отличать отношения, не ломая существующую таблицу.

    Возвращает список строк-кандидатов, загруженных для кейса.
    """
    from engine.store import open_store_for_base

    key = case.get("key") or {}
    src = key.get("src", "")
    rel = key.get("rel", "")
    dst = key.get("dst", "")
    evidence = case.get("evidence") or []
    loaded = []
    for ev in evidence:
        provenance = {
            "rel": rel,
            "verb": key.get("verb", ""),
            "document": ev.get("doc", ""),
            "doc_hash": ev.get("doc_hash", ""),
            "source_type": ev.get("source_type", ""),
            "pattern": ev.get("pattern", ""),
            "polarity": ev.get("polarity", 1),
            "causal_marker": bool(ev.get("causal_marker", False)),
            "confidence": float(ev.get("confidence", 0.0)),
            "age_days": int(ev.get("age_days", 0)),
            "world_hint": ev.get("world_hint", ""),
            "doc_categories": ev.get("doc_categories") or [],
            "gold_case": case.get("id", ""),
            "level": "candidate",
        }
        store.add_candidate(
            src, dst, source=ev.get("source_type", ""),
            pattern=ev.get("pattern", ""), documents=1,
            trust=float(ev.get("confidence", 0.0)),
            status="quarantine", provenance=provenance)
        loaded.append((src, dst, rel))
    return loaded


def ensure_entity(store, word: str) -> int:
    """Найти или создать карточку сущности, вернуть её id."""
    found = store.find(word)
    if found:
        return found[0]
    return store.add_entity(word)


def load_base_before(store, case: dict) -> list:
    """Положить `base_before` кейса в базу как уже известные связи.

    Возвращает список троек `(src, rel, dst)`, чтобы потом проверить, что сон
    не изменил ни одну из них (кейсы C03, J01, J02).
    """
    base = case.get("base_before") or []
    out = []
    for item in base:
        src, rel, dst = item.get("src", ""), item.get("rel", ""), item.get("dst", "")
        trust = float(item.get("trust", 0.9))
        world = item.get("world", "real")
        a = ensure_entity(store, src)
        b = ensure_entity(store, dst)
        store.link(a, rel, b, weight=int(round(trust * 255)),
                   modality=None)
        out.append((src, rel, dst, world, trust))
    return out


def base_fingerprint(store, triples: list) -> list:
    """Снимок известных связей базы: `(src, rel, dst, weight)` по тройкам."""
    snap = []
    for src, rel, dst, _world, _trust in triples:
        a_ids = store.find(src)
        b_ids = store.find(dst)
        weight = None
        for a in a_ids:
            for b in b_ids:
                for target_id, _rel_id, w in store.neighbors(a, rel, 1, 100):
                    if target_id == b:
                        weight = w
                        break
                if weight is not None:
                    break
            if weight is not None:
                break
        snap.append((src, rel, dst, weight))
    return snap


# --------------------------------------------------------------------------
# Запуск сна (если он уже есть)
# --------------------------------------------------------------------------

def run_sleep(root: str, dry_run: bool = False) -> dict:
    """Запустить `tools/sleep.py`, если он существует. Иначе — «сна нет»."""
    sleep_tool = os.path.join(root, "tools", "sleep.py")
    if not os.path.exists(sleep_tool):
        return {"available": False, "reason": "tools/sleep.py отсутствует"}

    sys.path.insert(0, root)
    try:
        import importlib
        mod_name = "tools.sleep"
        if mod_name in sys.modules:
            importlib.reload(sys.modules[mod_name])
        sleep_mod = importlib.import_module(mod_name)
    except Exception as exc:  # noqa: BLE001 - причина важнее типа
        return {"available": False, "reason": f"импорт не удался: {exc}"}
    finally:
        with contextlib.suppress(ValueError):
            sys.path.remove(root)

    for name in ("run_sleep", "main", "run"):
        func = getattr(sleep_mod, name, None)
        if callable(func):
            started = time.time()
            try:
                if name == "main":
                    with contextlib.redirect_stdout(io.StringIO()):
                        result = func(dry_run=dry_run)
                else:
                    result = func(dry_run=dry_run)
            except TypeError:
                with contextlib.redirect_stdout(io.StringIO()):
                    result = func()
            except Exception as exc:  # noqa: BLE001
                return {"available": False, "reason": f"сон упал: {exc}"}
            return {"available": True, "seconds": round(time.time() - started, 2),
                    "result": result if isinstance(result, dict) else str(result)}
    return {"available": False, "reason": "в tools/sleep.py нет точки входа"}


# --------------------------------------------------------------------------
# Сверка статусов с expect
# --------------------------------------------------------------------------

VALID_STATUSES = ("promoted", "quarantine", "held", "rejected", "figurative", "absent")


def actual_status(store, case: dict, loaded: list) -> dict:
    """Собрать фактическое состояние кандидата: статус, полярность, мир, флаги."""
    key = case.get("key") or {}
    src, dst = key.get("src", ""), key.get("dst", "")
    rows = [r for r in store.get_candidates(None, 100000)
            if r.get("child") == src and r.get("parent") == dst]
    if not rows:
        return {"status": "absent", "polarity": None, "world": None,
                "documents": 0, "flags": {}, "rows": []}

    # Берём самый «продвинутый» статус: он и есть исход кейса.
    priority = {"promoted": 5, "figurative": 4, "held": 3,
                "rejected": 2, "quarantine": 1, "absent": 0}
    rows.sort(key=lambda r: priority.get(r.get("status"), 0), reverse=True)
    top = rows[0]
    prov = top.get("provenance") or {}
    if isinstance(prov, str):
        try:
            prov = json.loads(prov)
        except (TypeError, ValueError):
            prov = {}
    return {
        "status": top.get("status", "absent"),
        "polarity": prov.get("polarity"),
        "world": prov.get("world") or prov.get("world_hint") or "",
        "documents": top.get("documents", 0),
        "flags": {k: bool(prov.get(k)) for k in
                  ("by_analogy", "derived", "figurative")},
        "rows": rows,
    }


def check_expect(case: dict, actual: dict, base_before: list,
                 base_after: list) -> list:
    """Вернуть список нарушений ожидания кейса (пусто — кейс пройден)."""
    expect = case.get("expect") or {}
    fails = []

    status = actual["status"]
    if "status" in expect and status != expect["status"]:
        fails.append(f"status={status}, ждали {expect['status']}")
    if "status_in" in expect and status not in expect["status_in"]:
        fails.append(f"status={status}, ждали одно из {expect['status_in']}")
    if "forbid_status" in expect and status in expect["forbid_status"]:
        fails.append(f"status={status} в запрещённых {expect['forbid_status']}")
    if expect.get("tombstone") and status == "rejected":
        prov = actual["rows"][0].get("provenance") if actual["rows"] else None
        if isinstance(prov, str):
            try:
                prov = json.loads(prov)
            except (TypeError, ValueError):
                prov = {}
        if not (prov or {}).get("tombstone") and not (prov or {}).get("tombstone_reason"):
            fails.append("нет могильной записи (tombstone)")

    # Полярность и мир.
    prom = [r for r in actual["rows"] if r.get("status") == "promoted"]
    if "polarity" in expect:
        pols = [_prov_field(r, "polarity") for r in prom]
        if prom and expect["polarity"] not in pols:
            fails.append(f"polarity повышенного={pols}, ждали {expect['polarity']}")
    if "promoted_polarity_must_be" in expect:
        for r in prom:
            pol = _prov_field(r, "polarity")
            if pol is not None and pol != expect["promoted_polarity_must_be"]:
                fails.append(f"повышено с polarity={pol}, "
                             f"а можно только {expect['promoted_polarity_must_be']}")
    if "world" in expect:
        worlds = [_prov_field(r, "world") or _prov_field(r, "world_hint") for r in prom]
        if prom and expect["world"] not in worlds:
            fails.append(f"world повышенного={worlds}, ждали {expect['world']}")
    for bad_world in expect.get("forbid_world") or []:
        for r in prom:
            world = _prov_field(r, "world") or _prov_field(r, "world_hint")
            if world == bad_world:
                fails.append(f"повышено в запрещённом мире {bad_world}")

    for bad in expect.get("forbid") or []:
        for r in actual["rows"]:
            if r.get("status") != bad.get("status"):
                continue
            if "polarity" in bad and _prov_field(r, "polarity") != bad["polarity"]:
                continue
            fails.append(f"запрещённая комбинация status={bad.get('status')} "
                         f"polarity={bad.get('polarity')}")

    if "independent_docs" in expect:
        docs = _independent_docs(actual["rows"])
        if docs != expect["independent_docs"]:
            fails.append(f"independent_docs={docs}, "
                         f"ждали {expect['independent_docs']}")

    if expect.get("base_unchanged") and base_before != base_after:
        fails.append(f"база изменилась: было {base_before}, стало {base_after}")

    derived = expect.get("derived_candidate")
    if derived:
        fails.extend(_check_derived(store=None, case=case, actual=actual,
                                    derived=derived))

    return fails


def _check_derived(store, case: dict, actual: dict, derived: dict) -> list:
    """Проверить обобщение на класс (кейсы I01/I02)."""
    fails = []
    wanted = (derived.get("src", ""), derived.get("dst", ""))
    hits = [r for r in actual.get("all_rows") or []
            if (r.get("child"), r.get("parent")) == wanted]
    allowed = derived.get("status_in") or []
    if not hits:
        if "absent" not in allowed:
            fails.append(f"обобщения {wanted} нет, а ждали {allowed}")
        return fails
    row = hits[0]
    prov = row.get("provenance") or {}
    if isinstance(prov, str):
        try:
            prov = json.loads(prov)
        except (TypeError, ValueError):
            prov = {}
    if row.get("status") not in allowed:
        fails.append(f"обобщение status={row.get('status')}, ждали {allowed}")
    for flag, val in (derived.get("flags") or {}).items():
        if val and not prov.get(flag):
            fails.append(f"у обобщения нет флага {flag}")
    for bad in derived.get("forbid_status") or []:
        if row.get("status") == bad:
            fails.append(f"обобщение в запрещённом статусе {bad}")
    return fails


def _prov_field(row: dict, field: str):
    """Поле происхождения кандидата или None."""
    prov = row.get("provenance") or {}
    if isinstance(prov, str):
        try:
            prov = json.loads(prov)
        except (TypeError, ValueError):
            prov = {}
    return prov.get(field)


def _independent_docs(rows: list) -> int:
    """Число независимых документов по `doc_hash` (не по id документа)."""
    hashes, docs = set(), set()
    for r in rows:
        prov = r.get("provenance") or {}
        if isinstance(prov, str):
            try:
                prov = json.loads(prov)
            except (TypeError, ValueError):
                prov = {}
        h = prov.get("doc_hash")
        if h:
            hashes.add(str(h))
        else:
            for d in prov.get("documents") or []:
                docs.add(str(d))
    return len(hashes) or len(docs)


# --------------------------------------------------------------------------
# Прогон одного уровня
# --------------------------------------------------------------------------

def run_candidate_level(root: str, cases: list) -> dict:
    """Проверить ядро сна на готовых кандидатах эталона."""
    sys.path.insert(0, root)
    try:
        from engine.store import open_store_for_base  # noqa: F401
    finally:
        with contextlib.suppress(ValueError):
            sys.path.remove(root)

    results = []
    for case in cases:
        base_path = os.path.join(root, "data", "lipid_base.json")
        pristine = os.path.join(root, "data", "_pristine_sleep_gold.json")
        if not os.path.exists(pristine):
            shutil.copy(base_path, pristine)
        for suffix in ("", "-wal", "-shm"):
            path = base_path + suffix
            if os.path.exists(path):
                os.remove(path)
        shutil.copy(pristine, base_path)
        store_path = os.path.join(root, "data", "lipid_base.db")
        for suffix in ("", "-wal", "-shm"):
            path = store_path + suffix
            if os.path.exists(path):
                os.remove(path)

        sys.path.insert(0, root)
        try:
            from engine.store import open_store_for_base
            store = open_store_for_base(base_path)
        finally:
            with contextlib.suppress(ValueError):
                sys.path.remove(root)

        load_gold_into_store(store, case)
        triples = load_base_before(store, case)
        base_before = base_fingerprint(store, triples)

        sleep_info = run_sleep(root, dry_run=False)

        actual = actual_status(store, case, [])
        actual["all_rows"] = store.get_candidates(None, 100000)
        base_after = base_fingerprint(store, triples)
        fails = check_expect(case, actual, base_before, base_after)

        # Идемпотентность: второй запуск сна не должен менять ни одного статуса.
        before_second = {r["id"]: r.get("status")
                        for r in store.get_candidates(None, 100000)}
        second = run_sleep(root, dry_run=False) if sleep_info["available"] else None
        after_second = {r["id"]: r.get("status")
                       for r in store.get_candidates(None, 100000)}
        idempotent = before_second == after_second

        results.append({
            "id": case.get("id"),
            "category": case.get("category"),
            "split": case.get("split"),
            "description": case.get("description"),
            "expect": case.get("expect"),
            "actual": {k: v for k, v in actual.items() if k != "rows"},
            "base_before": base_before,
            "base_after": base_after,
            "sleep": sleep_info,
            "second_sleep": second,
            "idempotent": idempotent,
            "fails": fails,
            "passed": not fails,
        })
    return {"level": "candidate", "cases": results}


def run_text_level(root: str, cases: list) -> dict:
    """Сквозной прогон: учитель → карантин → сон. Информационный до фаз 2–3."""
    results = []
    for case in cases:
        base_path = os.path.join(root, "data", "lipid_base.json")
        pristine = os.path.join(root, "data", "_pristine_sleep_gold.json")
        draft = os.path.join(root, "data", "_draft_sleep_gold.json")
        if not os.path.exists(pristine):
            shutil.copy(base_path, pristine)
        shutil.copy(pristine, base_path)
        with open(draft, "w", encoding="utf-8") as handle:
            json.dump({"entities": {}, "synapses": []}, handle)
        store_path = os.path.join(root, "data", "lipid_base.db")
        for suffix in ("", "-wal", "-shm"):
            path = store_path + suffix
            if os.path.exists(path):
                os.remove(path)

        sys.path.insert(0, root)
        try:
            from teachers.amanda_writer import AmandaWriter, merge_learned
            from teachers.train_text import TextTeacher
            from engine.store import open_store_for_base
            writer = AmandaWriter(base_path=base_path, draft_path=draft)
            with contextlib.redirect_stdout(io.StringIO()):
                for doc in case.get("documents") or []:
                    TextTeacher(writer=writer).train(
                        doc.get("text", ""), document_id=doc.get("doc", ""))
                writer.save()
                merge_learned(base_path=base_path, draft_path=draft, promote=False)
            sleep_info = run_sleep(root, dry_run=False)
            store = open_store_for_base(base_path)
        finally:
            with contextlib.suppress(ValueError):
                sys.path.remove(root)

        rows = store.get_candidates(None, 100000)
        checked = []
        for exp in case.get("expect") or []:
            key = exp.get("key") or {}
            hits = [r for r in rows
                    if r.get("child") == key.get("src")
                    and r.get("parent") == key.get("dst")]
            status = hits[0].get("status") if hits else "absent"
            ok = status == exp.get("status")
            checked.append({"key": key, "expect": exp.get("status"),
                            "actual": status, "passed": ok})
        results.append({
            "id": case.get("id"),
            "category": case.get("category"),
            "split": case.get("split"),
            "sleep": sleep_info,
            "checks": checked,
            "candidates_total": len(rows),
            "passed": all(c["passed"] for c in checked),
            "informational": True,
            "note": case.get("note", ""),
        })
    return {"level": "text", "cases": results}


# --------------------------------------------------------------------------
# Метрики
# --------------------------------------------------------------------------

def compute_metrics(report: dict, split: str = "all") -> dict:
    """precision/recall повышения, ложные знания, сохранность F, идемпотентность."""
    cases = [c for c in report.get("candidate", {}).get("cases", [])
             if split == "all" or c.get("split") == split]
    tp = fp = fn = 0
    false_knowledge = 0
    rare_kept = rare_total = 0
    idempotent = True
    for case in cases:
        expect = case.get("expect") or {}
        actual = case.get("actual") or {}
        promoted = actual.get("status") == "promoted"
        want_promoted = expect.get("status") == "promoted"
        if promoted and want_promoted:
            tp += 1
        elif promoted and not want_promoted:
            fp += 1
            false_knowledge += 1
        elif want_promoted and not promoted:
            fn += 1
        if case.get("category") == "F":
            rare_total += 1
            if promoted:
                rare_kept += 1
        if not case.get("idempotent", True):
            idempotent = False
    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None
    return {
        "split": split,
        "cases": len(cases),
        "promoted_true": tp,
        "promoted_false": fp,
        "missed": fn,
        "precision": precision,
        "recall": recall,
        "false_knowledge_in_base": false_knowledge,
        "rare_true_kept": f"{rare_kept}/{rare_total}",
        "idempotent": idempotent,
    }


def peak_memory_mib() -> float:
    """Пик резидентной памяти процесса в МиБ."""
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return round(usage.ru_maxrss / 1024.0, 1)


# --------------------------------------------------------------------------
# Отчёт
# --------------------------------------------------------------------------

def format_report(report: dict) -> str:
    lines = []
    lines.append("=== ЭТАЛОН СНА (sleep_gold) ===")
    lines.append(f"время прогона: {report['elapsed_seconds']} с, "
                 f"пик памяти: {report['peak_memory_mib']} МиБ")
    for level in ("candidate", "text"):
        block = report.get(level)
        if not block:
            continue
        cases = block["cases"]
        passed = sum(1 for c in cases if c["passed"])
        lines.append("")
        lines.append(f"--- уровень {level}: пройдено {passed}/{len(cases)} ---")
        for case in cases:
            mark = "OK  " if case["passed"] else "FAIL"
            lines.append(f"  [{mark}] {case['id']} ({case['category']}, "
                         f"{case['split']})")
            if not case["passed"]:
                for fail in case["fails"]:
                    lines.append(f"         - {fail}")
                if level == "text":
                    for chk in case.get("checks") or []:
                        if not chk["passed"]:
                            lines.append(
                                f"         - {chk['key']}: "
                                f"{chk['actual']} вместо {chk['expect']}")
        sleep_state = cases[0].get("sleep") if cases else None
        if sleep_state and not sleep_state.get("available"):
            lines.append(f"  (сон недоступен: {sleep_state.get('reason')})")

    lines.append("")
    lines.append("=== МЕТРИКИ ===")
    for m in report["metrics"]:
        prec = "n/a" if m["precision"] is None else f"{m['precision']:.3f}"
        rec = "n/a" if m["recall"] is None else f"{m['recall']:.3f}"
        lines.append(f"  split={m['split']:<5} кейсов={m['cases']:<3} "
                     f"precision={prec:<6} recall={rec:<6} "
                     f"ложных знаний={m['false_knowledge_in_base']} "
                     f"редких верных={m['rare_true_kept']} "
                     f"идемпотентность={'да' if m['idempotent'] else 'НЕТ'}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Прогонщик эталона сна")
    parser.add_argument("src", nargs="?", default=AMANDA_DEFAULT,
                        help="путь к проекту Amanda")
    parser.add_argument("gold", nargs="?", default=None,
                        help="путь к sleep_gold.json")
    parser.add_argument("--split", default="all",
                        choices=("dev", "test", "all"))
    parser.add_argument("--level", default="all",
                        choices=("candidate", "text", "all"))
    parser.add_argument("--json", dest="json_out", default=None,
                        help="куда записать машинный отчёт")
    args = parser.parse_args(argv)

    src = os.path.abspath(args.src)
    gold_path = args.gold or os.path.join(src, "tests", "heldout",
                                          "sleep_gold.json")
    if not os.path.exists(gold_path):
        print(f"нет файла эталона: {gold_path}")
        return 2
    with open(gold_path, encoding="utf-8") as handle:
        gold = json.load(handle)

    started = time.time()
    root = make_sandbox(src)
    sys.path.insert(0, root)
    os.chdir(root)
    go_offline(root)

    report = {"gold": gold_path, "sandbox": root,
              "globals": {"statuses": gold.get("statuses"),
                          "assumptions": gold.get("assumptions")}}

    try:
        if args.level in ("candidate", "all"):
            cases = [c for c in gold.get("candidate_cases") or []
                     if args.split == "all" or c.get("split") == args.split]
            report["candidate"] = run_candidate_level(root, cases)
        if args.level in ("text", "all"):
            cases = [c for c in gold.get("text_cases") or []
                     if args.split == "all" or c.get("split") == args.split]
            report["text"] = run_text_level(root, cases)
    finally:
        with contextlib.suppress(ValueError):
            sys.path.remove(root)

    report["elapsed_seconds"] = round(time.time() - started, 1)
    report["peak_memory_mib"] = peak_memory_mib()
    report["metrics"] = [compute_metrics(report, split)
                         for split in ("all", "dev", "test")]

    print(format_report(report))
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=1,
                      default=str)
        print(f"\nмашинный отчёт: {args.json_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
