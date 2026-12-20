# Technical details

## How an effort request works

A session's `config.json` holds `"reasoning_effort"`: a fixed level, or `"auto"`. In `auto` mode the runtime resolves
the effort of every model call in `Agent.resolve_effort` (`runtime/agent.py` of FreeHand):

1. **A request.** `effort.request` in the session directory holds one word: a level (`low`, `medium`, `high`, `xhigh`,
   `max`) or `auto` to clear an earlier raise. `freehand effort LEVEL` (core) and `fh-effort LEVEL` (this add-on) write
   it. The runtime reads it and deletes it before the call, and the level then sticks for the rest of the user
   request: the status line says `requested`.
2. **The starting level.** `effort_auto_base` (default `low`), the lowest level of `effort_auto_levels`, which
   FreeHand stores in the session config when the session is created from the model's offered levels plus `auto`.
3. **The safety rung.** After `n` failed turns in a row (a turn is one model call and its tool batch; a batch with any
   failing command is a failed turn) or a failing command repeated across turns, the runtime raises to the
   `max(n // 2, repeats - 1)`-th level above the start, never above `high`. A turn without a failing command resets
   the streak; a command that succeeds drops its repeat count. The status line says `after failures`.

The effort a call used is written to the session journal on its `model_call` record: `"effort": "low" | "medium" |
...` (`null` in a fixed session).

### What the model sees

- A static system-prompt section, `## Reasoning effort` (`effort_prompt()` in `runtime/agent.py`). It is the same in
  `auto` and fixed mode, so switching modes never changes the cached prompt prefix; `"effort_prompt": false` in
  `config.json` leaves it out.
- After every turn, a status line note added by the harness:

  ```
  [harness] turn 3 | context 1,640 tokens | total in 4,260 (cached 3,240) out 60 | $0.00 | effort auto (medium, after failures) | 0.0 min elapsed
  ```

  A fixed session has no `effort ...` part. While the effort is `auto` it is either `effort auto (LEVEL)`,
  `effort auto (LEVEL, requested)` or `effort auto (LEVEL, after failures)`.
- Once, when a session first runs in `auto`, a longer note explaining the lever (`effort_note`); and with every user
  request, a one-line reminder (`effort_reminder`):

  ```
  [harness] effort auto (low): raise with `freehand effort LEVEL` (e.g. `freehand effort high`) for design, root-cause analysis or a failure that resisted a fix; `freehand effort auto` returns to low. The status line shows the effort used.
  ```

### Session files

| File | Role |
|---|---|
| `effort.request` | pending request, one word; deleted by the runtime when it reads it |
| `config.json` | `reasoning_effort`, `effort_auto_base`, `effort_auto_levels`, `effort_prompt` |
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
| `fh-effort doctor` | 0 ready, 1 not ready | session dir, mode, offered levels, runtime support, write access |

Session directory: `--session DIR`, else `$FREEHAND_SESSION` (the runtime sets it in the agent's bash environment).

The add-on registers no `freehand <verb>` subcommand on purpose: `freehand effort` is core, and `fh-effort` writes the
same `effort.request` file. The offered levels come from `effort_auto_levels`, then `freehand.session.effort_offered`,
then `modelmetadata.DEFAULT_EFFORTS`.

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
2. serves `/chat/completions` on `127.0.0.1` with the OpenAI chat provider (`"provider": "openai-chat"`), replaying
   five scripted steps, with usage that follows the `reasoning_effort` the runtime asked for;
3. loads the runtime's `agent.py`, calls `Agent(session).start()`, sets fake credentials and `submit(TASK)`.

| Call | Effort | Why | Scripted command |
|---|---|---|---|
| 1 | `low` | start | `python check.py` (exit 1) |
| 2 | `low` | still at start; failed turn 1 | quick fix `int(cents * (1 + rate))` and check (exit 1); failed turn 2 -> safety rung |
| 3 | `medium` | after failures | `freehand effort high`, real fix (`round(...)`), check (exit 0) |
| 4 | `high` | requested by call 3 | `freehand effort auto` |
| 5 | `low` | start, request cleared | final reply |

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

## Tests

`tests/test_fh_effort.py` covers every verb and exit code against temporary session directories:

```
python -m pytest tests/test_fh_effort.py
```
