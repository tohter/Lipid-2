# -*- coding: utf-8 -*-
"""Русские строки главного окна Amanda.

Окно (`ui/main_gui.py`) и его тестируемая логика (`ui/presenter.py`) не
содержат пользовательского русского текста: он живёт здесь, в языковом
слое, рядом с говорилкой и понималкой.
"""
from __future__ import annotations

from typing import Dict, Iterable, Mapping

WINDOW_TITLE = "Amanda — активный движок на ящиках и синапсах"
APP_NAME = "Amanda"
ENGINE_LABEL = "движок: BoxHandler · граф собран из data/lipid_base.json"
KB_LABEL = "база: {entities} сущностей · {synapses} связей · черновик: {draft_entities}"
KB_UNREADABLE = "база не читается: {error}"

TAB_LEARN = " Обучение "
TAB_SIM = " Симуляция "

LEARN_CHANNEL_WIKI = "Википедия (интернет)"
LEARN_CHANNEL_ASK = "спрашивать меня"
LEARN_CHANNEL_NOTE = ("выключенный канал отказывает явно; локальной LLM в "
                      "Amanda пока нет — есть текст, Вики и обратный вопрос")
LEARN_BUTTON = "Учить"
LEARN_BUSY_BUTTON = "…работает"
LEARN_FILE_BUTTON = "▤ файл"
MERGE_BUTTON = "Слить черновик в базу"
MERGE_BUSY_BUTTON = "…слияние"
MERGE_CONFIRM_TITLE = "Слияние черновика"
MERGE_CONFIRM_TEXT = ("Черновик data/learned.json будет перенесён в рабочую "
                      "базу data/lipid_base.json, а черновик очищен. Продолжить?")

LEARN_HINT = ("одно слово · словосочетание · предложение · короткий текст. "
              "Enter — учить, Shift+Enter — новая строка")
SIM_HINT = ("история и вопрос через «?» · или только вопрос по базе. "
            "Enter — спросить, Shift+Enter — новая строка")
SIM_BUTTON = "Спросить"
SIM_BUSY_BUTTON = "…спрашиваю"
SIM_FILE_BUTTON = "▤ рассказ"
STORY_LABEL = "рассказ:"
STORY_REFRESH = "Обновить список"
STORY_LOAD = "Загрузить рассказ"
STORY_LOADING = "загружаю"
STORY_TRACE = "Трасса"
STORY_EMPTY = ("ни одного рассказа не найдено: положи .txt/.md в "
               "Amanda/experiments или в каталог из AMANDA_STORY_DIRS")
STORY_NONE_SELECTED = "выбери рассказ в списке"
STORY_LOADED = "рассказ загружен в поле симуляции: {name} ({words} слов)"
STORY_LOADED_ASK = "в рассказе уже есть вопрос — можно сразу нажать «Спросить»"
STORY_NOT_LOADED = "рассказ не загружен — нажми «Загрузить рассказ»"
STORY_HINT = "вопрос к загруженному рассказу: «почему кошка сожрала канарейку?»"
STORY_SELECTED = "{name} · {words} слов"
STORY_READ_ERROR = "файл не прочитан: {name} ({error})"
STORY_EMPTY_FILE = "файл {name} пуст — загружать нечего"
STORY_LOADED_HINT = "рассказ загружен — впиши вопрос внизу"
FILE_READ_ERROR = "файл не прочитан: {name} ({error})"
FILE_EMPTY_ERROR = "файл {name} пуст"
STATUS_FILE_NOT_OPENED = "файл не открылся"
STATUS_FILE_EMPTY = "файл пуст"
SIM_FILE_LOADED_HINT = "файл загружен — допиши вопрос и нажми «Спросить»"
STATUS_TEACHING = "учу…"
STATUS_ANSWER_ACCEPTED = "ответ принят"
JOB_SIMULATION = "симуляция"
JOB_STORY = "рассказ"
JOB_TRACE = "трасса рассказа"

ASK_LABEL_PREFIX = "❓ "
ASK_ANSWER_BUTTON = "Ответить"
ASK_DECLINE_BUTTON = "Не знаю"
ASK_PROMPT = "Что такое «{word}»? коротко: категория; свойства; действия"

STATUS_START = "готово: можно учить и спрашивать"
STATUS_EMPTY_LEARN = "пусто: введи слово, фразу или текст"
STATUS_EMPTY_ASK = "пусто: задай вопрос"
STATUS_NO_STORY = "сначала загрузи рассказ"
STATUS_BUSY_REJECTED = "уже работаю — дождись окончания «{label}»"

USER_PREFIX = "ты: "
AMANDA_PREFIX = "Amanda: "

