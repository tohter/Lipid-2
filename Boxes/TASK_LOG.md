# Boxes task log

## Queue — 2026-11-23

**Task:** Make the standalone Boxes engine demonstrate the owner-approved simplified trust model end to end. Preserve chronological trust steps across the cat/canary story: sharing raises trust; disclosure “на всю улицу” betrays and sets trust to zero. Add a focused regression/demo test and a readable trace/report. Keep implementation and all task artifacts inside `Boxes/`; do not touch `memory.txt`, core/, brain/, lang/, or the working memory.

**Acceptance:** deterministic integer trust 0..255; trace shows ordered before/after transitions (including raise then betrayal); cat/canary test passes; unrelated mentions of “улица” do not falsely trigger betrayal; targeted and full test results recorded in this folder.

**Status:** complete (2026-11-23).

## Queue after

Implemented chronological sentence processing and public-disclosure phrase detection in `engine.py`; added two contracts in `test_boxes_engine.py`; updated the runnable CatCanary demo. Targeted Boxes suite: 18/18 passed. Trust trace: 0 -> 6 -> 0. A street-only control remains at 6. Full project run reported the same six pre-existing failures as baseline (GUI display, stale presentation pins, stale project map, WikiTeacher network); details in `RESULT.md`. Only files under `Boxes/` were edited. Working memory was isolated at `/tmp/lipidqwen_boxes_memory`.


## Queue — Boxes v2 (2026-11-23, before code)

**Task:** Extend the standalone Boxes engine with entity/pair scope, event-type applicability, configured initial values and threshold labels; move vocabulary and public-disclosure patterns into data; add an extractor-event adapter; retain chronological evidence and answer with current threshold label. Add three configured boxes only: Trust, Word Fidelity, physical Integrity. Add shared discovery contracts and prove a new box can be added through data only.

**Acceptance fixed before implementation:**
1. Project baseline failures are recorded; regenerate presentation pins and project map before implementation, then keep those checks green.
2. Only three boxes exist; scope and applicability use data-defined types. Entity state starts from each box's configured `initial`; pair state remains directional. Integers are clamped to 0..255.
3. `feed_events` records negated events without applying steps, records threshold crossings, and `answer` returns the current data-defined threshold label or honest `None` when no box is excited.
4. Cat/canary positive disclosure => 0→6→0; negated disclosure => 6; unrelated raven disclosure does not alter cat→canary; sharing food does not excite Trust; private disclosure leaves 6 (no private raise required).
5. Cylinder block heating then cracking => state below 180 and ordered trace; animate cat is rejected by physical Integrity; keeping a promise changes Word Fidelity, not Integrity. Noun «перегрев» remains one explicit expected failure.
6. Engine contains no Russian lexical verbs/phrases. A fourth test-only box demonstrates data-only extensibility, without adding a production box. Existing 18 Boxes tests remain green.
7. Full suite, langborder Z/A4/msg_only, clean_world, project map, presnum and implementation diff are reported. All narrative/task reports stay in `Boxes/`; no working memory writes.

**Status:** complete (2026-11-23).


## Queue after — Boxes v2

Completed the frozen acceptance criteria. Added scope/type/initial/threshold data, the three configured boxes, a data-driven publicity pattern, extractor adapter and typed event processing. Added `tests/test_boxes_contract.py`; preserved and passed all 18 legacy Boxes tests. Full suite: 1448 tests, with only the pre-existing GUI display and WikiTeacher network failures; 1 skip and 3 expected failures. Z/A4/msg_only unchanged; clean_world clean. Results and unified diff are in `RESULT_V2.md` and `BOXES_V2.diff`. Reports and task records remain inside `Boxes/`; working memory was isolated.
