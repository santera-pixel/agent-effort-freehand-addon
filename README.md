# Agent Effort — FreeHand add-on

![A scripted FreeHand session at reasoning effort auto: it starts at medium, the first call after a multi-line request opens at high, a failed check keeps the next call at high, the model asks for high, fixes the bug, asks for low for the routine re-check and returns to auto](docs/images/terminal.png)

*A FreeHand session at reasoning effort `auto` starts at medium, the harness raises it when commands fail, and the agent can ask for a higher or lower level as the work changes.*

## What it is

Reasoning models have an effort dial. Low is fast and cheap; high thinks longer before it answers. Most tasks need
both: many small steps, and a few moments where a wrong answer costs more than the extra tokens.

With **agent-aware effort**, a FreeHand session runs at effort `auto`. Every call starts at the session's base
level — `medium`, the lowest level the model offers at or above the auto floor — and the agent can move it for the
rest of the current user request:

```
freehand effort high     # the next calls think harder
freehand effort low      # a routine stretch below the starting level
freehand effort auto     # back to the starting level
```

Any offered level is accepted, lower ones included: the agent decides what the work is worth. `auto` returns to
the base, and a new user message resets to `auto` as well. The status line the harness adds after every turn says
which effort that call used:

```
[harness] turn 1 | ... | effort auto (high, new request) | ...
[harness] turn 2 | ... | effort auto (high, after failures) | ...
[harness] turn 3 | ... | effort auto (high, requested) | ...
[harness] turn 5 | ... | effort auto (low, requested) | ...
[harness] turn 7 | ... | effort auto (medium) | ...
```

If the agent doesn't raise it by itself, the harness does: the first call after a substantial user message opens one
level up, a failed command puts the next call one level up, and a clean turn brings it back. The full rules are in
[docs/TECHNICAL.md](docs/TECHNICAL.md).

Agent-aware effort lives in the [FreeHand fork](https://github.com/santera-pixel/FreeHand/blob/main/docs/fork.md).
This add-on puts a small command around it, `fh-effort`, and a demo you can run in a few seconds.

## What you get

`fh-effort` — every verb takes `--session DIR` (default: `$FREEHAND_SESSION`, which is set inside the agent's shell):

- `fh-effort` — the mode, the starting level, the offered levels, and any pending request.
- `fh-effort high` — ask for any offered level on the next calls (`low`, `medium`, `high`, `xhigh`, `max`); a level
  below the starting level is allowed and holds for the rest of the user request.
- `fh-effort auto` — go back to the session's starting level (`medium` by default).
- `fh-effort report` — model calls, input, cached, output and reasoning tokens, and cost per effort level.
- `fh-effort doctor` — check that this session is `auto` and its runtime reads effort requests.

Plus:

- an add-on card in the model's capability list, so it knows `fh-effort` exists;
- `examples/demo.py` — a real runtime session with a scripted model and no API key: the request opens at high, a
  failed check keeps it at high, the model asks for high and fixes the bug, asks for low for the routine re-check,
  then returns to auto;
- [docs/TECHNICAL.md](docs/TECHNICAL.md) — the `effort.request` protocol, config keys, exit codes, report columns.

## Install

1. FreeHand with agent-aware effort — the fork
   ([what the fork changes and why](https://github.com/santera-pixel/FreeHand/blob/main/docs/fork.md)):

   ```powershell
   irm https://raw.githubusercontent.com/santera-pixel/FreeHand/main/install.ps1 | iex
   ```

   `freehand update` keeps it current. Start a session with the effort selector on **Auto**.

2. This add-on:

   ```
   freehand addons install https://github.com/santera-pixel/agent-effort-freehand-addon
   ```

`fh-effort` is then on your PATH (`~/.freehand/bin`). Inside a session, `fh-effort doctor` tells you whether
everything is wired up.

## Run the example

```
python examples/demo.py          # needs a Python that can import freehand, the one `freehand` runs on
python examples/demo.py --clean  # remove the temp session afterwards
```

It starts a local scripted chat endpoint, builds a temp session from your installed FreeHand runtime, and prints
each model call with the effort it ran at, the status line after it, and the `fh-effort report` table. No network and
no API key are used.

## Technical details

[docs/TECHNICAL.md](docs/TECHNICAL.md).

## License

MIT — see [LICENSE](LICENSE).
