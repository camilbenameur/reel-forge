"""The ``render`` step: renders the reel with Remotion (studio/), h264, crf 18, props = timeline.json.

Command run in studio/:

    npx remotion render src/index.ts Reel <reels/.../render.mp4> --props=<reels/.../timeline.json> --codec h264 --crf 18 \\
        --color-space=bt709 --pixel-format=yuv420p --jpeg-quality=95

with NODE_OPTIONS=--dns-result-order=ipv4first (ports and IPv4 fixed by studio/remotion.config.ts: 4310/4311, never ::1).
Concurrency: REELFORGE_RENDER_CONCURRENCY (default 2: at 4 tabs the ffmpeg assembly runs out of memory on a machine with
4 GB free).
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from typing import TYPE_CHECKING

from . import config, secrets
from .reel import Reel, ReelError

if TYPE_CHECKING:
    import numpy

log = logging.getLogger("reelforge.render")

AV_RATE = 16000                 # sample rate of the lag measurement
AV_WINDOW_S = 10.0              # first seconds of the audio compared
AV_MAX_LAG_S = 0.25             # search range of the lag (either direction)
AV_MIN_FIX_S = 0.010            # below this lag the file is left alone
BT709_BSF = "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"


def _decode(path: Path, seconds: float, ffmpeg: str) -> "numpy.ndarray":
    import numpy as np
    proc = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-t", str(seconds), "-vn", "-ac", "1", "-ar", str(AV_RATE),
                           "-f", "f32le", "-"], capture_output=True)
    if proc.returncode != 0:
        raise ReelError(f"ffmpeg could not decode {path}: {proc.stderr.decode(errors='replace')[-200:]}")
    return np.frombuffer(proc.stdout, dtype="<f4").astype("float64")


def measure_lag(mp4: str | Path, voice_wav: str | Path, ffmpeg: str = "ffmpeg") -> float:
    """Seconds by which the audio of ``mp4`` is LATE relative to ``voice_wav`` (negative: early), by cross-correlation of the
    first AV_WINDOW_S seconds (16 kHz mono)."""
    import numpy as np
    a = _decode(Path(mp4), AV_WINDOW_S + 1, ffmpeg)[: int((AV_WINDOW_S + 1) * AV_RATE)]
    b = _decode(Path(voice_wav), AV_WINDOW_S, ffmpeg)[: int(AV_WINDOW_S * AV_RATE)]
    n = min(len(a), len(b) + int(AV_MAX_LAG_S * AV_RATE))
    if len(b) < AV_RATE or n < AV_RATE:
        raise ReelError("audio too short to measure the lag")
    size = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    corr = np.fft.irfft(np.fft.rfft(a, size) * np.conj(np.fft.rfft(b, size)), size)
    m = int(AV_MAX_LAG_S * AV_RATE)
    window = np.concatenate([corr[-m:], corr[: m + 1]])        # lags -m .. +m
    return (int(np.argmax(window)) - m) / AV_RATE


def video_color_tags(mp4: str | Path) -> dict[str, str]:
    ffprobe = shutil.which("ffprobe") or "ffprobe"
    out = subprocess.run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=color_range,color_space,color_transfer,color_primaries", "-of", "default=nw=1", str(mp4)],
                         capture_output=True, text=True)
    return dict(line.split("=", 1) for line in out.stdout.split() if "=" in line)


def fix_av(mp4: str | Path, voice_wav: str | Path, *, dry_run: bool = False) -> dict:
    """Post-process a Remotion render without re-encoding the video: (1) the audio is ~43 ms late (AAC priming kept without an
    edit list): measure the lag against ``voice_wav`` and, if above AV_MIN_FIX_S, shift the audio earlier (stream copy with a
    negative input offset; if the result is not within tolerance, the audio alone is re-encoded with its head trimmed);
    (2) tag the video bt709 (primaries, transfer, matrix) in the H.264 stream. The file is replaced in place. If ffmpeg or numpy
    is missing, or anything fails, a warning is logged and the original is kept. Returns {"lag_before", "lag_after", "fixed"}."""
    mp4, voice_wav = Path(mp4), Path(voice_wav)
    info: dict = {"fixed": False, "lag_before": None, "lag_after": None}
    ffmpeg = shutil.which("ffmpeg")
    try:
        import numpy  # noqa: F401
    except ImportError:
        log.warning("fix-av skipped: numpy is missing (%s left as is)", mp4)
        return info
    if not ffmpeg:
        log.warning("fix-av skipped: ffmpeg is missing (%s left as is)", mp4)
        return info
    try:
        lag = measure_lag(mp4, voice_wav, ffmpeg)
        info["lag_before"] = round(lag, 4)
        tagged = video_color_tags(mp4)
        full = all(tagged.get(k) == "bt709" for k in ("color_space", "color_transfer", "color_primaries"))
        if abs(lag) <= AV_MIN_FIX_S and full:
            info["lag_after"] = info["lag_before"]
            return info
        if dry_run:
            return info
        shift = lag if abs(lag) > AV_MIN_FIX_S else 0.0
        with tempfile.TemporaryDirectory(dir=str(mp4.parent)) as tmp:
            candidates = []
            base_cmd = [ffmpeg, "-y", "-v", "error"]
            tail = ["-map", "0:v", "-map", "1:a", "-c", "copy", "-bsf:v", BT709_BSF, "-movflags", "+faststart"]
            candidates.append(base_cmd + ["-i", str(mp4), "-itsoffset", f"{-shift:.4f}", "-i", str(mp4)] + tail)
            reencode = base_cmd + ["-i", str(mp4)]
            af = f"atrim=start={shift:.4f},asetpts=PTS-STARTPTS" if shift > 0 else f"adelay={int(round(-shift * 1000))}:all=1"
            reencode += ["-map", "0:v", "-map", "0:a", "-c:v", "copy", "-bsf:v", BT709_BSF, "-af", af, "-c:a", "aac",
                         "-b:a", "192k", "-movflags", "+faststart"]
            for n, cmd in enumerate(candidates + [reencode]):
                out = Path(tmp) / f"out{n}.mp4"
                proc = subprocess.run(cmd + [str(out)], capture_output=True, text=True)
                if proc.returncode != 0 or not out.exists():
                    log.warning("fix-av: ffmpeg attempt %d failed: %s", n + 1, (proc.stderr or "")[-200:])
                    continue
                after = measure_lag(out, voice_wav, ffmpeg)
                if abs(after) <= AV_MIN_FIX_S * 1.5:
                    shutil.move(str(out), str(mp4))
                    info.update(fixed=True, lag_after=round(after, 4))
                    return info
                log.warning("fix-av: attempt %d leaves a lag of %.0f ms", n + 1, after * 1000)
        log.warning("fix-av: no attempt reached the tolerance: %s left as is", mp4)
    except (ReelError, OSError, ValueError) as exc:
        log.warning("fix-av failed (%s): %s left as is", exc, mp4)
    return info


def main(argv: list[str] | None = None) -> int:
    """``python -m reelforge.render fix-av <mp4> <voice.wav>``: fix the audio lag and the colour tags of an existing render."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 3 or argv[0] != "fix-av":
        print("usage: python -m reelforge.render fix-av <render.mp4> <voice.wav>", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    result = fix_av(argv[1], argv[2])
    print(result)
    return 0 if result["fixed"] or result["lag_before"] is not None else 1


if __name__ == "__main__":
    raise SystemExit(main())


def command(reel: Reel) -> list[str]:
    npx = shutil.which("npx") or "npx"
    return [npx, "remotion", "render", "src/index.ts", "Reel", str(reel.path("render.mp4")),
            f"--props={reel.path('timeline.json')}", "--codec", "h264", "--crf", "18",
            # Standard limited-range BT.709 yuv420p: the default (yuvj420p, full range, BT.601 matrix) is re-tagged
            # differently by players and platforms and shifts the paper colour. JPEG frames at 95 avoid ringing on
            # the red/black edges of stamps and icons.
            "--color-space=bt709", "--pixel-format=yuv420p", "--jpeg-quality=95",
            f"--concurrency={config.render_concurrency()}"]


def run(reel: Reel, force: bool = False) -> str:
    output = reel.path("render.mp4")
    inputs = (reel.path("timeline.json"), reel.path("voice.wav"))
    if reel.is_fresh(output, *inputs) and not force:
        log.info("render.mp4 is up to date: skipped")
        return str(output)
    reel.read("timeline.json")
    studio = config.paths().studio
    if not (studio / "node_modules").is_dir():
        raise ReelError(f"{studio}/node_modules is missing: run `npm install --ignore-scripts` in studio/")
    public = config.paths().public_reels / reel.name
    if not (public / "voice.wav").is_file():
        raise ReelError(f"{public}/voice.wav is missing: run `python -m reelforge timeline {reel.name} --force`")
    env = secrets.child_env()
    env["NODE_OPTIONS"] = (env.get("NODE_OPTIONS", "") + " --dns-result-order=ipv4first").strip()
    cmd = command(reel)
    log.info("render: %s", " ".join(cmd))
    reel.invalidate(output)             # Remotion writes straight to render.mp4, then fix_av corrects it
    proc = subprocess.run(cmd, cwd=str(studio), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    reel.path("qa").mkdir(exist_ok=True)
    reel.path("qa", "render.log").write_text((proc.stdout or "") + "\n" + (proc.stderr or ""), encoding="utf-8")
    if proc.returncode != 0 or not output.exists():
        raise ReelError(f"Remotion render failed (code {proc.returncode}): {(proc.stderr or proc.stdout).strip()[-600:]}")
    fix_av(output, reel.path("voice.wav"))
    reel.mark(output, *inputs)
    reel.update_state(render={"file": "render.mp4", "size": output.stat().st_size})
    return str(output)
