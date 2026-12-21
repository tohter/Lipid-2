# -*- coding: utf-8 -*-
"""Семантические классы модальности (аудит 19.12.2026).

До этого «может» жило в трёх таблицах и означало три разные вещи;
«редко» считалось отрицательной вероятностью; а «умеет» и «может»
давали разную уверенность одному и тому же знанию.

Здесь проверяется таблица из задания: одна русская конструкция —
один согласованный смысл у всех потребителей языкового слоя.
"""
import pytest

from lang.ru import modality as M
from lang.ru import frames


# ── 1. Таблица смыслов из задания ───────────────────────────────────

CASES = [
    ("Он умеет программировать", M.ABILITY, "must"),
    ("Он может программировать", M.ABILITY, "must"),
    ("Может быть, он дома", M.EPISTEMIC, "may"),
    ("Ему можно войти", M.PERMISSION, "must"),
    ("Он обязан войти", M.OBLIGATION, "must"),
    ("Он способен открыть дверь", M.ABILITY, "must"),
    ("Он любит программировать", M.TENDENCY, "may"),
    ("Он привык программировать", M.TENDENCY, "may"),
    ("Он склонен программировать", M.TENDENCY, "may"),
    ("Он иногда программирует", M.FREQUENCY, "may"),
    ("Он редко программирует", M.FREQUENCY, "may"),
    ("Он мог бы программировать", M.IRREALIS, "may"),
    ("Он не может не программировать", M.ABILITY, "must"),
]


@pytest.mark.parametrize("sent,cls,mod", CASES)
def test_class_and_modality(sent, cls, mod):
    assert M.detect_class(sent) == cls, sent
    assert M.modality_of(sent) == mod, sent


def test_can_and_umet_are_same_ability():
    """«умеет» и «может» в обычном вопросе о навыке — одна способность."""
    assert M.detect_class("Он умеет программировать") == M.ABILITY
    assert M.detect_class("Он может программировать") == M.ABILITY


def test_skill_and_current_opportunity_do_not_mix():
    """«Умеет плавать, но сейчас не может плавать»: навык остаётся навыком."""
    s = "Он умеет плавать, но сейчас не может плавать"
    assert M.ABILITY in M.classes_in(s)


def test_frequency_is_not_negative_probability():
    """«Редко» — частота, не «обычно не» (probably_not)."""
    assert M.modality_of("Он редко программирует") == "may"
    assert M.modality_of("Он изредка программирует") == "may"


def test_negated_frequency_is_probably_not():
    """«Обычно не» — именно отрицательная частота."""
    assert M.modality_of("Он обычно не программирует") == "probably_not"


def test_double_negation_is_ability_not_negation():
    """Двойное отрицание «не может не» — утверждение (полярность +1)."""
    from lang.ru import negation
    assert negation.polarity("Он не может не программировать") == 1
    assert M.detect_class("Он не может не программировать") == M.ABILITY


def test_ambiguous_can_kept_when_no_context():
    """Без инфинитива и без другого маркера «может» не выбирается."""
    assert M.detect_class("Это может случиться") == M.CAN


# ── 2. Старые таблицы согласны с новым слоем ─────────────────────────

def test_frequency_word_does_not_recolour_ability(tmp_path):
    """«иногда умеет ловить» — способность (must), а не частота (may).

    Дефект: класс брался по слову всего предложения и «иногда»
    перекрашивало знание из факта в догадку.
    """
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher
    w = AmandaWriter(base_path=str(tmp_path / "b.json"),
                     draft_path=str(tmp_path / "d.json"))
    t = TextTeacher(writer=w)
    assert t._can_do_class("Кошка иногда умеет ловить мышей.") \
        == (M.ABILITY, "must")
    assert t._can_do_class("Кошка склонна спать днём.") \
        == (M.TENDENCY, "may")


def test_adverb_before_modal_is_not_subject(tmp_path):
    """«иногда» перед модальным словом — наречие, а не подлежащее.

    Дефект: «Кошка иногда умеет ловить мышей» давало субъект «иногда».
    Правило грамматическое (POS=ADVB), а не список слов.
    """
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher
    w = AmandaWriter(base_path=str(tmp_path / "b.json"),
                     draft_path=str(tmp_path / "d.json"))
    t = TextTeacher(writer=w)
    for sent in ("Кошка иногда умеет ловить мышей.",
                 "Кошка всегда умеет ловить мышей."):
        got = t._analyze_can_do(sent)
        assert got and got[0] == "кошка" and got[1] == "ловить", (sent, got)
    assert t._can_do_class("Кошка иногда умеет ловить мышей.") \
        == (M.ABILITY, "must")


# ── 5. Хвосты аудита: доменное слово и единый источник ──────────────

def test_no_domain_word_in_pro_subjects():
    """«процесс» — понятие, а не заместитель подлежащего."""
    from lang.ru import teacher_words as T
    assert "процесс" not in T._PRO_SUBJECTS
    # остальные — местоимения/заглушки: настоящие
    assert {"он", "она", "это"} <= set(T._PRO_SUBJECTS)


