# -*- coding: utf-8 -*-
"""§27: разделялка история/вопрос — придаточное с «когда» не вопрос."""


def test_temporal_subordinate_clause_is_not_a_question():
    """«Когда человек долго не курит, … .» — повествование, не вопрос."""
    from lang.ru.split import split_hist_question
    text = ("Когда человек долго не курит, уровень никотина падает, "
            "и появляется тяга.\n\nПочему появляется тяга?")
    history, questions = split_hist_question(text)
    assert "Когда человек долго не курит" in history
    assert questions == ["Почему появляется тяга?"]


def test_real_question_without_mark_still_recognized():
    from lang.ru.split import split_hist_question
    history, questions = split_hist_question(
        "Курение вызывает зависимость. почему")
    assert history == "Курение вызывает зависимость."
    assert questions == ["почему?"]
