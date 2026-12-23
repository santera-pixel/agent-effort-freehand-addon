#!/usr/bin/env python3
"""fh-effort: show or change the reasoning effort of a FreeHand session.

    fh-effort                 mode, starting level, offered levels, any pending request
    fh-effort LEVEL           ask for LEVEL on the next calls (any offered level, lower ones included)
    fh-effort auto            go back to the session's starting level
    fh-effort report          model calls, tokens and cost per effort level
    fh-effort doctor          check that this session can take an effort request

Every verb takes --session DIR (default: $FREEHAND_SESSION). LEVEL and auto write the effort.request file in the
session directory; FreeHand's runtime reads it before its next model call and deletes it.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

AUTO = "auto"
FLOOR = "medium"                        # auto never starts below this; `effort_auto_floor` in the config lowers it
LEVELS = ("none", "low", "medium", "high", "xhigh", "max")
USAGE = "usage: fh-effort [status | LEVEL | auto | report | doctor] [--session DIR]"


def offered_levels(cfg: dict) -> list[str]:
    """The levels this session takes, without `auto`. The runtime stores them in config.json as effort_auto_levels."""
    raw = cfg.get("effort_auto_levels")
    levels = [str(x) for x in raw] if isinstance(raw, list) else []
    if not levels:
        try:
            from freehand import session  # a FreeHand with agent-aware effort
            levels = [x for x in session.effort_offered(cfg) if x != AUTO]
        except Exception:  # noqa: BLE001 - an older FreeHand has no session.effort_offered
            levels = []
    if not levels:
        try:
            from freehand.runtime import modelmetadata
            levels = list(modelmetadata.DEFAULT_EFFORTS)
        except Exception:  # noqa: BLE001
            levels = []
    return [x for x in levels if x != AUTO and x != "none"]


def floor_level(cfg: dict) -> str:
    """The lowest level auto may use: `effort_auto_floor` when the session sets a valid one, else medium."""
    floor = str(cfg.get("effort_auto_floor") or FLOOR).strip().lower()
    return floor if floor in LEVELS and floor != "none" else FLOOR


def base_level(cfg: dict, levels: list[str]) -> str:
    """The level auto starts at, as `freehand.runtime.agent.effort_base` resolves it: `effort_auto_base` when it is
    at or above the auto floor, else the lowest offered level at or above the floor, else the highest offered level.
    A session that stored the old `low` base starts at the floor instead."""
    floor = floor_level(cfg)
    at = LEVELS.index(floor)
    stored = str(cfg.get("effort_auto_base") or "").strip().lower()
    if stored in LEVELS and stored != "none" and LEVELS.index(stored) >= at:
        return stored
    above = [x for x in levels if x in LEVELS and LEVELS.index(x) >= at]
    if above:
        return above[0]
    return levels[-1] if levels else floor


def mode_of(cfg: dict) -> str:
    return str(cfg.get("reasoning_effort") or "").strip().lower()


def load_cfg(home: Path) -> dict:
    try:
        data = json.loads((home / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def pending(home: Path) -> str:
    try:
        return (home / "effort.request").read_text(encoding="utf-8").strip().lower()
    except OSError:
        return ""


def cmd_status(home: Path, cfg: dict) -> int:
    mode = mode_of(cfg) or "unset"
    if mode != AUTO:
        print(f"reasoning effort: {mode}")
        if mode != "unset":
            print("  fixed for this session: the agent cannot raise or lower it (pick Auto in the effort selector)")
        return 0
    levels = offered_levels(cfg)
    base = base_level(cfg, levels)
    print("reasoning effort: auto")
    print(f"  starts at: {base or 'unknown'}")
    print(f"  offered: {', '.join(levels) if levels else 'unknown'}")
    asked = pending(home)
    if asked:
        print(f"  pending request: {asked} (read before the next model call)")
    return 0


def cmd_ask(home: Path, cfg: dict, level: str) -> int:
    mode = mode_of(cfg)
    if mode != AUTO:
        print(f"fh-effort: this session's reasoning effort is {mode or 'unset'}, not auto; pick Auto in the effort "
              "selector to let the agent raise it.", file=sys.stderr)
        return 1
    levels = offered_levels(cfg)
    if level != AUTO and level not in levels:
        choices = ", ".join([*levels, AUTO]) if levels else AUTO
        print(f"fh-effort: {level!r} is not a reasoning effort this session offers; use {choices}.", file=sys.stderr)
        return 2
    target = home / "effort.request"
    try:
        target.write_text(level, encoding="utf-8")
    except OSError as exc:
        print(f"fh-effort: cannot write {target}: {exc}", file=sys.stderr)
        return 2
    base = base_level(cfg, levels)
    print(f"reasoning effort: {level} for the next calls" + (f" (back to {base})" if level == AUTO and base else ""))
    return 0


def journal_calls(home: Path) -> list[dict]:
    """One record per model call in this session's journal (compaction calls are left out)."""
    out: list[dict] = []
    try:
        with open(home / "log" / "journal.jsonl", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get("kind") == "model_call" and not rec.get("purpose"):
                    out.append(rec)
    except OSError:
        pass
    return out


def _n(rec: dict, key: str) -> int:
    try:
        return int(rec.get(key) or 0)
    except (TypeError, ValueError):
        return 0


def report_rows(home: Path, levels: list[str] | None = None) -> list[dict]:
    """Totals per effort level: calls, input, cached, output and reasoning tokens, cost."""
    order = [*[x for x in (levels or [])], "fixed"]
    by: dict[str, dict] = {}
    for rec in journal_calls(home):
        label = str(rec.get("effort") or "fixed")
        row = by.setdefault(label, {"effort": label, "calls": 0, "input": 0, "cached": 0, "output": 0,
                                    "reasoning": 0, "cost": 0.0})
        row["calls"] += 1
        row["input"] += _n(rec, "input_tokens")
        row["cached"] += _n(rec, "cached_tokens")
        row["output"] += _n(rec, "output_tokens")
        row["reasoning"] += _n(rec, "reasoning_tokens")
        row["cost"] += float(rec.get("cost_usd") or 0.0)
    rank = {name: i for i, name in enumerate(order)}
    return sorted(by.values(), key=lambda r: (rank.get(r["effort"], len(order)), r["effort"]))


def _row(label: str, calls: int, inp: int, cached: int, out: int, reasoning: int, cost: float) -> str:
    cells = [label.ljust(8), str(calls).rjust(5), str(inp).rjust(8), str(cached).rjust(8),
             str(out).rjust(7), str(reasoning).rjust(9), ("$" + format(cost, ".4f")).rjust(10)]
    return " ".join(cells)


def cmd_report(home: Path, cfg: dict) -> int:
    rows = report_rows(home, offered_levels(cfg))
    if not rows:
        print(f"fh-effort: no model calls in {home / 'log' / 'journal.jsonl'} yet.")
        return 0
    print(" ".join(["effort".ljust(8), "calls".rjust(5), "in".rjust(8), "cached".rjust(8), "out".rjust(7),
                    "reasoning".rjust(9), "cost".rjust(10)]))
    for r in rows:
        print(_row(r["effort"], r["calls"], r["input"], r["cached"], r["output"], r["reasoning"], r["cost"]))
    print(_row("total", sum(r["calls"] for r in rows), sum(r["input"] for r in rows), sum(r["cached"] for r in rows),
               sum(r["output"] for r in rows), sum(r["reasoning"] for r in rows), sum(r["cost"] for r in rows)))
    return 0


def cmd_doctor(home: Path, cfg: dict) -> int:
    mode = mode_of(cfg) or "unset"
    levels = offered_levels(cfg)
    print(f"session: {home}")
    print(f"mode: {mode}" + (f" (starts at {base_level(cfg, levels) or 'unknown'})" if mode == AUTO else ""))
    print(f"offered: {', '.join(levels) if levels else 'unknown'}")
    ok = True
    if mode != AUTO:
        print("fixed effort: effort requests are refused (exit 1); pick Auto in the effort selector")
        ok = False
    try:
        from freehand.runtime import agent as runtime_agent
        aware = getattr(runtime_agent, "AUTO_EFFORT", None) == AUTO and hasattr(runtime_agent.Agent, "resolve_effort")
    except Exception:  # noqa: BLE001
        aware = False
    print("runtime reads effort.request: " + ("yes" if aware else "no (this FreeHand has no agent-aware effort)"))
    ok = ok and aware
    try:
        probe = home / "effort.request.doctor"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
        print("session directory writable: yes")
    except OSError as exc:
        print(f"session directory writable: no ({exc})")
        ok = False
    print("OK" if ok else "NOT READY: fh-effort can still report, but a LEVEL request will be refused")
    return 0 if ok else 1


def parse(argv: list[str]) -> tuple[list[str], str | None, str | None]:
    words: list[str] = []
    session: str | None = None
    error: str | None = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--session":
            if i + 1 >= len(argv):
                error = "--session needs a directory"
                break
            session = argv[i + 1]
            i += 2
            continue
        if a.startswith("--session="):
            session = a.split("=", 1)[1]
            i += 1
            continue
        words.append(a)
        i += 1
    return words, session, error


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if any(a in ("-h", "--help", "help") for a in args):
        print(__doc__.strip())
        return 0
    words, session, error = parse(args)
    if error:
        print(f"fh-effort: {error}", file=sys.stderr)
        return 2
    env_home = os.environ.get("FREEHAND_SESSION")
    home = Path(session) if session else (Path(env_home) if env_home else None)
    if home is None:
        print("fh-effort: no session here; run it from the agent's bash tool or pass --session DIR.", file=sys.stderr)
        return 2
    if not home.is_dir():
        print(f"fh-effort: session directory {home} does not exist.", file=sys.stderr)
        return 2
    cfg = load_cfg(home)
    if not words or (len(words) == 1 and words[0].lower() == "status"):
        return cmd_status(home, cfg)
    if len(words) == 1 and words[0].lower() == "report":
        return cmd_report(home, cfg)
    if len(words) == 1 and words[0].lower() == "doctor":
        return cmd_doctor(home, cfg)
    if len(words) == 1:
        return cmd_ask(home, cfg, words[0].lower())
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
