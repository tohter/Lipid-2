"""Run the CatCanary trust demonstration through extractor events."""
from __future__ import annotations

import os
import sys

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from Boxes.adapter import events_from_text
from Boxes.engine import Engine


STORY = (
    "Кошка поделилась с канарейкой секретом. "
    "Канарейка рассказала подробности на всю улицу."
)


def main() -> None:
    engine = Engine()
    events = events_from_text(STORY)
    engine.feed_events(events)
    for record in engine.trace:
        print(f"{record['box']} {record['role']}: {record['before']} -> "
              f"{record['after']} ({record['action']})")
    for record in engine.threshold_trace:
        print(f"threshold {record['box']}: {record['before_label']} -> "
              f"{record['label']} ({record['before']} -> {record['after']})")
    print("answer:")
    print(engine.answer("Почему кошка больше не доверяет канарейке?",
                        holder="кошка", target="канарейка"))


if __name__ == "__main__":
    main()
