"""Repeated-epoch diagnostic for pilot suite wave 2."""
from __future__ import annotations

import json
from pathlib import Path

from pilot_suite import Layer, ROOT, scores

HERE = Path(__file__).resolve().parent
CASES = HERE / "pilot_cases.json"
OUT = HERE / "pilot_suite_v2_results.json"
REPORT = ROOT / "experiments" / "SYNAPSE_PILOT_SUITE_RESULT.md"
EPOCHS = (1, 2, 4, 8)


def main() -> None:
    source = json.loads(CASES.read_text(encoding="utf-8"))
    rows = []
    for frame in source["frames"]:
        train = [x for x in frame["cases"] if x["split"] == "train"]
        hold = [x for x in frame["cases"] if x["split"] == "holdout"]
        for inhibit in (True, False):
            for epochs in EPOCHS:
                layer = Layer(frame["classes"], frame["features"], inhibit)
                for _ in range(epochs):
                    layer.sleep(train)
                pred_train = [layer.predict(x["features"]) for x in train]
                pred_hold = [layer.predict(x["features"]) for x in hold]
                rows.append({"frame": frame["id"], "epochs": epochs,
                             "inhibition": inhibit, "step": 32,
                             "threshold": 64,
                             "train": scores([x["label"] for x in train],
                                             pred_train, frame["classes"]),
                             "holdout": scores([x["label"] for x in hold],
                                               pred_hold, frame["classes"]),
                             "predictions": [{"id": x["id"], "gold": x["label"],
                                              "predicted": y}
                                             for x, y in zip(hold, pred_hold)],
                             "weights": layer.weights})
    result = {"protocol": "PILOT_SUITE_V2_PROTOCOL.md",
              "epochs": list(EPOCHS), "variants": rows}
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    append_report(result)
    print(f"saved {len(rows)} repeated-epoch variants -> {OUT}")


def append_report(result: dict) -> None:
    lines = ["", "## Волна 2: повторные эпохи delta-сна", "",
             "Протокол второй волны записан отдельно до запуска в",
             "`experiments/synframe/PILOT_SUITE_V2_PROTOCOL.md`. Обучение шло на",
             "тех же train-примерах по 1/2/4/8 эпох; для каждой длины сравнивалось",
             "латеральное торможение 64 и его отключение. Ни одна конфигурация не",
             "выбиралась по holdout.", "",
             "| рамка | торможение | эпохи | train | holdout | macro-F1 | ordinal error |",
             "|---|---|---:|---:|---:|---:|---:|"]
    for r in result["variants"]:
        tr, ho = r["train"], r["holdout"]
        lines.append(f"| {r['frame']} | {'64' if r['inhibition'] else '0'} | {r['epochs']} | {tr['correct']}/{tr['total']} | {ho['correct']}/{ho['total']} | {ho['macro_f1']:.2f} | {ho['ordinal_absolute_error']} |")
    lines += ["", "Полные векторы предсказаний и обученные веса находятся в",
              "`experiments/synframe/pilot_suite_v2_results.json`. Эта серия",
              "характеризует только порядок-зависимость онлайн-дельты на данном",
              "авторском наборе и не изменяет решение волны 1.", ""]
    with REPORT.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


if __name__ == "__main__":
    main()
