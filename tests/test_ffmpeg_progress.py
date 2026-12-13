"""FFmpeg progress reporting."""

import shutil
import subprocess

import pytest

from ffmpeg_progress import find_ffprobe, probe_duration, run_ffmpeg_with_progress

ffmpeg = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(ffmpeg is None, reason="ffmpeg not installed")


def _make_clip(path):
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=s=160x120:d=1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
    )


def test_probe_duration(tmp_path):
    src = tmp_path / "clip.mp4"
    _make_clip(src)

    duration = probe_duration(ffmpeg, str(src), find_ffprobe(ffmpeg))
    assert 0.8 <= duration <= 1.5


def test_run_ffmpeg_with_progress(tmp_path):
    src = tmp_path / "clip.mp4"
    _make_clip(src)
    dst = tmp_path / "out.mp4"
    progress = []
    cmd = [
        ffmpeg,
        "-y",
        "-v",
        "error",
        "-i",
        str(src),
        "-c:v",
        "libx264",
        "-an",
        "-progress",
        "pipe:1",
        "-nostats",
        str(dst),
    ]

    returncode, stderr = run_ffmpeg_with_progress(
        cmd,
        probe_duration(ffmpeg, str(src)),
        progress_callback=progress.append,
    )

    assert returncode == 0, stderr
    assert dst.is_file()
    assert progress
    assert progress[-1] == 100
    assert progress == sorted(progress)


def test_video_optimizer_reports_progress(tmp_path):
    from app.mixins.media_optimizer import MediaOptimizerMixin

    src = tmp_path / "clip.mp4"
    _make_clip(src)
    dst = tmp_path / "optimized.mp4"
    progress = []

    class Harness(MediaOptimizerMixin):
        pass

    assert Harness().optimize_av_file(str(src), str(dst), 2, "video", progress_callback=progress.append)
    assert dst.is_file()
    assert progress[-1] == 100
    assert any(0 < value < 100 for value in progress)
