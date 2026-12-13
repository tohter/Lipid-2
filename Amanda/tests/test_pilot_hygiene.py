#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Тесты задания 4, фаза 4.5 (решения Виктора по разделу 6 отчёта).

  (а) кандидат хранит РЕАЛЬНЫЙ идентификатор правила (анализатор/рамка),
      а не постоянное «synapse»; связь, найденная двумя разными правилами,
      имеет n_patterns = 2;
  (б) служебные слова / модальные и вспомогательные глаголы / предикативы /
      инфинитивы не становятся аргументами связи, а отфильтрованное
      считается по причинам (не пропадает молча);
  (в) единица независимости документа — СТАТЬЯ (название), а не абзац.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from teachers.amanda_writer import AmandaWriter, merge_learned
from teachers.train_text import TextTeacher
from engine import router as R
from engine.store import open_store_for_base
from lang.ru import service_words


def _make_writer(tmp):
    base = os.path.join(tmp, "base.json")
    draft = os.path.join(tmp, "learned.json")
    for p in (base, draft):
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"entities": {}, "synapses": []}, f, ensure_ascii=False)
    return AmandaWriter(base_path=base, draft_path=draft)


class PatternIdentityTest(unittest.TestCase):
    """(а) n_patterns считается по РЕАЛЬНОМУ правилу, а не по 'synapse'."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_patterns_")
        self.writer = _make_writer(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _candidate(self, child, rel, parent):
        for row in self.writer.store.get_candidate_edges(limit=100000):
            if (row["child"], row["parent"]) == (child, parent) \
                    and str(row["rel"]).upper() == rel.upper():
                return row
        return None

    def test_pattern_is_rule_identifier_not_synapse(self):
        # определение «Вода — это вещество.» даёт правило definition_is_a
        TextTeacher(writer=self.writer).train("Вода — это вещество.")
        row = self._candidate("вода", "IS_A", "вещество")
        self.assertIsNotNone(row, "связь вода IS_A вещество не найдена")
        patterns = {(s or {}).get("pattern") for s in row["sources"]
                    if (s or {}).get("pattern")}
        self.assertIn("definition_is_a", patterns)
        self.assertNotIn("synapse", patterns)

    def test_two_rules_give_n_patterns_two(self):
        # два РАЗНЫХ правила про одну и ту же пару (вода IS_A вещество):
        #  1) определение «Вода — это вещество.»  -> definition_is_a
        #  2) связка «Вода является веществом.»   -> link_verb
        # Оба абзаца — из РАЗНЫХ статей, чтобы пара подтверждалась.
        teacher = TextTeacher(writer=self.writer)
        teacher.train("Вода — это вещество.", document_id="Вода")
        teacher.train("Вода является веществом.", document_id="Вещество")
        row = self._candidate("вода", "IS_A", "вещество")
        self.assertIsNotNone(row, "связь вода IS_A вещество не найдена")
        self.assertGreaterEqual(int(row["n_patterns"]), 2,
                                f"n_patterns={row['n_patterns']}, "
                                f"sources={row['sources']}")


class ServiceArgumentFilterTest(unittest.TestCase):
    """(б) служебные слова/инфинитивы/предикативы — не аргументы связи."""

    def test_resource_is_language_data(self):
        self.assertTrue(service_words.is_forbidden_argument("быть"))
        self.assertTrue(service_words.is_forbidden_argument("мочь"))
        self.assertTrue(service_words.is_forbidden_argument("можно"))
        self.assertTrue(service_words.is_forbidden_argument("и"))
        self.assertFalse(service_words.is_forbidden_argument("вода"))
        self.assertFalse(service_words.is_forbidden_argument("гроза"))

    def test_infinitive_pos_is_forbidden_by_morphology(self):
        self.assertTrue(service_words.is_forbidden_argument("летать", "INFN"))
        self.assertTrue(service_words.is_forbidden_argument("нужно", "PRED"))

    def test_service_verb_does_not_become_link_argument(self):
        tmp = tempfile.mkdtemp(prefix="amanda_filter_")
        try:
            writer = _make_writer(tmp)
            teacher = TextTeacher(writer=writer)
            stats = teacher.train("Можно использовать воду.")
            # «можно» — предикатив: связь с «можно» не учится
            pairs = {(r["child"], r["parent"])
                     for r in writer.store.get_candidate_edges(limit=100000)}
            self.assertNotIn("можно", {c for c, _ in pairs})
            # отфильтрованное посчитано по причинам (не пропало молча)
            reasons = {k: v for k, v in stats.items()
                       if k.startswith("filtered_")}
            self.assertTrue(reasons, "нет счётчиков filtered_* в статистике")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_adjective_only_phrase_is_rejected(self):
        # фраза БЕЗ существительного-головы (только прилагательные) — не аргумент
        tmp = tempfile.mkdtemp(prefix="amanda_filter2_")
        try:
            writer = _make_writer(tmp)
            teacher = TextTeacher(writer=writer)
            self.assertFalse(teacher._arg_ok("общий глобальный"))
            # несогласованное прилагательное отбрасывается ТАМ, ГДЕ ЕСТЬ
            # ФОРМА СЛОВА — при сборке группы; аргумент сюда приходит уже
            # собранным, поэтому проверяем сборку, а не готовую лемму
            self.assertEqual(teacher.full_noun_group("общий минерализация"),
                             "минерализация")
            # согласованная группа — законный аргумент
            self.assertTrue(teacher._arg_ok("водяной смерч"))
            self.assertTrue(teacher._arg_ok("минерализация"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class ArticleIndependenceTest(unittest.TestCase):
    """(в) единица независимости документа — статья, а не абзац."""

    def test_article_of_uses_title(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from tools import run_pilot
        rec = {"doc": "abc123:4", "doc_hash": "abc123", "title": "Гроза"}
        self.assertEqual(run_pilot.article_of(rec), "Гроза")
        # без названия — префикс doc до номера абзаца
        self.assertEqual(run_pilot.article_of({"doc": "abc123:4"}),
                         "abc123")

    def test_chunks_do_not_split_article(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from tools import run_pilot
        records = []
        for title in ("A", "B", "C", "D"):
            for i in range(3):
                records.append({"doc": f"{title}:{i}", "title": title,
                                "text": "x"})
        for chunk in run_pilot._chunks(records, 3):
            titles = [r["title"] for r in chunk]
            # каждая статья целиком в одном куске
            self.assertEqual(titles.count("A") in (0, 3), True)
            self.assertEqual(titles.count("B") in (0, 3), True)


class NounGroupFormTest(unittest.TestCase):
    """П. 2 и 4 решений Виктора: именная группа собирается на ФОРМЕ слова.

    Омонимичный разбор не должен решать за нас: «водяной» первым разбором
    существительное, «воды» первым родительный единственного. Группа
    принимается, если согласованная пара разборов СУЩЕСТВУЕТ.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_np_")
        self.writer = _make_writer(self.tmp)
        self.teacher = TextTeacher(writer=self.writer)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_adjective_kept_with_ambiguous_head(self):
        # «водяной» — существительное первым разбором, но здесь это
        # прилагательное к «смерч»; группа обязана сохранить оба слова
        self.assertEqual(self.teacher.full_noun_group("водяной смерч"),
                         "водяной смерч")

    def test_plural_agreement_kept(self):
        # «пресные воды»: «воды» первым разбором род. ед., но согласованная
        # пара (им. мн.) есть
        self.assertIn("вода", self.teacher.full_noun_group("пресные воды"))

    def test_disagreeing_modifier_dropped(self):
        # «общий минерализация» — род не совпадает: прилагательное
        # отбрасывается, остаётся голова
        self.assertEqual(self.teacher.full_noun_group("общий минерализация"),
                         "минерализация")

    def test_genitive_dependent_is_part_of_group(self):
        group = self.teacher.full_noun_group("плотность воздуха")
        self.assertIn("плотность", group)
        self.assertIn("воздух", group)

    def test_pluralia_tantum_not_touched(self):
        # у pluralia tantum рода нет — согласование по числу, группа цела
        self.assertEqual(self.teacher.full_noun_group("сливки"), "сливка")

    def test_hard_noun_only_group(self):
        # «нуль балл»: оба слова существительные, согласования нет
        # (родительный зависимый не определился) — берётся голова
        self.assertTrue(self.teacher.full_noun_group("нуль балл"))


