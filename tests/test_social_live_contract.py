"""Три факта рассказа -> близость(1+2) и доверие(3) в ЖИВОМ пути.

Модель хозяина: как только движок видит двух и более действующих лиц, он
ОБЯЗАН связать их. Первые два факта (живут вместе, весело играют) дают
БЛИЗОСТЬ; третий факт (поделилась секретом с просьбой не рассказывать) даёт
ДОВЕРИЕ — главный вклад. Доверие создаёт акт, а не совместная жизнь
(test_cohabitation_alone_gives_no_trust остаётся запертым).

Живой путь должен строить эту картину из текста и отвечать на «почему»
социальной цепочкой (предательство -> обида x близость -> гнев -> агрессия),
а не коротким «разозлиться -> сожрать».
"""
import csv
import os
import tempfile
import unittest

from brain.lipid2_brain import Lipid2Brain


STORY = (
    "Кошка дружно жила с канарейкой и весело с ней играла. "
    "Кошка разрабатывала искусственный интеллект и поделилась секретами "
    "проекта с канарейкой, просила никому не рассказывать. "
    "В один прекрасный день кошка видит, как канарейка сидит у открытой "
    "форточки и на всю улицу рассказывает детали своего проекта. "
    "Кошка разозлилась и сожрала канарейку."
)


class TestSocialLive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.brain = Lipid2Brain(memory_dir=tmp.name)
        self.brain.use_llm_teacher = False
        self.brain.use_wiki_teacher = False
        self.brain.ask_user_enabled = False

    def learn(self):
        self.brain.learner.learn_from_text(STORY, source="test_story",
                                           document="story")

    def seed_animated(self, *names):
        """Вручную засеивает маркер Animated в базу мира (как Учитель).

        Учитель ставит Animated на живое существо; в тестах засев вручную —
        тот же приём, что semantic:confidential у test_closeness_derive_contract.
        Без маркера движок честно не считает персонажа одушевлённым
        (object_animacy=animate), и соц-цепочка не строится.
        """
        w = self.brain._load_world()
        ents = w.setdefault("entities", {})
        for n in names:
            ent = ents.setdefault(n, {"properties": []})
            props = ent.get("properties") or []
            if "Animated" not in props:
                props.append("Animated")
            ent["properties"] = props
        self.brain._save_world(w)

    def world(self):
        return self.brain._load_world()

    # ── ДВА ДЕЙСТВУЮЩИХ ЛИЦА -> СВЯЗЬ ────────────────────────────
    def test_two_actors_detected(self):
        """Социальный слой видит двух действующих лиц: кошка и канарейка.

        Не «каждый в событиях-субъектах» — Learner хранит события с
        субъектом-подлежащим (кошка), а канарейка живёт объектом («сожрала
        канарейку») и наблюдением. ВАЖНО: оба агента участвуют в связи —
        социальный ответ называет обоих."""
        self.learn()
        self.seed_animated("канарейка", "кошка")
        ans = self.brain.process_input("Почему кошка сожрала канарейку?")
        self.assertIn("кошка", ans.lower())
        self.assertIn("канарейк", ans.lower())

    def test_trust_comes_from_sharing_secret(self):
        """Доверие создаёт ТРЕТИЙ факт (акт доверия), а не совместная жизнь.

        Совместная жизнь и игры (факты 1+2) близости могут поднять, но
        доверия — нет (закон test_cohabitation_alone_gives_no_trust).
        В рассказе доверие — событие «поделиться секретами ... просила никому
        не рассказывать»."""
        self.learn()
        self.seed_animated("канарейка", "кошка")
        events = self.world().get("events") or []
        has_share = any(e.get("action") == "поделиться" for e in events)
        self.assertTrue(has_share, "нет события «поделиться секретами»")
        # Акт доверия порождает объяснение (доверие из доверенного секрета).
        ans = self.brain.process_input("Почему кошка сожрала канарейку?")
        self.assertIn("доверие", ans.lower())

    # ── «ПОЧЕМУ СОЖРАЛА» -> СОЦИАЛЬНАЯ ЦЕПОЧКА ───────────────────
    def test_why_ate_uses_social_chain(self):
        """«Почему кошка сожрала» объясняется предательством/обидой,
        а не коротким «разозлиться -> сожрать»."""
        self.learn()
        self.seed_animated("канарейка", "кошка")
        ans = self.brain.process_input("Почему кошка сожрала канарейку?")
        self.assertIn("доверие", ans.lower())
        self.assertIn("предательств", ans.lower())

    def test_why_ate_mentions_violation(self):
        """В объяснении видно: канарейка нарушила просьбу/доверие."""
        self.learn()
        self.seed_animated("канарейка", "кошка")
        ans = self.brain.process_input("Почему кошка сожрала канарейку?")
        self.assertIn("рассказал", ans.lower())

    def test_why_angry_stays_level1_honest(self):
        """«Почему кошка разозлилась» остаётся честным уровнем 1: причина в
        событиях не названа прямо. Социальный слой объясняет КОНЕЧНОЕ
        агрессивное действие (сожрала), а не промежуточную эмоцию — так
        примирено с запертым test_why_contract.test_get_angry_honest_not_named.
        """
        self.learn()
        ans = self.brain.process_input("Почему кошка разозлилась?")
        self.assertIn("не названа", ans.lower())

    def test_confide_on_then_betray_public(self):
        """Симметричный затвор доверия/предательства: «рассказать секрет
        НАЕДИНЕ близкому» = акт доверия, а «рассказать НА ВСЮ УЛИЦУ» =
        публичное разглашение (предательство). Даже если доверие выражено
        словом «рассказала наедине» (а не явным «поделилась»), модель строит
        цепочку: доверие -> нарушение конфиденциальности -> обида -> агрессия.
        """
        self.brain.learner.learn_from_text(
            "Кошка дружно жила с канарейкой и весело с ней играла. "
            "Кошка рассказала канарейке свой секрет наедине, попросила никому "
            "не рассказывать. "
            "В один прекрасный день канарейка села у открытой форточки и на "
            "всю улицу рассказала детали секрета кошки. "
            "Кошка разозлилась и сожрала канарейку.",
            source="test_story", document="story")
        self.seed_animated("канарейка", "кошка")
        ans = self.brain.process_input("Почему кошка сожрала канарейку?")
        self.assertIn("доверие", ans.lower())
        self.assertIn("предательств", ans.lower())


