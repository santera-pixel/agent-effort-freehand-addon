"""Tests for fh_effort.py: contributed effort requests and the read-only views around them."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fh_effort  # noqa: E402

AUTO_CFG = {"reasoning_effort": "auto", "effort_auto_base": "low",
            "effort_auto_levels": ["low", "medium", "high", "xhigh", "max"]}


def session(tmp_path: Path, **cfg) -> Path:
    home = tmp_path / "session"
    home.mkdir()
    (home / "config.json").write_text(json.dumps(cfg or AUTO_CFG), encoding="utf-8")
    return home


def test_status_auto_prints_mode_base_and_offered(tmp_path, capsys):
    home = session(tmp_path, **AUTO_CFG)
    assert fh_effort.main(["--session", str(home)]) == 0
    out = capsys.readouterr().out
    assert "reasoning effort: auto" in out
    assert "starts at: medium" in out          # the stored low base is lifted to the auto floor
    assert "offered: low, medium, high, xhigh, max" in out


def test_status_auto_shows_pending_request(tmp_path, capsys):
    home = session(tmp_path, **AUTO_CFG)
    (home / "effort.request").write_text("high", encoding="utf-8")
    assert fh_effort.main(["--session", str(home)]) == 0
    assert "pending request: high" in capsys.readouterr().out


def test_status_fixed_level_keeps_the_level(tmp_path, capsys):
    home = session(tmp_path, reasoning_effort="high")
    assert fh_effort.main(["--session", str(home)]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "reasoning effort: high"
    assert "fixed for this session" in out


def test_level_writes_effort_request(tmp_path, capsys):
    home = session(tmp_path, **AUTO_CFG)
    assert fh_effort.main(["high", "--session", str(home)]) == 0
    assert (home / "effort.request").read_text(encoding="utf-8") == "high"
    assert capsys.readouterr().out.strip() == "reasoning effort: high for the next calls"


def test_auto_returns_to_the_configured_base(tmp_path, capsys):
    cfg = dict(AUTO_CFG, effort_auto_base="medium")
    home = session(tmp_path, **cfg)
    assert fh_effort.main(["auto", "--session", str(home)]) == 0
    assert (home / "effort.request").read_text(encoding="utf-8") == "auto"
    assert capsys.readouterr().out.strip() == "reasoning effort: auto for the next calls (back to medium)"


def test_fixed_session_refuses_the_request(tmp_path, capsys):
    home = session(tmp_path, reasoning_effort="high")
    assert fh_effort.main(["medium", "--session", str(home)]) == 1
    assert not (home / "effort.request").exists()
    assert "not auto" in capsys.readouterr().err


def test_unknown_level_lists_the_choices(tmp_path, capsys):
    home = session(tmp_path, **AUTO_CFG)
    assert fh_effort.main(["turbo", "--session", str(home)]) == 2
    assert not (home / "effort.request").exists()
    err = capsys.readouterr().err
    assert "'turbo' is not a reasoning effort this session offers" in err
    assert "low, medium, high, xhigh, max, auto" in err


def test_level_below_the_starting_level_is_accepted(tmp_path, capsys):
    home = session(tmp_path, **AUTO_CFG)
    assert fh_effort.main(["low", "--session", str(home)]) == 0
    assert (home / "effort.request").read_text(encoding="utf-8") == "low"
    assert capsys.readouterr().out.strip() == "reasoning effort: low for the next calls"


def test_stored_base_above_the_floor_is_kept(tmp_path, capsys):
    cfg = dict(AUTO_CFG, effort_auto_base="high")
    home = session(tmp_path, **cfg)
    assert fh_effort.main(["--session", str(home)]) == 0
    out = capsys.readouterr().out
    assert "starts at: high" in out
    assert "offered: low, medium, high, xhigh, max" in out
    assert fh_effort.main(["medium", "--session", str(home)]) == 0
    assert (home / "effort.request").read_text(encoding="utf-8") == "medium"


def test_a_lowered_floor_brings_low_back(tmp_path, capsys):
    cfg = dict(AUTO_CFG, effort_auto_floor="low")
    home = session(tmp_path, **cfg)
    assert fh_effort.main(["--session", str(home)]) == 0
    out = capsys.readouterr().out
    assert "starts at: low" in out
    assert "offered: low, medium, high, xhigh, max" in out
    assert fh_effort.main(["low", "--session", str(home)]) == 0
    assert (home / "effort.request").read_text(encoding="utf-8") == "low"


def test_base_falls_back_to_the_highest_level_the_model_takes(tmp_path, capsys):
    home = session(tmp_path, reasoning_effort="auto", effort_auto_levels=["low"])
    assert fh_effort.main(["--session", str(home)]) == 0
    out = capsys.readouterr().out
    assert "starts at: low" in out
    assert "offered: low" in out


def test_session_comes_from_the_environment(tmp_path, monkeypatch, capsys):
    home = session(tmp_path, **AUTO_CFG)
    monkeypatch.setenv("FREEHAND_SESSION", str(home))
    assert fh_effort.main([]) == 0
    assert "reasoning effort: auto" in capsys.readouterr().out


def test_no_session_is_an_error(monkeypatch, capsys):
    monkeypatch.delenv("FREEHAND_SESSION", raising=False)
    assert fh_effort.main([]) == 2
    assert "no session here" in capsys.readouterr().err


def test_missing_session_directory_is_an_error(tmp_path, capsys):
    assert fh_effort.main(["--session", str(tmp_path / "nope")]) == 2
    assert "does not exist" in capsys.readouterr().err


def test_extra_words_print_usage(tmp_path, capsys):
    home = session(tmp_path, **AUTO_CFG)
    assert fh_effort.main(["--session", str(home), "bogus", "extra"]) == 2
    assert "usage: fh-effort" in capsys.readouterr().err


def call(effort, inp=1000, cached=800, out=30, reasoning=10, cost=0.001, purpose=None):
    rec = {"kind": "model_call", "effort": effort, "input_tokens": inp, "cached_tokens": cached,
           "output_tokens": out, "reasoning_tokens": reasoning, "cost_usd": cost}
    if purpose:
        rec["purpose"] = purpose
    return rec


def write_journal(home: Path, records: list[dict]) -> None:
    (home / "log").mkdir(parents=True, exist_ok=True)
    (home / "log" / "journal.jsonl").write_text(chr(10).join(json.dumps(r) for r in records) + chr(10),
                                                encoding="utf-8")


def test_report_totals_calls_tokens_and_cost_per_level(tmp_path, capsys):
    home = session(tmp_path, **AUTO_CFG)
    write_journal(home, [
        {"kind": "user", "text": "hi"},
        call("low", inp=2000, cached=1500, out=20, reasoning=10, cost=0.002),
        call("high", inp=1000, cached=500, out=40, reasoning=90, cost=0.004),
        call("low", inp=1000, cached=500, out=10, reasoning=5, cost=0.001),
        call("max", inp=900, cached=0, out=10, reasoning=99, cost=0.5, purpose="compaction"),
        {"kind": "assistant", "text": "done"},
    ])
    assert fh_effort.main(["report", "--session", str(home)]) == 0
    out = capsys.readouterr().out
    low = next(line for line in out.splitlines() if line.startswith("low "))
    high = next(line for line in out.splitlines() if line.startswith("high "))
    total = next(line for line in out.splitlines() if line.startswith("total "))
    assert low.split() == ["low", "2", "3000", "2000", "30", "15", "$0.0030"]
    assert high.split() == ["high", "1", "1000", "500", "40", "90", "$0.0040"]
    assert total.split() == ["total", "3", "4000", "2500", "70", "105", "$0.0070"]
    assert "max" not in out


def test_report_without_calls_says_so(tmp_path, capsys):
    home = session(tmp_path, **AUTO_CFG)
    assert fh_effort.main(["report", "--session", str(home)]) == 0
    assert "no model calls" in capsys.readouterr().out


def test_doctor_reports_the_session(tmp_path, capsys):
    home = session(tmp_path, **AUTO_CFG)
    code = fh_effort.main(["doctor", "--session", str(home)])
    out = capsys.readouterr().out
    assert "mode: auto (starts at medium)" in out
    assert "offered: low, medium, high, xhigh, max" in out
    assert "session directory writable: yes" in out
    assert code in (0, 1)


def test_doctor_on_a_fixed_session_is_not_ready(tmp_path, capsys):
    home = session(tmp_path, reasoning_effort="low")
    assert fh_effort.main(["doctor", "--session", str(home)]) == 1
    assert "fixed effort" in capsys.readouterr().out
