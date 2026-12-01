#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ТЕКСТОВЫЙ УЧИТЕЛЬ: извлекает сущности и статические связи из связного текста.

Правила хозяина:
  - каждое слово = сущность, кроме предлогов;
  - поля минимальны, комплект — только по надобности;
  - перед записью проверяем существующие слова и синонимы (не плодим дубли);
  - классовая иерархия: свойства — у верхнего родителя;
  - база = статика (правила мира), а не готовые пары сил;
  - родителя создаём на одну ступень вверх (режим бесконечного обучения — потом).

Распознаваемые конструкции русского текста:
  - «X — это Y» / «X — это Y с Z»   -> IS_A / parent
  - «X называют Y»                   -> имя-синоним (Y -> X, родитель X)
  - «X способна гасить Y»            -> can_do (X может Y)
  - «X может погасить Y»             -> can_do
  - «X создаёт Y»                    -> CAUSES (X -> Y)
  - «X состоит из Y»                 -> HAS_PART (X -> Y)
  - антонимы/соседи                  -> relate

Не пишем в базу готовые «ливень тушит пожар» — это динамика симулятора.
Пишем статику: вода может гасить огонь; ливень — разновидность дождя;
пожар создаёт высокую температуру; испарение — превращение жидкости в газ.
"""
import json
import os
import re
import sys

from .amanda_writer import AmandaWriter
from .teacher_wiki_amanda import AmandaWikiTeacher

# Предлоги и служебные — НЕ сущности (живут в понималке).
PREPOSITIONS = {
    "в", "на", "с", "со", "из", "к", "ко", "от", "о", "об", "по", "под",
    "над", "у", "при", "для", "до", "про", "без", "через", "между", "за",
    "перед", "около", "вокруг", "из-за", "из-под", "кроме", "среди",
    "вместе", "после", "во", "же", "ли", "не", "и", "а", "но", "или",
    "да", "так", "что", "это", "то", "который", "каждый", "весь", "он",
    "она", "оно", "они", "мы", "вы", "ты", "я", "свой", "наш", "ваш",
    "его", "её", "их", "себя", "если", "как", "когда", "где", "там",
    "чтобы", "бы", "вот", "уже", "ещё", "только", "также", "причём",
}

# связки-глаголы/служебные, которые не сущности (или уже в понималке)
_SERVICE = PREPOSITIONS

_SENT_RE = re.compile(r"[^.!?]+[.!?]")
_WORD_RE = re.compile(r"[а-яёА-ЯЁ]+(?:-[а-яёА-ЯЁ]+)?")

# усилители и вводные — не сущности
_INTENSIFIERS = {"очень", "самый", "весьма", "крайне", "совсем", "сильно",
                 "довольно"}

_MORPH = None
_MORPH_TRIED = False


def _lemma(word: str) -> str:
    """Словарная форма слова через pymorphy3 (если доступен).

    Многословная строка («высокую температуру») — лемматизирует каждое слово
    и собирает обратно; число/падеж прилагательных не выравниваем (для
    идентификации сущности важна основа, а не согласование).
    """
    global _MORPH, _MORPH_TRIED
    raw = (word or "").strip()
    if not raw:
        return ""
    if not _MORPH_TRIED:
        _MORPH_TRIED = True
        try:
            import pymorphy3
            _MORPH = pymorphy3.MorphAnalyzer()
        except Exception:
            _MORPH = None
    if _MORPH is None:
        return raw.lower()
    parts = raw.lower().split()
    out = []
    for w in parts:
        try:
            p = _MORPH.parse(w)
            out.append(p[0].normal_form.lower() if p else w)
        except Exception:
            out.append(w)
    return " ".join(out)


def _is_adjective(word: str) -> bool:
    """Прилагательное/причастие (для пропуска при поиске существительного-родителя)."""
    if _MORPH is None:
        return False
    try:
        p = _MORPH.parse(word)
        if p and str(p[0].tag.POS) in ("ADJF", "ADJS", "PRTF", "PRTS", "COMP"):
            return True
    except Exception:
        pass
    return False


def _noun_of(phrase: str) -> str:
    """Последнее существительное фразы (для subject/object из многословия).

    «сильный ливень» -> «ливень»; «высокую температуру» -> «температура»;
    «лесной пожар» -> «пожар». Если существительного нет — вся фраза.
    Убирает хвостовую пунктуацию («пожар.» -> «пожар»).
    """
    words = re.findall(r"[а-яёА-ЯЁ]+", phrase)
    for w in reversed(words):
        lw = _lemma(w)
        if lw and not _is_adjective(lw) and lw not in _SERVICE \
                and lw not in _INTENSIFIERS:
            return lw
    return _lemma(phrase)


class TextTeacher:
    """Извлекает сущности и связи из связного текста в черновик Amanda."""

    def __init__(self, writer: AmandaWriter = None):
        self.writer = writer or AmandaWriter()
        self.wiki = AmandaWikiTeacher(writer=self.writer)

    # ── токенизация ──

    def tokens(self, text: str):
        """Все слова текста, приведённые к строчным, без предлогов/службы."""
        out = []
        for m in _WORD_RE.finditer(text):
            w = m.group(0).lower()
            if w in _SERVICE:
                continue
            out.append(w)
        return out

    def sentences(self, text: str):
        return [s.strip() for s in _SENT_RE.findall(text) if s.strip()]

    # ── анализ конструкций ──

    def _words_in(self, text: str):
        ws = []
        for w in _WORD_RE.findall(text):
            wl = w.lower()
            if wl in _SERVICE or wl in _INTENSIFIERS:
                continue
            ws.append(wl)
        return ws

    def _first_word(self, sent: str):
        ws = self._words_in(sent)
        return ws[0] if ws else ""

    def _analyze_definition(self, sent: str):
        """«X — это Y» / «X — это Y с Z» -> (subject, definition_predicate)."""
        m = re.match(r"\s*([а-яёА-ЯЁ\- ]+?)\s*[—-]\s*это\s+(.+)", sent)
        if not m:
            return None
        subj = _lemma(m.group(1).strip())
        pred = m.group(2).strip()
        # родитель = первое СУЩЕСТВИТЕЛЬНОЕ предиката (пропуск прилаг./усилит.)
        parent = ""
        for w in self._words_in(pred):
            lw = _lemma(w)
            if lw in _SERVICE or lw in _INTENSIFIERS:
                continue
            if _is_adjective(lw):
                continue
            parent = lw
            break
        return subj, parent, pred

    def _analyze_naming(self, sent: str):
        """«X называют Y» -> (признак X, имя Y)."""
        m = re.match(r"\s*([а-яёА-ЯЁ\- ]+?)\s+называют\s+([а-яёА-ЯЁ\- ]+)[\.,]?\s*(.*)", sent)
        if not m:
            return None
        qualifier = m.group(1).strip().lower()  # «сильный дождь»
        name = _lemma(m.group(2).strip())       # «ливнем» -> «ливень»
        qws = [w for w in self._words_in(qualifier)]
        base = ""
        for w in reversed(qws):
            lw = _lemma(w)
            if lw in _SERVICE or lw in _INTENSIFIERS or _is_adjective(lw):
                continue
            base = lw
            break
        return qualifier, name, base

    def _analyze_can_do(self, sent: str):
        """«X способна гасить Y» / «X может погасить Y» -> (субъект, глагол, объект)."""
        # берём только первую клаузу (до двоеточия/запятой-перечисления)
        clause = re.split(r"[:;,]", sent)[0].strip()
        m = re.match(r"\s*([а-яёА-ЯЁ\- ]+?)\s+(?:способна|способен|способно|может|умеет)\s+"
                     r"([а-яёА-ЯЁ\-]+?)\s+(.+)$", clause)
        if not m:
            return None
        subj = _noun_of(_lemma(m.group(1).strip()))
        verb = _lemma(m.group(2).strip())
        obj = _noun_of(_lemma(m.group(3).strip()))
        return subj, verb, obj

    def _analyze_causes(self, sent: str):
        """«X создаёт Y» / «X превращает Y в Z» -> (субъект, объект...)."""
        m = re.match(r"\s*([а-яёА-ЯЁ\- ]+?)\s+создаёт\s+(.+?)[\.,]?\s*$", sent)
        if m:
            return _noun_of(_lemma(m.group(1).strip())), _noun_of(_lemma(m.group(2).strip()))
        return None

    # ── ЭНЦИКЛОПЕДИЧЕСКИЕ СВЯЗКИ (общие русские глаголы, не под конкретный текст) ──

    # Переходные глаголы-связки «X [глагол] Y» -> X can_do глагол, глагол OBJECT_OF Y.
    # Общий алгоритм: субъект и прямой объект соединяем через глагол как действие.
    _BIND_VERBS = {
        "использовать": "CAUSES",     # «X использует Y»: X использует Y как ресурс
        "выделять": "CAUSES",
        "поддерживать": "CAUSES",
        "создавать": "CAUSES",
        "производить": "CAUSES",
        "обеспечивать": "CAUSES",
        "требовать": "REQUIRES",
        "содержать": "HAS_PART",
        "включать": "HAS_PART",
        "состоять": "HAS_PART",
    }

    def _split_enum(self, chunk: str):
        """Разбирает перечисление «свет, воду и углекислый газ» -> список полных лемм.
        Сохраняет составные термины («углекислый газ»), не сводя к последнему существит.
        """
        parts = re.split(r"\s+(?:и|или)\s+", chunk)
        out = []
        for p in parts:
            for item in re.split(r",\s*", p):
                it = item.strip()
                if not it:
                    continue
                out.append(_lemma(it))
        return [o for o in out if o]

    def _analyze_use_to_make(self, sent: str):
        """«X использует A, B и C, чтобы создавать D и выделять E»
        -> (X, [A,B,C], [(создавать,D),(выделять,E)])."""
        m = re.search(
            r"\s*([а-яёА-ЯЁ\- ]+?)\s+использу[а-яё]*\s+(.+?)\s+чтобы\s+(.+?)[\.,]?\s*$",
            sent)
        if not m:
            return None
        subj = _noun_of(_lemma(m.group(1).strip()))
        ingredients = self._split_enum(m.group(2).strip())
        acts_raw = m.group(3).strip()
        # перечисление действий: «создавать глюкозу и выделять кислород»
        actions = []
        for part in self._split_enum(acts_raw):
            actions.append(part)
        # каждый элемент — {verb: глагол, obj: объект}: ловим «глагол объект»
        acts = []
        for act_word in re.split(r"\s+(?:и|или)\s+", acts_raw):
            aw = act_word.strip()
            if not aw:
                continue
            ws = _lemma(aw).split()
            if len(ws) >= 2:
                acts.append((ws[0], _noun_of(" ".join(ws[1:]))))
            elif ws:
                acts.append((ws[0], ""))
        if subj and ingredients and acts:
            return subj, ingredients, acts
        return None

    # местоимения/служебные, не годящиеся в субъект действия
    _PRO_SUBJECTS = {"он", "она", "оно", "они", "это", "этот", "эта",
                    "поскольку", "который", "где", "что", "процесс"}
    # слова-меры перед объектом: «уровень кислорода» -> объект «кислород»
    _MEASURE_WORDS = {"уровень", "количество", "степень", "величина", "объём"}

    _PRONOUN_GENDER = {"он": "masc", "она": "femn", "оно": "neut",
                      "они": None, "это": "neut"}

    def _gender_of(self, word: str):
        """Род существительного через pymorphy3 (или None)."""
        global _MORPH
        if _MORPH is None:
            return None
        try:
            p = _MORPH.parse(word)
            return p[0].tag.gender if p else None
        except Exception:
            return None

    def _resolve_pronoun(self, sent: str, pron: str, obj: str):
        """Местоимение («он») -> ближайшее существительное того же рода в предложении.

        Ищет первое существительное (не объект действия), чей род совпадает с
        местоимением. Общий алгоритм анaфорического разрешения по роду.
        """
        need = self._PRONOUN_GENDER.get(pron)
        if not need:
            return None
        for w in self._words_in(sent):
            lw = _lemma(w)
            if lw in _SERVICE or lw in _INTENSIFIERS:
                continue
            if lw == obj or lw in self._PRO_SUBJECTS:
                continue
            if self._gender_of(lw) == need:
                return lw
        return None

    def _analyze_bind_verb(self, sent: str):
        """«X поддерживает Y», «X выделяет Y», «X содержит Y» -> (X, глагол, Y)."""
        for verb, rel in self._BIND_VERBS.items():
            root = verb[:-2] if verb.endswith("ать") else verb
            pat = rf"\s*([а-яёА-ЯЁ\- ]+?)\s+{root}[а-яё]*\s+(.+?)[\.,]?\s*$"
            m = re.search(pat, sent)
            if not m:
                continue
            # субъект = последний токен перед глаголом (обычно подлежащее)
            subj_words = m.group(1).strip().split()
            subj = _lemma(subj_words[-1]) if subj_words else ""
            obj_chunk = _lemma(m.group(2).strip())
            ow = re.split(r"\s+", obj_chunk)
            while ow and ow[0] in self._MEASURE_WORDS:
                ow.pop(0)
            # объект = ПЕРВОЕ существительное группы (не последнее):
            # «поддерживает уровень кислорода в атмосфере» -> кислород.
            obj = ""
            for w in ow:
                lw = _lemma(w)
                if lw in _SERVICE or lw in _INTENSIFIERS \
                        or _is_adjective(lw):
                    continue
                obj = _noun_of(lw)
                break
            if subj in self._PRO_SUBJECTS:
                subj = self._resolve_pronoun(sent, subj, obj)
            if subj and obj:
                return subj, verb, rel, obj
        return None

    def _analyze_responsible(self, sent: str):
        """«за захват света отвечает хлорофилл» -> (действие, объект, субъект)."""
        m = re.search(r"за\s+(.+?)\s+отвечает\s+(.+?)[\.,]?\s*$", sent)
        if not m:
            return None
        resp_group = m.group(1).strip()   # «захват света»
        subj = _noun_of(_lemma(m.group(2).strip()))  # хлорофилл
        rws = [w for w in resp_group.split() if w.strip()]
        if not rws:
            return None
        action = _lemma(rws[0])            # «захват»
        obj = _noun_of(_lemma(" ".join(rws[1:]))) if len(rws) > 1 else ""
        if subj and action:
            return action, obj, subj
        return None

    # ── основной прогон ──

    def train(self, text: str) -> dict:
        """Извлекает сущности и связи из текста. Возвращает статистику."""
        stats = {"entities": 0, "synapses": 0, "definitions": 0,
                 "naming": 0, "can_do": 0, "causes": 0, "synonyms_added": 0,
                 "use_to_make": 0, "bind_verb": 0, "responsible": 0}
        for sent in self.sentences(text):
            # «X использует A,B,C, чтобы создавать D» (ищем по всему предложению)
            utm = self._analyze_use_to_make(sent)
            if utm:
                subj, ingredients, acts = utm
                stats["use_to_make"] += 1
                self._teach_use_to_make(subj, ingredients, acts, stats)
            # «за Y отвечает X» (по всему предложению, напр. внутри «где за ... отвечает X»)
            resp = self._analyze_responsible(sent)
            if resp:
                action, obj, subj = resp
                stats["responsible"] += 1
                self._teach_responsible(action, obj, subj, stats)
            # «X может/способна Y» — по первой клаузе (ищем по всему предложению)
            cd = self._analyze_can_do(sent)
            if cd:
                subj, verb, obj = cd
                if subj and verb and obj:
                    stats["can_do"] += 1
                    self._teach_can_do(subj, verb, obj, stats)
            # «X создаёт Y»
            cause = self._analyze_causes(sent)
            if cause:
                subj, obj = cause
                stats["causes"] += 1
                self._teach_causes(subj, obj, stats)
            # «X поддерживает/выделяет/содержит Y» (только если не сработал use_to_make:
            #  у них один «шанс» на предложение, чтобы не дублировать действия из «чтобы»)
            if not utm:
                bv = self._analyze_bind_verb(sent)
                if bv:
                    subj, verb, rel, obj = bv
                    stats["bind_verb"] += 1
                    self._teach_bind_verb(subj, verb, rel, obj, stats)
            # определение: X — это Y (ищем по всему предложению)
            defn = self._analyze_definition(sent)
            if defn:
                subj, parent, pred = defn
                stats["definitions"] += 1
                self._teach_definition(subj, parent, pred, stats)
            # называние: X называют Y
            naming = self._analyze_naming(sent)
            if naming:
                qualifier, name, base = naming
                stats["naming"] += 1
                self._teach_naming(base, name, stats)
        self.writer.save()
        return stats

    # ── обучение конструкциям ──

    def _teach_definition(self, subj, parent, pred, stats):
        """«X — это Y»: X IS_A Y (родитель), X description из предиката."""
        # создаём родителя, если нет (одна ступень)
        self.writer.add_entity(parent, {"kind": "class"}, parent=None)
        card = self.writer.add_entity(subj, {"kind": "entity",
                                             "description": pred[:220]},
                                      parent=parent)
        self._link_is_a(subj, parent)
        stats["entities"] += 1

    def _teach_naming(self, base, name, stats):
        """«сильный дождь называют ливнем»: ливень IS_A дождь."""
        if not base:
            base = name
        self.writer.add_entity(base, {"kind": "entity"}, parent=None)
        self.writer.add_entity(name, {"kind": "entity"}, parent=base)
        self._link_is_a(name, base)
        stats["entities"] += 1

    def _teach_can_do(self, subj, verb, obj, stats):
        """«вода способна гасить огонь»: вода can_do гасить, гасить OBJECT_OF огонь."""
        subj, verb, obj = _lemma(subj), _lemma(verb), _lemma(obj)
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self.writer.add_entity(verb, {"kind": "action"}, parent=None)
        self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
        self._add_can_do(subj, verb)
        self._link_object_of(verb, obj)
        stats["entities"] += 3

    def _teach_causes(self, subj, obj, stats):
        """«пожар создаёт высокую температуру»: пожар CAUSES температура."""
        subj, obj = _lemma(subj), _lemma(obj)
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
        self._link_causes(subj, obj)
        stats["entities"] += 2

    def _teach_use_to_make(self, subj, ingredients, acts, stats):
        """«X использует A,B,C, чтобы создавать D и выделять E»: X CAUSES D,
        X CAUSES E, D/E REQUIRES {A,B,C}."""
        subj = _lemma(subj)
        ing = [_lemma(i) for i in ingredients if i]
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        for i in ing:
            self.writer.add_entity(i, {"kind": "entity"}, parent=None)
        for verb, obj in acts:
            verb = _lemma(verb)
            obj = _lemma(obj) if obj else ""
            if obj:
                self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
                # X создаёт/выделяет D
                self._link_causes(subj, obj)
                # D требует ингредиентов (для «из чего D»)
                for i in ing:
                    self._link_requires(obj, i)
        stats["entities"] += 1 + len(ing)

    def _teach_responsible(self, action, obj, subj, stats):
        """«за захват света отвечает хлорофилл»: хлорофилл can_do захват,
        захват OBJECT_OF свет."""
        action = _lemma(action)
        obj = _lemma(obj) if obj else ""
        subj = _lemma(subj)
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self.writer.add_entity(action, {"kind": "action"}, parent=None)
        self._add_can_do(subj, action)
        if obj:
            self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
            self._link_object_of(action, obj)
        stats["entities"] += 2

    def _teach_bind_verb(self, subj, verb, rel, obj, stats):
        """«X поддерживает/выделяет/содержит Y»: X REL_CAN_DO verb, verb OBJECT_OF Y."""
        subj, verb, obj = _lemma(subj), _lemma(verb), _lemma(obj)
        self.writer.add_entity(subj, {"kind": "entity"}, parent=None)
        self.writer.add_entity(verb, {"kind": "action"}, parent=None)
        self.writer.add_entity(obj, {"kind": "entity"}, parent=None)
        self._add_can_do(subj, verb)
        self._link_object_of(verb, obj)
        # дополнительная смысловая связь (CAUSES/REQUIRES/HAS_PART)
        c, o = self._id_of(subj), self._id_of(obj)
        if c and o and c != o:
            self.writer.add_synapse(c, o, rel, 200)
        stats["entities"] += 3

    # ── связи ──

    def _id_of(self, lemma):
        meta = self.writer._entity_cache.get(lemma)
        return int(meta["id"]) if isinstance(meta, dict) and "id" in meta else None

    def _link_is_a(self, child, parent):
        c, p = self._id_of(child), self._id_of(parent)
        if c and p and c != p:
            self.writer.add_synapse(c, p, "IS_A", 255)

    def _add_can_do(self, subj, verb):
        # can_do и в поле карточки, и связью REL_CAN_DO
        meta = self.writer._entity_cache.get(subj)
        if isinstance(meta, dict):
            meta.setdefault("can_do", [])
            if verb not in meta["can_do"]:
                meta["can_do"].append(verb)
            self.writer._write_back(subj, meta)
        c, v = self._id_of(subj), self._id_of(verb)
        if c and v:
            self.writer.add_synapse(c, v, "REL_CAN_DO", 200)

    def _link_object_of(self, verb, obj):
        v, o = self._id_of(verb), self._id_of(obj)
        if v and o:
            self.writer.add_synapse(v, o, "OBJECT_OF", 255)

    def _link_causes(self, subj, obj):
        c, o = self._id_of(subj), self._id_of(obj)
        if c and o and c != o:
            self.writer.add_synapse(c, o, "CAUSES", 200)

    def _link_requires(self, product, ingredient):
        """Продукт требует/сделан из ингредиента (для «из чего D»)."""
        c, o = self._id_of(product), self._id_of(ingredient)
        if c and o and c != o:
            self.writer.add_synapse(c, o, "REQUIRES", 180)


def train_text_file(path: str, writer: AmandaWriter = None) -> dict:
    """Тренирует учителя на текстовом файле (Python-модуль с TRAIN_TEXT)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_corpus", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    text = getattr(mod, "TRAIN_TEXT", "")
    tt = TextTeacher(writer=writer)
    return tt.train(text)


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "experiments/rain_fire_corpus.py"
    st = train_text_file(path)
    print("train stats:", st)