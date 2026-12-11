"""Run ffmpeg while reporting percentage progress."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Callable

_NO_WINDOW = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def find_ffprobe(ffmpeg_bin: str | None) -> str | None:
    """Find ffprobe next to ffmpeg, then on PATH."""
    if ffmpeg_bin:
        folder = Path(ffmpeg_bin).parent
        for name in ("ffprobe.exe", "ffprobe"):
            candidate = folder / name
            if candidate.is_file():
                return str(candidate)
    return shutil.which("ffprobe")


def probe_duration(ffmpeg_bin: str | None, media_path: str, ffprobe_bin: str | None = None) -> float:
    """Return media duration in seconds, or 0 when it cannot be determined."""
    ffprobe = ffprobe_bin or find_ffprobe(ffmpeg_bin)
    if ffprobe:
        try:
            result = subprocess.run(
                [
                    ffprobe,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    media_path,
                ],
                capture_output=True,
                text=True,
                timeout=30,
                creationflags=_NO_WINDOW,
            )
            if result.returncode == 0:
                return max(0.0, float(result.stdout.strip()))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass

    if ffmpeg_bin:
        try:
            result = subprocess.run(
                [ffmpeg_bin, "-hide_banner", "-i", media_path],
                capture_output=True,
                text=True,
                timeout=30,
                creationflags=_NO_WINDOW,
            )
            match = _DURATION_RE.search(result.stderr or "")
            if match:
                hours, minutes, seconds = match.groups()
                return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        except (OSError, subprocess.SubprocessError):
            pass
    return 0.0


def _percent_from_line(line: str, duration: float) -> int | None:
    if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
        try:
            microseconds = int(line.split("=", 1)[1])
        except ValueError:
            return None
        return min(99, int(microseconds / (duration * 1_000_000) * 100))
    if line.startswith("out_time="):
        value = line.split("=", 1)[1]
        parts = value.split(":")
        if len(parts) == 3:
            try:
                seconds = int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
            except ValueError:
                return None
            return min(99, int(seconds / duration * 100))
    return None


def run_ffmpeg_with_progress(
    cmd: list[str],
    duration: float,
    progress_callback: Callable[[int], None] | None = None,
    timeout: float = 3600,
) -> tuple[int, str]:
    """Run *cmd* and report 0-100 progress.

    *cmd* must include ``-progress pipe:1 -nostats``. The callback runs on the
    calling thread so it can safely update the Qt progress bar.
    """
    if progress_callback is None or duration <= 0:
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                creationflags=_NO_WINDOW,
            )
            stderr = result.stderr.decode("utf-8", errors="replace") if result.stderr else ""
            return result.returncode, stderr
        except subprocess.TimeoutExpired:
            return 124, "ffmpeg timed out"
        except OSError as exc:
            return 1, str(exc)

    err_file = tempfile.TemporaryFile()
    proc = None
    last_percent = -1
    timed_out = False

    def _on_timeout() -> None:
        nonlocal timed_out
        timed_out = True
        if proc is not None and proc.poll() is None:
            proc.kill()

    timer = threading.Timer(timeout, _on_timeout)
    timer.daemon = True
    timer.start()
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=err_file,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_NO_WINDOW,
        )
        if proc.stdout is not None:
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if line == "progress=end":
                    if last_percent < 100:
                        last_percent = 100
                        progress_callback(100)
                    continue
                percent = _percent_from_line(line, duration)
                if percent is not None and percent > last_percent:
                    last_percent = percent
                    progress_callback(percent)

        returncode = proc.wait()
        err_file.seek(0)
        stderr = err_file.read().decode("utf-8", errors="replace")
        if timed_out:
            return 124, stderr or "ffmpeg timed out"
        if returncode == 0 and last_percent < 100:
            progress_callback(100)
        return returncode, stderr
    finally:
        timer.cancel()
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait()
        err_file.close()
