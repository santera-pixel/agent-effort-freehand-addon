# Technical details

## How an effort request works

A session's `config.json` holds `"reasoning_effort"`: a fixed level, or `"auto"`. In `auto` mode the runtime resolves
the effort of every model call in `Agent.resolve_effort` (`runtime/agent.py` of FreeHand):

1. **A request.** `effort.request` in the session directory holds one word: a level (`low`, `medium`, `high`, `xhigh`,
   `max`) or `auto` to clear the requested level. `freehand effort LEVEL` (core) and `fh-effort LEVEL` (this add-on)
   write it. The runtime reads it and deletes it before the call, and the level then sticks for the rest of the user
   request, `auto` returns to the base. Any offered level is accepted, including one below the base: the model may
   ask for `low` for a routine stretch after a hard one. The status line says `requested`. A new user message
   clears the requested level and resets the safety signals.
2. **The starting level.** `effort_base(cfg)`: `effort_auto_base` when the session has one at or above the auto
   floor, else the lowest level of `effort_auto_levels` at or above the floor, else the highest level the model
   offers, else the floor. The floor (`effort_floor`) is `medium` unless `effort_auto_floor` sets it to `low`. A
   session created before the floor stored `low` and is lifted to `medium`. FreeHand stores `effort_auto_levels` in
   the session config when the session is created from the model's offered levels plus `auto`.
3. **The opening raise.** With `effort_opening_raise` on (the default), the first call after a substantial user
   message — 200 characters or three lines (`substantial_request`) — runs one level above the base (`high` from the
   `medium` floor), so the planning call is never made at the floor. Status: `new request`.
4. **The safety rung.** A turn is one model call and its tool batch; a batch with any failing bash command is a
   failed turn. A failed turn puts the next call one level above the base; a second failed turn in a row, or the
   same command (whitespace-normalised, first 200 characters) failing in a second turn, runs it at `high`, never
   above `high` and never below the base. A command that succeeds drops its repeat count, and a turn without a
   failing command resets the streak and returns the call to the base. Status: `after failures`.

Precedence: a requested level beats the safety rung, the safety rung beats the opening raise, and both beat the
base. The effort a call used is written to the session journal on its `model_call` record: `"effort": "low" |
"medium" | ...` (`null` in a fixed session).

