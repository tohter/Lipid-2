"""Contracts for the deterministic AST-only project map."""
import ast
import json
from pathlib import Path
import unittest

from tools.project_map import ROOT, build_project_map


class ProjectMapContract(unittest.TestCase):
    def setUp(self):
        self.notes = json.loads((ROOT / "tools/project_map_notes.json").read_text(
            encoding="utf-8"))
        self.map_text = (ROOT / "PROJECT_MAP.md").read_text(encoding="utf-8")

    def _section_paths(self, title):
        marker = f"## {title}\n"
        body = self.map_text.split(marker, 1)[1].split("\n## ", 1)[0]
        return [line.split("`", 2)[1] for line in body.splitlines()
                if line.startswith("- `")]

    def test_generated_map_matches_memory_byte_for_byte(self):
        generated = build_project_map().encode("utf-8")
        saved = (ROOT / "PROJECT_MAP.md").read_bytes()
        self.assertEqual(generated, saved,
                         "PROJECT_MAP.md is stale; rerun the project map generator")

    def test_every_production_orphan_has_a_status(self):
        orphans = self._section_paths("Сироты")
        required = [p for p in orphans if not p.startswith(("tests/", "tools/"))]
        missing = [p for p in required
                   if not self.notes.get(p, {}).get("status", "").strip()]
        self.assertEqual(missing, [],
                         f"new production orphans lack a status: {missing}")

    def test_core_and_brain_docstring_gaps_are_explicitly_waived(self):
        missing = set(self._section_paths(
            "Модули `core/` и `brain/` без первой строки docstring"))
        waived = {p for p, d in self.notes.items()
                  if d.get("note") == "нет докстринга"}
        self.assertEqual(missing, waived,
                         "core/brain docstring gaps changed; do not edit modules, "
                         "review and update notes only")

    def test_generator_source_has_no_project_imports(self):
        source_path = ROOT / "tools/project_map.py"
        tree = ast.parse(source_path.read_text(encoding="utf-8"),
                         filename=source_path.as_posix())
        local_roots = {p.name for p in ROOT.iterdir() if p.is_dir()
                       and not p.name.startswith(".") and p.name != ".venv"}
        local_roots.update(p.stem for p in ROOT.glob("*.py"))
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(a.name.split(".", 1)[0] for a in node.names
                             if a.name.split(".", 1)[0] in local_roots)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                top = node.module.split(".", 1)[0]
                if top in local_roots:
                    found.add(top)
        self.assertEqual(found, set(),
                         f"generator imports project code: {sorted(found)}")


if __name__ == "__main__":
    unittest.main()
