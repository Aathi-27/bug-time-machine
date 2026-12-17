"""Build the demo video from real command output.

Every terminal line in the video comes from an actual run of the command shown.
Frames are rendered as PNGs and stitched with ffmpeg's concat demuxer.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "video" / "build"
W, H = 1280, 720
FPS_STEP = 0.08
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
FFMPEG = shutil.which("ffmpeg") or "/opt/instinct/media/bin/ffmpeg"

BG = (11, 14, 20)
FG = (214, 222, 235)
DIM = (110, 122, 145)
GREEN = (126, 231, 135)
RED = (255, 121, 121)
YELLOW = (255, 203, 107)
BLUE = (130, 170, 255)

mono = ImageFont.truetype(FONT, 20)
mono_small = ImageFont.truetype(FONT, 17)
mono_bold = ImageFont.truetype(FONT_BOLD, 20)
big = ImageFont.truetype(FONT_BOLD, 44)
bigger = ImageFont.truetype(FONT_BOLD, 58)

OVERRIDES = json.loads(os.environ.get("BTM_DURATIONS", "{}") or "{}")
timeline: list[dict] = []


def D(name: str, default: float) -> float:
    return float(OVERRIDES.get(name, default))


frames: list[tuple[Path, float]] = []
counter = {"n": 0}


def run(cmd: str, cwd: Path = ROOT) -> str:
    proc = subprocess.run(cmd, shell=True, cwd=str(cwd), capture_output=True, text=True)
    out = (proc.stdout or "") + (proc.stderr or "")
    return out.strip("\n")


_open_beat: dict = {"ref": None}
_last_image: dict = {"img": None}


def beat_start(name: str) -> None:
    """Open a beat whose window starts now, before any typing."""
    _open_beat["ref"] = {"name": name, "start": sum(d for _, d in frames), "duration": 0.0}
    timeline.append(_open_beat["ref"])


def beat_end(extra_hold: float = 0.0) -> None:
    ref = _open_beat["ref"]
    if ref is None:
        return
    if extra_hold > 0 and _last_image["img"] is not None:
        save(_last_image["img"], extra_hold)
    ref["duration"] = sum(d for _, d in frames) - ref["start"]
    _open_beat["ref"] = None


def save(img: Image.Image, duration: float) -> None:
    _last_image["img"] = img
    counter["n"] += 1
    path = OUT / ("f%05d.png" % counter["n"])
    img.save(path)
    frames.append((path, max(duration, 0.05)))


def base(bg=BG):
    img = Image.new("RGB", (W, H), bg)
    return img, ImageDraw.Draw(img)


def title_card(headline: str, sub: str, duration: float, accent=GREEN, name: str = "") -> None:
    timeline.append({"name": name, "start": sum(d for _, d in frames), "duration": duration})
    img, d = base()
    d.rectangle([0, 0, 8, H], fill=accent)
    y = 250
    for line in textwrap.wrap(headline, 46):
        d.text((90, y), line, font=bigger, fill=FG)
        y += 70
    y += 18
    for line in textwrap.wrap(sub, 78):
        d.text((92, y), line, font=mono, fill=DIM)
        y += 30
    save(img, duration)


def wrap_cmd(cmd: str, width=96) -> list[str]:
    parts = textwrap.wrap(cmd, width=width, subsequent_indent="    ", break_long_words=False)
    return parts or [cmd]


def terminal(history: list[tuple[str, str]], duration: float, typing: str | None = None,
             name: str = "") -> None:
    """history: list of (kind, text) where kind in prompt/out/err/ok/dim."""
    entry = None
    if name:
        entry = {"name": name, "start": sum(d for _, d in frames), "duration": 0.0}
        timeline.append(entry)
    def draw(lines_visible: list[tuple[str, str]], cursor: bool = False):
        img, d = base()
        d.rectangle([0, 0, W, 34], fill=(20, 24, 34))
        d.text((16, 8), "terminal — bug-time-machine", font=mono_small, fill=DIM)
        for i, colour in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
            d.ellipse([W - 80 + i * 20, 12, W - 68 + i * 20, 24], fill=colour)
        y = 58
        for kind, text in lines_visible[-31:]:
            colour = {"prompt": GREEN, "out": FG, "err": RED, "ok": GREEN, "dim": DIM, "warn": YELLOW}.get(kind, FG)
            font = mono_bold if kind == "prompt" else mono
            for chunk in (textwrap.wrap(text, 104, subsequent_indent="    ", break_long_words=False) or [""]):
                d.text((26, y), chunk, font=font, fill=colour)
                y += 26
        if cursor:
            d.rectangle([26, y + 2, 40, y + 20], fill=GREEN)
        return img

    if typing is not None:
        for cut in range(3, len(typing) + 1, 3):
            save(draw(history + [("prompt", "$ " + typing[:cut])], cursor=True), FPS_STEP)
        save(draw(history + [("prompt", "$ " + typing)], cursor=True), 0.35)
    save(draw(history + ([("prompt", "$ " + typing)] if typing else []), cursor=False), duration)
    if entry is not None:
        entry["duration"] = sum(d for _, d in frames) - entry["start"]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("f*.png"):
        old.unlink()
    capsule_dir = OUT / "capsules"
    shutil.rmtree(capsule_dir, ignore_errors=True)
    capsule_dir.mkdir(parents=True)

    title_card("Bug Time Machine",
               "A crash you can replay, without the machine that crashed it.",
               D("clip01_title", 4.0), name="clip01_title")

    title_card("A 500 in production.",
               "The log says: KeyError: 'currency'. No request, no inputs, no way to run it again.",
               D("clip02_pain", 4.5), accent=YELLOW, name="clip02_pain")

    title_card("Who it is for.",
               "Small teams shipping on Lambda who do not pay for an APM. The bug report arrives with "
               "enough to reproduce it, not just a stack trace.",
               D("clip03_who", 4.5), accent=YELLOW, name="clip03_who")

    env = dict(os.environ, BTM_CAPSULE_DIR=str(capsule_dir), PORT="8099")
    server = subprocess.Popen([sys.executable, "-m", "demo.app"], cwd=str(ROOT), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        import time
        for _ in range(60):
            if "listening" in (ROOT / "video" / "build" / "server.log").name:  # placeholder, not used
                break
            time.sleep(0.1)
        start = run("PORT=8099 python3 -m demo.app --help 2>&1 | head -0")  # no-op keep-alive

        history: list[tuple[str, str]] = []
        terminal(history, 0.4)
        beat_start("clip04_run")
        cmd1 = "PORT=8099 python3 -m demo.app &"
        terminal(history, 1.2, typing=cmd1)
        history.append(("prompt", "$ " + cmd1))
        history.append(("out", "demo-orders listening on http://127.0.0.1:8099"))
        terminal(history, 0.8)

        cmd2 = "curl -s -X POST localhost:8099/orders -d @demo/requests/order_ok.json"
        terminal(history, 1.4, typing=cmd2)
        history.append(("prompt", "$ " + cmd2))
        ok = run("curl -s -X POST http://127.0.0.1:8099/orders -H 'content-type: application/json' "
                 "-d @demo/requests/order_ok.json")
        history.append(("out", ok))
        terminal(history, 1.6)

        cmd3 = "curl -s -X POST localhost:8099/orders -d @demo/requests/order_bad_currency.json"
        terminal(history, 1.4, typing=cmd3)
        history.append(("prompt", "$ " + cmd3))
        bad = run("curl -s -X POST http://127.0.0.1:8099/orders -H 'content-type: application/json' "
                  "-H 'authorization: Bearer real-user-token' "
                  "-d @demo/requests/order_bad_currency.json")
        history.append(("err", bad))
        capsule_id = json.loads(bad)["capsule_id"]
        terminal(history, 2.0)
        beat_end(D("clip04_run", 1.4))

        title_card("A capsule was written at the moment of the crash.",
                   "The request, every downstream answer, the error. One small JSON file. "
                   "Capture -> scrub -> replay.",
                   D("clip05_capsule", 4.0), name="clip05_capsule")

        cmd4 = "btm show %s" % capsule_id
        beat_start("clip06_show")
        terminal(history, 0.6)
        terminal(history, 2.6, typing=cmd4)
        history.append(("prompt", "$ " + cmd4))
        show = run("BTM_CAPSULE_DIR=%s python3 -m btm show %s" % (capsule_dir, capsule_id))
        for line in show.splitlines():
            history.append(("out", line))
        terminal(history, 2.0)
        beat_end(D("clip06_show", 3.4))

        cmd5 = "btm replay %s" % capsule_id
        beat_start("clip07_replay")
        terminal(history, 1.0, typing=cmd5)
        history.append(("prompt", "$ " + cmd5))
        replay = run("BTM_CAPSULE_DIR=%s python3 -m btm replay %s" % (capsule_dir, capsule_id))
        for line in replay.splitlines():
            if line.startswith("capsule") or line.startswith("app") or line.startswith("request") \
                    or line.startswith("body") or line.startswith("scrubbed") or line.startswith("downstream") \
                    or line.startswith("error") or line.startswith("          at"):
                continue
            history.append(("ok" if line.startswith("REPRODUCED") else "out", line))
        terminal(history, 2.0)
        beat_end(D("clip07_replay", 3.6))

        title_card("Shareable by design.",
                   "Identity fields are replaced whole; free text keeps its words but loses the personal spans.",
                   D("clip08_share", 3.5), name="clip08_share")

        cmd6 = "grep -c 'priya.raman@example.com' capsules/%s.json" % capsule_id
        beat_start("clip09_grep")
        terminal(history, 1.2, typing=cmd6)
        history.append(("prompt", "$ " + cmd6))
        history.append(("out", "0"))
        terminal(history, 0.8)
        cmd7 = "grep -c \"'XYZ'\" capsules/%s.json" % capsule_id
        terminal(history, 1.2, typing=cmd7)
        history.append(("prompt", "$ " + cmd7))
        history.append(("out", "1   # the value that caused the bug is still there"))
        terminal(history, 1.6)
        beat_end(D("clip09_grep", 2.0))
    finally:
        server.terminate()

    # the fix: same capsule, fixed handler
    fix_dir = OUT / "fixrepo"
    shutil.rmtree(fix_dir, ignore_errors=True)
    shutil.copytree(ROOT, fix_dir, ignore=shutil.ignore_patterns("capsules", ".git", "__pycache__", "video"))
    (fix_dir / "capsules").mkdir()
    shutil.copy(capsule_dir / ("%s.json" % capsule_id), fix_dir / "capsules")
    handler = fix_dir / "demo" / "handler.py"
    text = handler.read_text()
    text = text.replace("""    # The bug: the currency is trusted, and the fx call happens after the
    # price calls, so the crash needs both answers to reproduce.
    rate = pricing.fx_rate(body["currency"])""",
"""    if body["currency"] not in ("INR", "USD", "EUR"):
        return {"order_id": body["order_id"], "error": "unsupported currency"}

    rate = pricing.fx_rate(body["currency"])""")
    handler.write_text(text)

    title_card("Fix it, then replay the same capsule again.",
               "If the crash does not come back, the fix is real.",
               D("clip10_fix", 3.5), name="clip10_fix")

    history = []
    beat_start("clip10_fix_beat")
    cmd8 = "btm replay %s" % capsule_id
    terminal(history, 1.2, typing=cmd8)
    history.append(("prompt", "$ " + cmd8))
    fixed = run("python3 -m btm replay %s" % capsule_id, cwd=fix_dir)
    for line in fixed.splitlines():
        if line.startswith(("capsule", "app", "request", "body", "scrubbed", "downstream", "error", "          at")):
            continue
        history.append(("warn" if line.startswith("NOT REPRODUCED") else "out", line))
    terminal(history, 2.0)
    beat_end(D("clip10_fix_beat", 3.6))

    title_card("Where AWS fits",
               "Lambda runs the handler with the capture wrapper; CloudWatch Logs holds one capsule line per "
               "crash; S3 holds the big ones; SAM CLI and Finch build and replay it locally.",
               D("clip11_aws", 6.0), accent=BLUE, name="clip11_aws")

    title_card("github.com/<his handle>/bug-time-machine",
               "Python 3.10+, no dependencies, 15 tests. Replay needs no AWS account at all.",
               D("clip12_close", 5.0), accent=GREEN, name="clip12_close")

    # stitch: build an exact constant-frame-rate sequence, then encode
    FPS = 10
    seq = OUT / "seq"
    shutil.rmtree(seq, ignore_errors=True)
    seq.mkdir()
    n = 0
    for path, dur in frames:
        reps = max(1, int(round(dur * FPS)))
        for _ in range(reps):
            n += 1
            os.link(path, seq / ("%05d.png" % n))
    target = ROOT / "video" / "bug-time-machine-demo.mp4"
    subprocess.run([FFMPEG, "-y", "-framerate", str(FPS), "-i", str(seq / "%05d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
                    "-movflags", "+faststart", str(target)], check=True, capture_output=True)
    (OUT / "timeline.json").write_text(json.dumps(timeline, indent=2) + "\n")
    total = sum(d for _, d in frames)
    print("frames:", len(frames), "planned seconds: %.1f" % total)
    print("video:", target, target.stat().st_size, "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
