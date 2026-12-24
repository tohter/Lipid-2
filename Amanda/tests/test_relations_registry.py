# -*- coding: utf-8 -*-
"""§27 п.3: реестр отношений полон — OBJECT_OF, MENTIONS, DOMAIN в нём.

Раньше учитель писал эти рёбра строками, думалка читала их строками, а в
`engine/relations.py` (и `engine/ir.py`) их не было: реестр не знал часть
собственного языка связей.
"""
import sys

ROOT = "/home/tohter/LipidQwen/Amanda"
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def test_teacher_relations_are_in_registry():
    from engine.relations import REGISTRY
    for name in ("OBJECT_OF", "MENTIONS", "DOMAIN"):
        rel = REGISTRY.get_by_name(name)
        assert rel is not None, name
        assert rel.id and REGISTRY.get_name(rel.id) == name
        assert rel.inverse, name


def test_registry_and_ir_agree():
    """Один и тот же id у отношения в реестре и в ядре (ir.REL)."""
    from engine.relations import REGISTRY
    from engine.ir import REL
    for name in ("OBJECT_OF", "MENTIONS", "DOMAIN", "SYNONYM"):
        assert name in REL, name
        assert REGISTRY.get_id(name) == REL[name], name


def test_all_base_relations_are_registered():
    """Ни одного ребра базы с незарегистрированным именем отношения."""
    import json
    import os
    import pytest
    from engine.relations import REGISTRY
    path = ROOT + "/data/lipid_base.json"
    if not os.path.exists(path):
        pytest.skip("нет рабочей базы %s" % path)
    with open(path, encoding="utf-8") as fh:
        base = json.load(fh)
    for syn in base.get("synapses", []):
        rel = syn.get("rel")
        assert REGISTRY.get_by_name(rel) is not None, rel


def test_registry_is_complete_for_all_ir_opcodes():
    """§27 п.10: опкоды эмоций сознательно остаются в реестре.

    `REL_TRUST/REL_BETRAYAL/REL_FEAR/REL_AGGRESSION/REL_LOVE/REL_HUNGER`
    — типы синапсов ядра (есть в ir.REL), а не «модуль эмоций». Реестр
    обязан знать ВСЕ опкоды ядра с теми же id; убрать их из реестра
    значило бы сделать его непоследовательным.
    """
    from engine.relations import REGISTRY
    from engine.ir import REL
    for name, code in REL.items():
        rel = REGISTRY.get_by_name(name)
        assert rel is not None, name
        assert rel.id == code, (name, rel.id, code)
