"""Mux narration WAVs into the demo video, retiming beats so no line is cut off.

Usage: python3 video/add_narration.py <zip-of-wavs>
Each WAV is named after its clip (clip01_title.wav ...). Beats grow to fit the
audio, the video is rebuilt, then the clips are placed at their beat starts.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import wave
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "video" / "build"
FFMPEG = shutil.which("ffmpeg") or "/opt/instinct/media/bin/ffmpeg"
RATE = 44100
LEAD = 0.35

CLIP_TO_BEAT = {
    "clip01_title": ["clip01_title"],
    "clip02_pain": ["clip02_pain"],
    "clip03_who": ["clip03_who"],
    "clip04_run": ["clip04_run"],
    "clip05_capsule": ["clip05_capsule"],
    "clip06_show": ["clip06_show"],
    "clip07_replay": ["clip07_replay"],
    "clip08_share": ["clip08_share"],
    "clip09_grep": ["clip09_grep"],
    "clip10_fix": ["clip10_fix", "clip10_fix_beat"],
    "clip11_aws": ["clip11_aws"],
    "clip12_close": ["clip12_close"],
}


def normalize(src: Path, dst: Path) -> None:
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(src), "-ar", str(RATE), "-ac", "1",
                    "-c:a", "pcm_s16le", str(dst)], check=True)


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as fh:
        return fh.getnframes() / float(fh.getframerate())


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: add_narration.py <zip-of-wavs>", file=sys.stderr)
        return 2
    zip_path = Path(sys.argv[1])
    audio_dir = BUILD / "audio"
    shutil.rmtree(audio_dir, ignore_errors=True)
    audio_dir.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(audio_dir)

    clips: dict[str, Path] = {}
    for wav in sorted(audio_dir.rglob("*.wav")):
        name = wav.stem
        target = audio_dir / ("%s.norm.wav" % name)
        normalize(wav, target)
        clips[name] = target
    if not clips:
        print("no wav files in", zip_path, file=sys.stderr)
        return 2

    timeline = {b["name"]: b for b in json.loads((BUILD / "timeline.json").read_text()) if b["name"]}
    overrides: dict[str, float] = {}
    for clip, beats in CLIP_TO_BEAT.items():
        if clip not in clips:
            continue
        need = wav_seconds(clips[clip]) + LEAD
        have = sum(timeline[b]["duration"] for b in beats if b in timeline)
        if need > have and beats[0] in timeline:
            overrides[beats[0]] = round(timeline[beats[0]]["duration"] + (need - have), 2)
            print("%s: extending %s by %.2fs" % (clip, beats[0], need - have))

    env = dict(os.environ, BTM_DURATIONS=json.dumps(overrides))
    subprocess.run([sys.executable, str(ROOT / "video" / "make_video.py")], check=True, env=env)

    timeline = {b["name"]: b for b in json.loads((BUILD / "timeline.json").read_text()) if b["name"]}
    total = max(b["start"] + b["duration"] for b in timeline.values()) + 0.4

    out_wav = BUILD / "narration.wav"
    with wave.open(str(out_wav), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        written = 0.0
        for clip, beats in CLIP_TO_BEAT.items():
            if clip not in clips:
                continue
            start = min(timeline[b]["start"] for b in beats if b in timeline)
            if start > written:
                out.writeframes(b"\x00\x00" * int((start - written) * RATE))
                written = start
            with wave.open(str(clips[clip]), "rb") as fh:
                data = fh.readframes(fh.getnframes())
            out.writeframes(data)
            written += len(data) / 2.0 / RATE
        if total > written:
            out.writeframes(b"\x00\x00" * int((total - written) * RATE))

    video_in = ROOT / "video" / "bug-time-machine-demo.mp4"
    final = ROOT / "video" / "bug-time-machine-demo-narrated.mp4"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(video_in), "-i", str(out_wav),
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest",
                    "-movflags", "+faststart", str(final)], check=True)
    print("narrated video:", final, "%.1fs" % total)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
