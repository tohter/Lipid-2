"""Выбор СМЫСЛА слова в контексте: сначала ПОС, потом синсет.

Зачем. Одна лемма может значить разное: «водяной» — это и прилагательное
(«водяной пар»), и существительное («водяной всплыл на поверхности озера»,
хозяин водных вместилищ в поверьях). Сейчас движок хранит одну карточку
на лемму, и оба смысла смешиваются: описание от воды, родитель «жидкость»,
а сказочное существо дописывается в ту же запись.

Решение (Виктор): различать смыслы ДВУМЯ приметами по порядку.
  1. ПОС — грамматика внутри предложения: определение перед существительным
     («водяной пар») против подлежащего перед глаголом («водяной всплыл»).
  2. Синсет RuWordNet — когда ПОС не различает (одна часть речи) или когда
     синсеты различаются по контексту текста.

Никаких списков слов: только морфология, позиция и смысловые связи синсетов.

Модуль только ВЫБИРАЕТ смысл. Он не пишет в базу и не решает, как хранить
несколько карточек: это делает вызывающий код.
"""
from typing import Dict, List, Optional

from teachers import lexicon

#: Части речи, которые pymorphy выдаёт для «водяной» и подобных
#: прилагательных-субстантиватов.
_ADJ_POS = frozenset({"ADJF", "ADJS", "PRTF", "PRTS", "COMP"})
_NOUN_POS = frozenset({"NOUN", "PROPN", "NPRO"})


def pos_by_context(readings: List[dict], prev: Optional[dict],
                   nxt: Optional[dict]) -> Optional[str]:
    """ПОС слова по ПОЗИЦИИ в предложении (первая примета смысла).

    ``readings`` — все разборы формы (как их собирает train_text);
    ``prev``/``nxt`` — соседние токены в том же виде (или None).

    Правила (только грамматика, без списков слов):
      * определение перед существительным («водяной пар») — прилагательное;
      * слово, за которым идёт сказуемое («водяной всплыл»), — существительное;
      * если оба разбора невозможны или контекста нет — None (не гадаем).
    """
    pos_set = {r.get("pos") for r in (readings or []) if r.get("pos")}
    can_adj = bool(pos_set & _ADJ_POS)
    can_noun = bool(pos_set & _NOUN_POS)
    if not (can_adj and can_noun):
        # форма однозначна — спорить не о чем
        if can_adj and not can_noun:
            return next(iter(pos_set & _ADJ_POS))
        if can_noun and not can_adj:
            return next(iter(pos_set & _NOUN_POS))
        return None

    prev_pos = (prev or {}).get("pos")
    nxt_pos = (nxt or {}).get("pos")

    # 1. Сразу справа существительное — слово перед ним это определение.
    if nxt_pos in _NOUN_POS and prev_pos not in _NOUN_POS:
        return "ADJF"

    # 2. Справа сказуемое — слово само подлежащее, то есть существительное.
    if nxt_pos in ("VERB", "INFN", "PRTF", "PRTS", "GRND"):
        # причастие справа означает определение, а не сказуемое: «водяной
        # пар, содержащийся» — здесь «водяной» уже занят другим правилом
        if nxt_pos == "PRTF" or nxt_pos == "PRTS":
            return None
        return "NOUN"

    return None


def sense_by_pos(lemma: str, pos: str) -> List[dict]:
    """Синсеты, согласованные с частью речи (пустой список — не различить).

    В RuWordNet у синсета НЕТ граммемы ПОС: есть ``title`` вида
    «ВОДА (ЖИДКОСТЬ)» / «ВОДЯНОЙ (СКАЗОЧНЫЙ ПЕРСОНАЖ)» и часть речи
    толкования — существительным бывает и прилагательное-субстантиват.

    Поэтому ПОС сужает синсеты только там, где это видно в данных:
      * прилагательное («ADJF») — синсет, чьё название это САМО слово
        (толкование описывает признак: «ВОДЯНОЙ = водяной пар»);
      * существительное — синсет, у которого в ``senses`` есть слово И
        название НЕ совпадает со словом один-в-один (персонаж).
    Если по данным не различить — возвращаем пустой список, и решение
    переходит к контексту текста (второй различатель).
    """
    wanted = "ADJ" if pos in _ADJ_POS else "NOUN" if pos in _NOUN_POS else None
    if not wanted:
        return []
    out = []
    for s in lexicon._synsets_of(lemma) or []:
        kind = _synset_kind(s, lemma)
        if kind == wanted:
            out.append(s)
    return out


