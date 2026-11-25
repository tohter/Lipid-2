#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PROTOTYPE: детерминированная «защита от дурака» БЕЗ нейросети.
Ровно по логике хозяина:
  1) если слово ЕСТЬ в онтологии — это не опечатка, не трогаем (кашка = еда);
  2) если слова НЕТ — ищем ближайший концепт по редакционному расстоянию
     (кощка -> кошка, 1 правка);
  3) если ближайший слишком далёк — это неизвестное слово (bootstrap к учителю).

Никаких трансформеров. Только онтология + Damerau-Levenshtein.
"""

def damerau(a: str, b: str) -> int:
    """Damerau-Levenshtein: учитывает замену/вставку/удаление/транспозицию соседних."""
    a, b = a.lower().strip(), b.lower().strip()
    m, n = len(a), len(b)
    d = [[0] * (n + 2) for _ in range(m + 2)]
    for i in range(m + 1): d[i + 1][1] = i
    for j in range(n + 1): d[1][j + 1] = j
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            d[i + 1][j + 1] = min(d[i][j + 1] + 1, d[i + 1][j] + 1, d[i][j] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i + 1][j + 1] = min(d[i + 1][j + 1], d[i - 1][j - 1] + 1)
    return d[m + 1][n + 1]


class Ontology:
    """Мини-онтология: лемма -> ID концепта и категория. ID — число, языконейтрально."""
    def __init__(self):
        # в реальном движке это читается из бинарного графа (Lip1-формат: ID + синапсы)
        self.concepts = {
            #   лемма          id   категория
            "кошка":    (1001, "животное"),
            "кот":      (1001, "животное"),   # тот же концепт, другая форма
            "канарейка":(1002, "животное"),
            "каша":     (2001, "еда"),
            "кашка":    (2001, "еда"),        # уменьшительное от каши — тот же концепт еды
            "поделиться":(3001, "действие"),
            "доверие":  (4001, "эмоция"),
            "предательство":(4002, "эмоция"),
            "тайна":    (5001, "абстракция"),
            "секрет":   (5001, "абстракция"),
        }
        self.by_id = {}
        for lem, (cid, cat) in self.concepts.items():
            self.by_id.setdefault(cid, set()).add(lem)

    def spellguard(self, word: str, max_dist: int = 1):
        """
        Возвращает (концепт_id, категория, как_решено).
        как_решено: 'exact' | 'typo' | 'unknown'
        """
        w = word.lower().strip()
        # 1) точное совпадение — слово есть, это НЕ опечатка
        if w in self.concepts:
            cid, cat = self.concepts[w]
            return cid, cat, "exact"
        # 2) нет в онтологии -> ищем ближайший по расстоянию (это и ловит опечатки)
        best, best_d = None, 10 ** 9
        for cand in self.concepts:
            d = damerau(w, cand)
            if d < best_d:
                best, best_d = cand, d
        if best_d <= max_dist:
            cid, cat = self.concepts[best]
            return cid, cat, "typo"
        return None, None, "unknown"


def demo():
    o = Ontology()
    print("=== ПРОТОТИП: защита от дурака (без нейросети) ===")
    print("=" * 62)
    for w in ["кошка", "кощка", "кашка", "каша", "кот", "канарейка", "канарейк",
              "поделиться", "доверие", "зщбркх"]:
        cid, cat, how = o.spellguard(w)
        status = {"exact": "ТОЧНО", "typo": "ОПЕЧАТКА", "unknown": "НЕИЗВЕСТНО"}[how]
        print(f"  {w:12s} -> концепт#{cid} ({cat})  [{status}]")
    print("=" * 62)
    print("\nКлючевая проверка хозяина:")
    print(f"  «кошка» и «кашка» = РАЗНЫЕ концепты:  {o.spellguard('кошка')[0]} vs {o.spellguard('кашка')[0]}")
    print(f"  «кошка» и «кощка» = ОДИН концепт:    {o.spellguard('кошка')[0]} == {o.spellguard('кощка')[0]}")


if __name__ == "__main__":
    demo()