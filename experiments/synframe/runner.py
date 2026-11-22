"""Детерминированный пилот: экстракция, baseline, синапсы и сон.

Здесь нет лексических списков русского языка. Слова и классы приходят из
world/verb_classification.csv, морфологию даёт core.morph, события —
core.extract. Эксперимент не вызывается из brain/ или core/.
"""
from __future__ import annotations

import csv
import json
import os
import re
import sys
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brain.simulator import StaticKnowledge
from brain.social_sim import SocialSimulator, social_explain_why
from core.extract import SimpleExtractor
from core.morph import Morph

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases.json"
CONFIG = HERE / "experiment_spec.json"
WORLD_PATH = ROOT / "experiments" / "cat_canary_world.json"
STORY_PATH = ROOT / "experiments" / "cat_canary_story.json"
LEXICON = ROOT / "data" / "social" / "verb_classification.csv"
MORPH = Morph


def _read_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def _lexicon() -> tuple[dict[str, set[str]], dict[str, set[str]]]:
    by_lemma: dict[str, set[str]] = {}
    by_class: dict[str, set[str]] = {}
    with LEXICON.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            lemma = (row.get("lemma") or "").strip()
            class_id = (row.get("class_id") or "").strip()
            if lemma and class_id:
                by_lemma.setdefault(lemma, set()).add(class_id)
                by_class.setdefault(class_id, set()).add(lemma)
    return by_lemma, by_class


def _words(text: str) -> list[str]:
    return [MORPH.lemma(w.lower()) for w in re.findall(r"[^\W\d_]+", text,
                                                        flags=re.UNICODE)]


def _extract(text: str) -> dict[str, Any]:
    extractor = SimpleExtractor()
    sentences = extractor.extract_text(text)
    events = [asdict(e) for sf in sentences for e in sf.events]
    expectations = [asdict(e) for sf in sentences for e in sf.expectations]
    return {
        "sentences": sentences,
        "events": events,
        "expectations": expectations,
        "content_by_order": {sf.events[0].order: list(sf.content_lemmas)
                             for sf in sentences if sf.events},
        "notes": [n for sf in sentences for n in sf.notes],
    }


def _chain(k: StaticKnowledge, word: str) -> list[str]:
    seen: set[str] = set()
    todo = list(k.is_a(word))
    while todo:
        cur = todo.pop(0)
        if cur in seen:
            continue
        seen.add(cur)
        todo.extend(k.is_a(cur))
    return sorted(seen)


def _canonical_terms(world: dict) -> dict[str, set[str]]:
    terms: dict[str, set[str]] = {}
    for name, entity in (world.get("entities") or {}).items():
        group = {name.lower()}
        group.update(str(s).lower() for s in entity.get("synonyms", []))
        lemmas = {lemma for term in group for lemma in _words(term)}
        for lemma in lemmas:
            terms[lemma] = lemmas
    return terms


def _case_world(case: dict, base: dict) -> dict:
    world = json.loads(json.dumps(base))
    for name, entity in (case.get("world_entities") or {}).items():
        world.setdefault("entities", {})[name] = entity
        for parent in entity.get("hierarchy", []):
            world.setdefault("entities", {}).setdefault(parent, {
                "concept": parent, "hierarchy": [], "properties": []})
    return world


