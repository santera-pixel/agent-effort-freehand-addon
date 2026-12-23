# Changelog

## 1.1.0

- `auto` mode starts at the auto floor, `medium` by default (`effort_auto_floor` lowers it to `low`); a stored
  `effort_auto_base` of `low` is lifted to the floor.
- The harness raises effort on its own: the first call after a substantial user message opens one level above the
  base (`new request`), one failed bash turn raises the next call one level, and a second failed turn in a row or
  the same command failing twice runs it at `high` (`after failures`); a clean turn returns to the base.
- Any offered level can be asked for, lower ones included: `fh-effort low` holds for the rest of the user request,
  `fh-effort auto` (or a new user message) returns to the base.
- `fh-effort status` and `fh-effort doctor` show the starting level and every offered level; `fh-effort LEVEL`
  accepts any offered level and its error lists them.
- `examples/demo.py`: 7 scripted calls — opening raise to `high`, failure stays at `high`, requested `high`, drop to
  `low` for the re-check, `auto` back to `medium`.
- `docs/images/terminal.png` regenerated from the 7-call demo.

## 1.0.0

- `fh-effort`: status, `LEVEL`, `auto`, `report`, `doctor`.
- `addon.json`: CLI card for the model, `fh-effort` PATH shim, `freehand` requirement.
- `examples/demo.py`: real runtime, scripted model, no API key: low -> medium (after failures) -> high (requested) -> low.
- `docs/images/terminal.png` and `tools/make_screenshot.py`.
- `docs/TECHNICAL.md`: effort.request protocol, config keys, exit codes, report columns.
- `tests/test_fh_effort.py`.