Config keys involved: `reasoning_effort`, `effort_auto_base`, `effort_auto_levels`, `effort_auto_floor`,
`effort_opening_raise`, `effort_prompt`. See [Configuration](https://github.com/santera-pixel/FreeHand/blob/main/docs/config.md).

### What the model sees

- A static system-prompt section, `## Reasoning effort` (`effort_prompt()` in `runtime/agent.py`). It is the same in
  `auto` and fixed mode, so switching modes never changes the cached prompt prefix; `"effort_prompt": false` in
  `config.json` leaves it out. Its triggers: planning a multi-item request (raise before mapping the work, `auto`
  when the plan is set), a test or build failing after a change that should have worked (raise before the next
  hypothesis, `auto` once the fix is verified), and designing a piece (fallbacks, ordering, lifetimes, locking),
  even from a one-line plan item. Routine edits, searches, docs, builds and re-runs stay at the base; any offered
  level can be asked for, lower ones included.
- After every turn, a status line note added by the harness:

  ```
  [harness] turn 3 | context 1,640 tokens | total in 4,260 (cached 3,240) out 60 | $0.00 | effort auto (high, after failures) | 0.0 min elapsed
  ```

  A fixed session has no `effort ...` part. While the effort is `auto` it is `effort auto (LEVEL)` or
  `effort auto (LEVEL, requested)`, `effort auto (LEVEL, after failures)`, `effort auto (LEVEL, new request)`.
- Once, when a session first runs in `auto`, a longer note explaining the lever (`effort_note`); and with every user
  request, a one-line reminder (`effort_reminder`) built from the floor-lifted base:

  ```
  [harness] effort auto (medium): before planning a multi-item request, diagnosing a failure after a change that should have worked, or designing (fallbacks, ordering, lifetimes, locking) run `freehand effort high` first; `freehand effort auto` returns to medium. Routine edits, searches and builds stay at medium.
  ```

### Session files

| File | Role |
|---|---|
| `effort.request` | pending request, one word; deleted by the runtime when it reads it |
| `config.json` | `reasoning_effort`, `effort_auto_base`, `effort_auto_levels`, `effort_auto_floor`, `effort_opening_raise`, `effort_prompt` |
| `log/journal.jsonl` | `model_call` records with `effort`, tokens and cost; `fh-effort report` reads these |
| `transcript.json` | the `[harness] turn ...` notes the model sees |

## `fh-effort`

`fh_effort.py` in this repository. The add-on installs the `fh-effort` shim from `bin` in `addon.json`.

| Verb | Exit | Effect |
|---|---|---|
| `fh-effort`, `fh-effort status` | 0 | mode, starting level, offered levels, pending request |
| `fh-effort LEVEL` | 0 | writes `effort.request`; prints `reasoning effort: LEVEL for the next calls` |
| | 1 | session effort is fixed, not `auto`; nothing is written |
| | 2 | `LEVEL` is not offered here, no session found, or bad arguments |
| `fh-effort auto` | 0 | writes `auto`; prints `... (back to BASE)` |
| `fh-effort report` | 0 | per-level table from `log/journal.jsonl` |
| `fh-effort doctor` | 0 ready, 1 not ready | session dir, mode, starting level, offered levels, runtime support, write access |

Session directory: `--session DIR`, else `$FREEHAND_SESSION` (the runtime sets it in the agent's bash environment).
`LEVEL` may be any offered level, including one below the starting level; `low` and `none` are offered levels like
any other when the model lists them.

The add-on registers no `freehand <verb>` subcommand on purpose: `freehand effort` is core, and `fh-effort` writes the
same `effort.request` file. The offered levels come from `effort_auto_levels`, then `freehand.session.effort_offered`,
then `modelmetadata.DEFAULT_EFFORTS`. The starting level mirrors the runtime's `effort_base`: `effort_auto_base`
when at or above the floor (`effort_auto_floor`, default `medium`), else the lowest offered level at or above the
floor, else the highest offered level, else the floor.

`report` columns: `effort` (from each `model_call` record, `fixed` when absent), `calls`, `in` (input tokens, cache
hits included), `cached`, `out`, `reasoning`, `cost`. Compaction calls (`"purpose": "compaction"`) are left out; rows
follow the session's offered order, then `fixed`, then anything else.

## `addon.json`

| Field | Value |
|---|---|
| `id` | `agent-effort` |
| `kind` | `CLI` |
| `bin` | `fh-effort` -> `${python} ${addon}/fh_effort.py` |
| `requires.commands` | `freehand` |
| `description` | the card the model sees in its capability list (FreeHand cuts it at 180 characters) |

## The demo

`examples/demo.py` needs a Python that can import `freehand`. It:

1. copies the installed package's `runtime/` and `prompt.md` into a temp session (the layout container mode uses),
   with `workdir` next to it holding `invoices.py` (a `with_tax` that truncates with `int`) and `check.py` (three
   cases, exit 1 on a failure);
2. serves `/chat/completions` on `127.0.0.1` with the OpenAI chat provider (`"provider": "openai-chat"`, model
   `gpt-5-demo`), replaying seven scripted steps, with usage that follows the `reasoning_effort` the runtime asked
   for;
3. loads the runtime's `agent.py`, calls `Agent(session).start()`, sets fake credentials and `submit(TASK)`.

| Call | Effort | Why | Scripted command |
|---|---|---|---|
| 1 | `high` | `new request`: the three-line task opens one level above the `medium` base | `python check.py` (exit 1) |
| 2 | `high` | `after failures`: failed turn 1 | quick fix `int(cents * (1 + rate))` and check (exit 1); failed turn 2 |
| 3 | `high` | `after failures`: same command failing twice | `fh-effort high`, real fix (`round(...)`), check (exit 0) |
| 4 | `high` | `requested` by call 3 | `fh-effort low` (a routine stretch below the base is allowed) |
| 5 | `low` | `requested` | `python check.py` (exit 0) |
| 6 | `low` | `requested` | `fh-effort auto` |
| 7 | `medium` | base again, request cleared | final reply |

One command per call is deliberate: commands in one batch run concurrently, and the script needs the edit to finish
before the check runs. After the run the demo prints the calls from `log/journal.jsonl`, the status line the runtime
appended to `transcript.json` after each call, and the `fh-effort report` table.

What is real: the runtime, the tool calls and exit codes, effort resolution, the notes, the journal, the report. What
is scripted: the model's commands, replies and token counts; `pricing_per_token` is made up for the cost column.

`tools/make_screenshot.py` runs the demo and paints its output into `docs/images/terminal.png` (needs Pillow and
Consolas or DejaVu Sans Mono; `FREEHAND_PYTHON` picks the interpreter that has `freehand`).

## Limits

- Needs FreeHand with agent-aware effort. On a stock FreeHand the session's effort is fixed: `fh-effort LEVEL` exits
  1 with a message, while `fh-effort` and `fh-effort report` still work.
- `fh-effort` mirrors the checks `freehand effort` makes (auto mode, offered level) and writes the same file rather
  than calling the core command.
- The opening raise and the safety rung only exist in the runtime; on a FreeHand without them the session still
  starts at whatever base its config stores.

## Tests

`tests/test_fh_effort.py` covers every verb and exit code against temporary session directories:

```
python -m pytest tests/test_fh_effort.py
```