def _synset_kind(synset: dict, lemma: str) -> Optional[str]:
    """«ADJ» | «NOUN» | None — какой это смысл по данным RuWordNet.

    Примета, которая есть: название синсета совпадает со словом
    («ВОДЯНОЙ (СКАЗОЧНЫЙ ПЕРСОНАЖ)» — слово водяной само существительное)
    либо слово пришло как прилагательное в смысл другого понятия
    («ВОДА (ЖИДКОСТЬ)», среди имён которого есть «ВОДЯНОЙ»).
    """
    title = str(synset.get("title") or "").lower()
    base = title.split("(")[0].strip()
    names = {str(n).strip().lower() for n in synset.get("senses") or []}
    if base and base == lemma.strip().lower():
        # название синсета — само слово: это его собственное значение
        return "NOUN"
    if base and base != lemma.strip().lower() and lemma.strip().lower() in names:
        # слово пришло как имя ЧУЖОГО синсета — значит, оно там определение
        return "ADJ"
    return None


def choose_sense(lemma: str, readings: List[dict],
                 prev: Optional[dict] = None, nxt: Optional[dict] = None,
                 context: Optional[set] = None) -> Dict:
    """Выбрать смысл слова: сначала ПОС по позиции, потом синсет.

    Возвращает словарь:
      ``pos``      — часть речи, по которой выбран смысл (или None);
      ``synset``   — выбранный синсет RuWordNet (или None);
      ``by``       — какой приметой решено: ``pos`` | ``context`` | ``none``;
      ``ambiguous``— True, если смыслов больше одного и довод не найден.

    Правило честности: если довода нет, ``by`` == "none" и ``ambiguous``
    True. Угадывать «любой смысл» нельзя — иначе смешаются карточки.
    """
    synsets = lexicon._synsets_of(lemma) or []
    pos = pos_by_context(readings, prev, nxt)

    # 1. ПОС решает и сужает синсеты
    if pos:
        narrowed = sense_by_pos(lemma, pos)
        if len(narrowed) == 1:
            return {"pos": pos, "synset": narrowed[0], "by": "pos",
                    "ambiguous": False}
        if narrowed:
            synsets = narrowed
        elif len(synsets) == 1:
            return {"pos": pos, "synset": synsets[0], "by": "pos",
                    "ambiguous": False}

    # 2. Синсет по контексту
    if len(synsets) > 1 and context:
        try:
            picked = lexicon.pick_synset(lemma, context)
        except Exception:  # noqa: BLE001 - смысл не должен ронять обучение
            picked = None
        if picked:
            return {"pos": pos, "synset": picked, "by": "context",
                    "ambiguous": False}

    if len(synsets) == 1:
        return {"pos": pos, "synset": synsets[0], "by": "pos" if pos else "none",
                "ambiguous": False}

    return {"pos": pos, "synset": None, "by": "none",
            "ambiguous": len(synsets) > 1}


def sense_key(lemma: str, sense: Optional[dict]) -> str:
    """Ключ карточки для смысла: ``лемма#id_синсета`` (или просто лемма).

    Разные смыслы получают РАЗНЫЕ ключи, а значит и разные карточки с
    разными ID. Если смысла нет — ключ остаётся леммой (старое поведение,
    ни одна из 449 карточек не ломается).
    """
    lemma = (lemma or "").strip().lower()
    sid = (sense or {}).get("id") if sense else None
    if not sid:
        return lemma
    return f"{lemma}#{sid}"
