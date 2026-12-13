#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ПИЛОТ «кормления» (Задание 4, фаза 4).

Гонит корпус `data/corpus/pilot.jsonl` через учителя в ОТДЕЛЬНУЮ базу
`data/pilot.sqlite` (основная `data/lipid_base.*` не трогается), затем сон,
затем метрики и выборку для Виктора.

Запуск:
    ../.venv/bin/python tools/run_pilot.py               # полный пилот
    ../.venv/bin/python tools/run_pilot.py --limit 40     # проба
    ../.venv/bin/python tools/run_pilot.py --reset        # начать с чистой базы

Что делает:
  1. Параллельно (не более `ядра − 2`) гонит абзацы через `TextTeacher`.
     У каждого рабочего свой временный стор: SQLite не мешает друг другу.
     Связи-кандидаты складываются в журнал `data/pilot_done.jsonl`
     по мере готовности документов — это позволяет возобновлять прогон
     (повторный запуск пропускает уже сделанные документы).
  2. Сливает наблюдения всех рабочих в `data/pilot.sqlite` (склейка по
     ключу связи, счётчики по МНОЖЕСТВАМ документов/шаблонов).
  3. Запускает сон (`tools/sleep.py`) на пилотной базе с рабочей конфигурацией.
  4. Считает метрики: время на абзац и на 1000, потолок памяти, число
     кандидатов, распределение числа независимых документов на кандидата,
     статусы (повышено/удержано/отклонено/фигуративно/карантин).
  5. Пишет выборку для Виктора: до 50 повышенных и 30 случайных
     удержанных/карантинных связей с предложениями-источниками —
     `reports/candidates_sample_pilot.csv`.