class DefinitionFormCheckTest(unittest.TestCase):
    """П. 3 решений Виктора: проверки формы обеих сторон определения."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="amanda_def_")
        cls.teacher = TextTeacher(writer=_make_writer(cls.tmp))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def defn(self, sent):
        return self.teacher._analyze_definition(sent)

    def test_plain_definition_kept(self):
        got = self.defn("Смерч — вихрь.")
        self.assertEqual(got[0], "смерч")
        self.assertEqual(got[1], "вихрь")

    def test_ordinal_left_side_rejected(self):
        self.assertIsNone(self.defn("Второй тип — пастбищники-номады."))

    def test_numeral_left_side_rejected(self):
        self.assertIsNone(self.defn("Один термометр — измерение."))

    def test_meta_word_right_side_rejected(self):
        self.assertIsNone(self.defn(
            "Тропическая волна — разновидность области низкого давления."))

    def test_proper_name_right_side_rejected(self):
        self.assertIsNone(self.defn("Основатель общества — Гэвин Претор-Пинни."))

    def test_relational_left_side_rejected(self):
        # «N + N» без общего падежа — отношение, а не термин
        self.assertIsNone(self.defn("Недостатки термоанемометров — прочность."))
        self.assertIsNone(self.defn("Плотность воздуха — функция давления."))

    def test_ambiguous_genitive_is_known_limit(self):
        """Известное ограничение морфологии, а не правило.

        У «применения» pymorphy даёт и родительный, и винительный разбор, хотя
        в этой фразе слово стоит в родительном. Неоднозначность не отличить
        без синтаксиса, поэтому такая строка проходит. Ограничение записано
        в отчёте фазы 4.6; списком слов не лечится.
        """
        self.assertIsNotNone(self.defn("Область применения — метеорология."))


class DirectBaseDocumentGateTest(unittest.TestCase):
    """П. 1 решений Виктора: одиночное свидетельство в базу не идёт."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_gate_")
        self.store = open_store_for_base(os.path.join(self.tmp, "b.json"))

    def tearDown(self):
        try:
            self.store.close()
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_config_threshold_is_data(self):
        cfg = R.load_config()
        self.assertGreaterEqual(
            int(cfg["routing"]["direct_base_min_documents"]), 2)

    def test_single_document_stays_quarantine(self):
        where = R.apply(self.store, "вода", "is_a", "вещество",
                        labels={"kind": "generic"}, source_type="encyclopedia",
                        pattern="definition_is_a", confidence=0.9,
                        document="doc1")
        self.assertEqual(where, R.QUARANTINE)

    def test_second_document_promotes(self):
        for doc in ("doc1", "doc2"):
            R.apply(self.store, "вода", "is_a", "вещество",
                    labels={"kind": "generic"}, source_type="encyclopedia",
                    pattern="definition_is_a", confidence=0.9, document=doc)
        edges = self.store.get_candidate_edges("promoted")
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["n_documents"], 2)


