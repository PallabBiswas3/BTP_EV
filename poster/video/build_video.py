"""Build the two-minute ICC-12 poster video from slides.tex and narration.md.

    python poster/video/build_video.py [--voice Zira] [--rate 0]

Steps: compile slides.tex (XeLaTeX) -> render each page at 1920x1080 -> one narration WAV per
slide (your recording voice/slideN.wav if present, else Windows SAPI text-to-speech) -> subtitles
(poster_video.srt, sentence timing proportional to length) -> H.264/AAC MP4 with the subtitles as
a selectable track. Needs: xelatex, PyMuPDF, imageio-ffmpeg (bundled ffmpeg), Windows PowerShell.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import wave
from pathlib import Path

import fitz  # PyMuPDF
import imageio_ffmpeg

HERE = Path(__file__).resolve().parent
BUILD = HERE / "build"
VOICE = HERE / "voice"
PAD = 0.45        # seconds of silence after each slide's narration
LEAD = 0.6        # seconds before the first word


def compile_slides():
    for _ in range(2):
        subprocess.run(["xelatex", "-interaction=nonstopmode", "slides.tex"], cwd=HERE,
                       stdout=subprocess.DEVNULL, check=True)


def render_slides():
    BUILD.mkdir(exist_ok=True)
    doc = fitz.open(HERE / "slides.pdf")
    paths = []
    for i, page in enumerate(doc):
        zoom = 1920 / page.rect.width
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        path = BUILD / f"slide{i + 1}.png"
        pix.save(path)
        paths.append(path)
    return paths


def read_narration():
    text = (HERE / "narration.md").read_text(encoding="utf-8")
    parts = re.split(r"^## Slide \d+\s*$", text, flags=re.M)[1:]
    return [" ".join(p.split()) for p in parts]


def synthesise(text: str, out: Path, voice: str, rate: int):
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$s.SelectVoice('Microsoft {voice} Desktop'); $s.Rate = {rate};"
        "$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(44100, "
        "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono);"
        f"$s.SetOutputToWaveFile('{out}', $f);"
        "$s.Speak([Console]::In.ReadToEnd()); $s.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], input=text, text=True, check=True)


def wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def to_standard_wav(src: Path, dst: Path):
    """Any recording -> 44.1 kHz mono 16-bit, so all slides concatenate cleanly."""
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "44100",
                    "-sample_fmt", "s16", str(dst)], check=True)


def concat_audio(clips, out: Path):
    with wave.open(str(clips[0][0])) as w:
        params = w.getparams()
    rate, width = params.framerate, params.sampwidth
    silence = lambda s: b"\x00" * int(s * rate) * width  # noqa: E731
    with wave.open(str(out), "wb") as o:
        o.setparams(params)
        o.writeframes(silence(LEAD))
        for path, _ in clips:
            with wave.open(str(path)) as w:
                o.writeframes(w.readframes(w.getnframes()))
            o.writeframes(silence(PAD))


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_srt(texts, durations, out: Path):
    lines, n, t = [], 1, LEAD
    for text, dur in zip(texts, durations):
        sentences = [s for s in re.split(r"(?<=[.!?])\s+", text) if s]
        total = sum(len(s) for s in sentences)
        start = t
        for s in sentences:
            end = start + dur * len(s) / total
            lines += [str(n), f"{srt_time(start)} --> {srt_time(end)}", s, ""]
            n, start = n + 1, end
        t += dur + PAD
    out.write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--voice", default="Zira", choices=["Zira", "David"])
    ap.add_argument("--rate", type=int, default=1, help="SAPI speaking rate, -10..10")
    ap.add_argument("--skip-latex", action="store_true")
    args = ap.parse_args()

    if not args.skip_latex:
        compile_slides()
    slides = render_slides()
    texts = read_narration()
    assert len(texts) == len(slides), f"{len(texts)} narration sections for {len(slides)} slides"

    clips = []
    for i, text in enumerate(texts, start=1):
        own = next((p for p in VOICE.glob(f"slide{i}.*")), None) if VOICE.exists() else None
        wav = BUILD / f"slide{i}.wav"
        if own is not None:
            to_standard_wav(own, wav)
        else:
            synthesise(text, wav, args.voice, args.rate)
        clips.append((wav, wav_seconds(wav)))
        print(f"slide {i}: {clips[-1][1]:5.1f} s  ({'recording' if own else 'TTS'})")
    durations = [d for _, d in clips]
    audio = BUILD / "narration.wav"
    concat_audio(clips, audio)
    total = LEAD + sum(d + PAD for d in durations)
    print(f"total {total:.1f} s" + ("  ** over 2:00 **" if total > 120 else ""))

    srt = HERE / "poster_video.srt"
    write_srt(texts, durations, srt)

    # Each slide is shown for its narration (+ pad); the first also covers the lead-in.
    listing = BUILD / "slides.txt"
    shows = [d + PAD for d in durations]
    shows[0] += LEAD
    entries = [f"file '{p.as_posix()}'\nduration {s:.3f}" for p, s in zip(slides, shows)]
    listing.write_text("\n".join(entries) + f"\nfile '{slides[-1].as_posix()}'\n", encoding="utf-8")

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    out = HERE / "poster_video.mp4"
    subprocess.run([ff, "-y", "-loglevel", "error",
                    "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-i", str(audio), "-i", str(srt),
                    "-map", "0:v", "-map", "1:a", "-map", "2:s",
                    "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p", "-r", "30",
                    "-vf", "scale=1920:1080,setsar=1",
                    "-c:a", "aac", "-b:a", "160k", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
                    "-shortest", "-movflags", "+faststart", str(out)], check=True)
    print("wrote", out, f"({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