class TestSocialLexiconFromData(unittest.TestCase):
    """Лексика соц-слоя живёт в ДАННЫХ, а не в коде (замок эксперта).

    Механический перенос по плану Жозефины: классы глаголов читаются из
    data/social/verb_classification.csv. Код не хранит перечней лемм. Эти
    тесты — архитектурный замок: новая лемма добавляется правкой таблицы,
    а не кода.
    """

    DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                        "data", "social", "verb_classification.csv")

    def test_schema_has_required_columns(self):
        """Каждая строка имеет lemma, class_id, source, confidence, conditions.
        Пустой conditions = безусловный триггер (узкий глагол/маркер).
        Непустой conditions обязан быть машиночитаемым key=value;key=value.
        """
        import csv
        with open(self.DATA, encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertTrue(rows, "файл данных пуст")
        for row in rows:
            self.assertTrue(row.get("lemma"), "строка без lemma")
            self.assertTrue(row.get("class_id"), "строка без class_id")
            self.assertTrue(row.get("source"), "строка без source")
            self.assertTrue(row.get("confidence"), "строка без confidence")
            # колонка обязана существовать (может быть пустой = безусловный)
            self.assertIn("conditions", row, "строка без колонки conditions")
            c = (row.get("conditions") or "").strip()
            if c:
                for pair in c.split(";"):
                    self.assertIn("=", pair,
                                  f"conditions '{c}' не в key=value-формате")

    def test_no_closed_lexicons_in_code(self):
        """В brain/social_sim.py нет ЗАКРЫТЫХ НАБОРОВ соц-лексики: ни один
        литерал-множество {..} не группирует 2+ леммы соц-классов (такое
        множество = закрытый лексикон в коде, чего замок эксперта запрещает).
        Одиночные упоминания в тексте объяснения/примерах — не лексикон.
        """
        import csv
        import re
        src = open(
            os.path.join(os.path.dirname(os.path.dirname(__file__)),
                         "brain", "social_sim.py"),
            encoding="utf-8").read()
        with open(self.DATA, encoding="utf-8") as fh:
            lemmas = [r["lemma"] for r in csv.DictReader(fh)]
        # Замок сценария (витрина/_TRUST_ACTS) — вне этой проверки.
        allowed = {"доверить", "довериться", "доверять", "вверить",
                   "разболтать", "растрепать", "раскрыть", "выдать",
                   "разгласить", "проболтаться"}
        moved = [w for w in lemmas if w not in allowed]
        for m in re.finditer(r'\{[^}]*\}', src):
            block = m.group(0)
            hits = [w for w in moved if w in block]
            self.assertLessEqual(len(hits), 1,
                                 f"закрытый набор в коде: {hits} в {block}")

    def test_unknown_verb_not_invented(self):
        """Неизвестный глагол (нет в данных) не должен сам по себе дать
        доверие/предательство/агрессию — пулы пусты, объяснение честное.
        """
        from brain.social_sim import social_explain_why
        world = {"events": [
            {"action": "сожрать", "subject": "кошка",
             "obj": "канарейка", "evidence": "Кошка сожрала канарейку."},
        ], "observations": {}}
        self.assertIsNone(social_explain_why(world, "кошка", "сожрать"),
                          "без акта доверия движок не выдумывает соц-цепочку")

    def test_new_lemma_via_data_changes_behavior(self):
        """РАСШИРЯЕМОСТЬ (главный тест обоих советчиков): добавить НОВУЮ лемму
        в таблицу данных -> движок начинает её читать БЕЗ правки кода.
        """
        import csv
        import tempfile
        from brain import social_sim as S

        tmpdir = tempfile.mkdtemp(prefix="lex_")
        new_path = os.path.join(tmpdir, "verb_classification.csv")
        rows = list(csv.reader(open(self.DATA, encoding="utf-8")))
        rows.append(["оплодотворить", "aggression_act", "test:ext", "0.5",
                     "тестовая лемма из расширения данных"])
        with open(new_path, "w", encoding="utf-8") as fh:
            csv.writer(fh).writerows(rows)

        old_file = S._SOCIAL_LEX_FILE
        S._SOCIAL_LEX_FILE = new_path
        S._LEXICON = S._load_social_lexicon()
        try:
            S._AGGRESSIVE_ACTS = S._LEXICON.get("aggression_act", set())
            self.assertIn("оплодотворить", S._AGGRESSIVE_ACTS,
                          "новая лемма из данных попала в агрессию без правки кода")
        finally:
            S._SOCIAL_LEX_FILE = old_file
            S._LEXICON = S._load_social_lexicon()
            S._AGGRESSIVE_ACTS = S._LEXICON.get("aggression_act", set())


if __name__ == "__main__":
    unittest.main()