class NegationPolarityTest(unittest.TestCase):
    """Решение Виктора 4.7: отрицание в клаузе → полярность кандидата −1."""

    def setUp(self):
        from lang.ru import negation as N
        self.N = N

    def test_traction_engines_sentence(self):
        sent = ("Твердотопливные двигатели не содержат жидкого окислителя: "
                "окислитель входит в состав самого топлива.")
        self.assertTrue(self.N.is_negated(sent))
        self.assertEqual(self.N.polarity(sent), -1)

    def test_bezb_marker(self):
        self.assertEqual(self.N.polarity("Вода без примесей кипит позднее."), -1)

    def test_ni_and_never(self):
        self.assertEqual(self.N.polarity("Ни один двигатель не работает."), -1)
        self.assertEqual(self.N.polarity("Двигатель никогда не содержит смазку."),
                         -1)

    def test_absent_verb(self):
        self.assertEqual(self.N.polarity("В образце отсутствует вода."), -1)

    def test_double_negation_is_affirmation(self):
        self.assertEqual(self.N.polarity("Двигатель не может не содержать воду."), 1)

    def test_comparison_is_not_negation(self):
        self.assertEqual(self.N.polarity("Двигатель не менее эффективен."), 1)
        self.assertEqual(self.N.polarity("Он не только содержит воду."), 1)

    def test_plain_affirmative(self):
        self.assertEqual(self.N.polarity("Вода содержит кислород."), 1)

    def test_candidate_keeps_polarity_minus_one(self):
        """В боевом конвейере кандидат от отрицательной клаузы получает −1."""
        tmp = tempfile.mkdtemp(prefix="amanda_neg_")
        try:
            store = open_store_for_base(os.path.join(tmp, "b.json"))
            R.apply(store, "кислород", "has_part", "двигатель",
                    labels={"kind": "unknown"}, source_type="encyclopedia",
                    pattern="has_part", confidence=0.9,
                    document="d1",
                    sentence="Твердотопливные двигатели не содержат кислорода.")
            edges = store.get_candidate_edges(limit=100)
            self.assertEqual(len(edges), 1)
            self.assertEqual(int(edges[0]["polarity"]), -1)
            store.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class SentenceIndependenceTest(unittest.TestCase):
    """Решение Виктора 4.7: копия одного предложения — НЕ новый документ."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_indep_")
        self.store = open_store_for_base(os.path.join(self.tmp, "b.json"))

    def tearDown(self):
        try:
            self.store.close()
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_independent_documents_counts_distinct_sentences(self):
        same = "Вода — химическое вещество."
        sources = [
            {"document": "Вода", "sentence": same, "sentence_hash": "abc"},
            {"document": "Лёд", "sentence": same, "sentence_hash": "abc"},
        ]
        self.assertEqual(R.independent_documents(sources), 1)

    def test_independent_documents_distinct_sentences(self):
        sources = [
            {"document": "Вода", "sentence": "Вода — вещество.",
             "sentence_hash": "a"},
            {"document": "Лёд", "sentence": "Лёд — вода твёрдая.",
             "sentence_hash": "b"},
        ]
        self.assertEqual(R.independent_documents(sources), 2)

    def test_copy_of_sentence_does_not_promote(self):
        same = "Вода — химическое вещество."
        kwargs = dict(labels={"kind": "generic"}, source_type="encyclopedia",
                      pattern="definition_is_a", confidence=0.9,
                      sentence=same, sentence_hash="same-hash")
        R.apply(self.store, "вода", "is_a", "вещество", document="Вода",
                **kwargs)
        R.apply(self.store, "вода", "is_a", "вещество", document="Лёд",
                **kwargs)
        edges = self.store.get_candidate_edges(limit=100)
        self.assertEqual([e["status"] for e in edges], ["quarantine"])


class FramePolicyTest(unittest.TestCase):
    """Решение Виктора 4.7: рамка ниже порога не пишет даже в карантин."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="amanda_frames_")
        self.policy = os.path.join(self.tmp, "frames_policy.json")
        from lang.ru import frames_policy
        self.fp = frames_policy

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, enabled, disabled=()):
        with open(self.policy, "w", encoding="utf-8") as f:
            json.dump({"schema_version": 1, "enabled": list(enabled),
                       "disabled": list(disabled)}, f)

    def test_missing_policy_disables_nothing(self):
        missing = os.path.join(self.tmp, "none.json")
        self.assertTrue(self.fp.is_enabled("anything", missing))

    def test_enabled_frame_passes(self):
        self._write(["has_part"], ["link_verb"])
        self.assertTrue(self.fp.is_enabled("has_part", self.policy))
        self.assertFalse(self.fp.is_enabled("link_verb", self.policy))

    def test_disabled_frame_writes_nothing(self):
        """Политика применяется в _mirror_edge: отключённая рамка — ни записи."""
        self._write(["has_part"], ["link_verb"])
        old = self.fp.POLICY
        try:
            self.fp.POLICY = self.policy
            self.fp._cache["mtime"] = None
            self.fp._cache["policy"] = None
            writer = _make_writer(self.tmp)
            writer.cur_pattern = "link_verb"
            writer.cur_sentence = "Ветер изменяет форму русла."
            writer._mirror_edge(1, 2, "causes", 200, "must")
            edges = writer.store.get_candidate_edges(limit=10)
            self.assertEqual(edges, [])
        finally:
            self.fp.POLICY = old
            self.fp._cache["mtime"] = None
            self.fp._cache["policy"] = None


