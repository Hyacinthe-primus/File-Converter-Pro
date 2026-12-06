"""Audio/video presets, run through a real ffmpeg when it is installed."""

import shutil
import subprocess

import pytest

ffmpeg = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(ffmpeg is None, reason="ffmpeg not installed")


def test_10bit_hevc_video_to_mp4_is_8bit_h264(tmp_path):
    from converter.mixins import MediaConverters

    src = tmp_path / "phone.mov"
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=s=320x240:d=1",
            "-codec:v",
            "libx265",
            "-pix_fmt",
            "yuv420p10le",
            "-x265-params",
            "log-level=none",
            str(src),
        ],
        check=True,
    )
    dst = tmp_path / "phone.mp4"

    assert MediaConverters()._ffmpeg_convert(str(src), str(dst), "video_to_mp4")
    probe = subprocess.run(
        [
            shutil.which("ffprobe"),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=profile,pix_fmt",
            "-of",
            "csv=p=0",
            str(dst),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert probe.stdout.strip() == "High,yuv420p"
