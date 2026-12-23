#!/usr/bin/env python3
"""Runnable example for agent-aware reasoning effort.

Runs a real FreeHand runtime against a tiny project with a failing check, with a scripted stand-in for the model
(no API key, no network). The session is at effort auto with its starting level at medium (a stored `low` base is
lifted to the floor). The script plays a model that gets one rung above the base for the first call of a
multi-line request, keeps failing while the harness holds it at high, asks for high explicitly with
`fh-effort high` before the real fix, asks for `low` (below the starting level, allowed) for the routine re-check,
and goes back to medium with `fh-effort auto`.

Needs FreeHand installed with the agent-aware effort runtime (the fork). Run it with FreeHand's Python:

    python examples/demo.py           # prints the session; artifacts stay in a temp directory
    python examples/demo.py --clean   # remove the temp session when done
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TASK = (
    "check.py fails on the 1999-cent invoice: with_tax(1999, 0.07) should be 2139 but comes out 2138.\n"
    "Find the cause in invoices.py and fix it so every case in check.py passes.\n"
    "Reply with one line saying what was wrong; leave the rest of the module as it is."
)
LEVELS = ["low", "medium", "high", "xhigh", "max"]
EFFORT = "fh-effort" if shutil.which("fh-effort") else "freehand effort"
Q = chr(34)
WRONG_FIX = ("python -c " + Q + "import pathlib; p = pathlib.Path('invoices.py'); p.write_text(p.read_text()"
             ".replace('cents + int(cents * rate)', 'int(cents * (1 + rate))'))" + Q)
FIX = ("python -c " + Q + "import pathlib; p = pathlib.Path('invoices.py'); p.write_text(p.read_text()"
       ".replace('int(cents * (1 + rate))', 'round(cents * (1 + rate))'))" + Q)

# What the scripted model does on each call. One command per call on purpose: commands in one batch run at the
# same time, and this script needs the edit to finish before the check runs.
SCRIPT = [
    {"tools": ["python check.py"]},
    {"tools": [WRONG_FIX + " && python check.py"]},
    {"tools": [EFFORT + " high && " + FIX + " && python check.py"]},
    {"tools": [EFFORT + " low"]},
    {"tools": ["python check.py"]},
    {"tools": [EFFORT + " auto"]},
    {"reply": "Fixed with_tax: int() cut the tax down to the cent, so 1999 cents at 7% came out one cent low. "
              "It rounds to the nearest cent now, check.py passes, and the session is back at its starting effort."},
]
REASONING_TOKENS = {"none": 0, "low": 12, "medium": 45, "high": 110, "xhigh": 200, "max": 320}

INVOICES = '''"""Invoice totals for the demo project."""


def with_tax(cents, rate):
    """Cents for an invoice of `cents` with tax at `rate` (0.07 = 7%)."""
    return cents + int(cents * rate)
'''

CHECK = '''"""Checks for invoices.py: one line per case, exit code 1 when any case fails."""
from invoices import with_tax

CASES = [((1000, 0.07), 1070), ((1999, 0.07), 2139), ((4250, 0.08), 4590)]


def main():
    failures = 0
    for (cents, rate), expected in CASES:
        got = with_tax(cents, rate)
        if got == expected:
            print(f"PASS with_tax({cents}, {rate}) = {got}")
        else:
            failures += 1
            print(f"FAIL with_tax({cents}, {rate}): expected {expected}, got {got}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


class ScriptedChat:
    """A tiny OpenAI-compatible chat-completions endpoint that replays SCRIPT, with usage that follows the effort
    level the runtime asked for (so `fh-effort report` has something to total)."""

    def __init__(self):
        self.requests: list[dict] = []
        srv = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
                srv.requests.append(body)
                k = len(srv.requests) - 1
                entry = SCRIPT[k] if k < len(SCRIPT) else {"reply": "script exhausted"}
                srv._stream(self, body, k, entry)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:" + str(self.httpd.server_address[1])
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def _stream(self, handler, body, k, entry):
        chunks = []
        calls = entry.get("tools") or []
        text = entry.get("reply") or ""
        if text:
            chunks.append({"choices": [{"index": 0, "delta": {"role": "assistant", "content": text}}]})
        for n, command in enumerate(calls):
            raw = json.dumps({"command": command})
            chunks.append({"choices": [{"index": 0, "delta": {"tool_calls": [
                {"index": n, "id": "call_" + str(k) + "_" + str(n), "type": "function",
                 "function": {"name": "bash", "arguments": raw[:5]}}]}}]})
            chunks.append({"choices": [{"index": 0, "delta": {"tool_calls": [
                {"index": n, "function": {"arguments": raw[5:]}}]}}]})
        chunks.append({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls" if calls else "stop"}]})
        eff = str(body.get("reasoning_effort") or "low")
        reasoning = REASONING_TOKENS.get(eff, 12)
        usage = {"prompt_tokens": 1200 + 220 * k, "completion_tokens": reasoning + 8 + len(text) // 4,
                 "prompt_tokens_details": {"cached_tokens": 900 + 180 * k},
                 "completion_tokens_details": {"reasoning_tokens": reasoning}}
        chunks.append({"choices": [], "usage": usage, "model": body.get("model") or "gpt-5-demo"})
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream")
        handler.end_headers()
        nl2 = chr(10) * 2
        for chunk in chunks:
            handler.wfile.write(("data: " + json.dumps(chunk) + nl2).encode())
        handler.wfile.write(("data: [DONE]" + nl2).encode())
        handler.wfile.flush()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def build_session(root: Path, api_base: str) -> tuple[Path, Path]:
    import freehand
    pkg = Path(freehand.__file__).resolve().parent
    session, work = root / "session", root / "work"
    work.mkdir(parents=True)
    shutil.copytree(pkg / "runtime", session / "src", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(pkg / "prompt.md", session / "prompt.md")
    (session / "task.md").write_text(TASK + chr(10), encoding="utf-8")
    (work / "invoices.py").write_text(INVOICES, encoding="utf-8")
    (work / "check.py").write_text(CHECK, encoding="utf-8")
    cfg = {
        "api_base": api_base, "provider": "openai-chat", "model": "gpt-5-demo",
        "workdir": str(work), "bash_timeout_s": 60, "api_key_env": None,
        "reasoning_effort": "auto", "effort_auto_base": "low", "effort_auto_levels": LEVELS,
        "pricing_per_token": {"input": 3e-6, "cached_input": 3e-7, "output": 15e-6},
    }
    (session / "config.json").write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    return session, work


def run(session: Path, work: Path) -> tuple[str, str]:
    os.environ["FREEHAND_SESSION"] = str(session)
    spec = importlib.util.spec_from_file_location("fh_effort_demo_runtime", session / "src" / "agent.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    agent = mod.Agent(session)
    agent.log_to_stderr = False
    agent.start()
    agent.credentials = lambda force_refresh=False: ("demo-key", "api_key")
    return agent.submit(TASK)


def journal(session: Path) -> list[dict]:
    path = session / "log" / "journal.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def status_notes(session: Path) -> list[str]:
    """The effort fragment of each `[harness] turn ...` status line in the session transcript, in order."""
    data = json.loads((session / "transcript.json").read_text(encoding="utf-8"))
    out: list[str] = []

    def walk(node):
        if isinstance(node, str):
            if node.startswith("[harness] turn ") and " | effort " in node:
                out.append("effort " + node.split(" | effort ", 1)[1].split(" | ", 1)[0])
        elif isinstance(node, list):
            for x in node:
                walk(x)
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)

    walk(data.get("items"))
    return out


def pretty(command: str) -> str:
    command = command.replace(WRONG_FIX, "edit invoices.py (quick fix)")
    return command.replace(FIX, "edit invoices.py (round to the nearest cent)")


def story(session: Path) -> list[list[str]]:
    """One block per model call, from the session journal: the effort it ran at, what it did, and the status line
    the runtime appended to the transcript after that call."""
    calls: list[dict] = []
    for rec in journal(session):
        kind = rec.get("kind")
        if kind == "model_call" and not rec.get("purpose"):
            calls.append({"effort": str(rec.get("effort") or "-"), "lines": []})
        elif not calls:
            continue
        elif kind == "tool_call":
            args = json.loads(rec.get("args") or "{}")
            calls[-1]["lines"].append("bash: " + pretty(str(args.get("command") or "")))
        elif kind == "tool_result":
            if calls[-1]["lines"]:
                calls[-1]["lines"][-1] += "  -> exit " + str(rec.get("exit_code"))
        elif kind == "assistant" and rec.get("text"):
            calls[-1]["lines"].append("reply: " + str(rec["text"]))
    notes = status_notes(session)
    width = max([len("effort " + c["effort"]) for c in calls] + [12]) + 4
    blocks: list[list[str]] = []
    for i, c in enumerate(calls):
        head = ("call " + str(i + 1)).ljust(7) + ("effort " + c["effort"]).ljust(width)
        body = c["lines"] or ["-"]
        lines = [head + body[0]] + [" " * len(head) + extra for extra in body[1:]]
        if i < len(notes):
            lines.append(" " * len(head) + "[harness] status line: " + notes[i])
        blocks.append(lines)
    return blocks


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    clean = "--clean" in args
    try:
        import freehand  # noqa: F401
    except ImportError:
        print("demo: FreeHand is not importable here; run this with the Python that runs `freehand`.", file=sys.stderr)
        return 2
    root = Path(tempfile.mkdtemp(prefix="fh-effort-demo-"))
    srv = ScriptedChat()
    try:
        session, work = build_session(root, srv.url)
        status, reply = run(session, work)
    finally:
        srv.close()
    print("FreeHand agent-effort demo  (scripted model, synthetic project, no API key)")
    print()
    print("config: reasoning_effort = auto, starts at medium, offered low / medium / high / xhigh / max "
          "(a stored base of low is lifted to medium)")
    print("task:   " + TASK + "   (a synthetic project in a temp directory)")
    print()
    for block in story(session):
        for line in block:
            print("  " + line)
    print()
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import fh_effort
    print("fh-effort report  (from log/journal.jsonl):")
    fh_effort.cmd_report(session, {"effort_auto_levels": LEVELS})
    print()
    print("session kept at: " + str(session) + ("  (removed with --clean)" if clean else ""))
    if clean:
        shutil.rmtree(root, ignore_errors=True)
    return 0 if status == "replied" else 1


if __name__ == "__main__":
    sys.exit(main())
