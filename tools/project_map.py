"""Build a deterministic, AST-only map of this project without importing it."""
from __future__ import annotations

import ast
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "PROJECT_MAP.md"
NOTES_PATH = ROOT / "tools" / "project_map_notes.json"
SKIP_DIRS = {"__pycache__", ".venv", "experiments"}


def _python_files() -> list[Path]:
    found = []
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        found.append(path)
    return sorted(found, key=lambda p: p.relative_to(ROOT).as_posix())


def _module_name(path: Path) -> str:
    rel = path.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _package_name(path: Path) -> str:
    rel = path.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    else:
        parts.pop()
    return ".".join(parts)


def _resolve_relative(package: str, level: int, module: str | None) -> str:
    parts = package.split(".") if package else []
    remove = level - 1
    if remove > len(parts):
        return ""
    if remove:
        parts = parts[:-remove]
    if module:
        parts.extend(module.split("."))
    return ".".join(parts)


def _longest_known_prefix(candidate: str, known: set[str]) -> str | None:
    parts = candidate.split(".") if candidate else []
    for end in range(len(parts), 0, -1):
        prefix = ".".join(parts[:end])
        if prefix in known:
            return prefix
    return None


def _imports(tree: ast.AST, path: Path, known: set[str]) -> set[str]:
    imported = set()
    package = _package_name(path)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                target = _longest_known_prefix(alias.name, known)
                if target:
                    imported.add(target)
        elif isinstance(node, ast.ImportFrom):
            base = (_resolve_relative(package, node.level, node.module)
                    if node.level else (node.module or ""))
            candidates = [base]
            for alias in node.names:
                if alias.name != "*":
                    candidates.append(f"{base}.{alias.name}" if base else alias.name)
            matches = [_longest_known_prefix(c, known) for c in candidates]
            matches = [m for m in matches if m]
            if matches:
                imported.add(max(matches, key=lambda name: (len(name.split(".")), len(name))))
    return imported


def build_project_map() -> str:
    paths = _python_files()
    module_for = {p: _module_name(p) for p in paths}
    known = {m for m in module_for.values() if m}
    parsed = {}
    for path in paths:
        src = path.read_text(encoding="utf-8")
        parsed[path] = (src, ast.parse(src, filename=path.as_posix()))

    imports_by_file = {p: _imports(tree, p, known)
                       for p, (_, tree) in parsed.items()}
    importers: dict[str, set[str]] = defaultdict(set)
    test_importers: dict[str, set[str]] = defaultdict(set)
    for source, targets in imports_by_file.items():
        source_rel = source.relative_to(ROOT).as_posix()
        is_test = source_rel.startswith("tests/")
        for target in targets:
            importers[target].add(source_rel)
            if is_test:
                test_importers[target].add(source_rel)

    notes = json.loads(NOTES_PATH.read_text(encoding="utf-8"))
    rows = []
    orphans = []
    packages = []
    untested = []
    for path in paths:
        rel = path.relative_to(ROOT).as_posix()
        module = module_for[path]
        src, tree = parsed[path]
        doc = ast.get_docstring(tree, clean=True) or ""
        first_doc = doc.splitlines()[0].strip() if doc.splitlines() else ""
        outside_tests = {x for x in importers[module]
                         if not x.startswith("tests/")}
        direct_tests = test_importers[module]
        n = notes.get(rel, {})
        row = {
            "path": rel,
            "directory": Path(rel).parent.as_posix() if "/" in rel else ".",
            "lines": len(src.splitlines()),
            "docstring": first_doc,
            "importers": len(outside_tests),
            "tests": len(direct_tests),
            "status": n.get("status", ""),
            "note": n.get("note", ""),
        }
        rows.append(row)
        # Package initializers are listed separately, not as orphans.
        if rel.endswith("__init__.py"):
            packages.append(rel)
        # Tests and CLI tools are consumers, not production orphan candidates.
        elif (not rel.startswith(("tests/", "tools/")) and not outside_tests):
            orphans.append(rel)
        if rel.startswith(("core/", "brain/")) and not first_doc \
                and not rel.endswith("__init__.py"):
            untested.append(rel)

    lines = ["СГЕНЕРИРОВАНО, руками не править", "",
             "# Карта проекта", "",
             "Сводка построена разбором Python AST. Модули проекта не импортируются",
             "и не исполняются. Импортёрами считаются файлы, не отдельные строки.", "",
             "## Файлы Python", "",
             "| файл | каталог | строк | первая строка docstring | статус | импортёры вне tests | прямые тесты-импортёры | пометка |",
             "|---|---|---:|---:|---:|---:|---:|---|"]
    for row in rows:
        doc = row["docstring"].replace("|", "\\|")
        status = row["status"].replace("|", "\\|")
        note = row["note"].replace("|", "\\|")
        lines.append(f"| `{row['path']}` | `{row['directory']}` | {row['lines']} | {doc} | {status} | {row['importers']} | {row['tests']} | {note} |")
    lines += ["", "## Сироты", "",
              "Production-модули без импортёров вне `tests/` и `tools/`; пакеты",
              "(`__init__.py`) перечислены в разделе «Пакеты». Список не является",
              "рекомендацией удалить файлы; назначение оставлено владельцу.", ""]
    lines.extend(f"- `{p}` — {notes.get(p, {}).get('status', 'без статуса')}"
                 for p in orphans)
    if not orphans:
        lines.append("- нет")
    lines += ["", "## Пакеты", "",
              "Инициализаторы пакетов (`__init__.py`). Они не считаются сиротами;",
              "их назначение закреплено пакетом.", ""]
    lines.extend(f"- `{p}` — {notes.get(p, {}).get('status', 'инициализатор_пакета')}"
                 for p in packages)
    lines += ["", "## Модули `core/` и `brain/` без прямого теста-импортёра", ""]
    no_test = [r["path"] for r in rows if r["path"].startswith(("core/", "brain/"))
               and r["tests"] == 0]
    lines.extend(f"- `{p}`" for p in no_test)
    if not no_test:
        lines.append("- нет")
    lines += ["", "## Модули `core/` и `brain/` без первой строки docstring", ""]
    lines.extend(f"- `{p}`" for p in untested)
    if not untested:
        lines.append("- нет")
    lines += ["", "## Примечания владельца", ""]
    lines.extend(f"- `{p}` — {d.get('status', '')} : {d.get('note', '')}"
                 for p, d in sorted(notes.items()))
    lines.append("")
    return "\n".join(lines)


def write_project_map() -> None:
    OUTPUT.write_text(build_project_map(), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write_project_map()