Каждый абзац обрабатывается под жёстким таймаутом; зависший абзац
пропускается, а не вешает весь прогон.
"""
import argparse
import contextlib
import csv
import json
import os
import random
import signal
import sys
import time
import traceback
import uuid
from typing import Dict, List, Optional, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(_HERE)
sys.path.insert(0, ROOT)

from engine.store import open_store_for_base  # noqa: E402

CORPUS = os.path.join(ROOT, "data", "corpus", "pilot.jsonl")
PILOT_DB = os.path.join(ROOT, "data", "pilot.sqlite")
JOURNAL = os.path.join(ROOT, "data", "pilot_done.jsonl")
SAMPLE_CSV = os.path.join(ROOT, "reports", "candidates_sample_pilot.csv")

PER_DOC_TIMEOUT = 300  # секунд на абзац: защита от зависания разбора


class _DocTimeout(Exception):
    pass


def _raise_timeout(_signum, _frame):
    raise _DocTimeout()


def load_corpus(path: str = CORPUS) -> List[Dict]:
    records = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def load_journal(path: str = JOURNAL) -> Dict[str, List[Dict]]:
    """Уже обработанные документы: `doc -> [наблюдения]`."""
    done: Dict[str, List[Dict]] = {}
    if not os.path.exists(path):
        return done
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            done[item.get("doc", "")] = item.get("edges", [])
    return done


def _worker_init():
    """В рабочем процессе: сеть off, шум логов глушим."""
    import contextlib as _ctx
    import io as _io
    import teachers.lexicon as lx

    def _off(*_a, **_k):
        raise OSError("offline")

    lx._http_get = _off
    # Подавляем служебные предупреждения учителя в stdout (они не о метриках).
    with contextlib.redirect_stdout(_io.StringIO()), \
            contextlib.redirect_stderr(_io.StringIO()):
        import teachers.train_text  # noqa: F401


def article_of(record: Dict) -> str:
    """Идентификатор СТАТЬИ (единица независимости документа, решение п. в).

    Абзацы одной статьи должны схлопываться в один документ, иначе повтор
    внутри статьи ложно завышает n_documents. Берём название статьи; если
    его нет — префикс doc без номера абзаца.
    """
    title = (record.get("title") or "").strip()
    if title:
        return title
    return (record.get("doc_hash") or record.get("doc", "").split(":")[0])


def _parse_chunk(records: List[Dict], tmp_dir: str) -> List[Dict]:
    """Обработать набор абзацев в СВОЁМ временном сторе, вернуть наблюдения.

    Каждый документ — под таймаутом; зависший (или с ошибкой) помечается и
    всё равно возвращается (с пустыми наблюдениями), чтобы возобновление знало
    его статус. Стор рабочего приватный — все его связи принадлежат
    документам этого набора, поэтому сбираем их ОДИН раз в конце (не O(n²)).
    """
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher

    base = os.path.join(tmp_dir, f"base_{uuid.uuid4().hex}.json")
    store = open_store_for_base(base)
    draft = os.path.join(tmp_dir, f"draft_{uuid.uuid4().hex}.json")
    writer = AmandaWriter(base_path=base, draft_path=draft, store=store)
    teacher = TextTeacher(writer=writer)
    teacher.source_type = "encyclopedia"

    doc_status: Dict[str, str] = {}
    doc_error: Dict[str, str] = {}
    # причины фильтра аргументов (п. б): отфильтрованное не пропадает молча
    filter_stats: Dict[str, int] = {}
    old = signal.signal(signal.SIGALRM, _raise_timeout)
    try:
        for record in records:
            article = article_of(record)
            signal.setitimer(signal.ITIMER_REAL, PER_DOC_TIMEOUT)
            status = "ok"
            try:
                with contextlib.redirect_stdout(open(os.devnull, "w")), \
                        contextlib.redirect_stderr(open(os.devnull, "w")):
                    st = teacher.train(record.get("text", ""),
                                       document_id=article)
                for key, val in (st or {}).items():
                    if key.startswith("filtered_") and val:
                        filter_stats[key] = filter_stats.get(key, 0) + int(val)
            except _DocTimeout:
                status = "timeout"
            except Exception as exc:  # noqa: BLE001 - один абзац не должен ронять прогон
                status = "error"
                doc_error[article] = f"{type(exc).__name__}: {exc}"[:300]
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
            # статус статьи — "ok", если хотя бы один абзац разобран успешно
            if status == "ok" or article not in doc_status:
                doc_status[article] = status
            elif doc_status[article] != "ok":
                doc_status[article] = status
        # Единица независимости — СТАТЬЯ (п. в): все связи этого сторa из этих статей,
        # группировка по source.document (= статье).
        by_doc: Dict[str, List[Dict]] = {article: [] for article in doc_status}
        for edge in _collect_edges(store):
            article = (edge.get("source") or {}).get("document", "")
            by_doc.setdefault(article, []).append(edge)
    finally:
        signal.signal(signal.SIGALRM, old)
        with contextlib.suppress(Exception):
            store.close()

    return [{"doc": article, "status": doc_status.get(article, "ok"),
             "edges": edges, "error": doc_error.get(article, ""),
             "filter_stats": filter_stats,
             "peak_mb": memory_peak_mb()}
            for article, edges in by_doc.items()]


def _collect_edges(store) -> List[Dict]:
    """Все связи-кандидаты (наблюдения) из стора рабочего."""
    rows = store.get_candidate_edges(limit=1000000)
    out = []
    for row in rows:
        for src in row.get("sources") or []:
            out.append({
                "child": row["child"], "rel": row["rel"],
                "parent": row["parent"], "polarity": row.get("polarity", 1),
                "world": row.get("world", "real"),
                "modality": row.get("modality", "must"),
                "kind": row.get("kind", "unknown"),
                "status": row.get("status", "quarantine"),
                "source": src,
            })
    return out


def _chunks(items: List[Dict], workers: int) -> List[List[Dict]]:
    """Разбить абзацы на куски для рабочих, НЕ РАЗРЫВАЯ статью.

    Абзацы одной статьи должны считаться одним документом (п. в), поэтому
    все абзацы статьи обязаны попасть в один кусок — иначе два рабочих
    запишут журнал под одним ключом и один результат потеряется.
    """
    groups: Dict[str, List[Dict]] = {}
    for it in items:
        groups.setdefault(article_of(it), []).append(it)
    buckets: List[List[Dict]] = [[] for _ in range(max(1, workers))]
    sizes = [0] * len(buckets)
    for grp in groups.values():
        i = sizes.index(min(sizes))
        buckets[i].extend(grp)
        sizes[i] += len(grp)
    return [b for b in buckets if b]


def run_parse(records: List[Dict], workers: int, journal_path: str,
              quiet: bool = False) -> Dict[str, List[Dict]]:
    """Параллельный разбор корпуса. Пишет журнал по мере готовности.

    Возобновление: документы, уже записанные в журнал, пропускаются.
    """
    done = load_journal(journal_path)
    todo: List[Dict] = []
    seen_articles = set(done)
    for r in records:
        if article_of(r) in seen_articles:
            continue
        todo.append(r)
    if not quiet:
        print(f"абзацев всего: {len(records)}, статей сделано: {len(done)}, "
              f"абзацев к разбору: {len(todo)} (рабочих: {workers})")
    if not todo:
        return done

    import multiprocessing as mp
    import tempfile

    tmp_root = tempfile.mkdtemp(prefix="pilot_")
    started = time.time()
    journal_handle = open(journal_path, "a", encoding="utf-8")
    try:
        ctx = mp.get_context("fork")
        with ctx.Pool(processes=workers, initializer=_worker_init) as pool:
            tasks = [pool.apply_async(_parse_chunk, (chunk, tmp_root))
                     for chunk in _chunks(todo, workers)]
            finished = 0
            peaks: List[float] = []
            filters: Dict[str, int] = {}
            for task in tasks:
                for item in task.get():
                    done[item["doc"]] = item["edges"]
                    if item.get("peak_mb"):
                        peaks.append(float(item["peak_mb"]))
                    for key, val in (item.get("filter_stats") or {}).items():
                        filters[key] = filters.get(key, 0) + int(val)
                    journal_handle.write(
                        json.dumps({"doc": item["doc"],
                                    "status": item.get("status"),
                                    "error": item.get("error", ""),
                                    "edges": item["edges"]},
                                   ensure_ascii=False) + "\n")
                    journal_handle.flush()
                    finished += 1
                    if not quiet and finished % 50 == 0:
                        print(f"  статей готово {len(done)} "
                              f"({time.time() - started:.0f} с)")
            run_parse.peak_mb = max(peaks) if peaks else 0.0
            run_parse.filter_stats = filters
    finally:
        journal_handle.close()
        import shutil
        shutil.rmtree(tmp_root, ignore_errors=True)
    if not quiet:
        print(f"разбор готов за {time.time() - started:.0f} с")
    return done


def merge_into_pilot(done: Dict[str, List[Dict]], db_path: str,
                     reset: bool = False) -> Tuple[object, int]:
    """Слить наблюдения в пилотную базу. Возвращает (store, число наблюдений)."""
    if reset:
        for suffix in ("", "-wal", "-shm"):
            path = db_path + suffix
            if os.path.exists(path):
                os.remove(path)
    store = open_store_for_base(db_path)
    applied = 0
    for doc, edges in done.items():
        for edge in edges:
            store.add_candidate_edge(
                edge["child"], edge["rel"], edge["parent"],
                polarity=int(edge.get("polarity", 1)),
                world=edge.get("world", "real"),
                modality=edge.get("modality", "must"),
                kind=edge.get("kind", "unknown"),
                status=edge.get("status", "quarantine"),
                source=edge.get("source"),
                trust=float((edge.get("source") or {}).get("confidence", 0)
                            or 0))
            applied += 1
    return store, applied


def memory_peak_mb() -> float:
    """Пиковый RSS текущего процесса в МБ (Linux /proc)."""
    try:
        with open("/proc/self/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmHWM:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return 0.0


def missing_sense_note(edges: List[Dict]) -> int:
    """Сколько кандидатов помечено как сомнительный смысл (омоним/усечение).

    Метка `sense_uncertain` в базе пока не хранится; здесь считаем те, у
    которых в источнике есть признак сомнения (заглушка-честность: 0, пока
    признак не введён).
    """
    count = 0
    for edge in edges:
        if (edge.get("source") or {}).get("sense_uncertain"):
            count += 1
    return count


def collect_metrics(store, done: Dict[str, List[Dict]],
                    parse_seconds: float, sleep_seconds: float,
                    docs_total: int) -> Dict:
    """Собрать все метрики пилота."""
    edges = store.get_candidate_edges(limit=1000000)
    docs_done = len(done)
    doc_hist: Dict[int, int] = {}
    status_count: Dict[str, int] = {}
    figurative = 0
    for row in edges:
        nd = int(row.get("n_documents") or 0)
        doc_hist[nd] = doc_hist.get(nd, 0) + 1
        status = row.get("status") or "quarantine"
        status_count[status] = status_count.get(status, 0) + 1
        if row.get("figurative"):
            figurative += 1
    all_obs = sum(len(v) for v in done.values())
    return {
        "documents_total_in_corpus": docs_total,
        "documents_processed": docs_done,
        "observations": all_obs,
        "candidates_unique": len(edges),
        "parse_seconds": round(parse_seconds, 1),
        "sleep_seconds": round(sleep_seconds, 1),
        "seconds_per_doc": round(parse_seconds / docs_done, 2) if docs_done else 0,
        "minutes_per_1000": (round(parse_seconds / docs_done * 1000 / 60, 1)
                             if docs_done else 0),
        "memory_peak_mb": memory_peak_mb(),
        "by_status": status_count,
        "figurative": figurative,
        "sense_uncertain": missing_sense_note([]),
        "documents_per_candidate": dict(sorted(doc_hist.items())),
        "documents_per_candidate_avg": (
            round(sum(k * v for k, v in doc_hist.items()) / len(edges), 2)
            if edges else 0),
        # причины фильтра аргументов (п. б): сколько отброшено и почему
        "filtered_arguments": dict(sorted(
            getattr(run_parse, "filter_stats", {}).items())),
    }


def _edge_key(edge) -> tuple:
    """Ключ ребра для дедупликации выборки: понятие, отношение, понятие."""
    return (str(edge.get("child") or "").lower(),
            str(edge.get("rel") or "").lower(),
            str(edge.get("parent") or "").lower())


def write_sample(store, path: str, promoted_limit: int = 50,
                 other_limit: int = 30, seed: int = 20260710) -> int:
    """Выборка связей для разметки Виктором: до 50 повышенных + 30 прочих.

    Если повышенных нет (так вышло на пилоте: ни одна связь не набрала 3
    документа и 2 шаблона), первая группа — до 50 САМЫХ ПОДКРЕПЛЁННЫХ
    кандидатов по числу независимых документов (именно их съел бы сон
    первыми). Так Виктор всё равно видит главный риск — что проходит
    в базу в первую очередь.
    """
    edges = store.get_candidate_edges(limit=1000000)
    promoted = [e for e in edges if e.get("status") == "promoted"]
    rnd = random.Random(seed)
    rnd.shuffle(promoted)
    if promoted:
        # Решение Виктора: для критерия 0,95 в выборку идут ВСЕ повышенные
        # связи, а не случайные 50 — их мало, и решать надо по всем.
        top = [(e, "promoted") for e in promoted]
    else:
        strongest = sorted(edges, key=lambda e: -(int(e.get("n_documents")
                                                      or 0)))
        top = [(e, "strongest") for e in strongest[:promoted_limit]]
    # ВАЖНО: группы не должны пересекаться. Одно ребро — одна строка выборки,
    # иначе Виктор размечает дубли и «уникальных» строк оказывается меньше,
    # чем строк в файле (так и вышло: 110 строк = 79 рёбер + 31 дубль).
    picked = list(top)
    taken = {_edge_key(e) for e, _ in picked}
    others = [e for e in edges
              if e.get("status") in ("held", "quarantine", "figurative",
                                     "rejected")
              and _edge_key(e) not in taken]
    rnd.shuffle(others)
    tail = others[:other_limit]
    picked += [(e, "other") for e in tail]
    taken |= {_edge_key(e) for e in tail}
    # Отдельная группа — "сильнейшие с осмысленными аргументами"
    # (оба — существительные), чтобы Виктор видел не только мусор в топе.
    try:
        import pymorphy3  # noqa: F401
        morph = pymorphy3.MorphAnalyzer()

        def _is_noun(word: str) -> bool:
            try:
                return any(q.tag.POS == "NOUN" for q in morph.parse(word))
            except Exception:  # noqa: BLE001
                return False

        noun = [e for e in edges
                if _edge_key(e) not in taken
                and _is_noun(e.get("child") or "")
                and _is_noun(e.get("parent") or "")]
        noun.sort(key=lambda e: -(int(e.get("n_documents") or 0)))
        tail_noun = noun[:other_limit]
        picked += [(e, "strongest_noun") for e in tail_noun]
        taken |= {_edge_key(e) for e in tail_noun}
    except Exception:  # noqa: BLE001 - без морфологии просто без группы
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        # `frame` — идентификатор рамки разбора (тот, что пишется в улику как
        # `pattern`): без него нельзя считать точность ПО РАМКАМ и отключать
        # плохие рамки. `frames` — все рамки ребра через «|».
        writer.writerow(["n", "group", "child", "rel", "parent", "polarity",
                         "status", "trust", "documents", "patterns",
                         "source_type", "frame", "frames", "sentence",
                         "verdict", "reason_code"])
        for i, (edge, group) in enumerate(picked, 1):
            sources = edge.get("sources") or []
            src = sources[0] if sources else {}
            frames = []
            for s in sources:
                f = (s or {}).get("pattern") or ""
                if f and f not in frames:
                    frames.append(f)
            writer.writerow([
                i, group, edge.get("child"), edge.get("rel"),
                edge.get("parent"), edge.get("polarity"),
                edge.get("status"), round(float(edge.get("trust") or 0), 3),
                edge.get("n_documents"), edge.get("n_patterns"),
                src.get("source_type", ""), frames[0] if frames else "",
                "|".join(frames), (src.get("sentence") or "")[:200],
                "", ""])
    return len(picked)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Пилот кормления (фаза 4)")
    parser.add_argument("--corpus", default=CORPUS)
    parser.add_argument("--db", default=PILOT_DB)
    parser.add_argument("--journal", default=JOURNAL)
    parser.add_argument("--sample", default=SAMPLE_CSV)
    parser.add_argument("--limit", type=int, default=0,
                        help="обработать не более N абзацев (проба)")
    parser.add_argument("--workers", type=int, default=0,
                        help="число рабочих (по умолчанию ядра−2)")
    parser.add_argument("--reset", action="store_true",
                        help="начать с чистой пилотной базы и журнала")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    cores = os.cpu_count() or 2
    workers = args.workers or max(1, cores - 2)

    if args.reset:
        for path in (args.db, args.journal):
            for suffix in ("", "-wal", "-shm"):
                p = path + suffix
                if os.path.exists(p):
                    os.remove(p)

    records = load_corpus(args.corpus)
    if args.limit:
        records = records[:args.limit]

    started = time.time()
    done = run_parse(records, workers, args.journal, quiet=args.quiet)
    parse_seconds = time.time() - started

    store, applied = merge_into_pilot(done, args.db, reset=False)
    try:
        from engine import router as route_module
        from tools import sleep as sleep_mod
        config = route_module.load_config()
        config["wiki_index_path"] = None
        t0 = time.time()
        sleep_mod.run_sleep(store, config=config)
        sleep_seconds = time.time() - t0

        metrics = collect_metrics(store, done, parse_seconds, sleep_seconds,
                                  len(records))
        metrics["observations_merged"] = applied
        metrics["memory_peak_mb"] = round(
            max(float(getattr(run_parse, "peak_mb", 0.0)),
                memory_peak_mb()), 1)
        written = write_sample(store, args.sample)
        metrics["sample_rows"] = written
    finally:
        with contextlib.suppress(Exception):
            store.close()

    print(json.dumps(metrics, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