def _features(case: dict, world: dict, extracted: dict,
              by_lemma: dict[str, set[str]], by_class: dict[str, set[str]],
              roles: dict[str, str]) -> dict[str, Any]:
    k = StaticKnowledge(world)
    events = extracted["events"]
    expectations = extracted["expectations"]
    terms = _canonical_terms(world)
    secret_lemmas = by_class.get(roles["sensitive_content"], set())
    public_lemmas = by_class.get(roles["public_audience"], set())
    confidence_class = roles["confidence_act"]
    disclosure_class = roles["disclosure_act"]
    action_class = roles["final_action"]

    annotated_events = []
    for ev in events:
        evidence_words = set(_words(ev.get("evidence", "")))
        obj_words = set(_words(ev.get("obj", "")))
        annotated_events.append({
            **ev,
            "classes": sorted(by_lemma.get(ev.get("action", ""), set())),
            "object_categories": _chain(k, ev.get("obj", "")),
            "evidence_words": sorted(evidence_words),
            "content_marker": bool(evidence_words & secret_lemmas
                                    or obj_words & secret_lemmas),
            "public_marker": bool(evidence_words & public_lemmas),
        })

    confidence_events = [e for e in annotated_events
                         if confidence_class in e["classes"]
                         and not e["public_marker"]
                         and not e.get("negated")]
    disclosure_events = [e for e in annotated_events
                         if disclosure_class in e["classes"]
                         and not e.get("negated")]
    sensitive_content = bool(secret_lemmas & {
        word for e in annotated_events for word in e["evidence_words"]
    })
    explicit_expectations = [e for e in expectations if e.get("negated")]
    positive_expectations = [e for e in expectations if not e.get("negated")]

    pairs = []
    for expectation in explicit_expectations:
        expected_obj = set(_words(expectation.get("obj", "")))
        expected_group = set().union(*(terms.get(w, {w}) for w in expected_obj)) \
            if expected_obj else set()
        for ev in disclosure_events:
            event_obj = set(_words(ev.get("obj", "")))
            event_group = set().union(*(terms.get(w, {w}) for w in event_obj)) \
                if event_obj else set()
            same_person = ev.get("subject") == expectation.get("target")
            order_after = ev.get("order", -1) > expectation.get("order", -1)
            confidence_words = set().union(*(
                set(c["evidence_words"]) for c in confidence_events
            )) if confidence_events else set()
            content_match = (not expected_group or not event_group
                             or bool(expected_group & event_group)
                             or bool(event_group & confidence_words)
                             or bool(expected_group & confidence_words))
            pairs.append({
                "expectation_order": expectation.get("order"),
                "event_order": ev.get("order"),
                "same_person": same_person,
                "after_request": order_after,
                "content_match": content_match,
                "event_action": ev.get("action"),
                "event_subject": ev.get("subject"),
            })

    matching = [p for p in pairs if p["same_person"] and p["content_match"]]
    broken = [p for p in matching if p["after_request"]]
    confidence_before_disclosure = any(
        c.get("order", -1) < d.get("order", -1)
        for c in confidence_events for d in disclosure_events)
    public_disclosure = any(e["public_marker"] for e in disclosure_events)

    closeness = 0.0
    try:
        from brain.social_sim import derive_closeness
        for sf in extracted["sentences"]:
            for c in confidence_events:
                for d in disclosure_events:
                    rel = derive_closeness(sf, c.get("subject", ""),
                                           c.get("obj", ""))
                    closeness = max(closeness, float(rel.closeness))
    except (AttributeError, TypeError, ValueError):
        closeness = 0.0

    final_events = [e for e in annotated_events if action_class in e["classes"]]
    final_event = final_events[-1] if final_events else None
    category_chain = (final_event["object_categories"] if final_event else [])
    # Category evidence is retained as a first-class input and in each trace.
    # It distinguishes a known typed participant from an untyped noun without
    # embedding a category list in the experiment code.
    category_known = bool(category_chain)

    feats = {
        "explicit_expectation": bool(explicit_expectations),
        "positive_expectation": bool(positive_expectations),
        "confidence_act": bool(confidence_events),
        "disclosure": bool(disclosure_events),
        "sensitive_content": sensitive_content,
        "matching_disclosure": bool(matching),
        "after_request": bool(broken),
        "confidence_before_disclosure": confidence_before_disclosure,
        "public_disclosure": public_disclosure,
        "no_contract": not bool(explicit_expectations),
        "no_relevant_event": not bool(disclosure_events),
        "authorized_disclosure": bool(positive_expectations and disclosure_events),
        "negated_event": any(bool(e.get("negated")) for e in annotated_events),
        "negated_disclosure": any(bool(e.get("negated"))
                                   for e in annotated_events
                                   if disclosure_class in e["classes"]),
        "near_pair": min(255, round(closeness * 100)),
        "typed_final_object": category_known,
        "final_object_categories": category_chain,
        "events": annotated_events,
        "expectations": expectations,
        "expectation_event_pairs": pairs,
        "extraction_complete": bool(events),
    }
    return feats


