"""Isolated, deterministic integer-weight pilot; never imported by brain/core."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CASES_PATH = HERE / "pilot_cases.json"
EXTRACTED_PATH = HERE / "baseline_results_v3.json"
OUT_PATH = HERE / "pilot_suite_results.json"
REPORT_PATH = ROOT / "experiments" / "SYNAPSE_PILOT_SUITE_RESULT.md"
STEP = 32
THRESHOLD = 64
INHIBIT = 64


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


class Layer:
    """One threshold node per interpretation; edge weights are uint8 integers."""

    def __init__(self, classes: list[str], features: list[str], inhibit: bool):
        self.classes = classes
        self.features = features
        self.inhibit = inhibit
        self.weights = {label: {f: 0 for f in features} for label in classes}

    def trace(self, x: dict[str, int]) -> dict[str, Any]:
        # The pilot vectors are binary. Encode an active semantic signal as
        # full-scale 255 so uint8 weights contribute their intended magnitude.
        inputs = {f: (255 if int(x.get(f, 0)) else 0) for f in self.features}
        sums = {c: sum((inputs[f] * w) // 255
                       for f, w in self.weights[c].items())
                for c in self.classes}
        activation = {c: max(0, sums[c] - THRESHOLD) for c in self.classes}
        inhibited = {}
        for c in self.classes:
            competitors = [activation[k] for k in self.classes if k != c]
            lateral = (max(competitors, default=0) * INHIBIT // 255
                       if self.inhibit else 0)
            inhibited[c] = max(0, activation[c] - lateral)
        winner = max(self.classes, key=lambda c: inhibited[c])
        return {"inputs": inputs,
                "weights": {c: dict(self.weights[c]) for c in self.classes},
                "weighted_sums": sums, "threshold": THRESHOLD,
                "pre_inhibition_activation": activation,
                "inhibition": INHIBIT if self.inhibit else 0,
                "post_inhibition_activation": inhibited,
                "winner": winner}

    def predict(self, x: dict[str, int]) -> str:
        return self.trace(x)["winner"]

    def sleep(self, examples: list[dict[str, Any]]) -> None:
        for ex in examples:
            guess = self.predict(ex["features"])
            target = ex["label"]
            if guess == target:
                continue
            for f in self.features:
                if int(ex["features"].get(f, 0)) == 0:
                    continue
                self.weights[target][f] = min(255, self.weights[target][f] + STEP)
                self.weights[guess][f] = max(0, self.weights[guess][f] - STEP)


def scores(actual: list[str], predicted: list[str], classes: list[str]) -> dict:
    correct = sum(a == p for a, p in zip(actual, predicted))
    f1s = []
    for c in classes:
        tp = sum(a == c and p == c for a, p in zip(actual, predicted))
        fp = sum(a != c and p == c for a, p in zip(actual, predicted))
        fn = sum(a == c and p != c for a, p in zip(actual, predicted))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * precision * recall / (precision + recall)
                   if precision + recall else 0.0)
    rank = {c: i for i, c in enumerate(classes)}
    ordinal = sum(abs(rank[a] - rank[p]) for a, p in zip(actual, predicted))
    return {"correct": correct, "total": len(actual),
            "accuracy": correct / len(actual) if actual else 0.0,
            "macro_f1": sum(f1s) / len(f1s) if f1s else 0.0,
            "ordinal_absolute_error": ordinal}


def hard_baseline(frame: dict, features: dict[str, int]) -> str:
    # Simple rules in pilot_cases.json are the pre-registered baseline.
    name = frame["id"]
    get = lambda key: bool(features.get(key, 0))
    if name in {"social_trust", "social_trust_extractor"}:
        negative = get("negated") or get("negative")
        after = get("after_contract") or get("after_order")
        if negative or not get("disclosure"):
            return "none"
        if get("contract") and get("trust") and get("same_target") and after:
            return "breach"
        if get("trust") and get("same_target"):
            return "tactlessness"
        return "none"
    if name == "causal_stop":
        if get("negated") or not get("candidate_event"):
            return "none"
        if not get("causal_relation") or not get("same_process"):
            return "none"
        if get("alternative_cause"):
            return "plausible"
        if get("adjacent_before_stop") and get("direct_effect"):
            return "strong"
        return "plausible"
    if name == "order_violation":
        if get("negated") or not get("event"):
            return "none"
        if (get("expectation") and get("same_actor") and get("after_expectation")
                and get("sensitive_target")):
            return "strong"
        if get("same_actor") and get("sensitive_target"):
            return "weak"
        return "none"
    raise ValueError(f"unknown frame: {name}")


def eval_variant(frame: dict, cases: list[dict], inhibit: bool,
                 sleep: bool, include_trace: bool = False) -> dict:
    train = [x for x in cases if x["split"] == "train"]
    held = [x for x in cases if x["split"] == "holdout"]
    layer = Layer(frame["classes"], frame["features"], inhibit=inhibit)
    before = [layer.predict(x["features"]) for x in held]
    before_metrics = scores([x["label"] for x in held], before, frame["classes"])
    if sleep:
        layer.sleep(train)
    after = [layer.predict(x["features"]) for x in held]
    output = {"frame": frame["id"], "inhibition": inhibit,
              "sleep": sleep, "manual_weights": 0,
              "baseline": scores([x["label"] for x in held],
                                 [hard_baseline(frame, x["features"]) for x in held],
                                 frame["classes"]),
              "synapses_before_sleep": before_metrics,
              "synapses_after_sleep": scores([x["label"] for x in held], after,
                                               frame["classes"]),
              "holdout_predictions": [{"id": x["id"], "gold": x["label"],
                                       "before": b, "after": a}
                                      for x, b, a in zip(held, before, after)],
              "learned_weights": layer.weights}
    if include_trace:
        output["traces"] = []
        # Restore post-sleep state for complete inference traces.
        for x in held[:5]:
            t = layer.trace(x["features"])
            output["traces"].append({"id": x["id"], "gold": x["label"], **t})
    return output


def extracted_cases() -> tuple[dict, list[dict]]:
    rows = read_json(EXTRACTED_PATH)
    frame = {"id": "social_trust_extractor", "classes": ["no_frame", "tactlessness", "trust_breach"],
             "features": ["contract", "trust", "disclosure", "same_target", "after_order",
                          "public", "negative", "near"]}
    out = []
    for row in rows:
        f = row["features"]
        x = {"contract": int(bool(f["explicit_expectation"])),
             "trust": int(bool(f["confidence_act"])),
             "disclosure": int(bool(f["disclosure"])),
             "same_target": int(bool(f["matching_disclosure"])),
             "after_order": int(bool(f["after_request"])),
             "public": int(bool(f["public_disclosure"])),
             "negative": int(bool(f["negated_event"])),
             "near": int(int(f["near_pair"]) > 0)}
        label_map = {"no_frame": "none", "tactlessness": "tactlessness",
                     "trust_breach": "breach"}
        out.append({"id": row["id"], "split": row["split"],
                    "label": label_map[row["gold"]["label"]], "features": x})
    frame["classes"] = ["none", "tactlessness", "breach"]
    return frame, out


def run() -> dict:
    source = read_json(CASES_PATH)
    experiments = []
    for frame in source["frames"]:
        cases = frame["cases"]
        # A: hard baseline; B: initialized, no sleep; C: sleep with inhibition;
        # D: sleep ablation without inhibition.
        experiments.append({"frame": frame["id"], "cases": len(cases),
                            "hard_baseline": eval_variant(frame, cases, True, False)["baseline"],
                            "no_sleep": eval_variant(frame, cases, True, False)["synapses_before_sleep"],
                            "sleep_with_inhibition": eval_variant(frame, cases, True, True, True),
                            "sleep_without_inhibition": eval_variant(frame, cases, False, True)})
    real_frame, real_cases = extracted_cases()
    experiments.append({"frame": real_frame["id"], "cases": len(real_cases),
                        "hard_baseline": eval_variant(real_frame, real_cases, True, False)["baseline"],
                        "no_sleep": eval_variant(real_frame, real_cases, True, False)["synapses_before_sleep"],
                        "sleep_with_inhibition": eval_variant(real_frame, real_cases, True, True),
                        "sleep_without_inhibition": eval_variant(real_frame, real_cases, False, True)})
    result = {"protocol": str((HERE / "PILOT_SUITE_PROTOCOL.md").relative_to(ROOT)),
              "parameters": {"step": STEP, "threshold": THRESHOLD,
                             "lateral_inhibition": INHIBIT,
                             "weights_initial": 0, "randomness": False},
              "experiments": experiments}
    OUT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    render_report(result)
    return result


def render_report(result: dict) -> None:
    lines = ["# Результат автономной серии пилотов S2", "",
             "Результат структурированного пилота — проверка механики на авторских",
             "символьных признаках, не подтверждение понимания естественного языка.",
             "Реальные входы ниже — только признаки, полученные прежним extractor",
             "без ручного дополнения. Все правила и критерии были записаны до запуска.", "",
             "| рамка | N holdout | hard baseline | синапсы до сна | после сна + inhibition | после сна без inhibition |", "|---|---:|---:|---:|---:|---:|"]
    for e in result["experiments"]:
        b = e["hard_baseline"]
        n = e["no_sleep"]
        s = e["sleep_with_inhibition"]["synapses_after_sleep"]
        a = e["sleep_without_inhibition"]["synapses_after_sleep"]
        lines.append(f"| {e['frame']} | {b['total']} | {b['correct']}/{b['total']} ({b['accuracy']:.2f}) | {n['correct']}/{n['total']} ({n['accuracy']:.2f}) | {s['correct']}/{s['total']} ({s['accuracy']:.2f}) | {a['correct']}/{a['total']} ({a['accuracy']:.2f}) |")
    lines += ["", "## Пять трасс", "",
              "Каждая трасса содержит входы, веса, сумму до порога, активации до и",
              "после латерального торможения, победившую трактовку. Машиночитаемые",
              "полные записи лежат в `experiments/synframe/pilot_suite_results.json`.", ""]
    # Show the first controlled frame's post-sleep traces as compact JSON.
    first = result["experiments"][0]["sleep_with_inhibition"].get("traces", [])
    for t in first:
        lines += [f"### {t['id']} — эталон: {t['gold']}, выбор: {t['winner']}", "",
                  "```json", json.dumps({k: t[k] for k in ("inputs", "weighted_sums",
                       "threshold", "pre_inhibition_activation", "inhibition",
                       "post_inhibition_activation")}, ensure_ascii=False, indent=2), "```", ""]
    lines += ["## Ограничения", "",
              "Контрольные наборы малы и составлены тем же автором, что и модель;",
              "они показывают поведение слоя на прозрачных фактах, но не обобщение",
              "на независимых текстах. Parser-пилот использует лишь признаки из",
              "v3; пропуски ожиданий там сохранены. Ни живой памяти, ни файлов",
              "`brain/`, `core/` или схемы этот код не касается.", ""]
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    out = run()
    print(f"saved {len(out['experiments'])} pilot comparisons -> {OUT_PATH}")