class MinimalSyntaxTest(unittest.TestCase):
    """Решение Виктора 4.7: синтаксис для узкого набора рамок (has_part)."""

    def setUp(self):
        self.t = TextTeacher.__new__(TextTeacher)

    def test_consists_of_genitive_group(self):
        got = self.t._analyze_link_verb(
            "Вода состоит из кислорода и водорода.")
        self.assertIsNotNone(got)
        subj, obj, rel, _direction = got
        self.assertEqual(rel, "HAS_PART")
        self.assertEqual(subj, "вода")
        self.assertIn("кислород", obj)

    def test_contains_full_group(self):
        got = self.t._analyze_link_verb("Вечная мерзлота состоит из горных пород.")
        self.assertIsNotNone(got)
        subj, obj, rel, _ = got
        self.assertEqual(rel, "HAS_PART")
        self.assertEqual(subj, "мерзлота")     # голова, а не «вечный»
        self.assertIn("порода", obj)

    def test_contains_quantifier_genitive(self):
        got = self.t._analyze_link_verb(
            "Айсберги могут содержать до 10% пузырьков воздуха.")
        self.assertIsNotNone(got)
        subj, obj, rel, _ = got
        self.assertEqual(rel, "HAS_PART")
        self.assertEqual(subj, "айсберг")
        self.assertIn("пузырёк", obj)

    def test_causes_nominative_subject(self):
        """«X вызывает Y»: подлежащее — именительный СВОЕЙ клаузы."""
        got = self.t._analyze_link_verb("Дождь вызывает эрозию почвы.")
        self.assertIsNotNone(got)
        subj, obj, rel, _ = got
        self.assertEqual(rel, "CAUSES")
        self.assertEqual(subj, "дождь")
        self.assertEqual(obj, "эрозия")     # голова, а не «почва»

    def test_ellipsis_subject_kept_by_coord_conj(self):
        """При сочинительном союзе подлежащее берётся из связанной клаузы.

        «Плацебо не заменяет лекарство, но усиливает действие»: усиливает
        ПЛАЦЕБО. Брать «лекарство» (дополнение прошлой клаузы) — ошибка
        «слово рядом», а не грамматика.
        """
        got = self.t._analyze_link_verb(
            "Плацебо не заменяет настоящее лекарство, но усиливает "
            "действие терапии.")
        self.assertIsNotNone(got)
        subj, obj, rel, _ = got
        self.assertEqual(rel, "INCREASES")
        self.assertEqual(subj, "плацебо")
        self.assertEqual(obj, "действие")

    def test_possessive_pronoun_does_not_block_subject(self):
        """Притяжательное «их» не местоимение-подлежащее."""
        got = self.t._analyze_link_verb("Их тела состоят из клеток.")
        self.assertIsNotNone(got)
        subj, obj, rel, _ = got
        self.assertEqual(rel, "HAS_PART")
        self.assertEqual(subj, "тело")
        self.assertEqual(obj, "клетка")

    def test_subject_before_gerund_turn_survives(self):
        """Деепричастный оборот не отнимает подлежащее главного глагола."""
        got = self.t._analyze_link_verb(
            "Память, дорисовывая детали, вызывает растерянность.")
        self.assertIsNotNone(got)
        self.assertEqual((got[0], got[2]), ("память", "CAUSES"))
        got2 = self.t._analyze_link_verb(
            "Идеализируя прошлое, память вызывает растерянность.")
        self.assertIsNotNone(got2)
        self.assertEqual(got2[0], "память")

    def test_subject_from_own_clause_only(self):
        """Подлежащее не берётся из соседней клаузы."""
        from teachers import syntax_uvod
        t = self.t
        toks = t._tokens_with_morph(
            "Дождь идёт, потому что ветер содержит влагу.", keep_punct=True)
        index = [k for k, x in enumerate(toks) if x["lemma"] == "содержать"][0]
        subj = syntax_uvod.subject_of(toks, index)
        self.assertEqual(subj, index - 1)   # «ветер», а не «дождь»


class FramePrecisionToolTest(unittest.TestCase):
    """Инструмент точности по рамкам: дубли строк не дают второго голоса."""

    def test_duplicates_count_once(self):
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        from tools import frame_precision as FP
        tmp = tempfile.mkdtemp(prefix="amanda_fp_")
        try:
            path = os.path.join(tmp, "t.csv")
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write("child,rel,parent,frame,verdict\n")
                f.write("вода,is_a,вещество,has_part,\u2713\n")
                f.write("вода,is_a,вещество,has_part,\u2713\n")
                f.write("ветер,causes,волна,link_verb,\u2717\n")
            rows = FP.load_unique([path])
            frames = FP.by_frame(rows)
            self.assertEqual(frames["has_part"]["yes"], 1)   # дубль не дал голоса
            self.assertEqual(frames["link_verb"]["no"], 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