ANSWER_ROW = "ответ: {answer}"
LEARN_USER_ROW = "обучаю: {text}"
FILE_LOADED_ROW = "📄 файл {name}: {words} слов загружено в поле обучения"
FILE_LOADED_SIM_ROW = "📄 файл {name}: {words} слов загружено в поле симуляции"
CHANNEL_ASK_OFF = ("канал «спрашивать меня» выключен — {count} незнакомых "
                   "слов не выяснялись")
CHANNEL_ASK_REFUSED = ("ответ не дан — канал «спрашивать меня» по слову "
                       "«{word}» исчерпан")
CHANNEL_WIKI_MISS = "Википедия не дала определения для «{word}»"
CHANNEL_WIKI_ERROR = "Википедия недоступна для «{word}»: {error}"
# Канал «старый Вики-учитель» из Lipid-2 отключён: его словари
# (_TAXONOMIC_ADJECTIVES — «пикообразный», «эффузивный»…) были предметным
# хардкодом и писали в граф с чужим доверием (audit 19.12.2026).
CHANNEL_WIKI_DISABLED = ("канал Википедии отключён: старый учитель был "
                         "предметным хардкодом; {count} незнакомых слов "
                         "не выяснялись")
TRAIN_START = "начал обучение: {chars} симв."
TRAIN_USER_DEFINITION = "ты определил: {word} — это {answer}"
MERGE_START = "сливаю черновик learned.json в lipid_base.json"
MERGE_DONE = "слияние: добавлено {added}, дополнено {merged}, связей +{synapses_added}"
MERGE_EMPTY = "черновик пуст — нечего сливать"
TRACE_START = "строю трассу для истории ({chars} симв.)"
TRACE_TITLE = "Трасса движка — ход вычислений"
TRACE_ERROR = "трасса не построена: {error}"

SIM_ANSWER_HEAD = "=== ОТВЕТ ==="
SIM_HISTORY_HEAD = "=== ИСТОРИЯ ==="
SIM_VERIFY_HEAD = "=== ПРОВЕРКА ВОПРОСА ==="
SIM_BOXES_HEAD = "=== АКТИВНЫЕ ЯЩИКИ ==="
SIM_BOX_STATES_HEAD = "=== СОСТОЯНИЯ ЯЩИКОВ ==="
SIM_EMOTIONS_HEAD = "=== ЭМОЦИИ ==="
SIM_KNOWLEDGE_HEAD = "=== ЗНАНИЯ ==="
SIM_EXPECTATIONS_HEAD = "=== ОЖИДАНИЯ ==="
SIM_DYNAMIC_HEAD = "=== ДИНАМИЧЕСКИЕ СИНАПСЫ ==="
SIM_NONE = "  (нет)"
SIM_QUESTION = "  Вопрос: {question}"
SIM_STATUS = "  Статус: {status}"
SIM_ANSWER = "  {answer}"
SIM_HISTORY = "  {history}"
SIM_VERIFY_OK = "  подтверждено терминов: {matched}/{total}"
SIM_VERIFY_MISSING = "  не найдены в истории: {terms}"
SIM_BOX_LINE = "  • {label}[{box_id}] = {value}{scope}"
SIM_BOX_SCOPE = "  ({scope})"
SIM_EMOTION_LINE = "  • {label}: {values}"
SIM_KNOWLEDGE_LINE = "  • {label} знает [{content}] о «{about}» (событие {event})"
SIM_EXPECTATION_LINE = "  • {owner} ожидает неразглашения по «{about}»"
SIM_DYNAMIC_LINE = "  • {source} -[{rel}]-> {target} | weight={weight}{about}"
SIM_MATCHED_COUNT = "(сработавших синапсов: {count})"