def test_audit_service_words_derived_from_language():
    """SERVICE_WORDS в tools/audit_hardcode — производное от языка.

    Вторая копия списка предлогов-союзов жила в инструменте аудита;
    теперь база взята из lang/ru/prepositions.py.
    """
    import importlib.util, os, sys
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location(
        "_audit_hardcode", os.path.join(root, "tools", "audit_hardcode.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sys.path.insert(0, root)
    from lang.ru.prepositions import PREPOSITIONS
    assert set(PREPOSITIONS) <= set(mod.SERVICE_WORDS)


def test_big_language_tables_live_in_data():
    """R6=0: CHANGE_VERBS и пары вида — в data/lang_tables.json, не в коде."""
    from lang.ru import lang_tables, frames, label_words
    assert len(frames.CHANGE_VERBS) == 52   # +продлять (§27 п.5)
    assert len(label_words.ASPECT_PERFECTIVE) == 56
    assert len(label_words.ASPECT_IMPERFECTIVE) == 58
    assert lang_tables.change_verbs() == frames.CHANGE_VERBS
    # знак читается из данных
    assert frames.change_sign("расти") == 1
    assert frames.change_sign("падать") == -1
    assert label_words.ASPECT_PERFECTIVE["создать"] == "создавать"


def test_frames_modality_uses_semantic_classes():
    """frames.detect_modality — та же точка правды, что и modality_of."""
    for sent, _cls, mod in CASES:
        assert frames.detect_modality(sent) == mod, sent


def test_irrealis_lemmas_have_no_naked_moch():
    """«мочь» больше не ярлык нереальности: «может программировать» — факт."""
    from lang.ru import label_words
    assert "мочь" not in label_words.IRREALIS_LEMMAS
    assert "смочь" not in label_words.IRREALIS_LEMMAS


def test_modality_can_frame_is_derived_from_classes():
    """Рамка can_do собрана из классов (ABILITY | TENDENCY), а не сама."""
    from lang.ru import teacher_words as T
    assert "умеет" in T._MODAL_CAN
    assert "способен" in T._MODAL_CAN
    assert "склонен" in T._MODAL_CAN
    assert set(M.ABILITY_WORDS) <= set(T._MODAL_CAN)


def test_skill_frame_marks_tendency_as_may(tmp_path):
    """Учитель: «память склонна идеализировать» — ребро с модальностью may."""
    from teachers.amanda_writer import AmandaWriter
    from teachers.train_text import TextTeacher
    w = AmandaWriter(base_path=str(tmp_path / "b.json"),
                     draft_path=str(tmp_path / "d.json"))
    t = TextTeacher(writer=w)
    got = t._analyze_can_do(
        "С возрастом человеческая память склонна идеализировать прошлое.")
    assert got and got[0] == "память" and got[1] == "идеализировать"
    assert t._can_do_class(
        "С возрастом человеческая память склонна идеализировать прошлое.") \
        == (M.TENDENCY, "may")
    # а явная способность — факт
    assert t._can_do_class("Кошка умеет мяукать громко.") == (M.ABILITY, "must")


# ── 3. Единый источник правил ────────────────────────────────────────

def test_necessity_preds_derived_from_single_source():
    """_NAUKA_REQUIRE_PREDS ⊂ frames.NECESSITY_MARKERS (не отдельная копия)."""
    from lang.ru import teacher_words as T
    assert set(T._NAUKA_REQUIRE_PREDS) <= set(frames.NECESSITY_MARKERS)


def test_locative_verbs_share_frames_source():
    """Шесть связок LOCATED_IN живут в frames.TABLE, учитель берёт их оттуда."""
    from lang.ru import teacher_words as T
    fr_loc = {f.pattern for f in frames.TABLE.all_frames()
              if f.rel == "LOCATED_IN"}
    assert fr_loc <= set(T._LOCATIVE_VERBS)


# ── 4. Неоднозначность get_frame ─────────────────────────────────────

def test_get_frame_refuses_to_guess():
    """«превращаться» имеет две рамки — без контекста выбор запрещён."""
    assert frames.TABLE.get_frame("превращаться") is None


def test_get_frame_chooses_by_case_or_preposition():
    """С предлогом «в» (accs) — превращение, а не «превращаться чем»."""
    f = frames.TABLE.get_frame("превращаться", prep_phrase=True)
    assert f is not None and f.rel == "TRANSFORMS_TO"
    f2 = frames.TABLE.get_frame("превращаться", obj_case="accs")
    assert f2 is not None and f2.rel == "TRANSFORMS_TO"
    # одна рамка у леммы — как прежде
    assert frames.link_type("состоять") == "HAS_PART"


def test_link_verbs_module_archived():
    """Мёртвый дубликат lang/ru/link_verbs.py убран из кода."""
    import importlib
    with pytest.raises(ImportError):
        importlib.import_module("lang.ru.link_verbs")


def test_frames_conflicts_resolved_by_meaning():
    """Та же лемма — одна роль во всех потребителях (frames = истина)."""
    assert frames.link_type("состоять") == "HAS_PART"
    assert frames.link_type("содержать") == "HAS_PART"
    assert frames.link_type("входить") == "HAS_PART"
    assert frames.link_type("являться") == "IS_A"