def _baseline(case: dict, world: dict, extracted: dict,
              by_lemma: dict[str, set[str]], roles: dict[str, str]) -> dict:
    action_class = roles["final_action"]
    events = extracted["events"]
    actions = [e for e in events if action_class in by_lemma.get(e["action"], set())
               and not e.get("negated")]
    if not actions:
        return {"label": "no_frame", "answered": False,
                "reason": "extractor produced no unnegated final-action event",
                "social_explain_why": None}

    final = actions[-1]
    # Mirror the data-driven social story's setup and timing, while supplying
    # event and expectation records from this variant's actual extractor run.
    # Expectations must be loaded before script execution (the simulator's
    # documented contract), otherwise born_tick is later than early events.
    story = _read_json(STORY_PATH)
    setup = [d for d in story.get("script", [])
             if d.get("do") in {"agent", "please"}]
    script = list(setup) + [{"do": "ticks", "n": 2}]
    for index, ev in enumerate(events):
        if index in (2, 3):
            # Match cat_canary_story.json: 8 ticks from request to disclosure,
            # then 8 ticks from disclosure to queried action. These positions
            # are the fixed temporal slots in the baseline story template.
            script.append({"do": "ticks", "n": 8})
        script.append({"do": "event", "subject": ev["subject"],
                       "action": ev["action"], "obj": ev.get("obj", ""),
                       "text": ev.get("evidence", "")})
    sim_world = json.loads(json.dumps(world))
    sim_world["expectations"] = extracted["expectations"]
    # The baseline derives relation evidence over the whole story, not one
    # sentence at a time. Reuse its own derive_closeness rule on unioned
    # extractor lemmas; this keeps relation inference within baseline logic.
    from brain.social_sim import derive_closeness
    all_lemmas = sorted({lemma for sf in extracted["sentences"]
                         for lemma in (sf.content_lemmas or [])})
    context = SimpleNamespace(content_lemmas=all_lemmas)
    relation = derive_closeness(context, final["subject"], final.get("obj", ""))
    sim = SocialSimulator(sim_world, closeness=relation.closeness,
                          script=script)
    result = sim.why_acted(final["subject"], final["action"])
    direct = social_explain_why({**world, "events": events},
                                final["subject"], final["action"])
    answered = bool(result.ok)
    return {
        "label": "trust_breach" if answered else "no_frame",
        "answered": answered,
        "reason": "social_betrayal scheme completed" if answered
                  else "; ".join(result.missing[:3]) or "scheme did not complete",
        "answer": result.answer if answered else None,
        "social_explain_why": direct,
        "final_event": {k: final.get(k) for k in
                        ("subject", "action", "obj", "order")},
        "bad_at_action": sim._snapshot_at(next(
            ev for ev in sim.events
            if ev.subject == final["subject"] and ev.action == final["action"]
        )).get(final["subject"], {}).get("bad"),
        "expectations": [{**asdict(e),
                          "obj_lemmas": sorted(e.obj_lemmas)}
                         for e in sim.expectations],
        "violations": [{"event": v.event.describe(), "charge": v.charge,
                        "closeness": v.closeness, "applied": v.applied}
                       for v in sim.violations],
    }


def prepare() -> list[dict]:
    data = _read_json(CASES)
    base_world = _read_json(WORLD_PATH)
    by_lemma, by_class = _lexicon()
    roles = _read_json(CONFIG)["class_roles"]
    out = []
    for case in data["cases"]:
        world = _case_world(case, base_world)
        extracted = _extract(case["text"])
        features = _features(case, world, extracted, by_lemma, by_class, roles)
        baseline = _baseline(case, world, extracted, by_lemma, roles)
        out.append({
            "id": case["id"], "split": case["split"], "text": case["text"],
            "gold": {"label": case["label"], "strength": case["strength"],
                     "rationale": case["rationale"]},
            "events": features.pop("events"),
            "expectations": features.pop("expectations"),
            "features": features,
            "baseline": baseline,
        })
    return out


def main() -> int:
    results = prepare()
    target = HERE / "baseline_results_v3.json"
    target.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n",
                      encoding="utf-8")
    # This is a machine-readable experiment artifact, not an interactive
    # debug print. The summary is written by render_report after inspection.
    print(f"saved {len(results)} baseline cases -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
