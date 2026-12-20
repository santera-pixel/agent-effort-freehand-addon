# Agent Effort — FreeHand add-on

![A scripted FreeHand session at reasoning effort auto: it starts at low, the harness raises it to medium after two failed checks, the model runs "freehand effort high", fixes the bug and runs "freehand effort auto"](docs/images/terminal.png)

*A FreeHand session starts at the lowest reasoning effort and moves up only while the work is hard.*

## What it is

Reasoning models have an effort dial. Low is fast and cheap; high thinks longer before it answers. Most tasks need
both: many small steps, and a few moments where a wrong answer costs more than the extra tokens.

With **agent-aware effort**, a FreeHand session runs at effort `auto` and starts at the lowest level the model takes.
The agent can raise its own effort for design, for finding the cause of a confusing failure, or for a fix that should
have worked:

```
freehand effort high     # the next calls think harder
freehand effort auto     # back to the starting level
```

The status line the harness adds after every turn says which effort that call used:

```
[harness] turn 3 | ... | effort auto (medium, after failures) | ...
[harness] turn 4 | ... | effort auto (high, requested) | ...
```

If the agent doesn't raise it by itself, the harness does after repeated failing commands, and drops back when the
work is clean again.

Agent-aware effort lives in the [FreeHand fork](https://github.com/santera-pixel/FreeHand/blob/main/docs/fork.md).
This add-on puts a small command around it, `fh-effort`, and a demo you can run in a few seconds.

## What you get

`fh-effort` — every verb takes `--session DIR` (default: `$FREEHAND_SESSION`, which is set inside the agent's shell):

- `fh-effort` — the mode, the starting level, the offered levels, and any pending request.
- `fh-effort high` — ask for a level on the next calls (`low`, `medium`, `high`, `xhigh`, `max`).
- `fh-effort auto` — go back to the session's starting level.
- `fh-effort report` — model calls, input, cached, output and reasoning tokens, and cost per effort level.
- `fh-effort doctor` — check that this session is `auto` and its runtime reads effort requests.

Plus:

- an add-on card in the model's capability list, so it knows `fh-effort` exists;
- `examples/demo.py` — a real runtime session with a scripted model and no API key: a failing check, a quick fix
  that fails again, the harness escalates to medium, the model raises to high, fixes the bug and goes back to low;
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
