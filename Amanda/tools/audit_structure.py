# -*- coding: utf-8 -*-
"""СТРУКТУРНЫЙ АУДИТ ХАРДКОДА (AST).

Словарный аудит (`audit_hardcode.py`) ищет 16 «слов предметной области» —
такой список всегда неполон. Этот аудит ищет СТРУКТУРЫ, в которых живёт
хардкод:

  R1  engine/: таблицы слов и сравнения с русскими строками
      (движок не должен знать слов);
  R2  таблицы слов (>= MIN_TABLE русских строк) вне lang/ и вне tools/
      (знание о языке живёт в lang/ru или в data/*.json);
  R3  одинаковые таблицы в разных файлах (нарушение «один источник правды»);
  R4  абсолютные пути в коде (должны быть в конфиге);
  R5  дробные пороги в сравнениях вне tools/ и lang/ (должны быть в конфиге);
  R6  большие таблицы внутри lang/ — кандидаты вынести в data-файлы.

Запуск:
    python tools/audit_structure.py [--json out.json] [--baseline base.json]

С `--baseline` код возврата 1, если число находок по правилу R1–R5 выросло.
R6 — не нарушение, а «задний план»: базовой линии для него нет.
"""
import ast
import collections
import glob
import itertools
import json
import os
import re
import sys

CYR = re.compile(r'[А-Яа-яЁё]')
MIN_TABLE = 8      # с какого числа русских строк считать список «таблицей»
BIG_LANG = 50      # таблица в lang/ крупнее — кандидат в data-файл
SKIP = ('tests/', '.git/', 'archive/', '__pycache__')

NAMES = {
    'R1': 'движок знает слова',
    'R2': 'таблицы слов вне lang/',
    'R3': 'дубликаты таблиц',
    'R4': 'жёсткие пути',
    'R5': 'пороги в коде',
    'R6': 'большие таблицы в lang/ (в data)',
}
GUARDED = ('R1', 'R2', 'R3', 'R4', 'R5')


def _cy(v):
    return isinstance(v, str) and CYR.search(v) is not None


def _words_of(node):
    """Слова из набора/списка/словаря-литерала."""
    elts = node.keys if isinstance(node, ast.Dict) else node.elts
    return {e.value.lower() for e in elts
            if isinstance(e, ast.Constant) and _cy(e.value)}


def scan(root='.'):
    findings = collections.defaultdict(list)
    tables = {}
    for path in sorted(glob.glob(os.path.join(root, '**/*.py'), recursive=True)):
        rel = os.path.relpath(path, root)
        if rel.startswith(SKIP) or '/archive/' in rel:
            continue
        try:
            tree = ast.parse(open(path, encoding='utf-8').read())
        except Exception:
            continue
        in_engine = rel.startswith('engine/')
        in_lang = rel.startswith('lang/')
        for node in ast.walk(tree):
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(
                    node.value, (ast.Set, ast.List, ast.Tuple, ast.Dict)):
                words = _words_of(node.value)
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                name = getattr(target, 'id', getattr(target, 'attr', '?'))
                if in_engine and len(words) >= 3:
                    findings['R1'].append(
                        (rel, node.lineno, 'таблица %s (%d слов)' % (name, len(words))))
                elif (not in_lang and len(words) >= MIN_TABLE
                      and not rel.startswith('tools/')):
                    findings['R2'].append(
                        (rel, node.lineno, '%s (%d слов)' % (name, len(words))))
                if in_lang and len(words) >= BIG_LANG:
                    findings['R6'].append(
                        (rel, node.lineno, '%s (%d слов)' % (name, len(words))))
                if len(words) >= MIN_TABLE and not rel.startswith('tools/'):
                    tables[(rel, name)] = words
            if in_engine and isinstance(node, ast.Compare):
                for comp in node.comparators:
                    if isinstance(comp, (ast.Constant, ast.Set, ast.Tuple, ast.List)):
                        if isinstance(comp, ast.Constant):
                            ws = {comp.value} if _cy(comp.value) else set()
                        else:
                            ws = _words_of(comp)
                        if ws:
                            findings['R1'].append(
                                (rel, node.lineno,
                                 'сравнение со словами %s' % sorted(ws)[:3]))
            if isinstance(node, ast.Compare) and not rel.startswith(('tools/', 'lang/')):
                for comp in [node.left] + node.comparators:
                    if (isinstance(comp, ast.Constant)
                            and isinstance(comp.value, float)
                            and comp.value not in (0.0, 1.0)):
                        findings['R5'].append((rel, node.lineno, 'порог %s' % comp.value))
    return findings, tables


def _paths(root='.', tables=None):
    """R4 считаются по исходнику, R3 — по уже собранным таблицам."""
    findings = collections.defaultdict(list)
    tables = dict(tables or {})
    for path in sorted(glob.glob(os.path.join(root, '**/*.py'), recursive=True)):
        rel = os.path.relpath(path, root)
        if rel.startswith(SKIP) or '/archive/' in rel:
            continue
        src = open(path, encoding='utf-8').read()
        for m in re.finditer(r"""['"](/(?:home|mnt|tmp)/[^'"\s]+)['"]""", src):
            findings['R4'].append(
                (rel, src[:m.start()].count('\n') + 1, m.group(1)))
    for (a, wa), (b, wb) in itertools.combinations(tables.items(), 2):
        if a[0] == b[0]:
            continue
        small = min(len(wa), len(wb))
        if small and len(wa & wb) / small >= 0.5:
            findings['R3'].append(
                (a[0], 0, '%s ≈ %s:%s (%d общих)' % (a[1], b[0], b[1], len(wa & wb))))
    return findings


def run(root='.'):
    findings, tables = scan(root)
    extra = _paths(root, tables)
    for key, rows in extra.items():
        findings[key].extend(rows)
    counts = {k: len(findings.get(k, [])) for k in NAMES}
    return counts, findings


def main(argv):
    root = '.'
    counts, findings = run(root)
    print('СТРУКТУРНЫЙ АУДИТ ХАРДКОДА')
    for key in NAMES:
        print('  %s %-34s %4d' % (key, NAMES[key], counts[key]))
        for rel, line, msg in findings.get(key, [])[:6]:
            print('       %s:%s  %s' % (rel, line, msg))
    if '--json' in argv:
        out = argv[argv.index('--json') + 1]
        json.dump({'counts': counts,
                   'findings': {k: [list(x) for x in findings.get(k, [])]
                                for k in NAMES}},
                  open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    if '--baseline' in argv:
        base = json.load(open(argv[argv.index('--baseline') + 1], encoding='utf-8'))['counts']
        grew = [k for k in GUARDED if counts[k] > base.get(k, 0)]
        if grew:
            print('РОСТ находок:', grew)
            return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
