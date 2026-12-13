#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""КОНТРОЛЬ НЕПРИКОСНОВЕННОГО (класс K), задание 5.

Правило чистки делит файлы на три класса:
  G — генерируемое: удалять/игнорировать;
  A — архивное: переносить в archive/;
  K — неприкосновенное: не трогать вообще.

Класс K — это то, чего нельзя восстановить: база знаний (`data/lipid_base.json`,
`data/lipid_base.db`), эталонные разметки (`tests/heldout/*`), золотой снимок
(`tests/golden/before.json`), конфиги. Слова в этой базе — ручной труд, а
`before.json` — единственное доказательство, что рефакторинг ничего не сломал.

Как работает. Хэши снимаются ОДИН раз (до чистки) и лежат в
`tests/heldout/K_HASHES.txt`. Потом, в начале и конце каждой фазы:

    ../.venv/bin/python tools/check_k.py --check tests/heldout/K_HASHES.txt
    ../.venv/bin/python tools/check_k.py --save  tests/heldout/K_HASHES.txt

`--save` разрешён только когда K-файлы НАМЕРЕННО менялись по слову Виктора.
Молчаливое пересохранение — то же самое, что подгонка golden: запрещено
правилом, а не кодом.

Код возврата: 0 — всё совпало; 1 — расхождение.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Что входит в K. Список явный: автоматический обход папки поймал бы
# генерируемое (corpus_*.json пилот, pilot_*.json, candidates_*).
#
# `data/lipid_base.db` сюда НЕ входит: по определению K — то, чего нельзя
# восстановить, а .db строится из `lipid_base.json` заново. Более того, SQLite
# пишет служебные данные и порядок вставки недетерминированно: два прогона
# дают разные байты при одинаковом содержимом. Хэшировать его — значит ловить
# ложное расхождение после каждой пересборки. Неприкосновенность JSON уже
# стережёт, а .db — производное.
_K_FILES = [
    "data/lipid_base.json",
    "data/sleep_config.json",
    "data/learned.json",
    "data/role_config.json",
    "data/abilities_demo.json",
    "data/plants_demo.json",
    "data/corpus_domains.json",
    "tests/golden/before.json",
]
_K_DIRS = [
    "tests/heldout",
    "lang/ru",
]


def _targets() -> list[str]:
    out: list[str] = []
    for f in _K_FILES:
        if os.path.exists(os.path.join(ROOT, f)):
            out.append(f)
    for d in _K_DIRS:
        full = os.path.join(ROOT, d)
        if not os.path.isdir(full):
            continue
        for name in sorted(os.listdir(full)):
            rel = os.path.join(d, name).replace(os.sep, "/")
            if name == "K_HASHES.txt":
                continue
            if os.path.isfile(os.path.join(ROOT, rel)):
                out.append(rel)
    return sorted(set(out))


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def compute() -> list[tuple[str, str]]:
    return [(rel, _sha256(os.path.join(ROOT, rel))) for rel in _targets()]


def _load(path: str) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 1)
            if len(parts) != 2:
                continue
            rows.append((parts[1].strip(), parts[0].strip()))
    return rows


def save(path: str) -> int:
    rows = compute()
    with open(path, "w", encoding="utf-8") as f:
        f.write("# Контрольные хэши неприкосновенного (класс K), задание 5.\n")
        f.write("# Проверка: ../.venv/bin/python tools/check_k.py --check "
                "tests/heldout/K_HASHES.txt\n")
        f.write("# Формат: sha256  путь (пути от корня Amanda/)\n")
        for rel, digest in rows:
            f.write(f"{digest}  {rel}\n")
    print(f"записано {len(rows)} хэшей -> {path}")
    return 0


def check(path: str) -> int:
    expected = {rel: digest for rel, digest in _load(path)}
    actual = {rel: digest for rel, digest in compute()}

    missing = sorted(set(expected) - set(actual))
    added = sorted(set(actual) - set(expected))
    changed = sorted(rel for rel in set(expected) & set(actual)
                     if expected[rel] != actual[rel])

    for rel in changed:
        print(f"ИЗМЕНЁН  {rel}")
        print(f"    было {expected[rel]}")
        print(f"    стало {actual[rel]}")
    for rel in missing:
        print(f"ПРОПАЛ   {rel}")
    for rel in added:
        print(f"ПОЯВИЛСЯ {rel}")

    if missing or added or changed:
        print(f"\nРАСХОЖДЕНИЯ: изменено {len(changed)}, пропало {len(missing)}, "
              f"появилось {len(added)}")
        return 1
    print(f"класс K: все {len(expected)} файлов совпали побайтно")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", metavar="ФАЙЛ")
    group.add_argument("--save", metavar="ФАЙЛ")
    args = ap.parse_args()
    if args.save:
        return save(args.save)
    return check(args.check)


if __name__ == "__main__":
    sys.exit(main())