def _clip(text: str, limit: int = 300) -> str:
    text = str(text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def train_report(stats: Mapping[str, int], unknown: Iterable[str],
                 channel_calls: Mapping[str, int],
                 channel_found: Mapping[str, int]) -> str:
    """Журнал отчёта обучения: числа обязаны быть видны, а не «выучил»."""
    unknown_list = list(unknown)
    lines = [
        "📚 обучение из текста:",
        f"  сущностей +{int(stats.get('entities', 0))}, "
        f"связей +{int(stats.get('synapses', 0))}, "
        f"определений {int(stats.get('definitions', 0))}, "
        f"названий {int(stats.get('naming', 0))}, "
        f"can_do {int(stats.get('can_do', 0))}, "
        f"causes {int(stats.get('causes', 0))}, "
        f"синонимов +{int(stats.get('synonyms_added', 0))}",
        f"  незнакомых слов: {len(unknown_list)}"
        + (": " + ", ".join(unknown_list[:12]) if unknown_list else ""),
        f"  каналов вызвано: вики {int(channel_calls.get('wiki', 0))}, "
        f"у тебя {int(channel_calls.get('ask', 0))}; "
        f"нашли: вики {int(channel_found.get('wiki', 0))}, "
        f"у тебя {int(channel_found.get('ask', 0))}",
    ]
    return "\n".join(lines)


def train_summary(stats: Mapping[str, int], unknown_count: int,
                  channel_calls: Mapping[str, int]) -> str:
    """Короткая строка-итог для статус-бара (держится несколько секунд)."""
    return (f"фактов +{int(stats.get('entities', 0)) + int(stats.get('synapses', 0))}, "
            f"незнакомых {unknown_count}, "
            f"каналы: вики {int(channel_calls.get('wiki', 0))}, "
            f"вопрос тебе {int(channel_calls.get('ask', 0))}")


def sim_summary(result: Mapping) -> str:
    """Статус-бар после симуляции: статус + короткий ответ, без простыни."""
    return f"{result.get('answer_status', '')}: {_clip(result.get('answer', ''), 90)}"


def answer_row(answer: str) -> str:
    return ANSWER_ROW.format(answer=_clip(answer))


JOB_START = "начал: {label}"
JOB_FINISH_OK = "закончил: {label} за {seconds:.1f} с"
JOB_FINISH_ERROR = "закончил: {label} за {seconds:.1f} с (с ошибкой)"
JOB_ERROR = "⛔ {label}: {error}"
JOB_ERROR_DETAIL = "   {detail}"
ON_DONE_ERROR = "⚠️ on_done: {error}"
QUEUE_ERROR = "⛔ обработчик очереди: {error}"
STATUS_ASK_IGNORED = "вопрос уже не актуален — ответ проигнорирован"
STATUS_ASK_DECLINED = "ответ не дан — канал по этому слову исчерпан"
STORY_DISCOVER_ERROR = "рассказы не читаются: {error}"
STORY_UNREADABLE = "мир не выбран: список рассказов пуст или не прочитан"
TRACE_EMPTY = "трасса появится после первого ответа симуляции"

TAB_STORY = " Симулятор рассказа "
TAB_SLEEP = " Сон / память "
SIM_NOTE = ("История + вопрос в одном поле, или вопрос по базе. Движок Amanda: "
            "понималка → BoxHandler → говорилка; ниже виден ответ.")
SIM_STATE_BUTTON = "Состояние мира"
SIM_STATE_TITLE = "Amanda — состояние мира после ответа"
STORY_NOTE = ("Рассказ загружается с диска; вопрос вводится внизу. Трасса "
              "показывает события, сработавшие синапсы и состояние мира.")
STORY_NOT_FOUND = "рассказы не найдены — кнопка «Обновить список» проверит каталоги"
STORY_BUTTON = "Спросить по рассказу"
STORY_BUSY_BUTTON = "…симулирую"
STORY_TRACE_BUSY = "…трасса"
STORY_QUESTION_REQUIRED = "загрузи рассказ и введи вопрос"
STORY_ASK_LABEL = "вопрос к рассказу"
SLEEP_NOTE = ("В Amanda пока нет legacy-сна и гормонов. Здесь — честная "
              "консолидация обучения: сначала просмотр, затем явная запись.")
SLEEP_DRY_BUTTON = "Посмотреть слияние (не записывая)"
SLEEP_MERGE_BUTTON = "Слить черновик сейчас"
SLEEP_STATUS = "Черновик: {entities} новых сущностей, {synapses} новых связей"
SLEEP_DRY_START = "проверяю слияние без записи"
SLEEP_DRY_DONE = "ПРОСМОТР БЕЗ ЗАПИСИ: добавлено {added}, дополнено {merged}, связей +{synapses_added}"
SLEEP_DRY_LABEL = "просмотр слияния"
SLEEP_MERGE_LABEL = "слияние черновика"
FILE_DIALOG_TITLE = "Файл для обучения"
FILE_TYPES_TEXT = "Текстовые файлы"
FILE_TYPES_ALL = "Все файлы"
MENU_CUT = "Вырезать"
MENU_COPY = "Копировать"
MENU_PASTE = "Вставить"
MENU_SELECT_ALL = "Выделить всё"
MENU_CLEAR = "Очистить"
KB_REFRESH_ERROR = "не удалось обновить счётчики базы: {error}"
QUESTION_WHY_TITLE = "Почему"
STATUS_TRACE_DONE = "трасса готова: {rows} шагов"
