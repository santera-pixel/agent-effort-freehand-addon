#!/usr/bin/env python3
"""Render docs/images/terminal.png from a live run of examples/demo.py.

    python tools/make_screenshot.py

Needs Pillow and a monospace font (Consolas on Windows, DejaVu Sans Mono elsewhere). The demo itself runs with the
first Python that can import freehand (set FREEHAND_PYTHON to pick one).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "images" / "terminal.png"
COLS = 98
FONT_SIZE = 15
LINE_H = 22
PAD = 26
BAR_H = 38
SCALE = 2

BG = (13, 17, 23)
BAR = (22, 27, 34)
FG = (201, 209, 217)
BRIGHT = (240, 246, 252)
DIM = (110, 118, 129)
GREEN = (126, 231, 135)
RED = (255, 123, 114)
BLUE = (121, 176, 255)
AMBER = (230, 180, 80)
ORANGE = (255, 150, 100)


def mono_font(size: int):
    for name in ("consola.ttf", "DejaVuSansMono.ttf", "Menlo.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    for path in ("C:/Windows/Fonts/consola.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                 "/System/Library/Fonts/Menlo.ttc"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default()


def demo_python() -> str:
    for exe in (os.environ.get("FREEHAND_PYTHON"), shutil.which("python"), sys.executable):
        if exe and subprocess.run([exe, "-c", "import freehand"], capture_output=True).returncode == 0:
            return exe
    raise SystemExit("no Python with FreeHand installed found; set FREEHAND_PYTHON to one")


def run_demo() -> list[str]:
    proc = subprocess.run([demo_python(), str(ROOT / "examples" / "demo.py"), "--clean"],
                          capture_output=True, text=True, encoding="utf-8", cwd=str(ROOT))
    if proc.returncode != 0:
        sys.stderr.write(proc.stdout + proc.stderr)
        raise SystemExit("demo failed with exit code " + str(proc.returncode))
    return proc.stdout.splitlines()


def wrap(line: str, cols: int) -> list[str]:
    if len(line) <= cols:
        return [line]
    indent = len(line) - len(line.lstrip())
    cont = " " * (indent + 4)
    out: list[str] = []
    cur, prefix = line, ""
    while len(prefix + cur) > cols:
        cut = cur.rfind(" ", 0, cols - len(prefix))
        if cut <= 0:
            cut = cols - len(prefix)
        out.append(prefix + cur[:cut].rstrip())
        cur = cur[cut:].lstrip()
        prefix = cont
    out.append(prefix + cur)
    return out


def segments(line: str) -> list[tuple[str, tuple[int, int, int]]]:
    """One output line as (text, colour) pieces."""
    stripped = line.strip()
    if stripped.startswith("FreeHand agent-effort demo"):
        return [(line, BRIGHT)]
    if "[harness]" in line:
        return [(line, BLUE)]
    if "-> exit " in line:
        i = line.index("-> exit ")
        code = line[i + 8:i + 9]
        return [(line[:i], FG), (line[i:], GREEN if code == "0" else RED)]
    if stripped.startswith("call "):
        j = line.find("effort ")
        k = j + len("effort ")
        while k < len(line) and line[k] != " ":
            k += 1
        level = line[j + 7:k]
        lc = {"low": DIM, "medium": AMBER, "high": ORANGE}.get(level, FG)
        return [(line[:j], DIM), (line[j:k], lc), (line[k:], FG)]
    if stripped.startswith(("effort ", "total ")):
        return [(line, BRIGHT)]
    if stripped.startswith("fh-effort report"):
        return [(line, GREEN)]
    if stripped.startswith("session kept at") or stripped.startswith("(a synthetic"):
        return [(line, DIM)]
    return [(line, FG)]


def main() -> int:
    lines = run_demo()
    wrapped: list[str] = []
    for raw in lines:
        wrapped.extend(wrap(raw, COLS))
    while wrapped and not wrapped[-1].strip():
        wrapped.pop()
    font = mono_font(FONT_SIZE * SCALE)
    small = mono_font(13 * SCALE)
    char_w = int(font.getlength("M"))
    width = COLS * char_w + 2 * PAD * SCALE
    line_h = LINE_H * SCALE
    height = (BAR_H + PAD) * SCALE + line_h * len(wrapped) + PAD * SCALE
    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, BAR_H * SCALE], fill=BAR)
    for i, colour in enumerate((RED, AMBER, GREEN)):
        cx = (PAD + i * 22) * SCALE
        cy = (BAR_H // 2) * SCALE
        r = 6 * SCALE
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=colour)
    d.text((int(width / 2 - font.getlength("FreeHand agent-effort  -  examples/demo.py") / 2), 9 * SCALE),
           "FreeHand agent-effort  -  examples/demo.py", font=small, fill=DIM)
    y = (BAR_H + PAD) * SCALE
    for line in wrapped:
        x = PAD * SCALE
        if not line.strip():
            y += line_h * 0.55
            continue
        for text, colour in segments(line):
            d.text((x, y), text, font=font, fill=colour)
            x += int(font.getlength(text))
        y += line_h
    img = img.resize((width // SCALE, height // SCALE), Image.LANCZOS)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT)
    print("wrote " + str(OUT) + "  " + str(img.size[0]) + "x" + str(img.size[1]) + " from " + str(len(lines)) + " lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
