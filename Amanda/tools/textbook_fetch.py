#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""СКАЧАТЬ УЧЕБНИК/СПРАВОЧНИК: HTML-страницы → чистый текст (главы).

Зачем. Внешние источники смысла (RuWordNet, Википедия) неполны и местами
мусорны: RuWordNet не знает «нерегулируемого перекрёстка», Википедия не
содержит ПДД. Заведомо надёжный источник (правила, учебник, справочник)
скачивается целиком и лежит локально: учитель читает его как факт.

Каждый источник — каталог `textbooks/<slug>/`:
  * `meta.json`   — название, автор/ред., URL-ы, дата, `source_type`,
                    `authority`, `title`, главы (id, номер, название, файл);
  * `chapters/NN_<slug>.txt` — чистый текст главы (один абзац — строка).

Здесь только механика: `urllib` (сеть — ТОЛЬКО при явном `online=True` и
`AMANDA_OFFLINE` не выставлен), чистка HTML, склейка абзацев, запись.
Предметных слов и правил разбора страницы тут нет.

Запуск:
  python tools/textbook_fetch.py --slug pdd_2026 \\
      --title "Правила дорожного движения РФ" \\
      --chapter "1. Общие положения=https://..." \\
      --chapter "6. Сигналы светофора и регулировщика=https://..." \\
      --source-type rules --online
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.request
from typing import Dict, List, Optional, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

ROOT_DIR = os.path.join(_ROOT, "textbooks")
UA = "Amanda/0.3 (meaning engine research; offline-first)"

#: Служебные строки страниц Консультанта/сайтов, не относящиеся к тексту
#: главы: меню, заголовки навигации, копирайт, ссылки «предыдущая редакция».
#: Это формат ВЁРСТКИ источника, а не предметные слова.
SKIP_LINE_PREFIXES = (
    "вход в систему", "некоммерческие интернет-версии", "о компании и продуктах",
    "купить ", "пробный доступ", "новости", "вакансии", "главная ",
    "консультантплюс", "открыть полный текст", "см. текст в предыдущей редакции",
    "см. текст в предыдущей", "документы ", "кодексы ", "законы ",
    "постановление правительства", "(ред. от", "подготовлена редакция",
    "гражданский кодекс", "жилищный кодекс", "налоговый кодекс", "трудовой кодекс",
    "уголовный кодекс", "бюджетный кодекс", "арбитражный процессуальный",
    "конституция рф", "земельный кодекс", "лесной кодекс", "семейный кодекс",
    "уголовно-исполнительный", "уголовно-процессуальный",
    "производственный календарь", "мрот ", "фз «", "федеральный закон",
    "об исполнительном", "об обработке", "о налогах", "о средствах массовой",
    "о полиции", "расходы организации", "календарь бухгалтера",
    "частичная мобилизация", "другие документы", "пдд рф, 12.", "пдд рф, 14.",
    "(см. текст в предыдущей редакции", "(в ред.", "(абзац введен",
    "(абзац утратил", "(п. ", "(пункт ", "(ст.", "(положение ",
    "консультантплюс:", "примечание.", "---", "контактная информация",
    "все права защищены", "свидетельство мптр", "политика обработки персональных",
    "условия доступа к сайту", "сайт использует файлы cookies", "мы в социальных",
    "вконтакте", "яндекс.дзен", "одноклассники", "telegram", "max",
    "о защите прав потребителей", "о персональных данных", "минимальный размер оплаты",
    "117292", "ул. кржижановского", "contact@consultant.ru", "+7 (495)",
)

_SCRIPT_RE = re.compile(r"<script.*?</script>|<style.*?</style>", re.S | re.I)
_BLOCK_RE = re.compile(r"</p\s*>|</div\s*>|</li\s*>|</tr\s*>|<br\s*/?>|</h\d\s*>", re.I)
_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"[ \t\u00a0]+")


def offline() -> bool:
    return os.environ.get("AMANDA_OFFLINE", "").strip() in ("1", "true", "yes")


def _http_get(url: str, retry: int = 2) -> str:
    """Скачать страницу. Сеть — только при явном разрешении (не offline)."""
    if offline():
        raise RuntimeError("AMANDA_OFFLINE=1 — сеть выключена")
    last = None
    for attempt in range(retry + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as resp:
                return resp.read().decode("utf-8", "ignore")
        except Exception as exc:  # noqa: BLE001 - пробуем ещё раз
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError("не скачалось %s: %s" % (url, last))


def html_to_lines(raw: str) -> List[str]:
    """HTML страницы → строки-абзацы без вёрстки и навигации."""
    text = _SCRIPT_RE.sub(" ", raw or "")
    text = _BLOCK_RE.sub("\n", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = text.replace("\u00ad", "").replace("\ufeff", "")
    out: List[str] = []
    for line in text.split("\n"):
        line = _SPACE_RE.sub(" ", line).strip()
        if not line:
            continue
        low = line.lower()
        if any(low.startswith(p) for p in SKIP_LINE_PREFIXES):
            if low.startswith(("контактная информация", "все права защищены")):
                break
            continue
        # Шапка страницы Консультанта: заголовок «… \ КонсультантПлюс» и
        # меню до первой строки с номером пункта (1.1., 6.1., 13.1.).
        if r"\ консультантплюс" in low:
            continue
        if low in ("главная", "документы") or low.startswith('"о правилах'):
            continue
        if re.fullmatch(r"пдд рф, .*", low):
            continue
        if low.startswith("(вместе с"):
            continue
        if re.fullmatch(r"[-–—=_*. ]+", line):
            continue
        # ссылки-номера знаков («6.1» отдельной строкой) пропускаем
        if re.fullmatch(r"[\d.,()\-\[\]«»\s]+", line):
            continue
        out.append(line)
    return out


def clean_chapter(raw: str, title: str = "") -> List[str]:
    """Строки главы + дедуп подряд идущих повторов."""
    lines = html_to_lines(raw)
    out: List[str] = []
    for line in lines:
        if title and line.strip().lower() == title.strip().lower():
            continue
        if out and line == out[-1]:
            continue
        out.append(line)
    return out


def _slug(text: str) -> str:
    text = re.sub(r"[^\wа-яё]+", "-", (text or "").lower())
    return re.sub(r"-+", "-", text).strip("-")[:40] or "chapter"


def save_source(slug: str, meta: Dict, chapters: List[Tuple[str, str, str]],
                root: str = ROOT_DIR) -> Dict:
    """Записать источник. `chapters` — [(номер, название, сырой HTMl/текст)].

    Текст без тегов (уже строкой) принимается как есть — по признаку «нет
    `<`». Возвращает `meta` с числом глав/строк.
    """
    base = os.path.join(root, slug)
    cdir = os.path.join(base, "chapters")
    os.makedirs(cdir, exist_ok=True)
    records = []
    for idx, (number, title, raw) in enumerate(chapters, 1):
        if "<" in raw and ">" in raw:
            lines = clean_chapter(raw, title)
        else:
            lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        fname = "%02d_%s.txt" % (idx, _slug(number or title))
        with open(os.path.join(cdir, fname), "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
        records.append({
            "id": "%s:%s" % (slug, number or idx),
            "number": number, "title": title, "file": fname,
            "lines": len(lines),
            "chars": sum(len(x) for x in lines),
            "sha1": hashlib.sha1("\n".join(lines).encode("utf-8")).hexdigest()[:16],
        })
    meta = dict(meta)
    meta.setdefault("slug", slug)
    meta["chapters"] = records
    meta["source_type"] = meta.get("source_type") or "rules"
    meta["authority"] = meta.get("authority") or "reliable"
    meta["fetched_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(os.path.join(base, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    return meta


def fetch_source(slug: str, title: str, chapters: List[Tuple[str, str, str]],
                 source_type: str = "rules", note: str = "",
                 root: str = ROOT_DIR) -> Dict:
    """Скачать главы по URL (или принять готовый текст) и сохранить."""
    got = []
    for number, name, url_or_text in chapters:
        if url_or_text.startswith("http://") or url_or_text.startswith("https://"):
            if offline():
                raise RuntimeError("AMANDA_OFFLINE=1 — сеть выключена")
            got.append((number, name, url_or_text, _http_get(url_or_text)))
        else:
            got.append((number, name, "", url_or_text))
    meta = {
        "title": title, "slug": slug, "source_type": source_type,
        "authority": "reliable", "note": note, "lang": "ru",
        "uris": [g[2] for g in got if g[2]],
    }
    return save_source(slug, meta, [(n, t, raw) for n, t, _u, raw in got],
                       root=root)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="скачать источник в textbooks/<slug>")
    ap.add_argument("--slug", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--chapter", action="append", default=[],
                    metavar="NAME=URL_OR_FILE",
                    help="глава: «Номер. Название=https://…» или файл")
    ap.add_argument("--source-type", default="rules")
    ap.add_argument("--note", default="")
    ap.add_argument("--online", action="store_true",
                    help="разрешить сеть (иначе только локальные файлы)")
    args = ap.parse_args(argv)
    chapters = []
    for spec in args.chapter:
        if "=" not in spec:
            print("нужно NAME=URL|файл: %s" % spec, file=sys.stderr)
            return 2
        name, src = spec.split("=", 1)
        num = name.split()[0].rstrip(".")
        url = src
        if os.path.isfile(src):
            url = open(src, encoding="utf-8", errors="ignore").read()
        elif src.startswith(("http://", "https://")):
            if not args.online:
                print("сеть: добавь --online (ИЛИ AMANDA_OFFLINE=0)", file=sys.stderr)
                return 2
        chapters.append((num, name, url))
    res = fetch_source(args.slug, args.title, chapters,
                       source_type=args.source_type, note=args.note)
    print("сохранено: %s (%d глав, %d строк)" % (
        res["slug"], len(res["chapters"]),
        sum(c["lines"] for c in res["chapters"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
